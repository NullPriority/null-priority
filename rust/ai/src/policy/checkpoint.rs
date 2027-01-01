//! Private strategy memory. Match identity and persistence belong to the trusted host.

use std::{collections::BTreeSet, fmt};

use serde::{Deserialize, Serialize};

use super::{ActivationUse, MAX_OPTIONAL_ACTIVATIONS_PER_TURN, Policy, PolicyVersion, SeatId};

const CHECKPOINT_VERSION: u16 = 1;

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct ExpectedPolicy {
    pub seat: SeatId,
    pub preset: PolicyVersion,
    pub config_epoch: u64,
}

#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PolicyCheckpoint {
    version: u16,
    seat: SeatId,
    preset: PolicyVersion,
    config_epoch: u64,
    tie_state: u64,
    mulligans: u8,
    activation_turn: u64,
    activations: Vec<ActivationUse>,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum IncompatiblePolicy {
    Version,
    Seat,
    Preset,
    Configuration,
    FutureTurn,
    InvalidMemory,
}

impl fmt::Display for IncompatiblePolicy {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        formatter.write_str(match self {
            Self::Version => "unsupported policy checkpoint version",
            Self::Seat => "policy checkpoint belongs to another seat",
            Self::Preset => "policy checkpoint belongs to another preset",
            Self::Configuration => "policy checkpoint belongs to another configuration",
            Self::FutureTurn => "policy checkpoint contains a future turn",
            Self::InvalidMemory => "invalid bounded policy checkpoint memory",
        })
    }
}

impl std::error::Error for IncompatiblePolicy {}

impl Policy {
    /// The host commits this with the exact Game snapshot and configuration binding.
    pub fn checkpoint(&self, config_epoch: u64) -> PolicyCheckpoint {
        PolicyCheckpoint {
            version: CHECKPOINT_VERSION,
            seat: self.seat,
            preset: self.version,
            config_epoch,
            tie_state: self.tie_state,
            mulligans: self.mulligans,
            activation_turn: self.activation_turn,
            activations: self.activations.clone(),
        }
    }

    /// Invoke only after the trusted host verifies the companion's exact Game binding.
    pub fn restore(
        checkpoint: PolicyCheckpoint,
        expected: ExpectedPolicy,
        game_turn: u64,
    ) -> Result<Self, IncompatiblePolicy> {
        if checkpoint.version != CHECKPOINT_VERSION {
            return Err(IncompatiblePolicy::Version);
        }
        if checkpoint.seat != expected.seat {
            return Err(IncompatiblePolicy::Seat);
        }
        if checkpoint.preset != expected.preset {
            return Err(IncompatiblePolicy::Preset);
        }
        if checkpoint.config_epoch != expected.config_epoch {
            return Err(IncompatiblePolicy::Configuration);
        }
        if checkpoint.activation_turn > game_turn {
            return Err(IncompatiblePolicy::FutureTurn);
        }
        if !checkpoint.valid_memory() {
            return Err(IncompatiblePolicy::InvalidMemory);
        }
        Ok(Self {
            seat: checkpoint.seat,
            trace_enabled: false,
            last_trace: None,
            version: checkpoint.preset,
            tie_state: checkpoint.tie_state,
            mulligans: checkpoint.mulligans,
            activation_turn: checkpoint.activation_turn,
            activations: checkpoint.activations,
            decision_counts: checkpoint
                .preset
                .tracks_decision_counts()
                .then(|| Box::new(super::DecisionCounts::default())),
        })
    }
}

