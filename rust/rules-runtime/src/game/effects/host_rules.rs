//! Thin runtime binding wiring `np_rules_host_effects_flow::EffectsFlowAdapter`
//! as `RuntimeEffectsRulesHost`.

use np_rules_effects_rules::{
    EffectDecision as REffectDecision, EffectProgress as REffectProgress,
    InstructionOutcome as RInstructionOutcome,
};
use np_rules_host_effects_flow::EffectsFlowAdapter;
use np_rules_state_data::wire::Error;

use super::host_dispatch::RuntimeEffectsFlowCallbacks;
use super::{EffectDecision, EffectProgress, InstructionOutcome};

#[allow(non_upper_case_globals)]
pub(crate) const RuntimeEffectsRulesHost: EffectsFlowAdapter<RuntimeEffectsFlowCallbacks> =
    EffectsFlowAdapter(RuntimeEffectsFlowCallbacks);

pub(super) fn to_rt_effect_progress(p: REffectProgress) -> Result<EffectProgress, Error> {
    Ok(match p {
        REffectProgress::Complete(outcome) => EffectProgress::Complete(match outcome {
            RInstructionOutcome::ControllerLoses => InstructionOutcome::ControllerLoses,
            RInstructionOutcome::Applied => InstructionOutcome::Applied,
            RInstructionOutcome::Skipped => InstructionOutcome::Skipped,
            RInstructionOutcome::Exhausted => InstructionOutcome::Exhausted,
        }),
        REffectProgress::CompleteWithReceipt { outcome, receipt } => {
            EffectProgress::CompleteWithReceipt {
                outcome: match outcome {
                    RInstructionOutcome::ControllerLoses => InstructionOutcome::ControllerLoses,
                    RInstructionOutcome::Applied => InstructionOutcome::Applied,
                    RInstructionOutcome::Skipped => InstructionOutcome::Skipped,
                    RInstructionOutcome::Exhausted => InstructionOutcome::Exhausted,
                },
                receipt,
            }
        }
        REffectProgress::Pending(d) => EffectProgress::Pending(EffectDecision {
            actor: super::EffectContinuationExt::actor(&d.continuation),
            continuation: d.continuation,
        }),
    })
}

pub(super) fn to_r_effect_progress(p: EffectProgress) -> Result<REffectProgress, Error> {
    Ok(match p {
        EffectProgress::Complete(outcome) => REffectProgress::Complete(match outcome {
            InstructionOutcome::TargetLoses(_) => {
                return Err(super::invalid_state(
                    "rules effect host cannot represent TargetLoses outcome",
                ));
            }
            InstructionOutcome::ControllerLoses => RInstructionOutcome::ControllerLoses,
            InstructionOutcome::Applied => RInstructionOutcome::Applied,
            InstructionOutcome::Skipped => RInstructionOutcome::Skipped,
            InstructionOutcome::Exhausted => RInstructionOutcome::Exhausted,
        }),
        EffectProgress::CompleteWithReceipt { outcome, receipt } => {
            REffectProgress::CompleteWithReceipt {
                outcome: match outcome {
                    InstructionOutcome::TargetLoses(_) => {
                        return Err(super::invalid_state(
                            "rules effect host cannot represent TargetLoses outcome",
                        ));
                    }
                    InstructionOutcome::ControllerLoses => RInstructionOutcome::ControllerLoses,
                    InstructionOutcome::Applied => RInstructionOutcome::Applied,
                    InstructionOutcome::Skipped => RInstructionOutcome::Skipped,
                    InstructionOutcome::Exhausted => RInstructionOutcome::Exhausted,
                },
                receipt,
            }
        }
        EffectProgress::Pending(d) => REffectProgress::Pending(REffectDecision {
            actor: d.actor,
            continuation: d.continuation,
        }),
    })
}
