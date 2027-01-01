//! Static turn-step and extra-turn skip rules (CR 614.1, CR 614.10a).
//!
//! Covers:
//! - `participation.turn-step.skip.v1`:
//!   - Wild Wasteland, Symbiotic Deployment, Infernal Sovereign, Dragon Appeasement
//!     (`source_controller`, `draw`, `requires_empty_hand = false`)
//!   - Eon Hub (`all_players`, `upkeep`, `requires_empty_hand = false`)
//!   - Stasis (`all_players`, `untap`, `requires_empty_hand = false`)
//!   - Gibbering Descent (`source_controller`, `upkeep`, `requires_empty_hand = true`)
//! - `participation.turn-step.opponent-extra-skip.v1`:
//!   - Stranglehold (`source_opponents`, `extra_turn`, `requires_empty_hand = false`)

use serde::{Deserialize, Serialize};

use np_game_types::identity::SeatId;

/// Current schema version for serialized [`TurnStepSkipRule`] descriptors.
pub const TURN_STEP_SKIP_RULE_SCHEMA_VERSION: u8 = 1;

/// Turn step or extra-turn boundary skipped by a static [`TurnStepSkipRule`].
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum TurnStepSkipTarget {
    Untap,
    Upkeep,
    Draw,
    ExtraTurn,
}

/// Which player(s) a static [`TurnStepSkipRule`] applies to.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum TurnStepSkipScope {
    SourceController,
    AllPlayers,
    SourceOpponents,
}

/// Serialized static rule skipping a turn step or opponent extra turn while
/// its source permanent is active on the battlefield.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TurnStepSkipRule {
    pub schema_version: u8,
    pub step: TurnStepSkipTarget,
    pub scope: TurnStepSkipScope,
    #[serde(default)]
    pub requires_empty_hand: bool,
}

impl TurnStepSkipRule {
    pub const fn new(
        step: TurnStepSkipTarget,
        scope: TurnStepSkipScope,
        requires_empty_hand: bool,
    ) -> Self {
        Self {
            schema_version: TURN_STEP_SKIP_RULE_SCHEMA_VERSION,
            step,
            scope,
            requires_empty_hand,
        }
    }

    pub const fn handler_id(&self) -> &'static str {
        match self.step {
            TurnStepSkipTarget::ExtraTurn => "participation.turn-step.opponent-extra-skip.v1",
            TurnStepSkipTarget::Untap
            | TurnStepSkipTarget::Upkeep
            | TurnStepSkipTarget::Draw => "participation.turn-step.skip.v1",
        }
    }

    pub fn applies_to(
        &self,
        subject: SeatId,
        source_controller: SeatId,
        subject_is_opponent: bool,
        subject_hand_empty: bool,
    ) -> bool {
        if self.requires_empty_hand && !subject_hand_empty {
            return false;
        }
        match self.scope {
            TurnStepSkipScope::SourceController => subject == source_controller,
            TurnStepSkipScope::AllPlayers => true,
            TurnStepSkipScope::SourceOpponents => subject_is_opponent,
        }
    }

    pub fn validate(&self) -> Result<(), &'static str> {
        if self.schema_version != TURN_STEP_SKIP_RULE_SCHEMA_VERSION {
            return Err("turn step skip rule requires schema_version 1");
        }
        match self.step {
            TurnStepSkipTarget::ExtraTurn => {
                if self.scope != TurnStepSkipScope::SourceOpponents {
                    return Err("extra_turn skip rule requires scope source_opponents");
                }
                if self.requires_empty_hand {
                    return Err("extra_turn skip rule cannot require empty hand");
                }
            }
            TurnStepSkipTarget::Untap
            | TurnStepSkipTarget::Upkeep
            | TurnStepSkipTarget::Draw => {
                if self.scope == TurnStepSkipScope::SourceOpponents {
                    return Err("step skip rule does not support scope source_opponents");
                }
            }
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn validates_all_supported_rule_shapes() {
        let cases = [
            // Wild Wasteland / Symbiotic Deployment / Infernal Sovereign / Dragon Appeasement
            TurnStepSkipRule::new(
                TurnStepSkipTarget::Draw,
                TurnStepSkipScope::SourceController,
                false,
            ),
            // Eon Hub
            TurnStepSkipRule::new(
                TurnStepSkipTarget::Upkeep,
                TurnStepSkipScope::AllPlayers,
                false,
            ),
            // Stasis
            TurnStepSkipRule::new(
                TurnStepSkipTarget::Untap,
                TurnStepSkipScope::AllPlayers,
                false,
            ),
            // Gibbering Descent
            TurnStepSkipRule::new(
                TurnStepSkipTarget::Upkeep,
                TurnStepSkipScope::SourceController,
                true,
            ),
            // Stranglehold
            TurnStepSkipRule::new(
                TurnStepSkipTarget::ExtraTurn,
                TurnStepSkipScope::SourceOpponents,
                false,
            ),
        ];
        for rule in cases {
            assert!(rule.validate().is_ok());
            let json = serde_json::to_value(rule).expect("serialize");
            assert_eq!(
                serde_json::from_value::<TurnStepSkipRule>(json).expect("deserialize"),
                rule
            );
        }
    }

    #[test]
    fn rejects_invalid_rule_combinations() {
        let mut bad_ver = TurnStepSkipRule::new(
            TurnStepSkipTarget::Draw,
            TurnStepSkipScope::SourceController,
            false,
        );
        bad_ver.schema_version = 2;
        assert!(bad_ver.validate().is_err());

        assert!(
            TurnStepSkipRule::new(
                TurnStepSkipTarget::ExtraTurn,
                TurnStepSkipScope::AllPlayers,
                false,
            )
            .validate()
            .is_err()
        );
        assert!(
            TurnStepSkipRule::new(
                TurnStepSkipTarget::ExtraTurn,
                TurnStepSkipScope::SourceOpponents,
                true,
            )
            .validate()
            .is_err()
        );
        assert!(
            TurnStepSkipRule::new(
                TurnStepSkipTarget::Draw,
                TurnStepSkipScope::SourceOpponents,
                false,
            )
            .validate()
            .is_err()
        );
    }

    #[test]
    fn applies_to_respects_scope_and_hellbent() {
        let p0 = SeatId(0);
        let p1 = SeatId(1);

        let own_draw = TurnStepSkipRule::new(
            TurnStepSkipTarget::Draw,
            TurnStepSkipScope::SourceController,
            false,
        );
        assert!(own_draw.applies_to(p0, p0, false, false));
        assert!(!own_draw.applies_to(p1, p0, true, false));

        let all_upkeep = TurnStepSkipRule::new(
            TurnStepSkipTarget::Upkeep,
            TurnStepSkipScope::AllPlayers,
            false,
        );
        assert!(all_upkeep.applies_to(p0, p0, false, false));
        assert!(all_upkeep.applies_to(p1, p0, true, false));

        let hellbent = TurnStepSkipRule::new(
            TurnStepSkipTarget::Upkeep,
            TurnStepSkipScope::SourceController,
            true,
        );
        assert!(!hellbent.applies_to(p0, p0, false, false));
        assert!(hellbent.applies_to(p0, p0, false, true));
        assert!(!hellbent.applies_to(p1, p0, true, true));

        let stranglehold = TurnStepSkipRule::new(
            TurnStepSkipTarget::ExtraTurn,
            TurnStepSkipScope::SourceOpponents,
            false,
        );
        assert!(!stranglehold.applies_to(p0, p0, false, false));
        assert!(stranglehold.applies_to(p1, p0, true, false));
    }
}
