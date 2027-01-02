//! Shared effect progress types, extension traits, and cross-crate outcome converters.

#![allow(dead_code, clippy::all)]

use np_card_program::artifacts::instruction_path::InstructionPath;
use np_rules_effects_dispatch::types::{
    EffectDecision as DEffectDecision, EffectProgress as DEffectProgress,
    InstructionOutcome as DInstructionOutcome,
};
use np_rules_effects_library::host::{
    EffectDecision as LEffectDecision, EffectProgress as LEffectProgress,
    InstructionOutcome as LInstructionOutcome,
};
use np_rules_effects_rules::{
    EffectDecision as REffectDecision, EffectProgress as REffectProgress,
    InstructionOutcome as RInstructionOutcome,
};
use np_rules_host_effects_board::types::{
    EffectDecision as BEffectDecision, EffectProgress as BEffectProgress,
    InstructionOutcome as BInstructionOutcome,
};
use np_rules_state_data::effects::{
    ChooseDamageSourceRequest, EffectContinuation, InstructionFrame, PendingInstruction,
};
use np_rules_state_data::events::EventId;
use np_rules_state_data::scheduler::StackEntry;
use np_rules_state_data::state::SeatId;
use np_rules_state_data::wire::{Error, ErrorCode, ErrorContext};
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

pub use np_rules_effects_dispatch::cause;
pub use np_rules_effects_core::target_reveal::EffectResultReceipt;
pub use np_card_program::admission::invalid_artifact;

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

pub trait ChooseDamageSourceRequestExt: Sized {
    fn actor(&self) -> SeatId;
    fn path(&self) -> &InstructionPath;
}

impl ChooseDamageSourceRequestExt for ChooseDamageSourceRequest {
    fn actor(&self) -> SeatId {
        self.actor
    }
    fn path(&self) -> &InstructionPath {
        &self.path
    }
}

pub trait PendingInstructionExt: Sized {
    fn owned_path(&self) -> Option<&InstructionPath>;
}

impl PendingInstructionExt for PendingInstruction {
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
            Self::AmassArmy { path, .. }
            | Self::BolsterTie { path, .. }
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

pub trait InstructionFrameExt: Sized {
    fn matches_entry(&self, entry: &StackEntry) -> bool;
}

impl InstructionFrameExt for InstructionFrame {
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
            && self.declared_modes == np_rules_effects_dispatch::targets::declared_mode_roster(entry)
            && self.targets == entry.object.targets
            && self.occurrence == entry.trigger_occurrence
    }
}

pub fn invalid_state(error: impl std::fmt::Display) -> Error {
    Error::new(ErrorCode::InvalidState, error.to_string())
}

pub fn effect_error(entry: &StackEntry, error: impl Into<Error>) -> Error {
    error.into().with_context(ErrorContext {
        source: entry.object.source,
        ability: entry.object.program.ability.clone(),
        controller: Some(entry.object.controller),
        ..ErrorContext::default()
    })
}

pub fn completed(applied: bool) -> EffectProgress {
    EffectProgress::Complete(if applied {
        InstructionOutcome::Applied
    } else {
        InstructionOutcome::Skipped
    })
}

pub fn pending_effect(entry: &StackEntry, pending: PendingInstruction) -> EffectProgress {
    let continuation = EffectContinuation {
        frame: entry.into(),
        pending,
        branch: None,
        instruction_path: None,
        approved: None,
    };
    let actor = crate::effects::continuation_actor(&continuation);
    EffectProgress::Pending(EffectDecision {
        actor,
        continuation,
    })
}

pub fn match_context(entry: &StackEntry) -> np_rules_layers::MatchContext {
    np_rules_layers::MatchContext {
        controller: entry.object.controller,
        source: entry.object.source,
    }
}

pub(crate) fn cause_opt(entry: &StackEntry) -> Option<EventId> {
    cause(entry)
}

pub fn d_to_rt_outcome(o: DInstructionOutcome) -> InstructionOutcome {
    match o {
        DInstructionOutcome::TargetLoses(s) => InstructionOutcome::TargetLoses(s),
        DInstructionOutcome::ControllerLoses => InstructionOutcome::ControllerLoses,
        DInstructionOutcome::Applied => InstructionOutcome::Applied,
        DInstructionOutcome::Skipped => InstructionOutcome::Skipped,
        DInstructionOutcome::Exhausted => InstructionOutcome::Exhausted,
    }
}

