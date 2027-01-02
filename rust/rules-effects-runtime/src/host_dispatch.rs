//! Generic `EffectsFlowCallbacks` adapter parameterized over [`EffectsRuntimeCallbacks`].
#![allow(unused_imports, unused_variables, dead_code, clippy::all)]

use std::collections::BTreeMap;
use std::ops::Range;
use std::sync::Arc;

use np_card_program::artifacts::action_targets::{DeclaredTargetGroup, TargetGroup, TargetGroupId};
use np_card_program::artifacts::continuous::GrantedAbility;
use np_card_program::artifacts::cost::{CostSlotId, ModeId};
use np_card_program::artifacts::effect_operands::CanonicalEffect;
use np_card_program::artifacts::entry::BasicLandType;
use np_card_program::artifacts::instruction::*;
use np_card_program::artifacts::instruction_path::{InstructionBranch, InstructionPath};
use np_card_program::artifacts::library::*;
use np_card_program::artifacts::private_selection::LandSelector;
use np_card_program::artifacts::quantity::*;
use np_card_program::artifacts::recipient::*;
use np_card_program::artifacts::token_die::D20TokenResult;
use np_card_program::artifacts::*;
use np_card_program::combat_spec::DeclarationRestriction;
use np_card_program::layer_spec::{Duration, Modifier, SourceContinuitySnapshot};
use np_rules_combat::host::CombatHost;
use np_rules_effects_dispatch::host::{
    self as dh,
    AdmittedInstruction, AdmittedModeBody, ApnapStep, AttachmentPurpose, AuraEntry,
    AuraEntryProgress, AuthorizedLibraryPrompt, AuthorizedPrivatePrompt, BoundAbilityBody,
    CharacteristicRead, CombatError, CounterAmountUpdate, CounterDestination, CounterDirection,
    CounterDraft, CounterFollowupPolicy, CounterOutcome, CounterReceipt, DamageDraft,
    DamageProgress, DepartureDemand, DestructionDraft, DestructionProgress, DrawMode,
    DrawProgress, DrawResult, EnteringAttack, EntryAim, FaceDownArrival,
    FaceUpExileProof, GoadBatchResult, HandInspectionProgress, LibraryProgress, LifeBatch,
    LifeGainPlan, ManaEffectOutcome, ManaRecipient, ManifestDreadResult, ManifestResult,
    MatchContext, Occurrence, OpaqueValue, PaidSourceDeparture, PaymentQuote,
    PermanentStatusChange, PredicateFacts, PrefixPlan, PreparedAuraAttachment,
    PreparedCanonicalEffect, PreparedCounters, QuantitySnapshot, ResolvedCounterLeg, RevealedTop,
    SacrificeStep, SearchNamedProgress, TargetContext, TargetLibraryInspectionProgress,
    TemptProgress, TextBoxSnapshot, TombPrompt, VentureMode, VentureProgress, ZoneDraft,
    ZoneProgress,
};
use np_rules_effects_dispatch::types::{
    EffectDecision as DEffectDecision, EffectProgress as DEffectProgress,
    InstructionOutcome as DInstructionOutcome,
};
use np_rules_effects_library::host::{
    AdmittedInstruction as LAdmittedInstruction,
    DepartureDemand as LDepartureDemand,
    EffectDecision as LEffectDecision,
    EffectProgress as LEffectProgress,
    InstructionOutcome as LInstructionOutcome,
    PrefixPlan as LPrefixPlan,
    PreparedCanonicalEffect as LPreparedCanonicalEffect,
    ScryPartition as LScryPartition,
};
use np_rules_effects_library::library::LibraryProgress as LLibraryProgress;
use np_rules_effects_rules::host::{
    ActiveAbilities as RActiveAbilities, AttachmentLink as RAttachmentLink,
    ChildRequest as RChildRequest, MatchContext as RMatchContext, ReadStage as RReadStage,
    ResolutionManaRequest as RResolutionManaRequest,
    ResolutionPaymentAnswer as RResolutionPaymentAnswer,
};
use np_rules_effects_rules::{
    EffectDecision as REffectDecision, EffectProgress as REffectProgress,
    InstructionOutcome as RInstructionOutcome,
};
use np_rules_events_core::host::EventsCoreHost;
use np_rules_events_domains::host::EventsDomainsHost;
use np_rules_events_occurrences::host::EventOccurrencesHost;
use np_rules_events_zones::host::EventsZonesHost;
use np_rules_host_effects_flow::EffectsFlowCallbacks;
use np_rules_layers::host::LayerHost;
use np_rules_state::host::StateHost;
use np_rules_state_data::actions::{PaidCostReceipt, ResolutionManaRequest};
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::attachments::AuraEntryChoice;
use np_rules_state_data::combat::attack_obligations::BlockingRequirement;
use np_rules_state_data::combat::{AttackRecipient, CombatEvent};
use np_rules_state_data::effects::choose_mana::ChooseManaRequest;
use np_rules_state_data::effects::counter_kind_choice::Rule;
use np_rules_state_data::effects::discover::DiscoverRequest;
use np_rules_state_data::effects::dungeon::{DungeonId, DungeonRoomRef};
use np_rules_state_data::effects::optional_payment::OptionalPaymentRequest;
use np_rules_state_data::effects::private_selection::hand_inspection::{HandInspectionMove, HandInspectionRequest};
use np_rules_state_data::effects::private_selection::target_library_inspection::{TargetLibraryInspectionMove, TargetLibraryInspectionRequest};
use np_rules_state_data::effects::tempt::RingState;
use np_rules_state_data::effects::*;
use np_rules_state_data::events::damage::ReplacementChoice;
use np_rules_state_data::events::departures::{DepartureReceipt, PaidDepartureKind, QuantityDemand};
use np_rules_state_data::events::destruction_regeneration::{DeathExileMark, DestructionChoice, DestructionContinuation, DestructionProposal};
use np_rules_state_data::events::library_disclosure::LibraryRevealReceipt;
use np_rules_state_data::events::occurrences::TriggerContext;
use np_rules_state_data::events::tap::CommittedTapCause;
use np_rules_state_data::events::triggers::{Trigger, TriggerSpec};
use np_rules_state_data::events::zone::ZoneSelection;
use np_rules_state_data::events::{DamageContinuation, DamageProposal, DamageSource, Event, EventError, EventId, EventKind, ZoneArrival, ZoneChoice, ZoneContinuation, ZoneOptions, ZoneProposal};
use np_rules_state_data::layers::{CharacteristicFacts, CopyValues, PhaseReturn};
use np_rules_state_data::scheduler::child_cast::ChildQuote;
use np_rules_state_data::scheduler::miracle::Reveal as MiracleReveal;
use np_rules_state_data::scheduler::types::{CounterTargetSnapshot, TurnState};
use np_rules_state_data::scheduler::{NativeDecisionReceipt, StackEntry};
use np_rules_state_data::state::{
    Card, ChampionPairKey, ExileLinkLifetime, FaceState, LibraryPosition, ManaPool, ObjectRef,
    PermittedPlayPrice, PlayPermissionDuration, PlayerCounterName, SeatId, StackId, State,
    StateError, SyntheticTokenForm, Zone,
};
use np_rules_state_data::wire::{Action, ChoiceSlot, Error, Offer, Selection, Target};
use np_rules_state_data::{attachments, combat};

use crate::callbacks::EffectsRuntimeCallbacks;
use crate::effects;
use crate::events_shim as events;
use crate::layers_shim as layers;
use crate::shims;
use crate::shims::basic_land_type::RequestExt;
use crate::shims::bounded_hand_cast::BoundedHandCastRequestExt;
use crate::shims::cast_targeted_graveyard::CastTargetedGraveyardRequestExt;
use crate::shims::champion::ChampionRequestExt;
use crate::shims::choose_graveyard_return::ChooseOpponentRequestExt;
use crate::shims::choose_graveyard_return::ChooseGraveyardReturnRequestExt;
use crate::shims::choose_mana::ChooseManaRequestExt;
use crate::shims::choose_option::ChooseOptionRequestExt;
use crate::shims::choose_untap_lands::ChooseUntapLandsChoiceExt;
use crate::shims::cipher::EncodeRequestExt;
use crate::shims::cipher::EncodeMoveExt;
use crate::shims::cipher::CopyRequestExt;
use crate::shims::clash::RequestExt2;
use crate::shims::committed_sacrifice::SacrificeChoiceExt;
use crate::shims::committed_sacrifice::CommittedSacrificePendingExt;
use crate::shims::controlled_attachment_set::ControlledAttachmentChoiceExt;
use crate::shims::copy_retarget::CopyRetargetRequestExt;
use crate::shims::counter_kind_choice::RuleExt;
use crate::shims::counter_kind_choice::CounterKindChoiceExt;
use crate::shims::counter_placement::CounterRemovalChoiceExt;
use crate::shims::creature_type::RequestExt3;
use crate::shims::cumulative_upkeep::RequestExt4;
use crate::shims::cumulative_upkeep::ObjectRequestExt;
use crate::shims::cumulative_upkeep::LifeRequestExt;
use crate::shims::cumulative_upkeep::ManaRequestExt;
use crate::shims::death_returns::AuraReturnExt;
use crate::shims::delayed::DelayClockExt;
use crate::shims::delayed::DelayedCleanupKindExt;
use crate::shims::delayed::RegistrationExt;
use crate::shims::delayed::DelayedTriggerExt;
use crate::shims::designations::DayNightDesignationExt;
use crate::shims::designations::DesignationStateExt;
use crate::shims::discard_draw_up_to::DiscardDrawUpToChoiceExt;
use crate::shims::discard_hands::RequestExt5;
use crate::shims::discard_hands::DiscardHandsMoveExt;
use crate::shims::discover::DiscoverRequestExt;
use crate::shims::discover::DiscoverMoveExt;
use crate::shims::draws::DrawHoldExt;
use crate::shims::dungeon::RequestExt6;
use crate::shims::dungeon::DungeonVisitExt;
use crate::shims::dungeon::DungeonJourneyExt;
use crate::shims::dungeon::DungeonStateExt;
use crate::shims::dungeon::VentureRoomRequestExt;
use crate::shims::exile_top_choose::ChooseExiledForPlayRequestExt;
use crate::shims::exploit::ExploitRequestExt;
use crate::shims::gain_control::ControlEffectExt;
use crate::shims::library::LibraryRequestExt;
use crate::shims::library_piles::RoundExt;
use crate::shims::library_piles::WindowExt;
use crate::shims::library_piles::PileRequestExt;
use crate::shims::optional::OptionalManaRequestExt;
use crate::shims::optional::OptionalRequestExt;
use crate::shims::optional::OptionalBranchExt;
use crate::shims::optional_payment::OptionalPaymentRequestExt;
use crate::shims::own_commander::ReturnOwnCommanderRequestExt;
use crate::shims::own_commander::OwnedCommanderManaValueRequestExt;
use crate::shims::private_selection::RevealedHandExt;
use crate::shims::private_selection::HandInspectionRequestExt;
use crate::shims::private_selection::HandInspectionMoveExt;
use crate::shims::private_selection::TargetLibraryInspectionRequestExt;
use crate::shims::private_selection::TargetLibraryInspectionMoveExt;
use crate::shims::private_selection::PrivateOperandExt;
use crate::shims::private_selection::PrivateChoiceExt;
use crate::shims::private_selection::PrivateChoiceExt2;
use crate::shims::private_selection::PrivateMoveExt;
use crate::shims::private_selection::ApnapChoiceExt;
use crate::shims::private_selection::ApnapMoveExt;
use crate::shims::proliferate::ProliferateChoiceExt;
use crate::shims::put_graveyard_targets_in_library::PutGraveyardTargetsInLibraryChoiceExt;
use crate::shims::reanimation_riders::ArrivalKeywordChoiceExt;
use crate::shims::reveal_colored_hand::RevealColoredHandChoiceExt;
use crate::shims::search_departed_name::RequestExt7;
use crate::shims::search_named::SearchNamedRequestExt;
use crate::shims::search_partition::PresentationExt;
use crate::shims::search_partition::RequestExt8;
use crate::shims::soulbond::SoulbondRequestExt;
use crate::shims::spell_names::ResolvingSpellNamesExt;
use crate::shims::spell_names::SpellNameLedgerExt;
use crate::shims::tempt::RingStateExt;
use crate::shims::tempt::RingBearerRequestExt;
use crate::shims::throne::ThroneRequestExt;
use crate::shims::time_travel::TimeTravelChoiceExt;
use crate::shims::tokens::AttackingTokenRequestExt;
use crate::shims::tomb::TombRequestExt;
use crate::shims::venture_wizard::WizardOfferExt;
use np_rules_layers::CharacteristicFactsExt;
use np_rules_state::{StateCountersExt, StateCountersExt2, StateEntryDesignationExt, StateExileLinksExt, StateGoadExt, CardLegacyExt, StateLegacyExt, LegacyPriorityAuthorityExt, StateLibraryExt, StateLibraryDisclosureExt, StateLinksExt, StateManaExt, StateObjectFormsExt, CardObjectsExt, StateObjectsExt, PlayPermissionDurationExt, ExileDesignationKindExt, GraveyardCastKindExt, TemporaryCastTimingGrantExt, ConsumedPlayPermissionExt, StatePlayPermissionsExt, PlayerCountersExt, StatePlayerCountersExt, StatePreparationExt, StatePrivateDomainsExt, StateRegistrationExt, GameConfigRegistrationExt, StateRngExt, StateTransactionExt, PlayerUpkeepClockExt, StateUpkeepClockExt, CardExt, PlayerExt, GameConfigExt, StateExt, StatePureExt, StateExileLinksPureExt, StateGoadPureExt, StateLibraryPureExt, StateLibraryDisclosurePureExt, StateLinksPureExt, StateManaPureExt, StateObjectFormsPureExt, StateObjectsPureExt, StatePlayPermissionsPureExt, StateRegistrationPureExt };
use np_rules_events_zones::{ZoneProposalExt, ZoneChoiceKindExt, ZoneDepartureZoneExt, ZoneBasisExt, ZoneContinuationExt, ZoneOptionsExt, EventKindExt, ZoneDetailsZoneExt, EventStateExt, PaidEntryHasteExt, EntryPlanExt};
use crate::types::PendingInstructionExt;
use crate::types::{
    self, EffectDecision, EffectProgress, InstructionOutcome,
    to_d_core_progress, to_d_library_progress_ep, to_d_outcome, to_d_permanents_progress,
    to_d_private_progress, to_d_progress, to_d_rules_progress, to_d_zones_progress,
    to_l_effect_progress, to_r_effect_progress,
};
use crate::shims::optional_payment;

type CounterObject = ObjectRef;

#[derive(Clone, Copy, Debug, Default)]
pub struct EffectsRuntimeFlowCallbacks<C>(pub C);

fn to_rt_match(ctx: MatchContext) -> np_rules_layers::MatchContext {
    np_rules_layers::MatchContext { controller: ctx.controller, source: ctx.source }
}


fn take_zone_draft(draft: ZoneDraft) -> Result<np_rules_events_zones::events::zone::ZoneDraft, EventError> {
    draft.0.downcast::<np_rules_events_zones::events::zone::ZoneDraft>().map(|b| std::sync::Arc::unwrap_or_clone(b)).map_err(|_| EventError::Invalid("invalid ZoneDraft handle"))
}

fn to_rt_counter_dest(d: CounterDestination) -> shims::counter_followup::CounterDestination {
    match d {
        CounterDestination::Graveyard => shims::counter_followup::CounterDestination::Graveyard,
        CounterDestination::Exile => shims::counter_followup::CounterDestination::Exile,
        CounterDestination::OwnerHand => shims::counter_followup::CounterDestination::OwnerHand,
        CounterDestination::OwnerLibraryTop => shims::counter_followup::CounterDestination::OwnerLibraryTop,
        CounterDestination::OwnerLibraryBottom => shims::counter_followup::CounterDestination::OwnerLibraryBottom,
    }
}

fn to_d_counter_outcome(o: shims::counter_followup::CounterOutcome) -> CounterOutcome {
    match o {
        shims::counter_followup::CounterOutcome::Missing => CounterOutcome::Missing,
        shims::counter_followup::CounterOutcome::Uncounterable { snapshot } => CounterOutcome::Uncounterable { snapshot },
        shims::counter_followup::CounterOutcome::Countered { snapshot, destination, owner, arrival } => CounterOutcome::Countered {
            snapshot,
            destination: match destination {
                shims::counter_followup::CounterDestination::Graveyard => CounterDestination::Graveyard,
                shims::counter_followup::CounterDestination::Exile => CounterDestination::Exile,
                shims::counter_followup::CounterDestination::OwnerHand => CounterDestination::OwnerHand,
                shims::counter_followup::CounterDestination::OwnerLibraryTop => CounterDestination::OwnerLibraryTop,
                shims::counter_followup::CounterDestination::OwnerLibraryBottom => CounterDestination::OwnerLibraryBottom,
            },
            owner,
            arrival,
        },
    }
}

fn to_d_venture_progress(p: shims::dungeon::VentureProgress) -> VentureProgress {
    match p {
        shims::dungeon::VentureProgress::Complete(_) => VentureProgress::Complete,
        shims::dungeon::VentureProgress::Pending(r) => VentureProgress::Pending(r),
    }
}

fn to_d_tempt_progress(p: shims::tempt::TemptProgress) -> TemptProgress {
    match p {
        shims::tempt::TemptProgress::Complete(o) => TemptProgress::Complete(o.temptation_count),
        shims::tempt::TemptProgress::Pending(r) => TemptProgress::Pending(r),
    }
}

fn to_d_library_progress(p: shims::library::LibraryProgress) -> LibraryProgress {
    match p {
        shims::library::LibraryProgress::Complete => LibraryProgress::Complete,
        shims::library::LibraryProgress::Pending(r) => LibraryProgress::Pending(r),
    }
}

fn to_d_search_named_progress(p: shims::search_named::SearchNamedProgress) -> SearchNamedProgress {
    match p {
        shims::search_named::SearchNamedProgress::Complete => SearchNamedProgress::Complete,
        shims::search_named::SearchNamedProgress::Pending(r) => SearchNamedProgress::Pending(r),
    }
}

fn to_d_sacrifice_step(p: shims::committed_sacrifice::SacrificeStep) -> SacrificeStep {
    match p {
        shims::committed_sacrifice::SacrificeStep::Complete(b) => SacrificeStep::Complete(b),
        shims::committed_sacrifice::SacrificeStep::Pending(r) => SacrificeStep::Pending(r),
    }
}

fn to_d_apnap_step<C: EffectsRuntimeCallbacks>(cb: &C, p: shims::private_selection::ApnapStep) -> ApnapStep {
    match p {
        shims::private_selection::ApnapStep::Draw(e) => ApnapStep::Draw(Box::new(to_d_private_progress(cb, *e))),
        shims::private_selection::ApnapStep::Complete(b) => ApnapStep::Complete(b),
        shims::private_selection::ApnapStep::AwaitingSeat(c) => ApnapStep::AwaitingSeat(c),
        shims::private_selection::ApnapStep::AwaitingMove(m) => ApnapStep::AwaitingMove(m),
    }
}

pub(super) fn to_d_hand_inspection_progress(p: shims::private_selection::hand_inspection::HandInspectionProgress) -> HandInspectionProgress {
    match p {
        shims::private_selection::hand_inspection::HandInspectionProgress::Complete { applied, disclosure, private_knowledge, exile_grant } => {
            HandInspectionProgress::Complete {
                applied,
                disclosure: disclosure.map(|v| OpaqueValue(Arc::new(v))),
                private_knowledge: private_knowledge.map(|v| OpaqueValue(Arc::new(v))),
                exile_grant: exile_grant.map(|v| OpaqueValue(Arc::new(v))),
            }
        }
        shims::private_selection::hand_inspection::HandInspectionProgress::PendingRequest { request, disclosure, private_knowledge } => {
            HandInspectionProgress::PendingRequest {
                request,
                disclosure: disclosure.map(|v| OpaqueValue(Arc::new(v))),
                private_knowledge: private_knowledge.map(|v| OpaqueValue(Arc::new(v))),
            }
        }
        shims::private_selection::hand_inspection::HandInspectionProgress::PendingMove { request, disclosure, private_knowledge } => {
            HandInspectionProgress::PendingMove {
                request,
                disclosure: disclosure.map(|v| OpaqueValue(Arc::new(v))),
                private_knowledge: private_knowledge.map(|v| OpaqueValue(Arc::new(v))),
            }
        }
    }
}

pub(super) fn to_d_target_library_progress(p: shims::private_selection::target_library_inspection::TargetLibraryInspectionProgress) -> TargetLibraryInspectionProgress {
    match p {
        shims::private_selection::target_library_inspection::TargetLibraryInspectionProgress::Complete { applied } => TargetLibraryInspectionProgress::Complete { applied },
        shims::private_selection::target_library_inspection::TargetLibraryInspectionProgress::PendingRequest { request } => TargetLibraryInspectionProgress::PendingRequest { request },
        shims::private_selection::target_library_inspection::TargetLibraryInspectionProgress::PendingMove { request } => TargetLibraryInspectionProgress::PendingMove { request },
    }
}

fn to_d_prefix_plan(p: shims::reveal_until::PrefixPlan) -> PrefixPlan {
    match p {
        shims::reveal_until::PrefixPlan::Order(s, v) => PrefixPlan::Order(s, v),
        shims::reveal_until::PrefixPlan::Ready(v) => PrefixPlan::Ready(v),
    }
}

fn to_d_canonical_effect(p: np_rules_effects_core::batch::canonical::PreparedCanonicalEffect) -> PreparedCanonicalEffect {
    match p {
        np_rules_effects_core::batch::canonical::PreparedCanonicalEffect::Damage(v) => PreparedCanonicalEffect::Damage(v),
        np_rules_effects_core::batch::canonical::PreparedCanonicalEffect::Life(b) => PreparedCanonicalEffect::Life(LifeBatch {
            losses: b.losses,
            gain: match b.gain {
                np_rules_effects_core::host::LifeGainPlan::None => LifeGainPlan::None,
                np_rules_effects_core::host::LifeGainPlan::Fixed { seat, amount } => LifeGainPlan::Fixed { seat, amount },
                np_rules_effects_core::host::LifeGainPlan::FixedMany { seats, amount } => LifeGainPlan::FixedMany { seats, amount },
                np_rules_effects_core::host::LifeGainPlan::ActualLossSum { seat } => LifeGainPlan::ActualLossSum { seat },
            },
            source: b.source,
            cause: b.cause,
        }),
        np_rules_effects_core::batch::canonical::PreparedCanonicalEffect::Draw { seat, amount } => PreparedCanonicalEffect::Draw { seat, amount },
        np_rules_effects_core::batch::canonical::PreparedCanonicalEffect::DrawMany { plan } => PreparedCanonicalEffect::DrawMany { plan },
        np_rules_effects_core::batch::canonical::PreparedCanonicalEffect::Destruction(v) => PreparedCanonicalEffect::Destruction(v),
    }
}