impl PolicyCheckpoint {
    fn valid_memory(&self) -> bool {
        if self.mulligans > 1 + u8::from(self.preset.uses_curve())
            || self.activations.len() > MAX_OPTIONAL_ACTIVATIONS_PER_TURN
            || (!self.activations.is_empty()
                && matches!(self.preset, PolicyVersion::V1 | PolicyVersion::V1_1))
        {
            return false;
        }
        // A used source can legitimately have left its zone after a paid activation.
        // Retain its equality key without querying the current game for that object.
        let uses: BTreeSet<_> = self
            .activations
            .iter()
            .map(|entry| (entry.source, entry.ability.as_str()))
            .collect();
        uses.len() == self.activations.len()
            && self
                .activations
                .iter()
                .all(|entry| !entry.ability.is_empty())
            && self
                .activations
                .iter()
                .filter(|entry| entry.produces_mana)
                .count()
                <= usize::from(self.preset == PolicyVersion::V2)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use _np_rules_native::game::state::{ObjectId, ObjectRef};

    const CONFIG: ExpectedPolicy = ExpectedPolicy {
        seat: SeatId(2),
        preset: PolicyVersion::V2,
        config_epoch: 31,
    };

    fn used_activation() -> ActivationUse {
        ActivationUse {
            source: ObjectRef {
                id: ObjectId(7),
                incarnation: 2,
            },
            ability: "fixture:ability".into(),
            produces_mana: true,
        }
    }

    #[test]
    fn paid_redraw_memory_is_limited_to_the_curve_preset() {
        for preset in [
            PolicyVersion::V13,
            PolicyVersion::V14,
            PolicyVersion::V15,
            PolicyVersion::V16,
            PolicyVersion::V17,
            PolicyVersion::V18,
            PolicyVersion::V19,
            PolicyVersion::V20,
            PolicyVersion::V21,
            PolicyVersion::V22,
        ] {
            let mut pilot = Policy::with_version(CONFIG.seat, 17, preset);
            for redraws in 0..=3 {
                pilot.mulligans = redraws;
                let checkpoint = pilot.checkpoint(CONFIG.config_epoch);
                let expected = ExpectedPolicy { preset, ..CONFIG };
                let restored = Policy::restore(checkpoint, expected, 0);
                assert_eq!(
                    restored.is_ok(),
                    redraws <= 1
                        || (matches!(
                            preset,
                            PolicyVersion::V15
                                | PolicyVersion::V16
                                | PolicyVersion::V17
                                | PolicyVersion::V18
                                | PolicyVersion::V19
                                | PolicyVersion::V20
                                | PolicyVersion::V21
                                | PolicyVersion::V22
                        ) && redraws == 2)
                );
            }
        }
    }

    #[test]
    fn strategy_checkpoint_preserves_same_turn_memory_and_seed_progress() {
        let mut policy = Policy::with_version(CONFIG.seat, 17, CONFIG.preset);
        policy.mulligans = 1;
        policy.tie_state = 99;
        policy.activation_turn = 3;
        policy.activations.push(used_activation());
        let before = serde_json::to_vec(&policy.checkpoint(CONFIG.config_epoch)).unwrap();
        let restored =
            Policy::restore(serde_json::from_slice(&before).unwrap(), CONFIG, 3).unwrap();
        let after = serde_json::to_vec(&restored.checkpoint(CONFIG.config_epoch)).unwrap();
        assert_eq!(before, after);
        assert_eq!(restored.activations[0].source, policy.activations[0].source);
    }

    #[test]
    fn refuses_mismatched_or_corrupt_private_memory() {
        let policy = Policy::with_version(CONFIG.seat, 17, CONFIG.preset);
        let mut unknown_version = policy.checkpoint(CONFIG.config_epoch);
        unknown_version.version += 1;
        assert!(matches!(
            Policy::restore(unknown_version, CONFIG, 3),
            Err(IncompatiblePolicy::Version)
        ));
        assert!(matches!(
            Policy::restore(
                policy.checkpoint(CONFIG.config_epoch),
                ExpectedPolicy {
                    seat: SeatId(1),
                    ..CONFIG
                },
                3,
            ),
            Err(IncompatiblePolicy::Seat)
        ));
        assert!(matches!(
            Policy::restore(policy.checkpoint(30), CONFIG, 3),
            Err(IncompatiblePolicy::Configuration)
        ));
        assert!(matches!(
            Policy::restore(
                policy.checkpoint(CONFIG.config_epoch),
                ExpectedPolicy {
                    preset: PolicyVersion::V1,
                    ..CONFIG
                },
                3,
            ),
            Err(IncompatiblePolicy::Preset)
        ));
        let mut future = policy.checkpoint(CONFIG.config_epoch);
        future.activation_turn = 4;
        assert!(matches!(
            Policy::restore(future, CONFIG, 3),
            Err(IncompatiblePolicy::FutureTurn)
        ));
        let mut duplicate = policy.checkpoint(CONFIG.config_epoch);
        duplicate.activations = vec![used_activation(), used_activation()];
        assert!(matches!(
            Policy::restore(duplicate, CONFIG, 3),
            Err(IncompatiblePolicy::InvalidMemory)
        ));
        let successor = ExpectedPolicy {
            preset: PolicyVersion::V3,
            ..CONFIG
        };
        let mut floated = Policy::with_version(successor.seat, 17, successor.preset)
            .checkpoint(successor.config_epoch);
        floated.activations = vec![used_activation()];
        assert!(matches!(
            Policy::restore(floated, successor, 3),
            Err(IncompatiblePolicy::InvalidMemory)
        ));
    }
}