pub fn d_to_rt_progress(p: DEffectProgress) -> EffectProgress {
    match p {
        DEffectProgress::Complete(o) => EffectProgress::Complete(d_to_rt_outcome(o)),
        DEffectProgress::CompleteWithReceipt { outcome, receipt } => {
            EffectProgress::CompleteWithReceipt {
                outcome: d_to_rt_outcome(outcome),
                receipt,
            }
        }
        DEffectProgress::Pending(d) => EffectProgress::Pending(EffectDecision {
            actor: crate::effects::continuation_actor(&d.continuation),
            continuation: d.continuation,
        }),
    }
}

pub fn to_d_outcome(o: InstructionOutcome) -> DInstructionOutcome {
    match o {
        InstructionOutcome::TargetLoses(s) => DInstructionOutcome::TargetLoses(s),
        InstructionOutcome::ControllerLoses => DInstructionOutcome::ControllerLoses,
        InstructionOutcome::Applied => DInstructionOutcome::Applied,
        InstructionOutcome::Skipped => DInstructionOutcome::Skipped,
        InstructionOutcome::Exhausted => DInstructionOutcome::Exhausted,
    }
}

pub fn to_d_progress(p: EffectProgress) -> DEffectProgress {
    match p {
        EffectProgress::Complete(o) => DEffectProgress::Complete(to_d_outcome(o)),
        EffectProgress::CompleteWithReceipt { outcome, receipt } => {
            DEffectProgress::CompleteWithReceipt {
                outcome: to_d_outcome(outcome),
                receipt,
            }
        }
        EffectProgress::Pending(d) => DEffectProgress::Pending(DEffectDecision {
            actor: d.actor,
            continuation: d.continuation,
        }),
    }
}

pub fn from_board_progress(p: BEffectProgress) -> EffectProgress {
    let map_o = |o: BInstructionOutcome| match o {
        BInstructionOutcome::TargetLoses(s) => InstructionOutcome::TargetLoses(s),
        BInstructionOutcome::ControllerLoses => InstructionOutcome::ControllerLoses,
        BInstructionOutcome::Applied => InstructionOutcome::Applied,
        BInstructionOutcome::Skipped => InstructionOutcome::Skipped,
        BInstructionOutcome::Exhausted => InstructionOutcome::Exhausted,
    };
    match p {
        BEffectProgress::Complete(o) => EffectProgress::Complete(map_o(o)),
        BEffectProgress::CompleteWithReceipt { outcome, receipt } => {
            EffectProgress::CompleteWithReceipt {
                outcome: map_o(outcome),
                receipt,
            }
        }
        BEffectProgress::Pending(d) => EffectProgress::Pending(EffectDecision {
            actor: d.actor,
            continuation: d.continuation,
        }),
    }
}

pub fn to_board_progress(p: EffectProgress) -> BEffectProgress {
    let map_o = |o: InstructionOutcome| match o {
        InstructionOutcome::TargetLoses(s) => BInstructionOutcome::TargetLoses(s),
        InstructionOutcome::ControllerLoses => BInstructionOutcome::ControllerLoses,
        InstructionOutcome::Applied => BInstructionOutcome::Applied,
        InstructionOutcome::Skipped => BInstructionOutcome::Skipped,
        InstructionOutcome::Exhausted => BInstructionOutcome::Exhausted,
    };
    match p {
        EffectProgress::Complete(o) => BEffectProgress::Complete(map_o(o)),
        EffectProgress::CompleteWithReceipt { outcome, receipt } => {
            BEffectProgress::CompleteWithReceipt {
                outcome: map_o(outcome),
                receipt,
            }
        }
        EffectProgress::Pending(d) => BEffectProgress::Pending(BEffectDecision {
            actor: d.actor,
            continuation: d.continuation,
        }),
    }
}

pub fn core_to_rt_progress(p: np_rules_effects_core::EffectProgress) -> EffectProgress {
    let map_o = |o: np_rules_effects_core::InstructionOutcome| match o {
        np_rules_effects_core::InstructionOutcome::ControllerLoses => {
            InstructionOutcome::ControllerLoses
        }
        np_rules_effects_core::InstructionOutcome::Applied => InstructionOutcome::Applied,
        np_rules_effects_core::InstructionOutcome::Skipped => InstructionOutcome::Skipped,
        np_rules_effects_core::InstructionOutcome::Exhausted => InstructionOutcome::Exhausted,
    };
    match p {
        np_rules_effects_core::EffectProgress::Complete(o) => EffectProgress::Complete(map_o(o)),
        np_rules_effects_core::EffectProgress::CompleteWithReceipt { outcome, receipt } => {
            EffectProgress::CompleteWithReceipt {
                outcome: map_o(outcome),
                receipt,
            }
        }
        np_rules_effects_core::EffectProgress::Pending(d) => EffectProgress::Pending(EffectDecision {
            actor: crate::effects::continuation_actor(&d.continuation),
            continuation: d.continuation,
        }),
    }
}