fn to_d_quantity_snapshot(q: shims::amounts::QuantitySnapshot) -> QuantitySnapshot {
    QuantitySnapshot { raw: q.raw, magnitude: q.magnitude, from_departure: q.from_departure }
}

fn to_rt_followup_policy(p: CounterFollowupPolicy) -> shims::counter_followup::CounterFollowupPolicy {
    match p {
        CounterFollowupPolicy::OnlyIfCountered => shims::counter_followup::CounterFollowupPolicy::OnlyIfCountered,
        CounterFollowupPolicy::AlwaysIfTargeted => shims::counter_followup::CounterFollowupPolicy::AlwaysIfTargeted,
    }
}

fn to_d_goad_batch(r: shims::goad::GoadBatchResult) -> GoadBatchResult {
    GoadBatchResult { goaded: r.goaded, skipped: r.skipped }
}

fn to_rt_mana_recipient(r: ManaRecipient) -> shims::mana_op::ManaRecipient {
    match r {
        ManaRecipient::Controller => shims::mana_op::ManaRecipient::Controller,
        ManaRecipient::ContextPlayer => shims::mana_op::ManaRecipient::ContextPlayer,
    }
}

fn to_d_manifest_result(r: shims::manifest::ManifestResult) -> ManifestResult {
    ManifestResult { arrival: r.arrival, zone_event: r.zone_event, manifest_event: r.manifest_event }
}

fn to_rt_manifest_result(r: ManifestResult) -> shims::manifest::ManifestResult {
    shims::manifest::ManifestResult { arrival: r.arrival, zone_event: r.zone_event, manifest_event: r.manifest_event }
}

fn to_d_manifest_dread(r: shims::manifest::ManifestDreadResult) -> ManifestDreadResult {
    ManifestDreadResult { manifested: r.manifested.map(to_d_manifest_result), graveyarded: r.graveyarded }
}

fn to_d_occurrence<'a>(o: np_rules_effects_core::modal_occurrence::Occurrence<'a>) -> Occurrence<'a> {
    Occurrence { requirements: o.requirements, range: o.range }
}

fn to_rt_admitted_bodies<'body>(bodies: &[AdmittedModeBody<'body>]) -> Vec<np_rules_effects_core::mode_body::AdmittedModeBody<'body>> {
    bodies.iter().map(|b| np_rules_effects_core::mode_body::AdmittedModeBody { mode: b.mode, instructions: b.instructions }).collect()
}

fn to_d_admitted_instruction<'body>(a: np_rules_effects_core::mode_body::AdmittedInstruction<'body>) -> AdmittedInstruction<'body> {
    AdmittedInstruction { operation: a.operation, body: a.body, path: a.path }
}

fn to_d_revealed_top(r: shims::target_reveal::RevealedTop) -> RevealedTop {
    RevealedTop { receipt: r.receipt, proposal: r.proposal }
}

fn to_rt_revealed_top(r: RevealedTop) -> shims::target_reveal::RevealedTop {
    shims::target_reveal::RevealedTop { receipt: r.receipt, proposal: r.proposal }
}

fn to_rt_match_r(ctx: RMatchContext) -> np_rules_layers::MatchContext {
    np_rules_layers::MatchContext { controller: ctx.controller, source: ctx.source }
}
fn to_rt_match_l(ctx: np_rules_effects_library::host::MatchContext) -> np_rules_layers::MatchContext {
    np_rules_layers::MatchContext { controller: ctx.controller, source: ctx.source }
}


impl<C: EffectsRuntimeCallbacks> EffectsFlowCallbacks for EffectsRuntimeFlowCallbacks<C> {
    type StateHost = C::StateHost;
    fn state_host(&self) -> &Self::StateHost { self.0.state_host() }
    fn layer_host(&self) -> &dyn LayerHost { self.0.layer_host() }
    fn combat_host(&self) -> &dyn CombatHost { self.0.combat_host() }
    fn events_core_host(&self) -> &dyn EventsCoreHost { self.0.events_core_host() }
    fn events_occurrences_host(&self) -> &dyn EventOccurrencesHost { self.0.events_occurrences_host() }
    fn events_zones_host(&self) -> &dyn EventsZonesHost { self.0.events_zones_host() }
    fn events_domains_host(&self) -> &dyn EventsDomainsHost { self.0.events_domains_host() }
    fn with_events_departures_host<R>(
        &self,
        f: impl FnOnce(&dyn np_rules_events_departures::host::EventsDeparturesHost) -> R,
    ) -> R {
        use np_rules_host_effects_board::EffectsBoardCallbacks as _;
        f(self.0.board_callbacks().events_departures_host())
    }

