//! Thin runtime binding wiring `np_rules_host_effects_flow::EffectsFlowAdapter`
//! as `RuntimeEffectsLibraryHost`.

use np_rules_effects_library::host::{
    EffectDecision as LEffectDecision, EffectProgress as LEffectProgress,
    InstructionOutcome as LInstructionOutcome,
};
use np_rules_host_effects_flow::EffectsFlowAdapter;

use super::host_dispatch::RuntimeEffectsFlowCallbacks;
use super::{EffectDecision, EffectProgress, InstructionOutcome};

#[allow(non_upper_case_globals)]
pub(crate) const RuntimeEffectsLibraryHost: EffectsFlowAdapter<RuntimeEffectsFlowCallbacks> =
    EffectsFlowAdapter(RuntimeEffectsFlowCallbacks);

pub(super) fn to_l_effect_progress(p: EffectProgress) -> LEffectProgress {
    match p {
        EffectProgress::Complete(o) => LEffectProgress::Complete(to_l_outcome(o)),
        EffectProgress::CompleteWithReceipt { outcome, receipt } => {
            LEffectProgress::CompleteWithReceipt {
                outcome: to_l_outcome(outcome),
                receipt,
            }
        }
        EffectProgress::Pending(d) => LEffectProgress::Pending(LEffectDecision {
            actor: d.actor,
            continuation: d.continuation,
        }),
    }
}

pub(super) fn to_rt_effect_progress(p: LEffectProgress) -> EffectProgress {
    match p {
        LEffectProgress::Complete(o) => EffectProgress::Complete(to_rt_outcome(o)),
        LEffectProgress::CompleteWithReceipt { outcome, receipt } => {
            EffectProgress::CompleteWithReceipt {
                outcome: to_rt_outcome(outcome),
                receipt,
            }
        }
        LEffectProgress::Pending(d) => EffectProgress::Pending(EffectDecision {
            actor: super::EffectContinuationExt::actor(&d.continuation),
            continuation: d.continuation,
        }),
    }
}

fn to_l_outcome(o: InstructionOutcome) -> LInstructionOutcome {
    match o {
        InstructionOutcome::TargetLoses(s) => LInstructionOutcome::TargetLoses(s),
        InstructionOutcome::ControllerLoses => LInstructionOutcome::ControllerLoses,
        InstructionOutcome::Applied => LInstructionOutcome::Applied,
        InstructionOutcome::Skipped => LInstructionOutcome::Skipped,
        InstructionOutcome::Exhausted => LInstructionOutcome::Exhausted,
    }
}

fn to_rt_outcome(o: LInstructionOutcome) -> InstructionOutcome {
    match o {
        LInstructionOutcome::TargetLoses(s) => InstructionOutcome::TargetLoses(s),
        LInstructionOutcome::ControllerLoses => InstructionOutcome::ControllerLoses,
        LInstructionOutcome::Applied => InstructionOutcome::Applied,
        LInstructionOutcome::Skipped => InstructionOutcome::Skipped,
        LInstructionOutcome::Exhausted => InstructionOutcome::Exhausted,
    }
}