pub fn to_core_outcome(
    o: InstructionOutcome,
) -> Result<np_rules_effects_core::InstructionOutcome, Error> {
    Ok(match o {
        InstructionOutcome::TargetLoses(_) => {
            return Err(invalid_state(
                "core effect host cannot represent TargetLoses outcome",
            ));
        }
        InstructionOutcome::ControllerLoses => {
            np_rules_effects_core::InstructionOutcome::ControllerLoses
        }
        InstructionOutcome::Applied => np_rules_effects_core::InstructionOutcome::Applied,
        InstructionOutcome::Skipped => np_rules_effects_core::InstructionOutcome::Skipped,
        InstructionOutcome::Exhausted => np_rules_effects_core::InstructionOutcome::Exhausted,
    })
}

pub fn perm_to_rt_progress(p: np_rules_effects_permanents::EffectProgress) -> EffectProgress {
    let map_o = |o: np_rules_effects_permanents::InstructionOutcome| match o {
        np_rules_effects_permanents::InstructionOutcome::TargetLoses(s) => {
            InstructionOutcome::TargetLoses(s)
        }
        np_rules_effects_permanents::InstructionOutcome::ControllerLoses => {
            InstructionOutcome::ControllerLoses
        }
        np_rules_effects_permanents::InstructionOutcome::Applied => InstructionOutcome::Applied,
        np_rules_effects_permanents::InstructionOutcome::Skipped => InstructionOutcome::Skipped,
        np_rules_effects_permanents::InstructionOutcome::Exhausted => InstructionOutcome::Exhausted,
    };
    match p {
        np_rules_effects_permanents::EffectProgress::Complete(o) => {
            EffectProgress::Complete(map_o(o))
        }
        np_rules_effects_permanents::EffectProgress::CompleteWithReceipt { outcome, receipt } => {
            EffectProgress::CompleteWithReceipt {
                outcome: map_o(outcome),
                receipt,
            }
        }
        np_rules_effects_permanents::EffectProgress::Pending(d) => {
            EffectProgress::Pending(EffectDecision {
                actor: crate::effects::continuation_actor(&d.continuation),
                continuation: d.continuation,
            })
        }
    }
}

pub fn priv_to_rt_progress<C: crate::EffectsRuntimeCallbacks>(
    cb: &C,
    p: np_rules_effects_private::host::EffectProgress,
) -> EffectProgress {
    from_board_progress(np_rules_host_effects_board::host_private::to_rt_effect_progress(
        p,
        &cb.board_callbacks(),
    ))
}

pub fn zones_to_rt_progress<C: crate::EffectsRuntimeCallbacks>(
    cb: &C,
    p: np_rules_effects_zones::compat::EffectProgress,
) -> EffectProgress {
    from_board_progress(np_rules_host_effects_board::host_zones::to_rt_effect_progress(
        p,
        &cb.board_callbacks(),
    ))
}

pub fn to_l_effect_progress(p: EffectProgress) -> LEffectProgress {
    let map_o = |o: InstructionOutcome| match o {
        InstructionOutcome::TargetLoses(s) => LInstructionOutcome::TargetLoses(s),
        InstructionOutcome::ControllerLoses => LInstructionOutcome::ControllerLoses,
        InstructionOutcome::Applied => LInstructionOutcome::Applied,
        InstructionOutcome::Skipped => LInstructionOutcome::Skipped,
        InstructionOutcome::Exhausted => LInstructionOutcome::Exhausted,
    };
    match p {
        EffectProgress::Complete(o) => LEffectProgress::Complete(map_o(o)),
        EffectProgress::CompleteWithReceipt { outcome, receipt } => {
            LEffectProgress::CompleteWithReceipt {
                outcome: map_o(outcome),
                receipt,
            }
        }
        EffectProgress::Pending(d) => LEffectProgress::Pending(LEffectDecision {
            actor: d.actor,
            continuation: d.continuation,
        }),
    }
}

pub fn l_to_rt_effect_progress(p: LEffectProgress) -> EffectProgress {
    let map_o = |o: LInstructionOutcome| match o {
        LInstructionOutcome::TargetLoses(s) => InstructionOutcome::TargetLoses(s),
        LInstructionOutcome::ControllerLoses => InstructionOutcome::ControllerLoses,
        LInstructionOutcome::Applied => InstructionOutcome::Applied,
        LInstructionOutcome::Skipped => InstructionOutcome::Skipped,
        LInstructionOutcome::Exhausted => InstructionOutcome::Exhausted,
    };
    match p {
        LEffectProgress::Complete(o) => EffectProgress::Complete(map_o(o)),
        LEffectProgress::CompleteWithReceipt { outcome, receipt } => {
            EffectProgress::CompleteWithReceipt {
                outcome: map_o(outcome),
                receipt,
            }
        }
        LEffectProgress::Pending(d) => EffectProgress::Pending(EffectDecision {
            actor: crate::effects::continuation_actor(&d.continuation),
            continuation: d.continuation,
        }),
    }
}