    fn rules_optional_payment_is_payable(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        cost: &OptionalPaymentCost,
    ) -> Result<bool, Error> {
        use optional_payment::OptionalPaymentRequestExt as _;
        OptionalPaymentRequest::is_payable(
            &crate::board_adapter(&self.0),
            state,
            catalog,
            entry,
            &RecipientRef::Controller,
            cost,
        )
    }
    fn rules_optional_payment_slots(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        request: &OptionalPaymentRequest,
        cost: &OptionalPaymentCost,
    ) -> Result<Vec<ChoiceSlot>, Error> {
        use optional_payment::OptionalPaymentRequestExt as _;
        request.slots(
            &crate::board_adapter(&self.0),
            state,
            catalog,
            entry,
            &RecipientRef::Controller,
            cost,
        )
    }
    fn rules_optional_payment_commit(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        request: &OptionalPaymentRequest,
        cost: &OptionalPaymentCost,
        actor: SeatId,
        selection: &Selection,
    ) -> Result<bool, Error> {
        use optional_payment::OptionalPaymentRequestExt as _;
        Ok(matches!(
            request.commit_payment(
                &crate::board_adapter(&self.0),
                state,
                catalog,
                entry,
                &RecipientRef::Controller,
                cost,
                actor,
                selection,
            )?,
            optional_payment::OptionalPaymentOutcome::Paid
        ))
    }
    fn rules_dungeon_announcement(
        &self,
        state: &State,
        stack: StackId,
    ) -> Option<(EventId, EventId, SeatId, bool)> {
        let room = DungeonRoomRef::new(DungeonId::MadMage, 8);
        self.0.scheduler_dungeon_announcement(state, stack, room)
    }
    fn rules_pending_trigger_frames<'a>(&self, state: &'a State) -> Vec<&'a Trigger> {
        self.0.scheduler_pending_trigger_frames(state)
    }
    fn rules_draws_start(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        actor: SeatId,
        amount: u32,
    ) -> Result<np_rules_effects_rules::EffectProgress, Error> {
        let p = shims::draws::start(&self.0, state, catalog, entry, actor, amount)?;
        Ok(match p {
            EffectProgress::Complete(o) => REffectProgress::Complete(match o {
                InstructionOutcome::ControllerLoses => RInstructionOutcome::ControllerLoses,
                InstructionOutcome::TargetLoses(_) => {
                    return Err(types::invalid_state("unexpected TargetLoses from draws::start"));
                }
                InstructionOutcome::Applied => RInstructionOutcome::Applied,
                InstructionOutcome::Skipped => RInstructionOutcome::Skipped,
                InstructionOutcome::Exhausted => RInstructionOutcome::Exhausted,
            }),
            EffectProgress::CompleteWithReceipt { outcome, receipt } => {
                REffectProgress::CompleteWithReceipt {
                    outcome: match outcome {
                        InstructionOutcome::ControllerLoses => RInstructionOutcome::ControllerLoses,
                        InstructionOutcome::TargetLoses(_) => {
                            return Err(types::invalid_state("unexpected TargetLoses from draws::start"));
                        }
                        InstructionOutcome::Applied => RInstructionOutcome::Applied,
                        InstructionOutcome::Skipped => RInstructionOutcome::Skipped,
                        InstructionOutcome::Exhausted => RInstructionOutcome::Exhausted,
                    },
                    receipt,
                }
            }
            EffectProgress::Pending(d) => {
                REffectProgress::Pending(np_rules_effects_rules::EffectDecision {
                    actor: d.actor,
                    continuation: d.continuation,
                })
            }
        })
    }
    fn rules_start_zone_change(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        proposals: Vec<ZoneProposal>,
        options: ZoneOptions,
    ) -> Result<np_rules_effects_rules::EffectProgress, Error> {
        let progress = events::prepare_zone_with_options(&self.0, state, catalog, proposals, options)?;
        to_r_effect_progress(effects::finish_zone_change(&self.0, state, catalog, entry, None, progress)?)
    }
    fn rules_place_counters(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        target: ObjectRef,
        counter: CounterKind,
        amount: u32,
    ) -> Result<np_rules_effects_rules::EffectProgress, Error> {
        to_r_effect_progress(effects::place_counters(&self.0, 
            state, catalog, entry, target, counter, amount,
        )?)
    }
    fn rules_child_cast_declare(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        request: np_rules_effects_rules::host::ChildRequest,
    ) -> Result<Option<Offer>, Error> {
        self.0.scheduler_child_cast_declare(state, catalog, entry, request)
    }
    fn rules_child_cast_cast_declared(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        request: np_rules_effects_rules::host::ChildRequest,
        selection: &Selection,
        grant: &NativeDecisionReceipt,
    ) -> Result<(), Error> {
        self.0.scheduler_child_cast_cast_declared(
            state,
            catalog,
            entry,
            request,
            selection,
            grant,
        )
    }
    fn rules_execute_v4_path(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: &InstructionPath,
    ) -> Result<np_rules_effects_rules::EffectProgress, Error> {
        to_r_effect_progress(effects::execute_v4_path(&self.0, state, catalog, entry, path.clone())?)
    }
    fn rules_allows_permanent_counter_placement(
        &self,
        state: &State,
        catalog: &Catalog,
        facts: &CharacteristicFacts,
        counter: CounterKind,
    ) -> Result<bool, Error> {
        use np_card_program::artifacts::{
            AbilityKind, CounterProhibitionRelation, CounterProhibitionTargetKind,
        };
        use np_rules_state_data::state::AttachmentTarget;

        let read = layers::characteristic_read(&self.0, state, catalog);
        let name = events::counter_name(counter);
        for permanent in state.battlefield() {
            let source = permanent.reference();
            let Some(active) = layers::active_source_abilities(&read, source)? else {
                continue;
            };
            for ability in active.programs {
                let AbilityKind::CounterProhibition { rule } = &ability.kind else {
                    continue;
                };
                if rule.target_kind != CounterProhibitionTargetKind::Permanent
                    || rule.counter_name.as_deref().is_some_and(|kind| kind != name)
                    || (!rule.types_any.is_empty()
                        && !rule.types_any.iter().any(|kind| facts.has_type(*kind)))
                {
                    continue;
                }
                let prohibits = match rule.relation {
                    CounterProhibitionRelation::Any => true,
                    CounterProhibitionRelation::SelfPermanent => facts.reference == source,
                    CounterProhibitionRelation::You => facts.controller == permanent.controller,
                    CounterProhibitionRelation::Opponent => {
                        facts.controller != permanent.controller
                    }
                    CounterProhibitionRelation::Attached => {
                        permanent.attached_to == Some(AttachmentTarget::Object(facts.reference))
                    }
                    CounterProhibitionRelation::OpponentRemoval => false,
                };
                if prohibits {
                    return Ok(false);
                }
            }
        }
        Ok(true)
    }
    fn rules_commit_resolution_mana(
        &self,
        state: &mut State,
        catalog: &Catalog,
        request: &np_rules_effects_rules::host::ResolutionManaRequest,
        selection: &Selection,
    ) -> Result<np_rules_effects_rules::host::ResolutionPaymentAnswer, Error> {
        Ok(match self.0.actions_commit_resolution_mana(state, catalog, request, selection)? {
            RResolutionPaymentAnswer::Paid(pool) => RResolutionPaymentAnswer::Paid(pool),
            RResolutionPaymentAnswer::Declined => RResolutionPaymentAnswer::Declined,
        })
    }
    fn rules_historical_spell_targets_match(
        &self,
        catalog: &Catalog,
        state: &State,
        parent: &Event,
        announcement: EventId,
        selected: &[Target],
        expected: &[Target],
    ) -> bool {
        self.0.scheduler_historical_spell_targets_match(
            catalog,
            state,
            parent,
            announcement,
            selected,
            expected,
        )
    }
    fn rules_restored_target_matches(
        &self,
        catalog: &Catalog,
        state: &State,
        entry: &StackEntry,
        expected: &[Target],
    ) -> bool {
        self.0.scheduler_restored_target_matches(catalog, state, entry, expected)
    }
    fn rules_apnap_order(&self, state: &State) -> Vec<SeatId> {
        self.0.scheduler_apnap_order(state)
    }
    fn rules_original_source_transform_cause(&self, state: &State, entry: &StackEntry) -> Option<EventId> {
        self.0.scheduler_original_source_transform_cause(state, entry)
    }
    fn rules_paid_or_inherited_gift(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Option<SeatId>, Error> {
        self.0.scheduler_paid_or_inherited_gift(catalog, state, entry)
    }
    fn rules_target_is_legal(
        &self,
        state: &State,
        catalog: &Catalog,
        requirement: &TargetRequirement,
        target: &Target,
        context: np_rules_effects_rules::host::MatchContext,
    ) -> Result<bool, Error> {
        self.0.actions_target_is_legal(
            state,
            catalog,
            TargetContext {
                actor: context.controller,
                source: context.source,
                source_stack: None,
            },
            requirement,
            target,
        )
    }
    fn rules_uses_native_prepayment_placement(&self, state: &State) -> bool {
        self.0.actions_uses_native_prepayment_placement(state)
    }
    fn rules_scheduler_counter_stack(
        &self,
        catalog: &Catalog,
        state: &mut State,
        entry: &StackEntry,
        target: np_rules_state_data::state::StackId,
    ) -> Result<bool, Error> {
        self.0.scheduler_counter_stack(catalog, state, entry, target)
    }
    fn rules_counter_payment_decline(
        &self,
        catalog: &Catalog,
        state: &mut State,
        entry: &StackEntry,
        target: np_rules_state_data::state::StackId,
        exile: bool,
        record_snapshot: bool,
    ) -> Result<bool, Error> {
        use shims::counter_followup::{self, CounterDestination, CounterOutcome};
        let destination = if exile {
            CounterDestination::Exile
        } else {
            CounterDestination::Graveyard
        };
        let outcome =
            counter_followup::counter_target_with_destination(&self.0, catalog, state, entry, target, destination)?;
        let snapshot = match outcome {
            CounterOutcome::Countered { snapshot, .. }
            | CounterOutcome::Uncounterable { snapshot } => snapshot,
            CounterOutcome::Missing => {
                return Err(Error::new(
                    np_rules_state_data::wire::ErrorCode::InvalidState,
                    "counter payment target vanished",
                ));
            }
        };
        let countered = snapshot.countered;
        if record_snapshot {
            counter_followup::record_snapshot(state, entry.id, snapshot)?;
        }
        Ok(countered)
    }
    fn lib_apnap_order(&self, state: &State) -> Vec<SeatId> {
        self.0.scheduler_apnap_order(state)
    }
    fn lib_stack<'a>(&self, state: &'a State) -> &'a [StackEntry] {
        self.0.scheduler_stack(state)
    }
    fn lib_zone_choice_slot(&self, choice: &ZoneChoice) -> Result<ChoiceSlot, Error> {
        self.0.scheduler_zone_choice_slot(choice)
    }
    fn lib_decode_zone_choice(
        &self,
        choice: &ZoneChoice,
        selection: &Selection,
    ) -> Result<ZoneSelection, Error> {
        self.0.scheduler_decode_zone_choice(choice, selection)
    }
    fn lib_miracle_request(
        &self,
        state: &State,
        catalog: &Catalog,
        seat: SeatId,
        draw_event: EventId,
    ) -> Option<MiracleReveal> {
        self.0.scheduler_miracle_request(state, catalog, seat, draw_event)
    }
    fn lib_place_counters(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        object: ObjectRef,
        counter: CounterKind,
        amount: u32,
    ) -> Result<(), Error> {
        effects::place_counters(&self.0, state, catalog, entry, object, counter, amount).map(|_| ())
    }
    fn lib_target_is_legal(
        &self,
        state: &State,
        catalog: &Catalog,
        context: np_rules_effects_library::host::MatchContext,
        requirement: &TargetRequirement,
        target: &Target,
    ) -> Result<bool, Error> {
        self.0.actions_target_is_legal(
            state,
            catalog,
            TargetContext {
                actor: context.controller,
                source: context.source,
                source_stack: None,
            },
            requirement,
            target,
        )
    }
    fn lib_current_instruction<'a>(
        &self,
        catalog: &'a Catalog,
        entry: &StackEntry,
    ) -> Result<Option<np_rules_effects_library::host::AdmittedInstruction<'a>>, Error> {
        Ok(effects::current_instruction(&self.0, catalog, entry)?.map(|a| LAdmittedInstruction {
            operation: a.operation,
            path: a.path,
        }))
    }
    fn lib_operation_at<'a>(
        &self,
        catalog: &'a Catalog,
        entry: &StackEntry,
        path: &InstructionPath,
    ) -> Result<&'a Operation, Error> {
        shims::path::operation_at(&self.0, catalog, entry, path)
    }
    fn lib_enter_branch(
        &self,
        operation: &Operation,
        current: &InstructionPath,
        branch: InstructionBranch,
    ) -> Result<Option<InstructionPath>, Error> {
        shims::path::enter_branch(operation, current, branch)
    }
    fn lib_execute_v4_path(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: InstructionPath,
    ) -> Result<np_rules_effects_library::host::EffectProgress, Error> {
        effects::execute_v4_path(&self.0, state, catalog, entry, path).map(to_l_effect_progress)
    }
    fn lib_resolution_ability<'a>(
        &self,
        catalog: &'a Catalog,
        entry: &StackEntry,
    ) -> Result<Option<&'a AbilityDefinition>, Error> {
        effects::resolution_ability(&self.0, catalog, entry)
    }
    fn lib_bindings_bind_players(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        players: &RecipientRef,
        msg: &'static str,
    ) -> Result<Vec<SeatId>, Error> {
        np_rules_effects_core::batch::Binding::new(&crate::board_adapter(&self.0), state, catalog, entry).bind_players(players, msg)
    }
    fn lib_normalized_prepare(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: &InstructionPath,
    ) -> Result<Option<np_rules_effects_library::host::PreparedCanonicalEffect>, Error> {
        Ok(shims::normalized::prepare(&self.0, state, catalog, entry, path)?.map(|p| match p {
            shims::batch::canonical::PreparedCanonicalEffect::Draw { seat, amount } => {
                LPreparedCanonicalEffect::Draw { seat, amount }
            }
            shims::batch::canonical::PreparedCanonicalEffect::DrawMany { plan } => {
                LPreparedCanonicalEffect::DrawMany { plan }
            }
            _ => LPreparedCanonicalEffect::Other,
        }))
    }
    fn lib_source_death_counter_amount(
        &self,
        state: &State,
        entry: &StackEntry,
        counter: CounterKind,
    ) -> Result<u32, Error> {
        effects::source_death_counter_amount(&self.0, state, entry, counter)
    }
    fn lib_entrant_power_subject(&self, state: &State, entry: &StackEntry) -> Result<ObjectRef, Error> {
        effects::entrant_power_subject(&self.0, state, entry)
    }
    fn lib_entry_stats(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<(i32, i32), Error> {
        effects::entry_stats(&self.0, state, catalog, object)
    }
    fn lib_choose_option_hand_surplus_receipt(
        &self,
        state: &State,
        entry: &StackEntry,
        drawn: usize,
        required_opponent: Option<SeatId>,
    ) -> Result<u32, Error> {
        shims::choose_option::hand_surplus_receipt(
            &crate::board_adapter(&self.0),
            state,
            entry,
            drawn,
            required_opponent,
        )
    }
    fn lib_child_cast_quote(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        hit: ObjectRef,
        origin: Zone,
        max_mana_value: u32,
    ) -> Result<Option<ChildQuote>, Error> {
        self.0.scheduler_discover_quote(state, catalog, entry, hit, origin, max_mana_value)
    }
    fn lib_decode_binary_choice(
        &self,
        selection: &Selection,
        slot: &str,
        yes_option: &str,
        no_option: &str,
    ) -> Result<bool, Error> {
        self.0.scheduler_decode_binary_choice(selection, slot, yes_option, no_option)
    }
    fn lib_child_cast_declare_candidates(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        actor: SeatId,
        hit: ObjectRef,
        origin: Zone,
        max_mana_value: u32,
        ordinary: bool,
    ) -> Result<Vec<Offer>, Error> {
        let _ = (actor, ordinary); self.0.scheduler_discover_declare(state, catalog, entry, hit, origin, max_mana_value)
    }
    fn lib_child_cast_quote_declared_action(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        hit: ObjectRef,
        origin: Zone,
        max_mana_value: u32,
        ordinary: bool,
        action: &Action,
        prefix: &Selection,
    ) -> Result<np_rules_effects_library::host::PaymentQuote, Error> {
        let _ = (ordinary, action);
        self.0.scheduler_discover_quote_declared(state, catalog, entry, hit, origin, max_mana_value, prefix)
    }
    fn lib_child_cast_commit_declared_action(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        hit: ObjectRef,
        origin: Zone,
        max_mana_value: u32,
        ordinary: bool,
        action: &Action,
        selection: &Selection,
        grant: &NativeDecisionReceipt,
    ) -> Result<(), Error> {
        let _ = (ordinary, action);
        self.0.scheduler_discover_cast_declared(state, catalog, entry, hit, origin, max_mana_value, selection, grant)
    }
    fn lib_child_cast_commit(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        hit: ObjectRef,
        origin: Zone,
        max_mana_value: u32,
        selection: &Selection,
    ) -> Result<(), Error> {
        self.0.scheduler_discover_cast(state, catalog, entry, hit, origin, max_mana_value, selection)
    }
    fn lib_source_sacrifice_search_payload(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<bool, Error> {
        effects::source_sacrifice_search_payload(&self.0, state, catalog, entry)
    }
    fn lib_reflexive_operation_at<'a>(
        &self,
        entry: &'a StackEntry,
        path: &InstructionPath,
    ) -> Result<&'a Operation, Error> {
        effects::reflexive_operation_at(entry, path)
    }
    fn lib_enqueue_reflexive_operation(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        operation: &Operation,
    ) -> Result<(), Error> {
        effects::enqueue_reflexive_operation(&self.0, state, catalog, entry, operation).map(|_| ())
    }
    fn lib_reveal_until_begin_library(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: InstructionPath,
        instruction: &LibraryInstruction,
    ) -> Result<np_rules_effects_library::library::LibraryProgress, Error> {
        let LibraryInstruction::RevealUntil {
            predicate_groups,
            selection,
            stop_count,
            stop_count_expr,
            selected_destination,
            entry_tapped,
            remainder_destination,
            remainder_order,
        } = instruction
        else {
            return Err(types::invalid_state(
                "reveal_until_begin_library requires LibraryInstruction::RevealUntil",
            ));
        };
        match shims::reveal_until::begin(&self.0, 
            state,
            catalog,
            entry,
            path,
            instruction.clone(),
            predicate_groups,
            *selection,
            *stop_count,
            stop_count_expr.as_ref(),
            *selected_destination,
            *entry_tapped,
            *remainder_destination,
            *remainder_order,
        )? {
            np_rules_effects_private::LibraryProgress::Complete => Ok(LLibraryProgress::Complete),
            np_rules_effects_private::LibraryProgress::Pending(req) => {
                Ok(LLibraryProgress::Pending(req))
            }
        }
    }
    fn lib_replies_decode_search_cards(
        &self,
        selection: &Selection,
        candidates: &[ObjectRef],
        min: usize,
        max: usize,
    ) -> Result<Vec<ObjectRef>, Error> {
        self.0.scheduler_decode_search_cards(selection, candidates, min, max)
    }
    fn lib_replies_decode_scry_partition(
        &self,
        selection: &Selection,
        candidates: &[ObjectRef],
    ) -> Result<np_rules_effects_library::host::ScryPartition, Error> {
        let p = self.0.scheduler_decode_scry_partition(selection, candidates)?;
        Ok(LScryPartition {
            top: p.top,
            bottom: p.bottom,
        })
    }
    fn disp_actions_bound_ability_body<'a>(&self,  ability: &'a AbilityDefinition, paid: Option<&np_rules_state_data::actions::PaidCostReceipt>,) -> Result<np_rules_effects_dispatch::host::BoundAbilityBody<'a>, Error> {
        self.0.actions_bound_ability_body(ability, paid).map(|b| BoundAbilityBody {
            targets: b.targets,
            target_groups: b.target_groups,
            instructions: b.instructions,
            mode: b.mode,
        })
    }
    fn disp_actions_bound_group<'a>(&self,  groups: &[DeclaredTargetGroup], targets: &'a [Target], wanted: TargetGroupId,) -> Result<&'a [Target], Error> {
        self.0.actions_bound_group(groups, targets, wanted)
    }
    fn disp_actions_bound_mode_parts_for_entry<'a>(&self,  ability: &'a AbilityDefinition, entry: &StackEntry,) -> Result<Vec<np_rules_effects_dispatch::host::BoundAbilityBody<'a>>, Error> {
        self.0.actions_bound_mode_parts_for_entry(ability, entry).map(|v| v.into_iter().map(|b| BoundAbilityBody {
            targets: b.targets,
            target_groups: b.target_groups,
            instructions: b.instructions,
            mode: b.mode,
        }).collect())
    }
    fn disp_actions_count_legal_targets(&self,  state: &State, catalog: &Catalog, context: np_rules_effects_dispatch::host::TargetContext, requirement: &TargetRequirement,) -> Result<usize, Error> {
        self.0.actions_count_legal_targets(state, catalog, context, requirement)
    }
    fn disp_actions_disguise_reveal_current(&self,  state: &mut State, departing: Option<&[SeatId]>,) -> Result<(), Error> {
        self.0.actions_disguise_reveal_current(state, departing)
    }
    fn disp_actions_disguise_spell_program(&self) -> &'static AbilityDefinition {
        self.0.actions_disguise_spell_program()
    }
    fn disp_actions_ninjutsu_execute_ninjutsu_entry(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<bool, Error> {
        self.0.actions_ninjutsu_execute_entry(state, catalog, entry)
    }
    fn disp_actions_resolution_mana_slots(&self,  state: &State, catalog: &Catalog, request: &ResolutionManaRequest,) -> Result<Vec<ChoiceSlot>, Error> {
        self.0.actions_resolution_mana_slots(state, catalog, request)
    }
    fn disp_actions_target_is_legal(&self,  state: &State, catalog: &Catalog, context: np_rules_effects_dispatch::host::TargetContext, requirement: &TargetRequirement, target: &Target,) -> Result<bool, Error> {
        self.0.actions_target_is_legal(
            state,
            catalog,
            context,
            requirement,
            target,
        )
    }
    fn disp_actions_validate_resolution_shared_types(&self,  state: &State, catalog: &Catalog, authored: &[TargetGroup], declared: &[DeclaredTargetGroup], targets: &[Target],) -> Result<bool, Error> {
        self.0.actions_validate_resolution_shared_types(
            state,
            catalog,
            authored,
            declared,
            targets,
        )
    }
    fn disp_admission_is_fixed_discard_x_activation(&self, ability: &AbilityDefinition, min_x: u16, color: ManaColor) -> bool {
        shims::admission::is_fixed_discard_x_activation(ability, min_x, color)
    }
    fn disp_admission_is_named_hand_cast_win(&self, ability: &AbilityDefinition, operation: &Operation) -> bool {
        shims::admission::is_named_hand_cast_win(ability, operation)
    }
    fn disp_airbend_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, subjects: AirbendSubjects,) -> Result<Vec<ZoneProposal>, Error> {
        shims::airbend::proposals(&self.0, state, catalog, entry, subjects)
    }
    fn disp_airbend_publish_permissions(&self,  state: &mut State, entry: &StackEntry, arrivals: &[ZoneArrival],) -> Result<(), Error> {
        shims::airbend::publish_permissions(&self.0, state, entry, arrivals)
    }
    fn disp_amounts_committed_cast_mana_value(&self, state: &State, entry: &StackEntry) -> Result<u32, Error> {
        shims::amounts::committed_cast_mana_value(&self.0, state, entry)
    }
    fn disp_amounts_magnitude(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, expr: &AmountExpr,) -> Result<u32, Error> {
        shims::amounts::magnitude(&self.0, state, catalog, entry, expr)
    }
    fn disp_amounts_signed_value(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, expr: &AmountExpr,) -> Result<i32, Error> {
        shims::amounts::signed_value(&self.0, state, catalog, entry, expr)
    }
    fn disp_amounts_snapshot_maximum_stat(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, quantity: &QueryQuantity,) -> Result<np_rules_effects_dispatch::host::QuantitySnapshot, Error> {
        shims::amounts::snapshot_maximum_stat(&self.0, state, catalog, entry, quantity).map(to_d_quantity_snapshot)
    }
    fn disp_amounts_token_quantity(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, expr: &AmountExpr,) -> Result<u32, Error> {
        shims::amounts::token_quantity(&self.0, state, catalog, entry, expr)
    }
    fn disp_attached_permanent_add_counters_after_source_return(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, counter: CounterKind, amount: u32,) -> Result<bool, Error> {
        shims::attached_permanent::add_counters_after_source_return(&self.0, state, catalog, entry, counter, amount)
    }
    fn disp_attached_permanent_add_counters_attached(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, source: ObjectRef, required_types: &[CardType], required_color: Option<ManaColor>, counter: CounterKind, amount: u32,) -> Result<Vec<np_rules_effects_dispatch::host::CounterReceipt>, Error> {
        shims::attached_permanent::add_counters_attached(&self.0, state, catalog, entry, source, required_types, required_color, counter, amount)
            .map(|v| v.into_iter().map(|r| CounterReceipt {
                event: r.event,
                update: CounterAmountUpdate {
                    object: r.update.object,
                    counter: r.update.counter,
                    before: r.update.before,
                    after: r.update.after,
                },
            }).collect())
    }
    fn disp_attached_permanent_apply_bound_counter_rule(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, op: &np_card_program::artifacts::Operation,) -> Result<bool, Error> {
        shims::attached_permanent::apply_bound_counter_rule(&self.0, state, catalog, entry, op)
    }
    fn disp_attached_permanent_enchanted_creature_for_move(&self,  state: &State, catalog: &Catalog, entry: &StackEntry,) -> Result<Option<ObjectRef>, Error> {
        shims::attached_permanent::enchanted_creature_for_move(&self.0, state, catalog, entry)
    }
    fn disp_attached_permanent_live_or_departed_attached_creature(&self,  state: &State, catalog: &Catalog, source: ObjectRef,) -> Result<Option<ObjectRef>, Error> {
        shims::attached_permanent::live_or_departed_attached_creature(&self.0, state, catalog, source)
    }
    fn disp_attached_permanent_prepare_enchanted_fight(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, slot: Option<u8>,) -> Result<Vec<np_rules_state_data::events::DamageProposal>, Error> {
        shims::attached_permanent::prepare_enchanted_fight(&self.0, state, catalog, entry, slot)
    }
    fn disp_attached_permanent_regenerate_attached(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, source: ObjectRef, required_types: &[CardType], required_color: Option<ManaColor>,) -> Result<bool, Error> {
        shims::attached_permanent::regenerate_attached(&self.0, state, catalog, entry, source, required_types, required_color)
    }
    fn disp_attached_permanent_resolve_attached_permanent(&self,  state: &State, catalog: &Catalog, source: ObjectRef, required_types: &[CardType], required_color: Option<ManaColor>,) -> Result<Option<ObjectRef>, Error> {
        shims::attached_permanent::resolve_attached_permanent(&self.0, state, catalog, source, required_types, required_color)
    }
    fn disp_attached_permanent_tap_attached(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, source: ObjectRef, required_types: &[CardType], required_color: Option<ManaColor>,) -> Result<bool, Error> {
        shims::attached_permanent::tap_attached(&self.0, state, catalog, entry, source, required_types, required_color)
    }
    fn disp_attached_permanent_transformed_aura_return_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry,) -> Result<Vec<np_rules_state_data::events::ZoneProposal>, Error> {
        shims::attached_permanent::transformed_aura_return_proposals(&self.0, state, catalog, entry)
    }
    fn disp_attached_permanent_untap_attached(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, source: ObjectRef, required_types: &[CardType], required_color: Option<ManaColor>,) -> Result<bool, Error> {
        shims::attached_permanent::untap_attached(&self.0, state, catalog, entry, source, required_types, required_color)
    }
    fn disp_attack_milestone_threshold_met(&self, state: &State, entry: &StackEntry) -> Result<bool, Error> {
        shims::attack_milestone::threshold_met(state, entry)
    }
    fn disp_attack_modifiers_modify_attackers_with_artifact_entry_bonus(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, subtype: &str, base: &Modifier, bonus: &Modifier,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::attack_modifiers::modify_attackers_with_artifact_entry_bonus(&self.0, state, catalog, entry, subtype, base, bonus).map(to_d_permanents_progress)
    }
    fn disp_attack_modifiers_other_creatures_attacking_opponents(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, modifier: &Modifier,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::attack_modifiers::other_creatures_attacking_opponents(&self.0, state, catalog, entry, modifier).map(to_d_permanents_progress)
    }
    fn disp_basic_land_type_request_begin(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, at: InstructionPath,) -> Result<Option<np_rules_state_data::effects::basic_land_type::Request>, Error> {
        np_rules_effects_permanents::basic_land_type::Request::begin(&crate::board_adapter(&self.0), state, catalog, entry, at)
    }
    fn disp_batch_bound_player(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, recipient: &RecipientRef,) -> Result<Option<SeatId>, Error> {
        shims::batch::bound_player(&self.0, state, catalog, entry, recipient)
    }
    fn disp_batch_canonical_prepare(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, effect: &CanonicalEffect, cause: Option<EventId>,) -> Result<Option<np_rules_effects_dispatch::host::PreparedCanonicalEffect>, Error> {
        shims::batch::canonical::prepare(&self.0, state, catalog, entry, effect, cause).map(|o| o.map(to_d_canonical_effect))
    }
    fn disp_batch_canonical_prepare_creature_cohort(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, operation: &np_card_program::artifacts::Operation,) -> Result<Vec<DamageProposal>, Error> {
        shims::batch::canonical::prepare_creature_cohort(&self.0, state, catalog, entry, operation)
    }
    fn disp_batch_damage_source_or(&self, state: &State, catalog: &Catalog, entry: &StackEntry, missing: &str) -> Result<DamageSource, Error> {
        shims::batch::damage_source_or(&self.0, state, catalog, entry, || types::invalid_state(missing))
    }
    fn disp_batch_destruction_event_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, batch: &DestructionBatch, cause: Option<EventId>,) -> Result<Vec<np_rules_state_data::events::DestructionProposal>, Error> {
        shims::batch::destruction_event_proposals(&self.0, state, catalog, entry, batch, cause)
    }
    fn disp_batch_destruction_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, batch: &DestructionBatch,) -> Result<Vec<ZoneProposal>, Error> {
        shims::batch::destruction_proposals(&self.0, state, catalog, entry, batch)
    }
    fn disp_batch_token_controllers(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, recipient: Option<&RecipientRef>,) -> Result<Vec<SeatId>, Error> {
        shims::batch::token_controllers(&self.0, state, catalog, entry, recipient)
    }
    fn disp_bindings_battlefield_controllers(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, predicate: &np_card_program::artifacts::ObjectPredicate,) -> Result<Vec<SeatId>, Error> {
        shims::bindings::battlefield_controllers(&self.0, state, catalog, entry, predicate)
    }
    fn disp_bindings_blocked_attacker(&self, state: &State, entry: &StackEntry) -> Result<ObjectRef, Error> {
        shims::bindings::blocked_attacker(state, entry)
    }
    fn disp_bindings_bound_entry_controller(&self, state: &State, entry: &StackEntry) -> Result<(ObjectRef, SeatId), Error> {
        shims::bindings::bound_entry_controller(state, entry)
    }
    fn disp_bindings_bound_object_controller(&self,  state: &State, entry: &StackEntry, object: ObjectRef,) -> Result<Option<SeatId>, Error> {
        shims::bindings::bound_object_controller(&self.0, state, entry, object)
    }
    fn disp_bindings_bound_player_set(&self,  state: &State, entry: &StackEntry, recipient: &RecipientRef,) -> Result<Vec<SeatId>, Error> {
        shims::bindings::bound_player_set(&self.0, state, entry, recipient)
    }
    fn disp_bindings_bound_target_group<'a>(&self, entry: &'a StackEntry, group: u16) -> Result<&'a [Target], Error> {
        shims::bindings::bound_target_group(entry, group)
    }
    fn disp_bindings_current_bound_target(&self,  state: &State, entry: &StackEntry, slot: usize,) -> Result<Option<Target>, Error> {
        shims::bindings::current_bound_target(state, entry, slot)
    }
    fn disp_bindings_declared_target_groups<'a>(&self, entry: &'a StackEntry) -> Result<&'a [DeclaredTargetGroup], Error> {
        shims::bindings::declared_target_groups(entry)
    }
    fn disp_bindings_event_counter_object(&self,  state: &State, entry: &StackEntry, binding: EventCounterBinding,) -> Option<ObjectRef> {
        shims::bindings::event_counter_object(&self.0, state, entry, binding)
    }
    fn disp_bindings_event_plus_one_counter_amount(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, amount: np_card_program::artifacts::instruction::EventPlusOneCounterAmount,) -> Result<Option<(ObjectRef, u32)>, Error> {
        shims::bindings::event_plus_one_counter_amount(&self.0, state, catalog, entry, amount)
    }
    fn disp_bindings_legal_bound_object(&self, state: &State, catalog: &Catalog, entry: &StackEntry, slot: usize) -> Result<Option<ObjectRef>, Error> {
        shims::bindings::legal_target_object(&self.0, state, catalog, entry, slot)
    }
    fn disp_bindings_legal_target_object(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, slot: usize,) -> Result<Option<ObjectRef>, Error> {
        shims::bindings::legal_target_object(&self.0, state, catalog, entry, slot)
    }
    fn disp_bindings_live_battlefield_source(&self, state: &State, entry: &StackEntry) -> Option<ObjectRef> {
        shims::bindings::live_battlefield_source(state, entry)
    }
    fn disp_bindings_paid_announced_x(&self, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<u32, Error> {
        shims::bindings::paid_announced_x(&self.0, state, catalog, entry)
    }
    fn disp_bindings_paid_tapped_activation_source(&self, entry: &StackEntry) -> Result<ObjectRef, Error> {
        shims::bindings::paid_tapped_activation_source(entry)
    }
    fn disp_bindings_source_facts(&self,  state: &State, catalog: &Catalog, entry: &StackEntry,) -> Result<Option<DamageSource>, Error> {
        shims::bindings::source_facts(&self.0, state, catalog, entry)
    }
    fn disp_bindings_target_context(&self, entry: &StackEntry) -> np_rules_effects_dispatch::host::TargetContext {
        let ctx = shims::bindings::target_context(entry);
        TargetContext { actor: ctx.actor, source: ctx.source, source_stack: ctx.source_stack }
    }
    fn disp_bindings_validate_targeted_damage_source(&self, entry: &StackEntry) -> Result<(), Error> {
        shims::bindings::validate_targeted_damage_source(entry)
    }
    fn disp_bounded_hand_cast_execute_bounded_hand_cast(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::bounded_hand_cast::execute_bounded_hand_cast(&self.0, state, catalog, entry, path).map(to_d_progress)
    }
    fn disp_cases_resolve_solve(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::cases::resolve_solve(&self.0, state, catalog, entry).map(to_d_core_progress)
    }
    fn disp_cast_permissions_execute_grant_cast_permission(&self,  state: &mut np_rules_state_data::state::State, catalog: &Catalog, entry: &np_rules_state_data::scheduler::StackEntry, grant: &np_card_program::artifacts::instruction::CastPermissionGrant,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        self.0.runtime_execute_grant_cast_permission(state, catalog, entry, grant).map(to_d_progress)
    }
    fn disp_cast_targeted_graveyard_execute_cast_targeted_graveyard(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, source: &GraveyardSpellSource, owner: GraveyardSpellOwner, payment: GraveyardSpellPayment, exile_on_graveyard: GraveyardSpellExile, mana_value_max: Option<u32>, types_any: &[CardType], subtype: Option<&str>, allow_land_play: bool, path: &InstructionPath,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::cast_targeted_graveyard::execute_cast_targeted_graveyard(&crate::flow_adapter(&self.0), state, catalog, entry, source, owner, payment, exile_on_graveyard, mana_value_max, types_any, subtype, allow_land_play, path).and_then(shims::p_to_rt_effect_progress).map(to_d_progress)
    }
    fn disp_champion_source(&self,  state: &State, entry: &StackEntry, entering: bool,) -> Result<ObjectRef, Error> {
        shims::champion::source(&self.0, state, entry, entering)
    }
    fn disp_champion_start(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, pair: ChampionPairKey, predicate: &ObjectPredicate,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::champion::start(&self.0, state, catalog, entry, pair, predicate).map(to_d_progress)
    }
    fn disp_choose_graveyard_return_start(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, spec: &ChooseGraveyardReturnSpec,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::choose_graveyard_return::start(&self.0, state, catalog, entry, spec).map(to_d_progress)
    }
    fn disp_choose_mana_begin(&self,  state: &State, _catalog: &Catalog, entry: &StackEntry, amount: u32, combination: bool, colors: [bool; 5],) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        np_rules_effects_zones::choose_mana::begin(&crate::board_adapter(&self.0), state, _catalog, entry, amount, combination, colors).map(|p| to_d_zones_progress(&self.0, p))
    }
    fn disp_choose_mana_optional_islands_request(&self,  state: &State, catalog: &Catalog, entry: &StackEntry,) -> Result<Option<ChooseManaRequest>, Error> {
        shims::choose_mana::optional_islands_request(&self.0, state, catalog, entry)
    }
    fn disp_choose_option_chooseoptionrequest_prepare(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, instruction_path: InstructionPath,) -> Result<Option<np_rules_state_data::effects::choose_option::ChooseOptionRequest>, Error> {
        shims::choose_option::ChooseOptionRequest::prepare(&crate::board_adapter(&self.0), state, catalog, entry, instruction_path)
    }
    fn disp_choose_option_chosen_attack(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, object: np_rules_state_data::state::ObjectRef,) -> Result< ( np_rules_state_data::events::EventId, np_rules_state_data::combat::AttackRecipient, ), Error, > {
        shims::choose_option::chosen_attack(&self.0, state, catalog, entry, object)
    }
    fn disp_choose_option_chosen_creature(&self,  state: &State, entry: &StackEntry,) -> Result<(np_rules_state_data::state::ObjectRef, Option<i32>), Error> {
        shims::choose_option::chosen_creature(&self.0, state, entry)
    }
    fn disp_choose_option_chosen_movement(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, returning: bool,) -> Result<Vec<np_rules_state_data::events::ZoneProposal>, Error> {
        shims::choose_option::chosen_movement(&self.0, state, catalog, entry, returning)
    }
    fn disp_choose_option_draw_target_opponent_hand_surplus(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::choose_option::draw_target_opponent_hand_surplus(&self.0, state, catalog, entry).map(to_d_progress)
    }
    fn disp_choose_option_transfer_domain(&self,  state: &State, catalog: &Catalog, entry: &StackEntry,) -> Result<Vec<np_card_program::artifacts::CounterKind>,Error> {
        shims::choose_option::transfer_domain(&self.0, state, catalog, entry)
    }
    fn disp_choose_option_transfer_one(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, kind: np_card_program::artifacts::CounterKind,) -> Result<np_rules_effects_dispatch::types::EffectProgress,Error> {
        shims::choose_option::transfer_one(&self.0, state, catalog, entry, kind).map(to_d_progress)
    }
    fn disp_choose_untap_lands_chooseuntaplandschoice_prepare(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, maximum: u32, controller_scope: UntapLandsControllerScope,) -> Result<Option<np_rules_state_data::effects::choose_untap_lands::ChooseUntapLandsChoice>, Error> {
        shims::choose_untap_lands::ChooseUntapLandsChoice::prepare(&crate::board_adapter(&self.0), state, catalog, entry, maximum, controller_scope)
    }
    fn disp_cipher_decline_slot(&self) -> ChoiceSlot {
        shims::cipher::decline_slot()
    }
    fn disp_cipher_start_copy(&self,  state: &State, catalog: &Catalog, entry: &StackEntry,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::cipher::start_copy(&self.0, state, catalog, entry).map(to_d_progress)
    }
    fn disp_cipher_start_encode(&self,  state: &State, catalog: &Catalog, entry: &StackEntry,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::cipher::start_encode(&self.0, state, catalog, entry).map(to_d_progress)
    }
    fn disp_cipher_valid_encode_departure(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, departure: &DepartureReceipt,) -> bool {
        shims::cipher::valid_encode_departure(state, catalog, entry, departure)
    }
    fn disp_clash_begin(&self, state: &State, entry: &StackEntry, path: InstructionPath) -> np_rules_effects_dispatch::types::EffectProgress {
        to_d_library_progress_ep(shims::clash::begin(state, entry, path))
    }
    fn disp_committed_sacrifice_begin(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: InstructionPath,) -> Result<np_rules_effects_dispatch::host::SacrificeStep, Error> {
        shims::committed_sacrifice::begin(&self.0, state, catalog, entry, path).map(to_d_sacrifice_step)
    }
    fn disp_conditional_counter_begin(&self,  state: &State, entry: &StackEntry, slot: usize, price: &ManaCost,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::conditional_counter::begin(state, entry, slot, price).map(to_d_rules_progress)
    }
    fn disp_conditional_counter_begin_dynamic(&self,  state: &State, entry: &StackEntry, slot: usize, generic_amount: u32,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::conditional_counter::begin_dynamic(state, entry, slot, generic_amount).map(to_d_rules_progress)
    }
    fn disp_conditional_counter_dynamic_amount(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, slot: usize, amount: &np_card_program::artifacts::quantity::AmountExpr,) -> Result<u32, Error> {
        use np_card_program::artifacts::quantity::{AmountExpr, BoundAmountRef};
        if matches!(amount, AmountExpr::Captured(BoundAmountRef::CounterTargetManaValue)) {
            shims::conditional_counter::dynamic_amount(&self.0, state, catalog, entry, slot, amount)
        } else {
            shims::amounts::magnitude(&self.0, state, catalog, entry, amount)
        }
    }
    fn disp_conditional_counter_generic_price(&self, generic_amount: u32) -> Result<ManaCost, Error> {
        shims::conditional_counter::generic_price(generic_amount)
    }
    fn disp_conditional_counter_is_post_counter_power_tax(&self, ability: &AbilityDefinition, groups: &[TargetGroup]) -> bool {
        shims::conditional_counter::is_post_counter_power_tax(ability, groups)
    }
    fn disp_conditional_destruction_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, target: u8, condition: CreatureDestructionCondition,) -> Result<Vec<DestructionProposal>, Error> {
        shims::conditional_destruction::proposals(&self.0, state, catalog, entry, target, condition)
    }
    fn disp_conditional_zone_moves_execute_exile_death_arrivals_then_return_target_to_hand(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, target: u8,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::conditional_zone_moves::execute_exile_death_arrivals_then_return_target_to_hand(&self.0, state, catalog, entry, target).map(to_d_progress)
    }
    fn disp_conditional_zone_moves_execute_reanimate_graveyard_targets_with_self_damage(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::conditional_zone_moves::execute_reanimate_graveyard_targets_with_self_damage(&self.0, state, catalog, entry, path).map(to_d_progress)
    }
    fn disp_conditional_zone_moves_execute_shuffle_target_into_library_then_owner_discovers(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, target: u8, path: &InstructionPath,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::conditional_zone_moves::execute_shuffle_target_into_library_then_owner_discovers(&self.0, state, catalog, entry, target, path).map(to_d_progress)
    }
    fn disp_connive_equipped_subject(&self,  state: &State, entry: &StackEntry,) -> Result<(ObjectRef, u32), Error> {
        shims::connive::equipped_subject(state, entry)
    }
    fn disp_connive_publish(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, subject: ObjectRef, actor: SeatId,) -> Result<(), Error> {
        shims::connive::publish(&self.0, state, catalog, entry, subject, actor)
    }
    fn disp_controlled_attachment_set_controlledattachmentchoice_prepare(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, recipient: Target,) -> Result<Option<np_rules_state_data::effects::controlled_attachment_set::ControlledAttachmentChoice>, Error> {
        shims::controlled_attachment_set::ControlledAttachmentChoice::prepare(&crate::board_adapter(&self.0), state, catalog, entry, recipient)
    }
    fn disp_controlled_attachment_set_attach_announced_pair(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::controlled_attachment_set::attach_announced_pair(&self.0, state, catalog, entry).map(to_d_permanents_progress)
    }
    fn disp_controlled_attachment_set_attach_source_aura(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::controlled_attachment_set::attach_source_aura(&self.0, state, catalog, entry).map(to_d_permanents_progress)
    }
    fn disp_copy_retarget_copyretargetrequest_mandatory(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, original: StackId, any_stack_item: bool,) -> Result<Option<np_rules_state_data::effects::copy_retarget::CopyRetargetRequest>, Error> {
        shims::copy_retarget::CopyRetargetRequest::mandatory(&crate::board_adapter(&self.0), state, catalog, entry, original, any_stack_item)
    }
    fn disp_copy_retarget_copyretargetrequest_prepare(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, original: StackId,) -> Result<Option<np_rules_state_data::effects::copy_retarget::CopyRetargetRequest>, Error> {
        shims::copy_retarget::CopyRetargetRequest::prepare(&crate::board_adapter(&self.0), state, catalog, entry, original)
    }
    fn disp_copy_retarget_copyretargetrequest_prepare_original(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, original: StackId,) -> Result<Option<np_rules_state_data::effects::copy_retarget::CopyRetargetRequest>, Error> {
        shims::copy_retarget::CopyRetargetRequest::prepare_original(&crate::board_adapter(&self.0), state, catalog, entry, original)
    }
    fn disp_copy_retarget_copyretargetrequest_prepare_source_redirect(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, original: StackId, optional: bool,) -> Result<Option<np_rules_state_data::effects::copy_retarget::CopyRetargetRequest>, Error> {
        shims::copy_retarget::CopyRetargetRequest::prepare_source_redirect(&crate::board_adapter(&self.0), state, catalog, entry, original, optional)
    }
    fn disp_copy_retarget_original_for_copy(&self,  state: &State, entry: &StackEntry, source: &StackCopySource,) -> Result<Option<StackId>, Error> {
        shims::copy_retarget::original_for_copy(&self.0, state, entry, source)
    }
    fn disp_copy_transform_token_cleanup_due_turn(&self, state: &State, cleanup: TokenCleanup) -> u64 {
        shims::copy_transform::token_cleanup_due_turn(state, cleanup)
    }
    fn disp_counter_followup_counter_ability_and_destroy_source(&self,  state: &mut State, catalog: &Catalog, resolving: &StackEntry, target: StackId,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::counter_followup::counter_ability_and_destroy_source(&self.0, state, catalog, resolving, target).map(to_d_permanents_progress)
    }
    fn disp_counter_followup_counter_context_target_with_destination(&self,  catalog: &Catalog, state: &mut State, resolving: &StackEntry, target: StackId, destination: np_rules_effects_dispatch::host::CounterDestination,) -> Result<np_rules_effects_dispatch::host::CounterOutcome, Error> {
        shims::counter_followup::counter_context_target_with_destination(&self.0, catalog, state, resolving, target, to_rt_counter_dest(destination)).map(to_d_counter_outcome)
    }
    fn disp_counter_followup_counter_target_with_destination(&self,  catalog: &Catalog, state: &mut State, resolving: &StackEntry, target: StackId, destination: np_rules_effects_dispatch::host::CounterDestination,) -> Result<np_rules_effects_dispatch::host::CounterOutcome, Error> {
        shims::counter_followup::counter_target_with_destination(&self.0, catalog, state, resolving, target, to_rt_counter_dest(destination)).map(to_d_counter_outcome)
    }
    fn disp_counter_followup_execute_with_options(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, target_slot: usize, body: &[Operation], path: &InstructionPath, destination: np_rules_effects_dispatch::host::CounterDestination, guard: Option<np_card_program::artifacts::instruction::CounterSpellGuard>, policy: np_rules_effects_dispatch::host::CounterFollowupPolicy,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::counter_followup::execute_with_options(&self.0, state, catalog, entry, target_slot, body, path, to_rt_counter_dest(destination), guard, to_rt_followup_policy(policy)).map(to_d_permanents_progress)
    }
    fn disp_counter_followup_record_snapshot(&self,  state: &mut State, resolving_id: StackId, snapshot: CounterTargetSnapshot,) -> Result<(), Error> {
        shims::counter_followup::record_snapshot(state, resolving_id, snapshot)
    }
    fn disp_counter_followup_spell_condition_met(&self,  state: &State, catalog: &Catalog, resolving: &StackEntry, target: StackId, condition: np_card_program::artifacts::instruction::CounterSpellCondition,) -> Result<bool, Error> {
        shims::counter_followup::spell_condition_met(&self.0, state, catalog, resolving, target, condition)
    }
    fn disp_counter_followup_target_spell_has_color(&self,  state: &State, catalog: &Catalog, resolving: &StackEntry, target: StackId, color: np_card_program::artifacts::ManaColor,) -> Result<bool, Error> {
        shims::counter_followup::target_spell_has_color(&self.0, state, catalog, resolving, target, color)
    }
    fn disp_counter_kind_choice_counterkindchoice_read(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, rule: Rule,) -> Result<Option<np_rules_state_data::effects::counter_kind_choice::CounterKindChoice>, Error> {
        shims::counter_kind_choice::CounterKindChoice::read(&crate::board_adapter(&self.0), state, catalog, entry, rule)
    }
    fn disp_counter_placement_counterremovalchoice_prepare(&self,  state: &State, entry: &StackEntry, subject: CounterObject, up_to_three: bool,) -> Result<Option<np_rules_state_data::effects::counter_placement::CounterRemovalChoice>, Error> {
        shims::counter_placement::CounterRemovalChoice::prepare(state, entry, subject, up_to_three)
    }
    fn disp_counter_placement_add_double_plus_counters_and_gain_life(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, target: u8,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::counter_placement::add_double_plus_counters_and_gain_life(&self.0, state, catalog, entry, target).map(to_d_permanents_progress)
    }
    fn disp_counter_placement_apply_creature_clause(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, domain: &np_card_program::artifacts::action_targets::TargetGroup, action: np_card_program::artifacts::instruction::CreatureClauseAction,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::counter_placement::apply_creature_clause(&self.0, state, catalog, entry, domain, action).map(to_d_permanents_progress)
    }
    fn disp_counter_placement_clear_opponent_player_counters(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<bool, Error> {
        shims::counter_placement::clear_opponent_player_counters(&self.0, state, catalog, entry)
    }
    fn disp_counter_placement_controlled_creature_counter_total(&self, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<u32, Error> {
        shims::counter_placement::controlled_creature_counter_total(&self.0, state, catalog, entry)
    }
    fn disp_counter_placement_counter_qualified_attackers(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::counter_placement::counter_qualified_attackers(&self.0, state, catalog, entry).map(to_d_permanents_progress)
    }
    fn disp_counter_placement_distribute_counters(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, kind: CounterKind,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::counter_placement::distribute_counters(&self.0, state, catalog, entry, kind).map(to_d_permanents_progress)
    }
    fn disp_counter_placement_execute_captured_set(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, followup: np_card_program::artifacts::instruction::CounterSetFollowup,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::counter_placement::execute_captured_set(&self.0, state, catalog, entry, followup).map(to_d_permanents_progress)
    }
    fn disp_counter_placement_execute_controller_power_above_base_counters(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::counter_placement::execute_controller_power_above_base_counters(&self.0, state, catalog, entry).map(to_d_permanents_progress)
    }
    fn disp_counter_placement_execute_counter_group(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, include_source: bool, kind: CounterKind, count: u32,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::counter_placement::execute_counter_group(&self.0, state, catalog, entry, include_source, kind, count).map(to_d_permanents_progress)
    }
    fn disp_counter_placement_execute_creature_counter_rule(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, op: &np_card_program::artifacts::Operation,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::counter_placement::execute_creature_counter_rule(&self.0, state, catalog, entry, op).map(to_d_permanents_progress)
    }
    fn disp_counter_placement_execute_double_counters_on_set(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, predicate: &ObjectPredicate, kind: CounterKind,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::counter_placement::execute_double_counters_on_set(&self.0, state, catalog, entry, predicate, kind).map(to_d_permanents_progress)
    }
    fn disp_counter_placement_execute_place_counters_on_set(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, predicate: &ObjectPredicate, kind: CounterKind, count: u32,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::counter_placement::execute_place_counters_on_set(&self.0, state, catalog, entry, predicate, kind, count).map(to_d_permanents_progress)
    }
    fn disp_counter_placement_execute_place_player_counters(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, recipient: &RecipientRef, counter: &PlayerCounterName, amount: u32,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::counter_placement::execute_place_player_counters(&self.0, state, catalog, entry, recipient, counter, amount).map(to_d_permanents_progress)
    }
    fn disp_counter_placement_execute_target_player_counters_on_set(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, target: u8, predicate: &ObjectPredicate, kind: CounterKind, count: u32,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::counter_placement::execute_target_player_counters_on_set(&self.0, state, catalog, entry, target, predicate, kind, count).map(to_d_permanents_progress)
    }
    fn disp_counter_placement_place_kinds_on_announced_groups(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, kinds: &[CounterKind; 2],) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::counter_placement::place_kinds_on_announced_groups(&self.0, state, catalog, entry, kinds).map(to_d_permanents_progress)
    }
    fn disp_counter_placement_place_scaled_counters(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::counter_placement::place_scaled_counters(&self.0, state, catalog, entry).map(to_d_permanents_progress)
    }
    fn disp_creature_modifiers_apply_cohort(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, plan: CreatureCohortModifierPlan,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::creature_modifiers::apply_cohort(&self.0, state, catalog, entry, plan).map(to_d_permanents_progress)
    }
    fn disp_creature_modifiers_apply_target(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, plan: &CreatureModifierPlan,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::creature_modifiers::apply_target(&self.0, state, catalog, entry, plan).map(to_d_permanents_progress)
    }
    fn disp_creature_modifiers_protect_countered(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::creature_modifiers::protect_countered(&self.0, state, catalog, entry).map(to_d_permanents_progress)
    }
    fn disp_creature_modifiers_set_controller_base_to_x(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, amount: &np_card_program::artifacts::quantity::AmountExpr, all_creature_types: bool,) -> Result<bool, Error> {
        shims::creature_modifiers::set_controller_base_to_x(&self.0, state, catalog, entry, amount, all_creature_types)
    }
    fn disp_creature_type_request_begin(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, at: InstructionPath,) -> Result<Option<np_rules_state_data::effects::creature_type::Request>, Error> {
        np_rules_effects_permanents::creature_type::Request::begin(&crate::board_adapter(&self.0), state, catalog, entry, at)
    }
    fn disp_cumulative_upkeep_begin(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, cost_per_counter: &ManaCost,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::cumulative_upkeep::begin(&crate::flow_adapter(&self.0), state, catalog, entry, cost_per_counter).map(to_d_rules_progress)
    }
    fn disp_cumulative_upkeep_begin_add_mana(&self,  state:&mut State,catalog:&Catalog,entry:&StackEntry,color:np_card_program::artifacts::ManaColor,) -> Result<np_rules_effects_dispatch::types::EffectProgress,Error> {
        shims::cumulative_upkeep::begin_add_mana(&self.0, state, catalog, entry, color).map(to_d_progress)
    }
    fn disp_cumulative_upkeep_begin_hybrid(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, colors: [ManaColor; 2],) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::cumulative_upkeep::begin_hybrid(&crate::flow_adapter(&self.0), state, catalog, entry, colors).map(to_d_rules_progress)
    }
    fn disp_cumulative_upkeep_begin_life(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath, life_per_counter: u16,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::cumulative_upkeep::begin_life(&self.0, state, catalog, entry, path, life_per_counter).map(to_d_progress)
    }
    fn disp_cumulative_upkeep_begin_objects(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath, unit: &OptionalPaymentCost,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::cumulative_upkeep::begin_objects(&self.0, state, catalog, entry, path, unit).map(to_d_progress)
    }
    fn disp_cumulative_upkeep_can_sacrifice(&self, state: &State, entry: &StackEntry) -> Result<bool, Error> {
        shims::cumulative_upkeep::can_sacrifice(state, entry)
    }
    fn disp_cumulative_upkeep_units_begin(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, cost: UpkeepUnitCost,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::cumulative_upkeep::units::begin(&crate::flow_adapter(&self.0), state, catalog, entry, cost).map(to_d_rules_progress)
    }
    fn disp_damage_recipient_tokens_execute(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, token: &np_card_program::artifacts::CardId,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::damage_recipient_tokens::execute(&self.0, state, catalog, entry, token).map(to_d_permanents_progress)
    }
    fn disp_death_combat_observed_death_return(&self,  state: &np_rules_state_data::state::State, entry: &np_rules_state_data::scheduler::StackEntry,) -> Result<Vec<np_rules_state_data::events::ZoneProposal>, Error> {
        shims::death_combat::observed_death_return(&self.0, state, entry)
    }
    fn disp_death_combat_own_death_damage_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry,) -> Result<Vec<np_rules_state_data::events::DamageProposal>, Error> {
        shims::death_combat::own_death_damage_proposals(&self.0, state, catalog, entry)
    }
    fn disp_death_returns_needs_aura_entry(&self,  state: &State, catalog: &Catalog, operation: &Operation, proposals: &[ZoneProposal],) -> bool {
        shims::death_returns::needs_aura_entry(state, catalog, operation, proposals)
    }
    fn disp_death_returns_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, operation: &Operation,) -> Result<Vec<ZoneProposal>, Error> {
        shims::death_returns::proposals(&self.0, state, catalog, entry, operation)
    }
    fn disp_death_returns_start_aura_entry(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, proposals: &[ZoneProposal],) -> Result<Option<np_rules_effects_dispatch::types::EffectProgress>, Error> {
        shims::death_returns::start_aura_entry(&self.0, state, catalog, entry, proposals).map(|o| o.map(|p| to_d_zones_progress(&self.0, p)))
    }
    fn disp_delayed_schedule_execute_delayed_referred_object_action(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, action: DelayedFixedObjectAction, path: &InstructionPath,) -> Result<bool, Error> {
        shims::delayed_schedule::execute_delayed_referred_object_action(&crate::flow_adapter(&self.0), state, catalog, entry, action, path)
    }
    fn disp_delayed_schedule_execute_schedule_delayed_trigger(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, timing: DelayedScheduleTiming, ability_id: &AbilityId, bind_source: bool, object_binding: Option<DelayedObjectBinding>,) -> Result<bool, Error> {
        shims::delayed_schedule::execute_schedule_delayed_trigger(&crate::flow_adapter(&self.0), state, catalog, entry, timing, ability_id, bind_source, object_binding)
    }
    fn disp_delayed_schedule_is_reanimation_departure(&self, catalog: &Catalog, entry: &StackEntry) -> bool {
        shims::delayed_schedule::is_reanimation_departure(catalog, entry)
    }
    fn disp_delayed_schedule_reanimation_departure_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, action: DelayedFixedObjectAction,) -> Result<Vec<np_rules_state_data::events::ZoneProposal>, Error> {
        shims::delayed_schedule::reanimation_departure_proposals(&crate::flow_adapter(&self.0), state, catalog, entry, action)
    }
    fn disp_designations_execute_transform_operation(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, target_slot: Option<u8>, ability_timestamp: Option<u64>,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::designations::execute_transform_operation(&self.0, state, catalog, entry, target_slot, ability_timestamp).map(to_d_progress)
    }
    fn disp_designations_execute_transform_subtype_set(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, subtype: &str,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::designations::execute_transform_subtype_set(&self.0, state, catalog, entry, subtype).map(to_d_progress)
    }
    fn disp_designations_reconcile_static_ascend(&self, catalog: &Catalog, state: &mut State) -> Result<(), Error> {
        shims::designations::reconcile_static_ascend(&self.0, catalog, state)
    }
    fn disp_designations_try_grant_citys_blessing(&self,  state: &mut State, seat: SeatId, has_active_ascend: bool,) -> Result<bool, StateError> {
        shims::designations::try_grant_citys_blessing(state, seat, has_active_ascend)
    }
    fn disp_discard_draw_up_to_execute(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, maximum: Option<u32>, draw_offset: u8,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::discard_draw_up_to::execute(&self.0, state, catalog, entry, maximum, draw_offset).map(to_d_progress)
    }
    fn disp_discard_hands_execute(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath, players: &RecipientRef, random_count: Option<u32>,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::discard_hands::execute(&self.0, state, catalog, entry, path, players, random_count).map(to_d_progress)
    }
    fn disp_discard_hands_execute_shuffle(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath, all_players: bool,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::discard_hands::execute_shuffle(&self.0, state, catalog, entry, path, all_players).map(to_d_progress)
    }
    fn disp_discard_hands_execute_then_draw(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath, players: &RecipientRef, draw_offset: i32,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::discard_hands::execute_then_draw(&self.0, state, catalog, entry, path, players, draw_offset).map(to_d_progress)
    }
    fn disp_discard_hands_execute_wheel(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath, players: &RecipientRef, draw_offset: i32, greatest: bool,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::discard_hands::execute_wheel(&self.0, state, catalog, entry, path, players, draw_offset, greatest).map(to_d_progress)
    }
    fn disp_discard_hands_optional_begin(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath, plan: OptionalHandRedrawPlan,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::discard_hands::optional::begin(&self.0, state, catalog, entry, path, plan).map(to_d_progress)
    }
    fn disp_discover_execute_discover(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, amount: &AmountExpr, path: &InstructionPath,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::discover::execute_discover(&self.0, state, catalog, entry, amount, path).map(to_d_progress)
    }
    fn disp_draws_public_count_execute(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, quantity: PublicDrawCount,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::draws::public_count::execute(&self.0, state, catalog, entry, quantity).map(to_d_progress)
    }
    fn disp_draws_start(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, seat: SeatId, amount: u32,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::draws::start(&self.0, state, catalog, entry, seat, amount).map(to_d_progress)
    }
    fn disp_draws_start_many(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, plan: Vec<(SeatId, u32)>,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::draws::start_many(&self.0, state, catalog, entry, plan).map(to_d_progress)
    }
    fn disp_dungeon_rooms_begin(&self,  catalog: &Catalog, state: &mut State, owner: SeatId,) -> Result<np_rules_effects_dispatch::host::VentureProgress, Error> {
        shims::dungeon::rooms::begin(&self.0, catalog, state, owner).map(to_d_venture_progress)
    }
    fn disp_dungeon_rooms_begin_with_mode(&self,  catalog: &Catalog, state: &mut State, owner: SeatId, mode: np_rules_effects_dispatch::host::VentureMode, authority: Option<np_rules_state_data::events::EventId>,) -> Result<np_rules_effects_dispatch::host::VentureProgress, Error> {
        shims::dungeon::rooms::begin_with_mode(&crate::flow_adapter(&self.0), catalog, state, owner, match mode { VentureMode::Ordinary => np_rules_effects_rules::dungeon::VentureMode::Ordinary, VentureMode::Undercity => np_rules_effects_rules::dungeon::VentureMode::Undercity }, authority).map(to_d_venture_progress)
    }
    fn disp_dungeon_untap_resolve(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::dungeon::untap::resolve(&self.0, state, catalog, entry).map(to_d_progress)
    }
    fn disp_earthbend_execute_earthbend(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, target: u8, amount: &AmountExpr,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::earthbend::execute_earthbend(&self.0, state, catalog, entry, target, amount).map(to_d_permanents_progress)
    }
    fn disp_echo_begin(&self,  state: &State, _catalog: &Catalog, entry: &StackEntry, price: &ManaCost,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::echo::begin(state, _catalog, entry, price).map(to_d_rules_progress)
    }
    fn disp_exile_top_choose_execute_exile_top_and_choose_for_play(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, count: u16, duration: ImpulseDuration, path: &InstructionPath,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::exile_top_choose::execute_exile_top_and_choose_for_play(&self.0, state, catalog, entry, count, duration, path).map(to_d_progress)
    }
    fn disp_exploit_exploitrequest_prepare(&self,  state: &State, catalog: &Catalog, entry: &StackEntry,) -> Result<Option<np_rules_state_data::effects::exploit::ExploitRequest>, Error> {
        shims::exploit::ExploitRequest::prepare(&crate::board_adapter(&self.0), state, catalog, entry)
    }
    fn disp_extra_combat_execute(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath, plan: ExtraCombatPlan,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::extra_combat::execute(&self.0, state, catalog, entry, path, plan).map(to_d_permanents_progress)
    }
    fn disp_gain_control_apply_exchange_permanent_control(&self,  state: &mut State, journal: &mut Vec<ControlEffect>, entry: &StackEntry, left: ExchangePermanentRef, right: ExchangePermanentRef,) -> Result<bool, Error> {
        shims::gain_control::apply_exchange_permanent_control(&self.0, state, journal, entry, left, right)
    }
    fn disp_gain_control_apply_gain_control(&self,  state: &mut State, journal: &mut Vec<ControlEffect>, entry: &StackEntry, target_slot: u8, duration: Duration, source_bound: bool, source_snapshot: Option<SourceContinuitySnapshot>,) -> Result<bool, Error> {
        shims::gain_control::apply_gain_control(&self.0, state, journal, entry, target_slot, duration, source_bound, source_snapshot)
    }
    fn disp_gain_control_apply_give_control(&self,  state: &mut State, catalog: &Catalog, journal: &mut Vec<ControlEffect>, entry: &StackEntry, target: ControlTarget, recipient: &RecipientRef, duration: Duration,) -> Result<bool, Error> {
        np_rules_effects_permanents::gain_control::apply_give_control(&crate::board_adapter(&self.0), state, catalog, journal, entry, target, recipient, duration)
    }
    fn disp_gain_control_give_source_to_unique_maximum(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, metric: &np_card_program::artifacts::quantity::PlayerMaximumMetric,) -> Result<bool, Error> {
        shims::gain_control::give_source_to_unique_maximum(&self.0, state, catalog, entry, metric)
    }
    fn disp_gain_control_set_announced_creatures(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, groups: &[np_card_program::artifacts::TargetGroup],) -> Result<Vec<ObjectRef>, Error> {
        shims::gain_control_set::announced_creatures(&self.0, state, catalog, entry, groups)
    }
    fn disp_gain_control_set_execute(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, predicate: &ObjectPredicate, duration: Duration, untap: bool, haste: bool, untap_before_control: bool,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::gain_control_set::execute(&self.0, state, catalog, entry, predicate, duration, untap, haste, untap_before_control).map(to_d_permanents_progress)
    }
    fn disp_gain_control_set_execute_announced(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, groups: &[np_card_program::artifacts::TargetGroup],) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::gain_control_set::execute_announced(&self.0, state, catalog, entry, groups).map(to_d_permanents_progress)
    }
    fn disp_gain_control_set_execute_paid_x_control(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, groups: &[np_card_program::artifacts::TargetGroup],) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::gain_control_set::execute_paid_x_control(&self.0, state, catalog, entry, groups).map(to_d_permanents_progress)
    }
    fn disp_gain_control_set_execute_role_control(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, groups: &[np_card_program::artifacts::TargetGroup],) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::gain_control_set::execute_role_control(&self.0, state, catalog, entry, groups).map(to_d_permanents_progress)
    }
    fn disp_gain_control_set_give_other_controlled_permanents(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::gain_control_set::give_other_controlled_permanents(&self.0, state, catalog, entry).map(to_d_permanents_progress)
    }
    fn disp_gain_control_set_restore_to_owners(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, required_type: Option<np_card_program::artifacts::CardType>, nontoken_only: bool,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::gain_control_set::restore_to_owners(&self.0, state, catalog, entry, required_type, nontoken_only).map(to_d_permanents_progress)
    }
    fn disp_goad_detain_opposing_nonlands(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, maximum_mana_value: u16,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::goad::detain_opposing_nonlands(&self.0, state, catalog, entry, maximum_mana_value).map(to_d_permanents_progress)
    }
    fn disp_goad_execute_creature_set(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, scope: np_card_program::artifacts::instruction::GoadCreatureScope,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::goad::execute_creature_set(&self.0, state, catalog, entry, scope).map(to_d_permanents_progress)
    }
    fn disp_goad_execute_goad(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, permanent: ObjectRef, rest_of_game: bool,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::goad::execute_goad(&self.0, state, catalog, entry, permanent, rest_of_game).map(to_d_permanents_progress)
    }
    fn disp_goad_execute_goad_many(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, permanents: &[ObjectRef], rest_of_game: bool,) -> Result<np_rules_effects_dispatch::host::GoadBatchResult, Error> {
        shims::goad::execute_goad_many(&self.0, state, catalog, entry, permanents, rest_of_game).map(to_d_goad_batch)
    }
    fn disp_graveyard_aura_commit(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, minimum: u32, draft: np_rules_effects_dispatch::host::ZoneDraft,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::graveyard_aura::commit(&self.0, state, catalog, entry, minimum, np_rules_effects_permanents::host::ZoneDraft::new(take_zone_draft(draft)?)).map(to_d_permanents_progress)
    }
    fn disp_graveyard_aura_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, minimum: u32,) -> Result<Vec<ZoneProposal>, Error> {
        shims::graveyard_aura::proposals(&self.0, state, catalog, entry, minimum)
    }
    fn disp_keyword_share_execute(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, suite: CombatKeywordSuite,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::keyword_share::execute(&self.0, state, catalog, entry, suite).map(to_d_permanents_progress)
    }
    fn disp_kinship_execute_kinship_reveal(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, operation: &Operation, current_path: &InstructionPath,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::kinship::execute_kinship_reveal(&self.0, state, catalog, entry, operation, current_path).map(to_d_progress)
    }
    fn disp_land_animation_execute(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, base: LandAnimationBase, color: ManaColor, subtype: &str, keywords: &[Keyword],) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::land_animation::execute(&self.0, state, catalog, entry, base, color, subtype, keywords).map(to_d_permanents_progress)
    }
    fn disp_land_animation_execute_announced(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, amount: &np_card_program::artifacts::quantity::AmountExpr, subtype: &str, keywords: &[Keyword],) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::land_animation::execute_announced(&self.0, state, catalog, entry, amount, subtype, keywords).map(to_d_permanents_progress)
    }
    fn disp_library_begin(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: InstructionPath, instruction: LibraryInstruction,) -> Result<np_rules_effects_dispatch::host::LibraryProgress, Error> {
        shims::library::begin(&self.0, state, catalog, entry, path, instruction).map(to_d_library_progress)
    }
    fn disp_library_finish_creature_window(&self,  state:&mut State, catalog:&Catalog, entry:&StackEntry, looked:usize, bottom:usize, into_hand:bool,) -> Result<np_rules_effects_dispatch::types::EffectProgress,Error> {
        shims::library::finish_creature_window(&self.0, state, catalog, entry, looked, bottom, into_hand).map(to_d_progress)
    }
    fn disp_library_look_at_each_library_top(&self,  state: &mut State, _catalog: &Catalog, entry: &StackEntry,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::library::look_at_each_library_top(&self.0, state, _catalog, entry).map(to_d_progress)
    }
    fn disp_library_mill_enchanted_player_by_graveyard_arrivals(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::library::mill_enchanted_player_by_graveyard_arrivals(&self.0, state, catalog, entry).map(to_d_progress)
    }
    fn disp_library_reveal_each_top_lose_mana_value_to_hand(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::library::reveal_each_top_lose_mana_value_to_hand(&self.0, state, catalog, entry).map(to_d_progress)
    }
    fn disp_library_reveal_top_draw_if_creature(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::library::reveal_top_draw_if_creature(&self.0, state, catalog, entry).map(to_d_progress)
    }
    fn disp_library_piles_begin(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::library_piles::begin(&self.0, state, catalog, entry, path).map(to_d_progress)
    }
    fn disp_linked_exile_cohorts_battlefield_creature_sacrifice_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry,) -> Result<Vec<ZoneProposal>, Error> {
        np_rules_effects_zones::linked_exile::cohorts::battlefield_creature_sacrifice_proposals(&crate::board_adapter(&self.0), state, catalog, entry)
    }
    fn disp_linked_exile_cohorts_cast_entry_exchange_cause(&self,  entry: &StackEntry,) -> Result<np_rules_state_data::events::EventId, Error> {
        np_rules_effects_zones::linked_exile::cohorts::cast_entry_exchange_cause(entry)
    }
    fn disp_linked_exile_cohorts_cast_entry_exchange_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, operation: &np_card_program::artifacts::Operation,) -> Result<Vec<ZoneProposal>, Error> {
        np_rules_effects_zones::linked_exile::cohorts::cast_entry_exchange_proposals(&crate::board_adapter(&self.0), state, catalog, entry, operation)
    }
    fn disp_linked_exile_commit_linked_exile_setup(&self,  state: &mut State, entry: &StackEntry, lifetime: ExileLinkLifetime, arrivals: &[ZoneArrival],) -> Result<bool, Error> {
        shims::linked_exile::commit_linked_exile_setup(&self.0, state, entry, lifetime, arrivals)
    }
    fn disp_linked_exile_committed_subtype_draw(&self, state: &State, entry: &StackEntry, subtypes: &[String]) -> Result<bool, Error> {
        shims::linked_exile::committed_subtype_draw(&self.0, state, entry, subtypes)
    }
    fn disp_linked_exile_finish_subtype_counter_return(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, arrivals: &[ZoneArrival], subtype: &str, counter: &LinkedEntryCounter,) -> Result<(), Error> {
        shims::linked_exile::finish_subtype_counter_return(&self.0, state, catalog, entry, arrivals, subtype, counter)
    }
    fn disp_linked_exile_grant_arrival_keyword(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, arrivals: &[ZoneArrival], keyword: np_card_program::artifacts::Keyword,) -> Result<(), Error> {
        shims::linked_exile::grant_arrival_keyword(&self.0, state, catalog, entry, arrivals, keyword)
    }
    fn disp_linked_exile_linked_exile_setup_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, lifetime: ExileLinkLifetime, subject: &LinkedExileSubject,) -> Result<Vec<ZoneProposal>, Error> {
        shims::linked_exile::linked_exile_setup_proposals(&self.0, state, catalog, entry, lifetime, subject)
    }
    fn disp_linked_exile_owner_return_proposals(&self,  state: &State, entry: &StackEntry,) -> Result<Vec<ZoneProposal>, Error> {
        shims::linked_exile::owner_return_proposals(&self.0, state, entry)
    }
    fn disp_linked_exile_place_return_entry_counters(&self,  state: &mut State, catalog: &Catalog, arrivals: &[ZoneArrival], entry_counters: &[LinkedEntryCounter], cause: Option<EventId>,) -> Result<(), Error> {
        shims::linked_exile::place_return_entry_counters(&self.0, state, catalog, arrivals, entry_counters, cause)
    }
    fn disp_linked_exile_start_linked_exile_setup(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, lifetime: ExileLinkLifetime, subject: &LinkedExileSubject, path: &InstructionPath,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::linked_exile::start_linked_exile_setup(&self.0, state, catalog, entry, lifetime, subject, path).map(to_d_progress)
    }
    fn disp_lone_blocker_commit(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, except: Option<ObjectRef>,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        let bound_target = shims::bindings::current_bound_target(state, entry, 0)?;
        shims::lone_blocker::commit(&self.0, state, catalog, entry, bound_target, except).map(to_d_progress)
    }
    fn disp_mana_op_execute_entry_land_subtype(&self,  state:&mut State,catalog:&Catalog,entry:&StackEntry,color:ManaColor,subtype:&str,) -> Result<Option<np_rules_effects_dispatch::host::ManaEffectOutcome>, Error> {
        let (land, _) = shims::bindings::bound_entry_controller(state, entry)?;
        let present = layers::current_characteristics(&self.0, state, catalog, land)?;
        let facts = present.as_ref().or_else(|| events::departure(&self.0, state, land).and_then(|receipt| self.0.events_departure_effective(receipt)));
        if !facts.is_some_and(|facts| facts.subtypes.iter().any(|name| name.eq_ignore_ascii_case(subtype))) {
            return Ok(None);
        }
        np_rules_effects_core::mana_op::execute_for_recipient(&crate::board_adapter(&self.0),
            state,
            catalog,
            entry,
            color,
            &AmountExpr::Fixed(1),
            ManaRetention::EndOfStep,
            None,
            np_rules_effects_core::mana_op::ManaRecipient::Controller,
        ).map(|o| o.map(|v| ManaEffectOutcome(Arc::new(v))))
    }
    fn disp_mana_op_execute_for_recipient(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, color: ManaColor, amount: &AmountExpr, retain_until: ManaRetention, spend_restriction: Option<ManaSpendRestriction>, recipient: np_rules_effects_dispatch::host::ManaRecipient,) -> Result<Option<np_rules_effects_dispatch::host::ManaEffectOutcome>, Error> {
        shims::mana_op::execute_for_recipient(&self.0, state, catalog, entry, color, amount, retain_until, spend_restriction, to_rt_mana_recipient(recipient)).map(|o| o.map(|v| ManaEffectOutcome(Arc::new(v))))
    }
    fn disp_manifest_execute_manifest_dread(&self,  state: &mut State, catalog: &Catalog, actor: SeatId, domain: &np_rules_state_data::state::PrivateDomain, selected: Option<ObjectRef>, cause: Option<EventId>,) -> Result<np_rules_effects_dispatch::host::ManifestDreadResult, Error> {
        shims::manifest::execute_manifest_dread(&self.0, state, catalog, actor, domain, selected, cause).map(to_d_manifest_dread)
    }
    fn disp_manifest_execute_manifest_top(&self,  state: &mut State, catalog: &Catalog, owner: SeatId, controller: SeatId, cause: Option<EventId>,) -> Result<Option<np_rules_effects_dispatch::host::ManifestResult>, Error> {
        shims::manifest::execute_manifest_top(&self.0, state, catalog, owner, controller, cause).map(|o| o.map(to_d_manifest_result))
    }
    fn disp_manifest_execute_manifest_top_attach_source_as_aura(&self,  state: &mut State, catalog: &Catalog, source: Option<ObjectRef>, controller: SeatId, cause: Option<EventId>,) -> Result<bool, Error> {
        shims::manifest::execute_manifest_top_attach_source_as_aura(&self.0, state, catalog, source, controller, cause)
    }
    fn disp_manifest_place_manifest_result_counters(&self,  state: &mut State, catalog: &Catalog, actor: SeatId, result: np_rules_effects_dispatch::host::ManifestResult, count: u32,) -> Result<(), Error> {
        shims::manifest::place_manifest_result_counters(&self.0, state, catalog, actor, to_rt_manifest_result(result), count)
    }
    fn disp_manifest_target_controller(&self, state: &State, catalog:&Catalog, entry: &np_rules_state_data::scheduler::StackEntry) -> Result<Option<SeatId>, Error> {
        shims::manifest::target_controller(&self.0, state, catalog, entry)
    }
    fn disp_modal_occurrence_active<'a>(&self,  catalog: &'a Catalog, ability: &'a AbilityDefinition, entry: &StackEntry,) -> Result<Option<np_rules_effects_dispatch::host::Occurrence<'a>>, Error> {
        shims::modal_occurrence::active(&self.0, catalog, ability, entry).map(|o| o.map(to_d_occurrence))
    }
    fn disp_modal_occurrence_frame(&self, catalog: &Catalog, entry: &StackEntry) -> Result<Option<StackEntry>, Error> {
        shims::modal_occurrence::frame(&self.0, catalog, entry)
    }
    fn disp_modal_occurrence_legal(&self, catalog: &Catalog, state: &State, scoped: &StackEntry) -> Result<bool, Error> {
        shims::modal_occurrence::legal(&self.0, catalog, state, scoped)
    }
    fn disp_mode_body_at<'body>(&self,  bodies: &[np_rules_effects_dispatch::host::AdmittedModeBody<'body>], stack_instruction: usize,) -> Result<Option<np_rules_effects_dispatch::host::AdmittedInstruction<'body>>, Error> {
        np_rules_effects_core::mode_body::at(&to_rt_admitted_bodies(bodies), stack_instruction).map(|o| o.map(to_d_admitted_instruction))
    }
    fn disp_mode_body_at_checked_occurrence<'body>(&self,  bodies: &[np_rules_effects_dispatch::host::AdmittedModeBody<'body>], stack_instruction: usize,) -> Result<Option<np_rules_effects_dispatch::host::AdmittedInstruction<'body>>, Error> {
        np_rules_effects_core::mode_body::at_checked_occurrence(&to_rt_admitted_bodies(bodies), stack_instruction).map(|o| o.map(to_d_admitted_instruction))
    }
    fn disp_modifiers_attach_entry_to_target(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, target: ObjectRef,) -> Result<bool, Error> {
        shims::modifiers::attach_entry_to_target(&self.0, state, catalog, entry, target)
    }
    fn disp_modifiers_attach_equipment(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, source: ObjectRef, target: ObjectRef, purpose: np_rules_effects_dispatch::host::AttachmentPurpose<'_>,) -> Result<bool, Error> {
        let p_purpose = match purpose {
            AttachmentPurpose::Equip { activator, requirement } => np_rules_effects_permanents::AttachmentPurpose::Equip { activator, requirement },
            AttachmentPurpose::OpponentCreature { activator, requirement } => np_rules_effects_permanents::AttachmentPurpose::OpponentCreature { activator, requirement },
            AttachmentPurpose::Effect => np_rules_effects_permanents::AttachmentPurpose::Effect,
            AttachmentPurpose::ReconfigureAttach { .. } => {
                return Err(types::invalid_state("reconfigure attach is not supported by modifiers::attach_equipment"));
            }
        };
        shims::modifiers::attach_equipment(&self.0, state, catalog, entry, source, target, p_purpose)
    }
    fn disp_modifiers_attach_source(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, target: ObjectRef,) -> Result<bool, Error> {
        shims::modifiers::attach_source(&self.0, state, catalog, entry, target)
    }
    fn disp_modifiers_attach_source_to_entry(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<bool, Error> {
        shims::modifiers::attach_source_to_entry(&self.0, state, catalog, entry)
    }
    fn disp_modifiers_attach_target_equipment(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, to_source: bool,) -> Result<bool, Error> {
        shims::modifiers::attach_target_equipment(&self.0, state, catalog, entry, to_source)
    }
    fn disp_modifiers_attach_target_to_entry(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, target: u8,) -> Result<bool, Error> {
        shims::modifiers::attach_target_to_entry(&self.0, state, catalog, entry, target)
    }
    fn disp_modifiers_double_target_power_by_announced_x(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<bool, Error> {
        shims::modifiers::double_target_power_by_announced_x(&self.0, state, catalog, entry)
    }
    fn disp_modifiers_grant_temporary_land_mana(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, grant: np_card_program::artifacts::continuous::TemporaryLandMana,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::modifiers::grant_temporary_land_mana(&self.0, state, catalog, entry, grant).map(to_d_progress)
    }
    fn disp_modifiers_growth_of_turned_face_up_creature(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, power: i32, toughness: i32,) -> Result<bool, Error> {
        shims::modifiers::growth_of_turned_face_up_creature(&self.0, state, catalog, entry, power, toughness)
    }
    fn disp_modifiers_modify_bound_attacker_dynamic(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, power_amount: &AmountExpr, toughness_amount: &AmountExpr, keywords: &[Keyword],) -> Result<bool, Error> {
        shims::modifiers::modify_bound_attacker_dynamic(&self.0, state, catalog, entry, power_amount, toughness_amount, keywords)
    }
    fn disp_modifiers_modify_bound_entry_object(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, modifier: &Modifier,) -> Result<bool, Error> {
        shims::modifiers::modify_bound_entry_object(&self.0, state, catalog, entry, modifier)
    }
    fn disp_modifiers_modify_counted_attacker(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, count: np_card_program::artifacts::instruction::AttackerCount,) -> Result<bool, Error> {
        shims::modifiers::modify_counted_attacker(&self.0, state, catalog, entry, count)
    }
    fn disp_modifiers_modify_power_cost_permanent(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, modifier: &Modifier,) -> Result<bool, Error> {
        shims::modifiers::modify_power_cost_permanent(&self.0, state, catalog, entry, modifier)
    }
    fn disp_modifiers_modify_selection(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, predicate: &ObjectPredicate, modifier: &Modifier,) -> Result<bool, Error> {
        shims::modifiers::modify_selection(&self.0, state, catalog, entry, predicate, modifier)
    }
    fn disp_modifiers_modify_source(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, modifier: &Modifier,) -> Result<bool, Error> {
        shims::modifiers::modify_source(&self.0, state, catalog, entry, modifier)
    }
    fn disp_modifiers_modify_target(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, target: ObjectRef, modifier: &Modifier, condition: Option<&ObjectPredicate>,) -> Result<bool, Error> {
        shims::modifiers::modify_target(&self.0, state, catalog, entry, target, modifier, condition)
    }
    fn disp_modifiers_multiply_stats(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, target: &np_card_program::artifacts::instruction::MultiplyStatsTarget, stat: np_card_program::artifacts::instruction::MultipliedStat, factor: u32, keywords: &[Keyword], bound_target: Option<ObjectRef>,) -> Result<bool, Error> {
        shims::modifiers::multiply_stats(&self.0, state, catalog, entry, target, stat, factor, keywords, bound_target)
    }
    fn disp_modifiers_tap_and_unattach_enchanted_equipment(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<bool, Error> {
        shims::modifiers::tap_and_unattach_enchanted_equipment(&self.0, state, catalog, entry)
    }
    fn disp_modifiers_unattach_source(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<bool, Error> {
        shims::modifiers::unattach_source(&self.0, state, catalog, entry)
    }
    fn disp_move_library_execute_move_source_to_owner_zone(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, destination: Zone, position: Option<LibraryPosition>, path: Option<&InstructionPath>,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::move_library::execute_move_source_to_owner_zone(&self.0, state, catalog, entry, destination, position, path).map(to_d_progress)
    }
    fn disp_move_library_execute_move_to_owner_library(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, target: u8, position: LibraryPosition, path: Option<&InstructionPath>,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::move_library::execute_move_to_owner_library(&self.0, state, catalog, entry, target, position, path).map(to_d_progress)
    }
    fn disp_normalized_execute(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath,) -> Result<Option<np_rules_effects_dispatch::types::EffectProgress>, Error> {
        shims::normalized::execute(&self.0, state, catalog, entry, path).map(|o| o.map(to_d_core_progress))
    }
    fn disp_optional_optionalmanarequest_prepare(&self,  state: &State, entry: &StackEntry, instruction_path: InstructionPath, payer_ref: &RecipientRef, price: &ManaCost, then_body: &[Operation], else_body: &[Operation],) -> Result<Option<np_rules_state_data::effects::optional::OptionalManaRequest>, Error> {
        shims::optional::OptionalManaRequest::prepare(&crate::board_adapter(&self.0), state, entry, instruction_path, payer_ref, price, then_body, else_body)
    }
    fn disp_optional_optionalmanarequest_prepare_flexible(&self,  entry: &StackEntry, path: InstructionPath, cost: np_card_program::artifacts::instruction::FlexibleManaPrice,) -> Result<np_rules_state_data::effects::optional::OptionalManaRequest, Error> {
        shims::optional::OptionalManaRequest::prepare_flexible(entry, path, cost)
    }
    fn disp_optional_prepare_optional_hybrid_wb_mana(&self,  entry: &StackEntry, payer: SeatId, price: &ManaCost,) -> Result<ResolutionManaRequest, Error> {
        shims::optional::prepare_optional_hybrid_wb_mana(entry, payer, price)
    }
    fn disp_optional_result_available(&self, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<bool, Error> {
        shims::optional::result_available(&self.0, state, catalog, entry)
    }
    fn disp_optional_payment_optionalpaymentrequest_is_payable(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, payer_ref: &RecipientRef, cost: &OptionalPaymentCost,) -> Result<bool, Error> {
        shims::optional_payment::OptionalPaymentRequest::is_payable(&crate::board_adapter(&self.0), state, catalog, entry, payer_ref, cost)
    }
    fn disp_optional_payment_optionalpaymentrequest_prepare(&self,  state: &State, entry: &StackEntry, instruction_path: InstructionPath, payer_ref: &RecipientRef, cost: &OptionalPaymentCost, then_body: &[Operation], else_body: &[Operation], mandatory: bool,) -> Result<Option<np_rules_state_data::effects::optional_payment::OptionalPaymentRequest>, Error> {
        shims::optional_payment::OptionalPaymentRequest::prepare(&crate::board_adapter(&self.0), state, entry, instruction_path, payer_ref, cost, then_body, else_body, mandatory)
    }
    fn disp_optional_payment_optionalpaymentrequest_resolve_unpayable_mandatory(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, instruction_path: &InstructionPath,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::optional_payment::OptionalPaymentRequest::resolve_unpayable_mandatory(&crate::board_adapter(&self.0), state, catalog, entry, instruction_path).map(to_d_core_progress)
    }
    fn disp_own_commander_execute_owned_commander_mv_draw_lose_life(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::own_commander::execute_owned_commander_mv_draw_lose_life(&self.0, state, catalog, entry, path).map(to_d_progress)
    }
    fn disp_own_commander_execute_return_own_commander_to_hand(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::own_commander::execute_return_own_commander_to_hand(&self.0, state, catalog, entry, path).map(to_d_progress)
    }
    fn disp_parley_resolve(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, reward: &ParleyReward,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::parley::resolve(&self.0, state, catalog, entry, reward).map(to_d_progress)
    }
    fn disp_path_after_child_commit(&self,  catalog: &Catalog, entry: &StackEntry, path: &InstructionPath,) -> Result<Option<InstructionPath>, Error> {
        shims::path::after_child_commit(&self.0, catalog, entry, path)
    }
    fn disp_path_enter_branch(&self,  operation: &Operation, path: &InstructionPath, branch: InstructionBranch,) -> Result<Option<InstructionPath>, Error> {
        shims::path::enter_branch(operation, path, branch)
    }
    fn disp_path_operation_at<'a>(&self,  catalog: &'a Catalog, entry: &StackEntry, path: &InstructionPath,) -> Result<&'a Operation, Error> {
        shims::path::operation_at(&self.0, catalog, entry, path)
    }
    fn disp_path_select_branch(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, operation: &Operation, path: &InstructionPath,) -> Result<Option<InstructionPath>, Error> {
        shims::path::select_branch(&self.0, state, catalog, entry, operation, path)
    }
    fn disp_player_hit_player_hit(&self,  state: &State, entry: &StackEntry, self_combat: bool,) -> Result<(ObjectRef, SeatId), Error> {
        shims::player_hit::player_hit(state, entry, self_combat)
    }
    fn disp_player_hit_resolve_received_combat_life(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, controller_gains: bool,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        let TriggerContext::CombatHits { event, recipient } = entry.trigger_context else {
            return Err(types::invalid_state("received combat life lost its damage receipt"));
        };
        let source = entry.object.source.ok_or_else(|| types::invalid_state("received combat life lost its struck source"))?;
        let (attacker, amount) = events::received_combat_damage(&self.0, state, event, source)
            .map_err(|error| types::effect_error(entry, error))?;
        if entry.object.kind != np_rules_state_data::scheduler::StackKind::TriggeredAbility
            || !entry.object.targets.is_empty()
            || !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == event)
            || attacker != recipient
            || amount == 0
        {
            return Err(types::invalid_state("received combat life changed its damage source or attacking player"));
        }
        let attribution = shims::bindings::source_facts(&self.0, state, catalog, entry)?;
        if controller_gains {
            events::apply_life_batch(&self.0, 
                state,
                catalog,
                events::LifeBatch {
                    losses: vec![],
                    gain: events::LifeGainPlan::Fixed { seat: entry.object.controller, amount },
                    source: attribution,
                    cause: types::cause(entry),
                },
            ).map_err(|error| types::effect_error(entry, error))?;
            return Ok(to_d_progress(types::completed(true)));
        }
        if !state.player(attacker)?.in_game {
            return Ok(to_d_progress(types::completed(false)));
        }
        events::lose_life(&self.0, state, catalog, attacker, amount, attribution, types::cause(entry))
            .map(|_| to_d_progress(types::completed(true)))
            .map_err(|error| types::effect_error(entry, error))
    }
    fn disp_prevention_apply(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, subject: &DamagePreventionSubject, mode: &DamagePreventionMode, damage_kind: DamagePreventionKind, application_group: Option<&str>, scope: Option<&DamagePreventionScope>, aftermath: Option<&ShieldAftermath>,) -> Result<bool, Error> {
        shims::prevention::apply(&self.0, state, catalog, entry, subject, mode, damage_kind, application_group, scope, aftermath)
    }
    fn disp_prevention_apply_redirection(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, scope: DamageRedirectionScope, destination: DamageRedirectionDestination, maximum_damage: Option<u32>, consume_on_application: bool,) -> Result<bool, Error> {
        shims::prevention::apply_redirection(&self.0, state, catalog, entry, scope, destination, maximum_damage, consume_on_application)
    }
    fn disp_prevention_apply_target_players_creature_combat(&self,  state: &mut State, entry: &StackEntry,) -> Result<bool, Error> {
        shims::prevention::apply_target_players_creature_combat(&self.0, state, entry)
    }
    fn disp_private_selection_apnapchoice_begin_with_payments(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: InstructionPath,) -> Result<np_rules_effects_dispatch::host::ApnapStep, Error> {
        shims::private_selection::ApnapChoice::begin_with_payments(&crate::board_adapter(&self.0), state, catalog, entry, path).map(|s| to_d_apnap_step(&self.0, s))
    }
    fn disp_private_selection_privatechoice_begin(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, path: InstructionPath,) -> Result<np_rules_state_data::effects::private_selection::PrivateChoice, Error> {
        shims::private_selection::PrivateChoice::begin(&crate::board_adapter(&self.0), state, catalog, entry, path)
    }
    fn disp_private_selection_hand_inspection_begin(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: InstructionPath, target: HandInspectionTarget, visibility: HandVisibility, chooser: HandChooser, action: HandInspectionAction, predicate: Option<&ObjectPredicate>, optional_owner_play_tax: Option<ManaCost>,) -> Result<np_rules_effects_dispatch::host::HandInspectionProgress, Error> {
        shims::private_selection::hand_inspection::begin(&self.0, state, catalog, entry, path, target, visibility, chooser, action, predicate, optional_owner_play_tax).map(to_d_hand_inspection_progress)
    }
    fn disp_private_selection_hand_redraw_player(&self,  state: &State, entry: &StackEntry, event_player: bool,) -> Result<Option<SeatId>, Error> {
        shims::private_selection::hand_redraw_player(state, entry, event_player)
    }
    fn disp_private_selection_target_library_inspection_begin(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: InstructionPath, target_slot: u8, count: u16, mode: TargetLibraryInspectionMode, opponent_only: bool,) -> Result<np_rules_effects_dispatch::host::TargetLibraryInspectionProgress, Error> {
        shims::private_selection::target_library_inspection::begin(&self.0, state, catalog, entry, path, target_slot, count, mode, opponent_only).map(to_d_target_library_progress)
    }
    fn disp_proliferate_proliferatechoice_prepare(&self, state: &State, entry: &StackEntry) -> Result<Option<np_rules_state_data::effects::proliferate::ProliferateChoice>, Error> {
        shims::proliferate::ProliferateChoice::prepare(&crate::board_adapter(&self.0), state, entry)
    }
    fn disp_proliferate_double_controller_counters(&self, state: &mut State, entry: &StackEntry) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::proliferate::double_controller_counters(&self.0, state, entry).map(to_d_permanents_progress)
    }
    fn disp_proliferate_increment_target_counter_kinds(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, target: Target,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::proliferate::increment_target_counter_kinds(&self.0, state, catalog, entry, target).map(to_d_permanents_progress)
    }
    fn disp_proliferate_remaining_for_creature_arrivals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry,) -> Result<(np_card_program::artifacts::InstructionPath, usize), Error> {
        shims::proliferate::remaining_for_creature_arrivals(&self.0, state, catalog, entry)
    }
    fn disp_public_object_choice_destruction_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, choice: PublicObjectChoice,) -> Result<Vec<DestructionProposal>, Error> {
        shims::public_object_choice::destruction_proposals(&self.0, state, catalog, entry, choice)
    }
    fn disp_public_object_choice_force_sole_least(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, operation: &Operation, path: &InstructionPath,) -> Result<Option<np_rules_effects_dispatch::types::EffectProgress>, Error> {
        shims::public_object_choice::force_sole_least(&self.0, state, catalog, entry, operation, path).map(|o| o.map(|p| to_d_zones_progress(&self.0, p)))
    }
    fn disp_public_object_choice_slot(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, choice: PublicObjectChoice,) -> Result<Option<ChoiceSlot>, Error> {
        shims::public_object_choice::slot(&self.0, state, catalog, entry, choice)
    }
    fn disp_public_object_choice_zone_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, choice: PublicObjectChoice,) -> Result<Vec<ZoneProposal>, Error> {
        shims::public_object_choice::zone_proposals(&self.0, state, catalog, entry, choice)
    }
    fn disp_put_graveyard_targets_in_library_announced_player(&self, entry: &StackEntry) -> Result<SeatId, Error> {
        shims::put_graveyard_targets_in_library::announced_player(&self.0, entry)
    }
    fn disp_put_graveyard_targets_in_library_announced_player_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry,) -> Result<Vec<ZoneProposal>, Error> {
        shims::put_graveyard_targets_in_library::announced_player_proposals(&self.0, state, catalog, entry)
    }
    fn disp_put_graveyard_targets_in_library_execute(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, position: LibraryPosition, scope: GraveyardTargetScope, path: Option<&InstructionPath>,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::put_graveyard_targets_in_library::execute(&self.0, state, catalog, entry, position, scope, path).map(to_d_progress)
    }
    fn disp_put_graveyard_targets_in_library_valid_announced_player(&self,  state: &State, catalog: &Catalog, entry: &StackEntry,) -> Result<Option<SeatId>, Error> {
        shims::put_graveyard_targets_in_library::valid_announced_player(&self.0, state, catalog, entry)
    }
    fn disp_reanimation_entry_counters(&self,  operation: &Operation, proposals: &[ZoneProposal],) -> Vec<np_rules_state_data::events::ConditionalEntryCounter> {
        shims::reanimation::entry_counters(operation, proposals)
    }
    fn disp_reanimation_expected_arrival(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, operation: &Operation,) -> Result<ObjectRef, Error> {
        shims::reanimation::expected_arrival(&self.0, state, catalog, entry, operation)
    }
    fn disp_reanimation_finish(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath, operation: &Operation, expected: ObjectRef, arrivals: &[np_rules_state_data::events::ZoneArrival],) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::reanimation::finish(&self.0, state, catalog, entry, path, operation, expected, arrivals).map(to_d_progress)
    }
    fn disp_reanimation_is_followup_return(&self, operation: &Operation) -> bool {
        shims::reanimation::is_followup_return(operation)
    }
    fn disp_reanimation_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, operation: &Operation,) -> Result<Vec<ZoneProposal>, Error> {
        shims::reanimation::proposals(&self.0, state, catalog, entry, operation)
    }
    fn disp_reanimation_riders_choose_returned_creature_counter(&self,  state: &State, entry: &StackEntry, arrivals: &[ZoneArrival],) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::reanimation_riders::choose_returned_creature_counter(&self.0, state, entry, arrivals).map(to_d_progress)
    }
    fn disp_reanimation_riders_finish(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, rider: ReanimateCreatureRider, arrivals: &[ZoneArrival],) -> Result<(), Error> {
        shims::reanimation_riders::finish(&self.0, state, catalog, entry, rider, arrivals)
    }
    fn disp_reanimation_riders_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, rider: ReanimateCreatureRider,) -> Result<Vec<ZoneProposal>, Error> {
        shims::reanimation_riders::proposals(&self.0, state, catalog, entry, rider)
    }
    fn disp_remove_from_combat_execute_ordered(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, subject: RemoveFromCombatSubject, untap_before: bool, untap_after: bool,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::remove_from_combat::execute_ordered(&self.0, state, catalog, entry, subject, untap_before, untap_after).map(to_d_permanents_progress)
    }
    fn disp_result_draws_execute(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, result: DrawResultSource,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::result_draws::execute(&self.0, state, catalog, entry, result).map(to_d_progress)
    }
    fn disp_return_random_gy_execute(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, count: RandomGraveyardCount, subject: RandomGraveyardSubject, subtype: Option<&str>, creature_to_battlefield: bool,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::return_random_gy::execute(&self.0, state, catalog, entry, count, subject, subtype, creature_to_battlefield).map(to_d_progress)
    }
    fn disp_reveal_colored_hand_revealcoloredhandchoice_prepare_or_resolve(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, color: Option<ManaColor>, followup: ColoredHandFollowup,) -> Result<Option<np_rules_state_data::effects::reveal_colored_hand::RevealColoredHandChoice>, Error> {
        shims::reveal_colored_hand::RevealColoredHandChoice::prepare_or_resolve(&crate::board_adapter(&self.0), state, catalog, entry, color, followup)
    }
    fn disp_reveal_colored_hand_execute_followup(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, actor: SeatId, followup: &ColoredHandFollowup, count: usize,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::reveal_colored_hand::execute_followup(&self.0, state, catalog, entry, actor, followup, count).map(to_d_progress)
    }
    fn disp_reveal_until_prefix_plan(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, damaged_player: bool,) -> Result<np_rules_effects_dispatch::host::PrefixPlan, Error> {
        shims::reveal_until::prefix_plan(&self.0, state, catalog, entry, damaged_player).map(to_d_prefix_plan)
    }
    fn disp_reveal_until_resolve_prefix(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &InstructionPath, damaged_player: bool, first: bool,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::reveal_until::resolve_prefix(&self.0, state, catalog, entry, path, damaged_player, first).map(to_d_progress)
    }
    fn disp_revealed_exile_proposals(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, targeted: bool,) -> Result<Vec<ZoneProposal>, Error> {
        shims::revealed_exile::proposals(&self.0, state, catalog, entry, targeted)
    }
    fn disp_scheduler_apnap_order(&self, state: &State) -> Vec<SeatId> {
        self.0.scheduler_apnap_order(state)
    }
    fn disp_scheduler_copy_stack_item_during_resolution(&self,  catalog: &Catalog, state: &mut State, parent: &StackEntry, original: StackId, targets: Option<Vec<Target>>,) -> Result<Option<StackId>, Error> {
        self.0.scheduler_copy_stack_item_during_resolution(catalog, state, parent, original, targets)
    }
    fn disp_scheduler_counter_opponents_stack_abilities(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<bool, Error> {
        self.0.scheduler_counter_opponents_stack_abilities(state, catalog, entry)
    }
    fn disp_scheduler_damage_replacement_slot(&self, choice: &ReplacementChoice) -> ChoiceSlot {
        self.0.scheduler_damage_replacement_slot(choice)
    }
    fn disp_scheduler_damage_source_choice_slot(&self, candidates: &[ObjectRef]) -> Result<ChoiceSlot, Error> {
        self.0.scheduler_damage_source_choice_slot(candidates)
    }
    fn disp_scheduler_destruction_replacement_slot(&self, choice: &DestructionChoice) -> ChoiceSlot {
        self.0.scheduler_destruction_replacement_slot(choice)
    }
    fn disp_scheduler_exile_stack_spells(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, operation: &Operation,) -> Result<bool, Error> {
        self.0.scheduler_exile_stack_spells(state, catalog, entry, operation)
    }
    fn disp_scheduler_move_spell_by_effect(&self,  catalog: &Catalog, state: &mut State, resolving: &StackEntry, target: StackId, destination: np_card_program::artifacts::instruction::MixedOwnerDestination,) -> Result<bool, Error> {
        self.0.scheduler_move_spell_by_effect(catalog, state, resolving, target, destination)
    }
    fn disp_scheduler_optional_effect_slot(&self) -> ChoiceSlot {
        self.0.scheduler_optional_effect_slot()
    }
    fn disp_scheduler_placement_granted_stack_program(&self,  catalog: &Catalog, state: &State, entry: &StackEntry,) -> Option<AbilityDefinition> {
        self.0.scheduler_granted_stack_program(catalog, state, entry)
    }
    fn disp_scheduler_return_spell_to_hand(&self,  catalog: &Catalog, state: &mut State, resolving: &StackEntry, target: StackId,) -> Result<bool, Error> {
        self.0.scheduler_return_spell_to_hand(catalog, state, resolving, target)
    }
    fn disp_scheduler_schedule_extra_turn(&self,  catalog: &Catalog, state: &mut State, entry: &StackEntry, path: &InstructionPath,) -> Result<bool, Error> {
        self.0.scheduler_schedule_extra_turn(catalog, state, entry, path)
    }
    fn disp_scheduler_schedule_turn_skip(&self,  catalog: &Catalog, state: &mut State, entry: &StackEntry, path: &InstructionPath,) -> Result<bool, Error> {
        self.0.scheduler_schedule_turn_skip(catalog, state, entry, path)
    }
    fn disp_scheduler_stack<'a>(&self, state: &'a State) -> &'a [StackEntry] {
        self.0.scheduler_stack(state)
    }
    fn disp_scheduler_turn<'a>(&self, state: &'a State) -> &'a TurnState {
        self.0.scheduler_turn(state)
    }
    fn disp_scheduler_zone_choice_slot(&self, choice: &ZoneChoice) -> Result<ChoiceSlot, Error> {
        self.0.scheduler_zone_choice_slot(choice)
    }
    fn disp_search_departed_name_begin(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, at: &InstructionPath,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::search_departed_name::begin(&self.0, state, catalog, entry, at).map(to_d_progress)
    }
    fn disp_search_named_begin(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, instruction_path: InstructionPath, name: String, optional: bool,) -> Result<np_rules_effects_dispatch::host::SearchNamedProgress, Error> {
        shims::search_named::begin(&self.0, state, catalog, entry, instruction_path, name, optional).map(to_d_search_named_progress)
    }
    fn disp_search_named_begin_target_library(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, instruction_path: InstructionPath, slot: u8, name: String, optional: bool,) -> Result<np_rules_effects_dispatch::host::SearchNamedProgress, Error> {
        shims::search_named::begin_target_library(&self.0, state, catalog, entry, instruction_path, slot, name, optional).map(to_d_search_named_progress)
    }
    fn disp_search_partition_begin(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: InstructionPath, partition: RevealedSearchPartition,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::search_partition::begin(&self.0, state, catalog, entry, path, partition).map(to_d_progress)
    }
    fn disp_seat_draw_offer_advance(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry, offer: &DrawOffer) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::seat_draw_offer::advance(&self.0, state, catalog, entry, offer).map(to_d_progress)
    }
    fn disp_seat_draw_offer_slot(&self, state: &State, catalog: &Catalog, entry: &StackEntry, seat: SeatId) -> Result<ChoiceSlot, Error> {
        shims::seat_draw_offer::slot(&self.0, state, catalog, entry, seat)
    }
    fn disp_selection_targets_modify_controller_then_untap(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, power: i32, toughness: i32, subtypes: Option<&[String]>,) -> Result<bool, Error> {
        shims::selection_targets::modify_controller_then_untap(&self.0, state, catalog, entry, power, toughness, subtypes)
    }
    fn disp_selection_targets_modify_target_bound_selection(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, selector: &TargetBoundSelection, modifier: &Modifier, untap: bool,) -> Result<bool, Error> {
        shims::selection_targets::modify_target_bound_selection(&self.0, state, catalog, entry, selector, modifier, untap)
    }
    fn disp_soulbond_soulbondrequest_prepare(&self,  state: &State, catalog: &Catalog, entry: &StackEntry,) -> Result<Option<np_rules_state_data::effects::soulbond::SoulbondRequest>, Error> {
        shims::soulbond::SoulbondRequest::prepare(&crate::board_adapter(&self.0), state, catalog, entry)
    }
    fn disp_spell_gift_deliver(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, token: &np_card_program::artifacts::CardId,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::spell_gift::deliver(&self.0, 
            state,
            catalog,
            entry,
            token,
            |state, catalog, entry, token, recipient| {
                shims::tokens::create_with_flags(&self.0, 
                    state, catalog, entry, token, recipient, 1, true, false, None, false,
                )
                .map(|created| !created.is_empty())
            },
        ).map(to_d_progress)
    }
    fn disp_spell_gift_skip_return(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, timing: DelayedScheduleTiming,) -> Result<bool, Error> {
        shims::spell_gift::skip_return(&self.0, state, catalog, entry, timing)
    }
    fn disp_spell_grants_publish(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: &np_card_program::artifacts::InstructionPath, benefits: &[CastBenefit],) -> Result<(), Error> {
        shims::spell_grants::publish(state, catalog, entry, path, benefits)
    }
    fn disp_spell_names_named_hand_cast_after_another(&self,  state: &State, entry: &StackEntry, name: &str,) -> Result<bool, Error> {
        shims::spell_names::named_hand_cast_after_another(state, entry, name)
    }
    fn disp_tap_state_execute(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, predicate: &ObjectPredicate, tapped: bool, exclude_source: bool, target_player: Option<u8>,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::tap_state::execute(&self.0, state, catalog, entry, predicate, tapped, exclude_source, target_player).map(to_d_permanents_progress)
    }
    fn disp_tap_state_execute_freeze_snapshot(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, scope: np_card_program::artifacts::instruction::UntapSnapshotScope,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::tap_state::execute_freeze_snapshot(&self.0, state, catalog, entry, scope).map(to_d_permanents_progress)
    }
    fn disp_tap_state_execute_tap_lands_and_empty_mana(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, target: u8,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::tap_state::execute_tap_lands_and_empty_mana(&self.0, state, catalog, entry, target).map(to_d_permanents_progress)
    }
    fn disp_tap_state_execute_untap_snapshot(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, predicate: &ObjectPredicate, target_player: Option<u8>, use_target_player_untap: bool,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::tap_state::execute_untap_snapshot(&self.0, state, catalog, entry, predicate, target_player, use_target_player_untap).map(to_d_permanents_progress)
    }
    fn disp_tap_state_tap_selection_while_source_remains_tapped(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, predicate: &ObjectPredicate,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::tap_state::tap_selection_while_source_remains_tapped(&self.0, state, catalog, entry, predicate).map(to_d_permanents_progress)
    }
    fn disp_tap_state_tap_target_for_mana_value(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::tap_state::tap_target_for_mana_value(&self.0, state, catalog, entry).map(to_d_permanents_progress)
    }
    fn disp_target_reveal_aura_slot(&self, choice: &AuraEntryChoice) -> ChoiceSlot {
        shims::target_reveal::aura_slot(choice)
    }
    fn disp_target_reveal_begin_controller_reveal(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, instruction: &LibraryInstruction,) -> Result<Option<np_rules_effects_dispatch::host::RevealedTop>, Error> {
        shims::target_reveal::begin_controller_reveal(&self.0, state, catalog, entry, instruction).map(|o| o.map(to_d_revealed_top))
    }
    fn disp_target_reveal_begin_defending_reveal(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<Option<np_rules_effects_dispatch::host::RevealedTop>, Error> {
        shims::target_reveal::begin_defending_reveal(&self.0, state, catalog, entry).map(|o| o.map(to_d_revealed_top))
    }
    fn disp_target_reveal_begin_top_reveal(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, authored: &InstructionPath, prior: &EffectResultReceipt,) -> Result<Option<np_rules_effects_dispatch::host::RevealedTop>, Error> {
        shims::target_reveal::begin_top_reveal(&self.0, state, catalog, entry, authored, prior).map(|o| o.map(to_d_revealed_top))
    }
    fn disp_target_reveal_commit_target_shuffle(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, authored: &InstructionPath, arrivals: &[ZoneArrival],) -> Result<EffectResultReceipt, Error> {
        shims::target_reveal::commit_target_shuffle(&self.0, state, catalog, entry, authored, arrivals)
    }
    fn disp_target_reveal_prepare_revealed_entry(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, revealed: np_rules_effects_dispatch::host::RevealedTop,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::target_reveal::prepare_revealed_entry(&self.0, state, catalog, entry, to_rt_revealed_top(revealed)).map(to_d_core_progress)
    }
    fn disp_target_reveal_reveal_creature_otherwise_may_bottom(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: InstructionPath,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::target_reveal::reveal_creature_otherwise_may_bottom(&self.0, state, catalog, entry, path).map(to_d_core_progress)
    }
    fn disp_target_reveal_reveal_land_tapped_or_draw(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::target_reveal::reveal_land_tapped_or_draw(&self.0, state, catalog, entry).map(to_d_core_progress)
    }
    fn disp_temporary_activation_definition<'a>(&self, catalog: &'a Catalog, id: &str) -> Option<&'a AbilityDefinition> {
        shims::temporary_activation::definition(catalog, id)
    }
    fn disp_temporary_activation_publish(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        let recipient = shims::bindings::legal_target_object(&self.0, state, catalog, entry, 0)?;
        shims::temporary_activation::publish(&self.0, state, catalog, entry, recipient).map(to_d_progress)
    }
    fn disp_tempt_begin_tempt_with_ring(&self,  ring_state: &mut RingState, state: &State, catalog: &Catalog, entry: &StackEntry,) -> Result<np_rules_effects_dispatch::host::TemptProgress, Error> {
        shims::tempt::begin_tempt_with_ring(&crate::flow_adapter(&self.0), ring_state, state, catalog, entry).map(to_d_tempt_progress)
    }
    fn disp_throne_start(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: InstructionPath,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::throne::start(&self.0, state, catalog, entry, path).map(to_d_progress)
    }
    fn disp_time_travel_timetravelchoice_prepare(&self, state: &State, entry: &StackEntry) -> Result<Option<np_rules_state_data::effects::time_travel::TimeTravelChoice>, Error> {
        shims::time_travel::TimeTravelChoice::prepare(&crate::board_adapter(&self.0), state, entry)
    }
    fn disp_time_travel_adjust_all(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, add: bool, amount: u16,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::time_travel::adjust_all(&self.0, state, catalog, entry, add, amount).map(to_d_permanents_progress)
    }
    fn disp_token_die_execute(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, token: &CardId, result: D20TokenResult,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::token_die::execute(&self.0, state, catalog, entry, token, result).map(to_d_permanents_progress)
    }
    fn disp_token_die_start_draw(&self, state:&mut State,catalog:&Catalog,entry:&StackEntry) -> Result<np_rules_effects_dispatch::types::EffectProgress,Error> {
        shims::token_die::start_draw(&self.0, state, catalog, entry).map(to_d_permanents_progress)
    }
    fn disp_tokens_amass(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, amount: &AmountExpr, subtype: &str, path: &np_card_program::artifacts::InstructionPath,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::tokens::amass(&self.0, state, catalog, entry, amount, subtype, path).map(to_d_permanents_progress)
    }
    fn disp_tokens_attacking_begin(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, operation: &Operation,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        np_rules_effects_permanents::tokens::attacking::begin(&crate::board_adapter(&self.0), state, catalog, entry, operation).map(to_d_permanents_progress)
    }
    fn disp_tokens_copy_committed_graveyard_exiles(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, arrivals: &[np_rules_state_data::events::ZoneArrival], copies: np_card_program::artifacts::instruction::GraveyardExileCopies,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::tokens::copy_committed_graveyard_exiles(&self.0, state, catalog, entry, arrivals, copies).map(to_d_permanents_progress)
    }
    fn disp_tokens_copy_departed_squad(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, count: u32,) -> Result<Vec<ObjectRef>, Error> {
        shims::tokens::copy_departed_squad(&self.0, state, catalog, entry, count)
    }
    fn disp_tokens_create(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, definition: &CardId, actor: SeatId, count: u32, attack_this_combat: bool,) -> Result<Vec<ObjectRef>, Error> {
        shims::tokens::create(&self.0, state, catalog, entry, definition, actor, count, attack_this_combat)
    }
    fn disp_tokens_create_attached_role(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, definition: &CardId, host: ObjectRef,) -> Result<bool, Error> {
        shims::tokens::create_attached_role(&self.0, state, catalog, entry, definition, host)
    }
    fn disp_tokens_create_by_source_counter_threshold(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, token: &CardId, counter: np_card_program::artifacts::CounterKind, minimum: u32,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::tokens::create_by_source_counter_threshold(&self.0, state, catalog, entry, token, counter, minimum).map(to_d_permanents_progress)
    }
    fn disp_tokens_create_controlled_token_copies(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, subjects: TokenCopyBatchSubjects,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::tokens::create_controlled_token_copies(&self.0, state, catalog, entry, subjects).map(to_d_permanents_progress)
    }
    fn disp_tokens_create_entry_x_cohort(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, body: &[Operation],) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::tokens::create_entry_x_cohort(&self.0, state, catalog, entry, body).map(to_d_permanents_progress)
    }
    fn disp_tokens_create_for_controllers(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, token: &CardId, controllers: Vec<SeatId>,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::tokens::create_for_controllers(&self.0, state, catalog, entry, token, controllers).map(to_d_permanents_progress)
    }
    fn disp_tokens_create_grouped_role(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, token: &CardId, group: u16,) -> Result<bool, Error> {
        shims::tokens::create_grouped_role(&self.0, state, catalog, entry, token, group)
    }
    fn disp_tokens_create_predefined_ability_tokens_with_flags(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, definition: &CardId, recipient: Option<&RecipientRef>, count: u32, tapped: bool, attacking: bool, cleanup: Option<TokenCleanup>,) -> Result<Vec<ObjectRef>, Error> {
        shims::tokens::create_predefined_ability_tokens_with_flags(&self.0, state, catalog, entry, definition, recipient, count, tapped, attacking, cleanup)
    }
    fn disp_tokens_create_then_attach(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, definition: &CardId,) -> Result<(), Error> {
        shims::tokens::create_then_attach(&self.0, state, catalog, entry, definition)
    }
    fn disp_tokens_create_token_cohort(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, body: &[Operation], count: u32,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::tokens::create_token_cohort(&self.0, state, catalog, entry, body, count).map(to_d_permanents_progress)
    }
    fn disp_tokens_create_token_copy_extended(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, source: ObjectRef, controller: SeatId, count: u32, tapped: bool, attacking: bool, cleanup: Option<TokenCleanup>, origin: CopySpecOrigin, copy_exception: Option<&TokenCopyException>, temporary_keywords: &[Keyword], keyword_duration: Option<TokenKeywordDuration>,) -> Result<Vec<ObjectRef>, Error> {
        shims::tokens::create_token_copy_extended(&self.0, state, catalog, entry, source, controller, count, tapped, attacking, cleanup, origin, copy_exception, temporary_keywords, keyword_duration)
    }
    fn disp_tokens_create_with_flags(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, definition: &CardId, actor: SeatId, count: u32, tapped: bool, attacking: bool, cleanup: Option<TokenCleanup>, attack_this_combat: bool,) -> Result<Vec<ObjectRef>, Error> {
        shims::tokens::create_with_flags(&self.0, state, catalog, entry, definition, actor, count, tapped, attacking, cleanup, attack_this_combat)
    }
    fn disp_tokens_create_with_flags_and_base_pt(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, definition: &CardId, actor: SeatId, count: u32, tapped: bool, attacking: bool, cleanup: Option<TokenCleanup>, attack_this_combat: bool, base_pt: Option<(i32, i32)>,) -> Result<Vec<ObjectRef>, Error> {
        shims::tokens::create_with_flags_and_base_pt(&self.0, state, catalog, entry, definition, actor, count, tapped, attacking, cleanup, attack_this_combat, base_pt)
    }
    fn disp_tokens_declared_attack_actor(&self,  state: &State, entry: &StackEntry,) -> Result<Option<SeatId>, Error> {
        np_rules_effects_permanents::tokens::declared_attack::actor(&crate::board_adapter(&self.0), state, entry)
    }
    fn disp_tokens_declared_attack_execute(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, token: &CardId, attacking: bool,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        np_rules_effects_permanents::tokens::declared_attack::execute(&crate::board_adapter(&self.0), state, catalog, entry, token, attacking).map(to_d_permanents_progress)
    }
    fn disp_tokens_encore_execute_encore_tokens(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::tokens::encore::execute_encore_tokens(&self.0, state, catalog, entry).map(to_d_permanents_progress)
    }
    fn disp_tokens_execute_choose_myriad_token_destinations(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::tokens::execute_choose_myriad_token_destinations(&self.0, state, catalog, entry).map(to_d_permanents_progress)
    }
    fn disp_tokens_investigate_sequential(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, clue_token: &CardId, count: &InvestigateCount,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::tokens::investigate_sequential(&self.0, state, catalog, entry, clue_token, count).map(to_d_permanents_progress)
    }
    fn disp_tokens_player_total_count(&self,  state: &State, actor: SeatId, measure: np_card_program::artifacts::instruction::TokenPlayerMeasure,) -> Result<u32, Error> {
        shims::tokens::player_total_count(&self.0, state, actor, measure)
    }
    fn disp_tokens_populate(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, operation: &np_card_program::artifacts::Operation, path: &InstructionPath,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::tokens::populate(&self.0, state, catalog, entry, operation, path).map(to_d_permanents_progress)
    }
    fn disp_tokens_token_base_stat(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, expression: &AmountExpr,) -> Result<i32, Error> {
        shims::tokens::token_base_stat(&self.0, state, catalog, entry, expression)
    }
    fn disp_tomb_begin(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, path: InstructionPath, room: TombChoiceRoom,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::tomb::begin(&self.0, state, catalog, entry, path, room).map(to_d_progress)
    }
    fn disp_turn_result_tap_target_player_announced_permanents(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<bool, Error> {
        shims::turn_result::tap_target_player_announced_permanents(&self.0, state, catalog, entry)
    }
    fn disp_venture_limits_can_venture(&self, state: &State, catalog: &Catalog, actor: SeatId) -> Result<bool, Error> {
        shims::venture_limits::can_venture(&self.0, state, catalog, actor)
    }
    fn disp_venture_wizard_start(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::venture_wizard::start(&self.0, state, catalog, entry).map(to_d_progress)
    }
    fn disp_zone_results_apply_movement_life_result(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, operation: &Operation, arrivals: &[ZoneArrival],) -> Result<bool, Error> {
        shims::zone_results::apply_movement_life_result(&self.0, state, catalog, entry, operation, arrivals)
    }
    fn disp_zone_results_clue_after_graveyard_exile(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, arrivals: &[ZoneArrival], token: &np_card_program::artifacts::CardId,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        np_rules_effects_zones::zone_results::graveyard_exile_results::clue_after_graveyard_exile(&crate::board_adapter(&self.0), state, catalog, entry, arrivals, token).map(|p| to_d_zones_progress(&self.0, p))
    }
    fn disp_zone_results_departure_demands(&self,  catalog: &Catalog, entry: &StackEntry, path: Option<&InstructionPath>,) -> Result<BTreeMap<ObjectRef, np_rules_effects_dispatch::host::DepartureDemand>, Error> {
        shims::zone_results::departure_demands(&self.0, catalog, entry, path)
            .map(|m| m.into_iter().map(|(k, d)| (k, DepartureDemand {
                effective: d.effective,
                offering_cost: d.offering_cost,
                damage: d.damage,
                attachments: d.attachments,
                attack_declaration: d.attack_declaration,
                quantities: d.quantities,
                counters: d.counters,
                modified: d.modified,
                attacking: d.attacking,
            })).collect())
    }
    fn disp_zone_results_drain_after_creature_exile(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, arrivals: &[ZoneArrival],) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::zone_results::drain_after_creature_exile(&self.0, state, catalog, entry, arrivals).map(|p| to_d_zones_progress(&self.0, p))
    }
    fn disp_zone_results_execute_recycle_graveyards_into_libraries(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, players: &RecipientRef, include_hand: bool, include_source: bool, nonland_only: bool, return_owned_commanders: bool, placement: np_card_program::artifacts::instruction::RecycleLibraryPlacement,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        shims::zone_results::execute_recycle_graveyards_into_libraries(&self.0, state, catalog, entry, players, include_hand, include_source, nonland_only, return_owned_commanders, placement).map(|p| to_d_zones_progress(&self.0, p))
    }
    fn disp_zone_results_exile_attacking_opponent_top(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, owner: SeatId,) -> Result<bool, Error> {
        shims::zone_results::exile_attacking_opponent_top(&self.0, state, catalog, entry, owner)
    }
    fn disp_zone_results_exile_controller_top_for_free_play(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<bool, Error> {
        shims::zone_results::exile_controller_top_for_free_play(&self.0, state, catalog, entry)
    }
    fn disp_zone_results_exile_opponent_prefix_through_next_own_turn(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, owner: SeatId,) -> Result<bool, Error> {
        shims::zone_results::exile_opponent_prefix_through_next_own_turn(&self.0, state, catalog, entry, owner)
    }
    fn disp_zone_results_exile_opponent_top_for_turn(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, owner: SeatId,) -> Result<bool, Error> {
        shims::zone_results::exile_opponent_top_for_turn(&self.0, state, catalog, entry, owner)
    }
    fn disp_zone_results_exile_opponents_top_while_exiled(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<bool, Error> {
        shims::zone_results::exile_opponents_top_while_exiled(&self.0, state, catalog, entry)
    }
    fn disp_zone_results_exile_top_and_permit(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, count: usize, graveyard_free: bool, duration: np_card_program::artifacts::library::ImpulseDuration,) -> Result<Vec<ObjectRef>, Error> {
        shims::zone_results::exile_top_and_permit(&self.0, state, catalog, entry, count, graveyard_free, duration)
    }
    fn disp_zone_results_exile_top_for_combat_impulse(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, mode: np_card_program::artifacts::library::CombatImpulse,) -> Result<bool, Error> {
        shims::zone_results::exile_top_for_combat_impulse(&self.0, state, catalog, entry, mode)
    }
    fn disp_zone_results_exile_top_grant_play_and_modify_source_power(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry,) -> Result<bool, Error> {
        shims::zone_results::exile_top_grant_play_and_modify_source_power(&self.0, state, catalog, entry)
    }
    fn disp_zone_results_gain_returned_toughness(&self,  state: &mut State, catalog: &Catalog, actor: SeatId, arrival: &np_rules_state_data::events::ZoneArrival,) -> Result<(), Error> {
        if arrival.destination != Zone::Battlefield {
            return Ok(());
        }
        let Some(toughness) = layers::current_characteristics(&self.0, state, catalog, arrival.object)?
            .and_then(|facts| facts.toughness)
            .and_then(|value| u32::try_from(value).ok().filter(|&amount| amount > 0))
        else {
            return Ok(());
        };
        events::apply_life_batch(&self.0, state, catalog, events::LifeBatch {
            losses: vec![],
            gain: events::LifeGainPlan::Fixed { seat: actor, amount: toughness },
            source: None,
            cause: Some(arrival.event),
        })?;
        Ok(())
    }
    fn disp_zone_results_life_after_graveyard_exile(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, arrivals: &[ZoneArrival], outcome: GraveyardExileLife,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        np_rules_effects_zones::zone_results::graveyard_exile_results::life_after_graveyard_exile(&crate::board_adapter(&self.0), state, catalog, entry, arrivals, outcome).map(|p| to_d_zones_progress(&self.0, p))
    }
    fn disp_zone_results_life_from_destroy_target_subtype(&self,  state: &mut State, catalog: &Catalog, entry: &StackEntry, subtype: &str,) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        np_rules_effects_zones::zone_results::life_from_destroy_target_subtype(&crate::board_adapter(&self.0), state, catalog, entry, subtype).map(|p| to_d_zones_progress(&self.0, p))
    }
    fn disp_zone_results_public_moves(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, selection: &np_card_program::artifacts::instruction::PublicZoneSelection,) -> Result<Vec<ZoneProposal>, Error> {
        np_rules_effects_zones::zone_results::public_moves(&crate::board_adapter(&self.0), state, catalog, entry, selection)
    }
    fn disp_zone_results_public_moves_enters_tapped(&self,  selection: &np_card_program::artifacts::instruction::PublicZoneSelection, proposals: &[ZoneProposal],) -> Vec<ObjectRef> {
        np_rules_effects_zones::zone_results::public_moves_enters_tapped(selection, proposals)
    }
    fn disp_zone_results_retained_player_moves(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, group: &np_card_program::artifacts::action_targets::TargetGroup, destination: Zone,) -> Result<Vec<ZoneProposal>, Error> {
        np_rules_effects_zones::zone_results::retained_player_moves(&crate::board_adapter(&self.0), state, catalog, entry, group, destination)
    }
    fn disp_zone_results_selected_graveyard_exiles(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, maximum: u16,) -> Result<Vec<ZoneProposal>, Error> {
        np_rules_effects_zones::zone_results::graveyard_exile_results::selected_graveyard_exiles(&crate::board_adapter(&self.0), state, catalog, entry, maximum)
    }
    fn disp_zone_results_validate_madness_cast_choice(&self,  state: &State, catalog: &Catalog, entry: &StackEntry, authored: &InstructionPath, exiled_object: ObjectRef, cast_instead: bool,) -> Result<Option<np_rules_state_data::events::MadnessRedirect>, Error> {
        shims::zone_results::validate_madness_cast_choice(&self.0, state, catalog, entry, authored, exiled_object, cast_instead)
    }
    fn disp_continuation_operation<'a>(&self, catalog: &'a Catalog, entry: &'a StackEntry, instruction_path: Option<&InstructionPath>, branch: Option<np_rules_state_data::effects::optional::OptionalBranch>) -> Result<&'a Operation, Error> {
        effects::continuation_operation(&self.0, catalog, entry, instruction_path, branch)
    }
    fn disp_validate_continuation_binding(&self, state: &State, catalog: &Catalog, entry: &StackEntry, effect: &EffectContinuation) -> Result<(), Error> {
        effects::validate_continuation_binding(&self.0, state, catalog, entry, effect)
    }
    fn disp_private_choice_expose_look(&self, request: &np_rules_state_data::effects::private_selection::PrivateChoice, state: &mut State, entry: &StackEntry) -> Result<(), Error> {
        request.expose_look(&crate::board_adapter(&self.0), state, entry)
    }
    fn disp_private_choice_needs_choice(&self, request: &np_rules_state_data::effects::private_selection::PrivateChoice, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<bool, Error> {
        request.needs_choice(&crate::board_adapter(&self.0), state, catalog, entry)
    }
    fn disp_private_choice_commit_prohibited_shuffle(&self, request: &np_rules_state_data::effects::private_selection::PrivateChoice, state: &mut State, catalog: &Catalog, entry: &StackEntry) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        request.commit_prohibited_shuffle(&crate::board_adapter(&self.0), state, catalog, entry).map(|p| to_d_private_progress(&self.0, p))
    }
    fn disp_private_choice_commit_empty_remainder(&self, request: &np_rules_state_data::effects::private_selection::PrivateChoice, state: &mut State, catalog: &Catalog, entry: &StackEntry) -> Result<np_rules_effects_dispatch::types::EffectProgress, Error> {
        request.clone().commit_empty_remainder(&crate::board_adapter(&self.0), state, catalog, entry).map(|p| to_d_private_progress(&self.0, p))
    }
    fn disp_hand_inspection_apply_side_effects(&self, state: &mut State, entry: &StackEntry, progress: &np_rules_effects_dispatch::host::HandInspectionProgress) -> Result<(), Error> {
        use shims::private_selection::hand_inspection::{HandDisclosure, HandKnowledgeEntry, PendingExilePlayGrant};
        let (disclosure, private_knowledge, exile_grant) = match progress {
            HandInspectionProgress::Complete { disclosure, private_knowledge, exile_grant, .. } => {
                (disclosure.as_ref(), private_knowledge.as_ref(), exile_grant.as_ref())
            }
            HandInspectionProgress::PendingRequest { disclosure, private_knowledge, .. }
            | HandInspectionProgress::PendingMove { disclosure, private_knowledge, .. } => {
                (disclosure.as_ref(), private_knowledge.as_ref(), None)
            }
        };
        if let Some(disc) = disclosure {
            let disc = disc.0.downcast_ref::<HandDisclosure>()
                .ok_or_else(|| types::invalid_state("invalid HandDisclosure handle"))?;
            let kind = match disc {
                HandDisclosure::HandRevealed { owner, contents } => {
                    np_rules_state_data::events::EventKind::HandRevealed { owner: *owner, contents: contents.clone() }
                }
                HandDisclosure::HandLooked { viewer, owner, count } => {
                    np_rules_state_data::events::EventKind::HandLooked { viewer: *viewer, owner: *owner, count: *count }
                }
            };
            events::publish_hand_disclosure(&self.0, state, None, kind)
                .map_err(|error| types::effect_error(entry, error))?;
        }
        if let Some(knowledge) = private_knowledge {
            let knowledge = knowledge.0.downcast_ref::<HandKnowledgeEntry>()
                .ok_or_else(|| types::invalid_state("invalid HandKnowledgeEntry handle"))?;
            let refs = knowledge.object_refs();
            state.record_hand_knowledge(knowledge.viewer, knowledge.owner, &refs)
                .map_err(|error| types::effect_error(entry, error))?;
        }
        if let Some(grant) = exile_grant {
            let grant = grant.0.downcast_ref::<PendingExilePlayGrant>()
                .ok_or_else(|| types::invalid_state("invalid PendingExilePlayGrant handle"))?;
            let price = PermittedPlayPrice::PrintedPlusGenericTax {
                generic: grant.additional_generic_tax,
            };
            events::publish_face_up_exile_with_duration(&self.0, 
                state,
                grant.grantee,
                std::slice::from_ref(&grant.arrival),
                grant.cause,
                price,
                PlayPermissionDuration::WhileExiled,
            ).map_err(|error| types::effect_error(entry, error))?;
        }
        Ok(())
    }
    fn disp_state_execute_monarch(&self, state: &mut State, catalog: &Catalog, designations: &mut np_rules_state_data::effects::designations::DesignationState, player: SeatId, entry: Option<&StackEntry>) -> Result<bool, Error> {
        np_rules_effects_rules::intrinsic::IntrinsicRule::AcquireMonarch { player }.execute_monarch(
            &crate::flow_adapter(&self.0),
            state,
            catalog,
            designations,
            entry,
        )
    }
    fn disp_optional_request_prepare_simple(&self, entry: &StackEntry, optional: &np_card_program::artifacts::recipient::OptionalControlled, actor: SeatId) -> Result<np_rules_state_data::effects::optional::OptionalRequest, Error> {
        <np_rules_state_data::effects::optional::OptionalRequest as np_rules_effects_core::optional::OptionalRequestExt>::prepare(entry, optional, actor)
    }
    fn disp_tempt_begin_with_ring_state(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry, ring_state: &mut RingState) -> Result<np_rules_effects_dispatch::host::TemptProgress, Error> {
        np_rules_effects_rules::tempt::begin_tempt_with_ring(&crate::flow_adapter(&self.0), ring_state, state, catalog, entry).map(to_d_tempt_progress)
    }
    fn disp_scheduler_schedule_end_cleanup(&self, state: &mut State, object: ObjectRef, controller: SeatId, due_turn: u64, kind: np_rules_state_data::scheduler::turn_agenda::DelayedCleanupKind, live: &[SeatId]) -> Result<(), StateError> {
        self.0.scheduler_end_cleanups_schedule(state, object, controller, due_turn, kind, live)
    }
    fn rules_execute_grant_cast_permission(&self, state: &mut State, catalog: &Catalog, entry: &StackEntry, grant: &CastPermissionGrant) -> Result<np_rules_effects_rules::EffectProgress, Error> { to_r_effect_progress(self.0.runtime_execute_grant_cast_permission(state, catalog, entry, grant)?) }
    fn lib_receipt_seal_effect_objects(
        &self,
        receipt: &NativeDecisionReceipt,
        state: &mut State,
        entry: &StackEntry,
        path: &InstructionPath,
        objects: &[ObjectRef],
    ) -> Result<(), Error> {
        self.0.scheduler_receipt_seal_effect_objects(receipt, state, entry, path, objects)
    }
    fn lib_reveal_until_decode_remainder_order(
        &self,
        slot: &str,
        selection: &Selection,
        cards: &[ObjectRef],
    ) -> Result<Vec<ObjectRef>, Error> {
        shims::reveal_until::decode_remainder_order(slot, selection, cards)
    }
    fn lib_reveal_until_resolve_prefix_damaged(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: &InstructionPath,
        damaged_player: bool,
        top: bool,
    ) -> Result<np_rules_effects_library::host::EffectProgress, Error> {
        shims::reveal_until::resolve_prefix(&self.0, state, catalog, entry, path, damaged_player, top)
            .map(to_l_effect_progress)
    }
    fn lib_reveal_until_prefix_plan_damaged(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        damaged_player: bool,
    ) -> Result<np_rules_effects_library::host::PrefixPlan, Error> {
        Ok(match shims::reveal_until::prefix_plan(&self.0, state, catalog, entry, damaged_player)? {
            shims::reveal_until::PrefixPlan::Order(seat, cards) => LPrefixPlan::Order(seat, cards),
            _ => LPrefixPlan::Other,
        })
    }
    fn lib_private_selection_matches_land_selector(
        &self,
        definition: &CardDefinition,
        selector: Option<&LandSelector>,
    ) -> bool {
        shims::private_selection::matches_land_selector(definition, selector.copied())
    }
    fn lib_amounts_contains_fraction_of_subject(&self, expr: &AmountExpr) -> bool {
        shims::amounts::contains_fraction_of_subject(expr)
    }
    fn lib_bindings_bound_target_group(
        &self,
        entry: &StackEntry,
        group: u16,
    ) -> Result<Vec<Target>, Error> {
        shims::bindings::bound_target_group(entry, group).map(|s| s.to_vec())
    }
    fn lib_bindings_bound_player_set(
        &self,
        state: &State,
        entry: &StackEntry,
        players: &RecipientRef,
    ) -> Result<Vec<SeatId>, Error> {
        shims::bindings::bound_player_set(&self.0, state, entry, players)
    }
    fn lib_bindings_bound_entry_controller(
        &self,
        state: &State,
        entry: &StackEntry,
    ) -> Result<(ObjectRef, SeatId), Error> {
        shims::bindings::bound_entry_controller(state, entry)
    }
    fn lib_library_mill(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: &InstructionPath,
        player: &np_card_program::artifacts::library::MillPlayer,
        count: u16,
    ) -> Result<np_rules_effects_library::host::EffectProgress, Error> {
        match shims::library::begin(&self.0, 
            state,
            catalog,
            entry,
            path.clone(),
            LibraryInstruction::Mill {
                count,
                player: *player,
            },
        )? {
            shims::library::LibraryProgress::Complete => {
                Ok(LEffectProgress::Complete(LInstructionOutcome::Applied))
            }
            shims::library::LibraryProgress::Pending(request) => {
                let continuation = np_rules_state_data::effects::EffectContinuation {
                    frame: entry.into(),
                    pending: np_rules_state_data::effects::PendingInstruction::Library {
                        request,
                    },
                    branch: None,
                    instruction_path: Some(path.clone()),
                    approved: None,
                };
                Ok(LEffectProgress::Pending(LEffectDecision {
                    actor: effects::continuation_actor(&continuation),
                    continuation,
                }))
            }
        }
    }
    fn lib_library_reveal_each_top_lose_mana_value_to_hand(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<bool, Error> {
        shims::library::reveal_each_top_lose_mana_value_to_hand(&self.0, state, catalog, entry)
            .map(|p| matches!(p, EffectProgress::Complete(InstructionOutcome::Applied)))
    }
    fn lib_library_mill_enchanted_player_by_graveyard_arrivals(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        _arrivals: &[ZoneArrival],
    ) -> Result<bool, Error> {
        shims::library::mill_enchanted_player_by_graveyard_arrivals(&self.0, state, catalog, entry)
            .map(|p| matches!(p, EffectProgress::Complete(InstructionOutcome::Applied)))
    }
    fn lib_library_move_cards_with_cause(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        cards: &[ObjectRef],
        destination: Zone,
        _position: Option<LibraryPosition>,
        cause: Option<EventId>,
    ) -> Result<Vec<ZoneArrival>, Error> {
        shims::library::move_library_cards_with_cause(&self.0, state, catalog, entry, cards, destination, cause)
    }
    fn lib_library_begin(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: &InstructionPath,
        instruction: &LibraryInstruction,
    ) -> Result<np_rules_effects_library::host::EffectProgress, Error> {
        match shims::library::begin(&self.0, state, catalog, entry, path.clone(), instruction.clone())? {
            shims::library::LibraryProgress::Complete => {
                Ok(LEffectProgress::Complete(LInstructionOutcome::Applied))
            }
            shims::library::LibraryProgress::Pending(request) => {
                let continuation = np_rules_state_data::effects::EffectContinuation {
                    frame: entry.into(),
                    pending: np_rules_state_data::effects::PendingInstruction::Library {
                        request,
                    },
                    branch: None,
                    instruction_path: Some(path.clone()),
                    approved: None,
                };
                Ok(LEffectProgress::Pending(LEffectDecision {
                    actor: effects::continuation_actor(&continuation),
                    continuation,
                }))
            }
        }
    }
    fn lib_discover_resume(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        request: DiscoverRequest,
        selection: &Selection,
    ) -> Result<np_rules_effects_library::host::EffectProgress, Error> {
        shims::discover::resume_discover(&crate::flow_adapter(&self.0), state, catalog, entry, request, selection)
    }
    fn lib_discover_execute_for_player(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: &InstructionPath,
        actor: SeatId,
        max_mana_value: u32,
    ) -> Result<np_rules_effects_library::host::EffectProgress, Error> {
        shims::discover::execute_discover_for_player(&crate::flow_adapter(&self.0), state, catalog, entry, actor, max_mana_value, path)
    }
    fn lib_venture_wizard_finish_draws(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<np_rules_effects_library::host::EffectProgress, Error> {
        shims::venture_wizard::finish_draws(&self.0, state, catalog, entry).map(to_l_effect_progress)
    }
    fn lib_venture_wizard_frame(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        shims::venture_wizard::frame(&self.0, state, catalog, entry).map(|_| ())
    }
    fn lib_venture_wizard_is_room(&self, catalog: &Catalog, entry: &StackEntry) -> bool {
        shims::venture_wizard::is_room(catalog, entry)
    }
    fn lib_token_die_draw_count(&self, state: &State, entry: &StackEntry) -> Result<u32, Error> {
        shims::token_die::draw_count(&self.0, state, entry)
    }
    fn lib_private_selection_hand_redraw_player(
        &self,
        state: &State,
        entry: &StackEntry,
        event_player: bool,
    ) -> Result<Option<SeatId>, Error> {
        shims::private_selection::hand_redraw_player(state, entry, event_player)
    }
    fn lib_creature_modifiers_toxic_target(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<bool, Error> {
        shims::creature_modifiers::toxic_target(&self.0, state, catalog, entry)
    }
    fn lib_linked_exile_copied_subtype_return(&self, catalog: &Catalog, entry: &StackEntry) -> bool {
        shims::linked_exile::copied_subtype_return(catalog, entry)
    }
    fn lib_linked_exile_committed_subtype_draw(
        &self,
        state: &State,
        entry: &StackEntry,
        subtypes: &[String],
    ) -> Result<bool, Error> {
        shims::linked_exile::committed_subtype_draw(&self.0, state, entry, subtypes)
    }
    fn lib_counter_placement_entered_creature_draw_committed(
        &self,
        state: &State,
        entry: &StackEntry,
    ) -> bool {
        shims::counter_placement::entered_creature_draw_committed(&self.0, state, entry)
    }
    fn lib_zone_results_departure_demands(
        &self,
        catalog: &Catalog,
        entry: &StackEntry,
        path: Option<&InstructionPath>,
    ) -> Result<BTreeMap<ObjectRef, np_rules_effects_library::host::DepartureDemand>, Error> {
        Ok(shims::zone_results::departure_demands(&self.0, catalog, entry, path)?
            .into_iter()
            .map(|(obj, d)| {
                (
                    obj,
                    LDepartureDemand {
                        effective: d.effective,
                        offering_cost: d.offering_cost,
                        damage: d.damage,
                        attachments: d.attachments,
                        attack_declaration: d.attack_declaration,
                        quantities: d.quantities,
                        counters: d.counters,
                        modified: d.modified,
                        attacking: d.attacking,
                    },
                )
            })
            .collect())
    }
    fn lib_modifiers_modify_all_matching_permanents_until_end_of_turn(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        predicate: &ObjectPredicate,
        modifier: &Modifier,
    ) -> Result<(), Error> {
        shims::modifiers::modify_all_matching_permanents_until_end_of_turn(&self.0, 
            state, catalog, entry, predicate, modifier,
        )
        .map(|_| ())
    }
    fn lib_tokens_create_one_definition_batch(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        token: &str,
        assigned: &[(SeatId, u32)],
    ) -> Result<bool, Error> {
        shims::tokens::create_one_definition_batch(&self.0, 
            state,
            catalog,
            entry,
            &token.to_owned(),
            assigned,
        )
    }
    fn lib_tokens_create_with_flags(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        token: &str,
        controller: SeatId,
        count: u32,
        tapped: bool,
        attacking: bool,
        exile_at_eoc: Option<bool>,
        sac_at_eoc: bool,
    ) -> Result<bool, Error> {
        let cleanup = match (exile_at_eoc, sac_at_eoc) {
            (Some(true), _) => Some(np_card_program::artifacts::instruction::TokenCleanup::ExileAtEndOfCombat),
            (_, true) => Some(np_card_program::artifacts::instruction::TokenCleanup::SacrificeAtEndOfCombat),
            _ => None,
        };
        shims::tokens::create_with_flags(&self.0, 
            state,
            catalog,
            entry,
            &token.to_owned(),
            controller,
            count,
            tapped,
            attacking,
            cleanup,
            attacking,
        )
        .map(|created| !created.is_empty())
    }
    fn lib_tokens_create(
        &self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        token: &str,
        controller: SeatId,
        count: u32,
        tapped: bool,
    ) -> Result<bool, Error> {
        shims::tokens::create(&self.0, 
            state,
            catalog,
            entry,
            &token.to_owned(),
            controller,
            count,
            tapped,
        )
        .map(|created| !created.is_empty())
    }
    fn lib_amounts_read_turn_history(
        &self,
        state: &State,
        seat: SeatId,
        metric: &TurnMetric,
    ) -> Result<Option<i64>, Error> {
        Ok(shims::amounts::read_turn_history(&self.0, state, seat, metric)?.map(i64::from))
    }
    fn lib_amounts_magnitude_with_source_counter_lki(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        expr: &AmountExpr,
    ) -> Result<u32, Error> {
        shims::amounts::magnitude_with_source_counter_lki(&self.0, state, catalog, entry, expr)
    }
    fn lib_amounts_magnitude_with_subject_value(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        expr: &AmountExpr,
        subject_value: i32,
    ) -> Result<u32, Error> {
        shims::amounts::magnitude_with_subject(&self.0, state, catalog, entry, expr, subject_value)
    }
    fn lib_amounts_magnitude(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        expr: &AmountExpr,
    ) -> Result<u32, Error> {
        shims::amounts::magnitude(&self.0, state, catalog, entry, expr)
    }
    fn lib_amounts_current_turn_events<'a>(&self, state: &'a State) -> Result<Vec<&'a Event>, Error> {
        shims::amounts::current_turn_events(&self.0, state)
    }
    fn lib_batch_damage_source_or(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        msg: &'static str,
    ) -> Result<DamageSource, Error> {
        shims::batch::damage_source_or(&self.0, state, catalog, entry, || types::invalid_state(msg))
    }
    fn lib_bindings_source_facts(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Option<DamageSource>, Error> {
        shims::bindings::source_facts(&self.0, state, catalog, entry)
    }
    fn lib_bindings_paid_announced_x(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<u32, Error> {
        shims::bindings::paid_announced_x(&self.0, state, catalog, entry)
    }
    fn lib_bindings_legal_player_target(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        slot: usize,
        requirement: TargetRequirement,
    ) -> Result<Option<SeatId>, Error> {
        shims::bindings::legal_player_target(&self.0, state, catalog, entry, slot, requirement)
    }
    fn lib_bindings_declared_player_target(
        &self,
        catalog: &Catalog,
        entry: &StackEntry,
        slot: usize,
        requirement: TargetRequirement,
    ) -> Result<SeatId, Error> {
        shims::bindings::declared_player_target(&self.0, catalog, entry, slot, requirement)
    }
    fn lib_bindings_current_bound_target(
        &self,
        state: &State,
        entry: &StackEntry,
        slot: usize,
    ) -> Result<Option<Target>, Error> {
        shims::bindings::current_bound_target(state, entry, slot)
    }
    fn lib_bindings_live_battlefield_source(
        &self,
        state: &State,
        entry: &StackEntry,
    ) -> Option<ObjectRef> {
        shims::bindings::live_battlefield_source(state, entry)
    }
    fn lib_bank_play_permissions(
        &self,
        state: &mut State,
        proof: &np_rules_effects_library::host::ExilePlayProof,
    ) -> Result<(), EventError> {
        let wrapped = np_rules_effects_dispatch::host::FaceUpExileProof(proof.0.clone(), Vec::new());
        self.0.events_bank_play_permissions(state, &wrapped).map_err(|_| EventError::Invalid("failed to bank play permissions"))
    }
    fn disp_state_bank_play_permissions(&self, state: &mut State, proof: &np_rules_effects_dispatch::host::FaceUpExileProof) -> Result<(), StateError> {
        self.0.events_bank_play_permissions(state, proof)
    }
    fn disp_pending_held_zone_choice<'a>(&self, pending: &'a PendingInstruction) -> Option<&'a ZoneChoice> {
        match pending {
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
    fn disp_pending_actor(&self, pending: &PendingInstruction) -> SeatId {
        match pending {
            PendingInstruction::Damage { continuation }
            | PendingInstruction::DamageThenReanimate { continuation, .. } => continuation.choice.actor,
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
            PendingInstruction::Connive { actor, .. }
            | PendingInstruction::FaceDownChoice { actor, .. }
            | PendingInstruction::ManifestDread { actor, .. }
            | PendingInstruction::AmassArmy { actor, .. }
            | PendingInstruction::BolsterTie { actor, .. }
            | PendingInstruction::PopulateChoice { actor, .. } => *actor,
            PendingInstruction::ChooseDamageSource { request } => request.actor,
            PendingInstruction::ChooseExiledForPlay { request } => request.actor(),
            PendingInstruction::DestroyAllReplacement { continuation, .. } => continuation.choice.actor,
            PendingInstruction::BoundedHandCast { request } => request.actor(),
            PendingInstruction::CastTargetedGraveyard { request } => request.actor(),
            PendingInstruction::DiscoverMove { request } => request.zone.choice().actor,
            PendingInstruction::Discover { request } => request.actor(),
            PendingInstruction::ReturnOwnCommanderToHand { request } => request.actor(),
            PendingInstruction::OwnedCommanderManaValue { request } => request.actor(),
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
            PendingInstruction::MadnessCast { .. }
            | PendingInstruction::WizardCast { .. }
            | PendingInstruction::EffectMana => panic!("frame-controller pending variant handled by EffectContinuationExt::actor"),
        }
    }
    fn disp_private_choice_requires_prohibited_shuffle(&self, request: &np_rules_state_data::effects::private_selection::PrivateChoice) -> bool {
        request.requires_prohibited_shuffle()
    }
    fn disp_counter_kind_choice_rule_for_operation(&self, operation: &np_card_program::artifacts::Operation) -> np_rules_state_data::effects::counter_kind_choice::Rule {
        np_rules_state_data::effects::counter_kind_choice::Rule::for_operation(operation)
    }
    fn lib_miracle_slot(&self, reveal: &MiracleReveal, state: &State, catalog: &Catalog, seat: SeatId) -> Result<ChoiceSlot, Error> { self.0.scheduler_miracle_slot(reveal, state, catalog, seat) }
    fn lib_miracle_respond(&self, reveal: &MiracleReveal, state: &mut State, catalog: &Catalog, actor: SeatId, selection: &Selection) -> Result<(), Error> { self.0.scheduler_miracle_respond(reveal, state, catalog, actor, selection) }
    fn disp_private_choice_has_nonempty_variable_window(&self, request: &np_rules_state_data::effects::private_selection::PrivateChoice) -> bool { request.has_nonempty_variable_window() }
    fn disp_pending_owned_path<'a>(&self, pending: &'a PendingInstruction) -> Option<&'a InstructionPath> { crate::types::PendingInstructionExt::owned_path(pending) }
    fn disp_pending_resolution_mana_request<'a>(&self, pending: &'a PendingInstruction) -> Option<&'a ResolutionManaRequest> { match pending { PendingInstruction::Echo { request } | PendingInstruction::CounterPayment { request } | PendingInstruction::CumulativeUpkeep { request } | PendingInstruction::Extort { request } => Some(request), PendingInstruction::Apnap { request } => request.mana_request(), PendingInstruction::OptionalMana { request } => Some(request.mana_request()), _ => None } }
    fn disp_continuation_optional_effect_body<'a>(&self, cont: &EffectContinuation, catalog: &'a Catalog, entry: &StackEntry) -> Option<&'a [Operation]> { effects::continuation_optional_effect_body(&self.0, cont, catalog, entry) }
    fn disp_continuation_child_cast_offers(&self, cont: &EffectContinuation, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<Vec<np_rules_state_data::wire::Offer>, Error> { effects::continuation_pending_child_cast_offers(&self.0, cont, state, catalog, entry) }
    fn disp_continuation_quote_child_cast(&self, cont: &EffectContinuation, state: &State, catalog: &Catalog, entry: &StackEntry, offer: &np_rules_state_data::wire::Offer, prefix: &Selection) -> Result<np_rules_effects_dispatch::host::PaymentQuote, Error> { effects::continuation_quote_pending_child_cast(&self.0, cont, state, catalog, entry, offer, prefix).map(|q| PaymentQuote(Arc::new(q))) }
    fn disp_continuation_miracle_reveal_source(&self, cont: &EffectContinuation) -> Option<ObjectRef> { effects::continuation_miracle_reveal_source(cont) }
    fn disp_continuation_choice_slots(&self, cont: &EffectContinuation, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<Vec<ChoiceSlot>, Error> { effects::continuation_choice_slots(&self.0, cont, state, catalog, entry) }
    fn disp_continuation_authorized_library_prompt<'a>(&self, cont: &'a EffectContinuation, state: &State, catalog: &Catalog, entry: &StackEntry, viewer: SeatId) -> Result<Option<np_rules_effects_dispatch::host::AuthorizedLibraryPrompt<'a>>, Error> { Ok(effects::continuation_authorized_library_prompt(&self.0, cont, state, catalog, entry, viewer)?.map(|p| AuthorizedLibraryPrompt { instruction: p.instruction, owner: p.owner, observed: p.observed })) }
    fn disp_continuation_authorized_private_prompt(&self, cont: &EffectContinuation, state: &State, catalog: &Catalog, entry: &StackEntry, viewer: SeatId) -> Result<Option<np_rules_effects_dispatch::host::AuthorizedPrivatePrompt>, Error> { Ok(effects::continuation_authorized_private_prompt(&self.0, cont, state, catalog, entry, viewer)?.map(|p| AuthorizedPrivatePrompt { owner: p.owner, ordered: p.ordered, observed: p.observed })) }
    fn disp_continuation_tomb_prompt(&self, cont: &EffectContinuation) -> Option<np_rules_effects_dispatch::host::TombPrompt> { effects::continuation_tomb_prompt(cont).map(|t| TombPrompt(Arc::new(t))) }
    fn disp_paid_cost_departure_for_source(&self, paid: &PaidCostReceipt) -> Option<np_rules_effects_dispatch::host::PaidSourceDeparture> { self.0.actions_paid_cost_departure_for_source(paid) }
    fn lib_bindings_target_context(&self, entry: &StackEntry) -> np_rules_effects_library::host::MatchContext { let ctx = shims::bindings::target_context(entry); np_rules_effects_library::host::MatchContext { controller: ctx.actor, source: ctx.source } }
    fn rules_active_source_abilities<'a>(&self, state: &'a State, catalog: &'a Catalog, object: ObjectRef) -> Result<Option<np_rules_effects_rules::host::ActiveAbilities<'a>>, Error> { self.0.layers_active_source_abilities(state, catalog, object) }
}