pub fn to_r_effect_progress(p: EffectProgress) -> Result<REffectProgress, Error> {
    let map_o = |o: InstructionOutcome| -> Result<RInstructionOutcome, Error> {
        Ok(match o {
            InstructionOutcome::TargetLoses(_) => {
                return Err(invalid_state(
                    "rules effect host cannot represent TargetLoses outcome",
                ));
            }
            InstructionOutcome::ControllerLoses => RInstructionOutcome::ControllerLoses,
            InstructionOutcome::Applied => RInstructionOutcome::Applied,
            InstructionOutcome::Skipped => RInstructionOutcome::Skipped,
            InstructionOutcome::Exhausted => RInstructionOutcome::Exhausted,
        })
    };
    Ok(match p {
        EffectProgress::Complete(o) => REffectProgress::Complete(map_o(o)?),
        EffectProgress::CompleteWithReceipt { outcome, receipt } => {
            REffectProgress::CompleteWithReceipt {
                outcome: map_o(outcome)?,
                receipt,
            }
        }
        EffectProgress::Pending(d) => REffectProgress::Pending(REffectDecision {
            actor: d.actor,
            continuation: d.continuation,
        }),
    })
}

pub fn r_to_rt_effect_progress(p: REffectProgress) -> Result<EffectProgress, Error> {
    let map_o = |o: RInstructionOutcome| match o {
        RInstructionOutcome::ControllerLoses => InstructionOutcome::ControllerLoses,
        RInstructionOutcome::Applied => InstructionOutcome::Applied,
        RInstructionOutcome::Skipped => InstructionOutcome::Skipped,
        RInstructionOutcome::Exhausted => InstructionOutcome::Exhausted,
    };
    Ok(match p {
        REffectProgress::Complete(o) => EffectProgress::Complete(map_o(o)),
        REffectProgress::CompleteWithReceipt { outcome, receipt } => {
            EffectProgress::CompleteWithReceipt {
                outcome: map_o(outcome),
                receipt,
            }
        }
        REffectProgress::Pending(d) => EffectProgress::Pending(EffectDecision {
            actor: crate::effects::continuation_actor(&d.continuation),
            continuation: d.continuation,
        }),
    })
}

pub(crate) fn to_d_core_progress(p: np_rules_effects_core::EffectProgress) -> DEffectProgress {
    to_d_progress(core_to_rt_progress(p))
}

pub(crate) fn to_d_rules_progress(p: REffectProgress) -> DEffectProgress {
    let map_o = |o: RInstructionOutcome| match o {
        RInstructionOutcome::ControllerLoses => DInstructionOutcome::ControllerLoses,
        RInstructionOutcome::Applied => DInstructionOutcome::Applied,
        RInstructionOutcome::Skipped => DInstructionOutcome::Skipped,
        RInstructionOutcome::Exhausted => DInstructionOutcome::Exhausted,
    };
    match p {
        REffectProgress::Complete(o) => DEffectProgress::Complete(map_o(o)),
        REffectProgress::CompleteWithReceipt { outcome, receipt } => {
            DEffectProgress::CompleteWithReceipt {
                outcome: map_o(outcome),
                receipt,
            }
        }
        REffectProgress::Pending(d) => DEffectProgress::Pending(DEffectDecision {
            actor: crate::effects::continuation_actor(&d.continuation),
            continuation: d.continuation,
        }),
    }
}

pub(crate) fn to_d_library_progress_ep(p: LEffectProgress) -> DEffectProgress {
    to_d_progress(l_to_rt_effect_progress(p))
}

pub(crate) fn to_d_permanents_progress(
    p: np_rules_effects_permanents::EffectProgress,
) -> DEffectProgress {
    to_d_progress(perm_to_rt_progress(p))
}

pub(crate) fn to_d_private_progress<C: crate::EffectsRuntimeCallbacks>(
    cb: &C,
    p: np_rules_effects_private::host::EffectProgress,
) -> DEffectProgress {
    to_d_progress(priv_to_rt_progress(cb, p))
}

pub(crate) fn to_d_zones_progress<C: crate::EffectsRuntimeCallbacks>(
    cb: &C,
    p: np_rules_effects_zones::compat::EffectProgress,
) -> DEffectProgress {
    to_d_progress(zones_to_rt_progress(cb, p))
}
