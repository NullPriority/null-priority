//! Active token behavior, independent of the historical wire's exact presence.

use super::ArtifactError;
use crate::game::rules_profile::{MarkerPresence, StateMarker};
use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum TokenCopyMode {
    #[default]
    NativeEstablished,
    HistoricalStock,
    CopyValue,
}

#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum TokenNameMode {
    #[default]
    NativeEstablished,
    HistoricalStock,
    DefinedName,
}

/// Delayed end-of-turn cleanup action attached to a created token (CR 111.10 / CR 603.7).
#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum TokenEndOfTurnCleanup {
    #[default]
    None,
    Sacrifice,
    Exile,
}

impl TokenEndOfTurnCleanup {
    pub(crate) const fn is_none(&self) -> bool {
        matches!(self, Self::None)
    }
}

/// Entry state and delayed end-of-turn cleanup flags for created tokens.
///
/// Both `(tapped: true, attacking: true)` (e.g., Myriad) and
/// `(tapped: false, attacking: true)` (e.g., Brimaz) are valid Magic token entries.
#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(default, deny_unknown_fields)]
pub(crate) struct TokenCreationFlags {
    #[serde(skip_serializing_if = "std::ops::Not::not")]
    pub tapped: bool,
    #[serde(skip_serializing_if = "std::ops::Not::not")]
    pub attacking: bool,
    #[serde(skip_serializing_if = "TokenEndOfTurnCleanup::is_none")]
    pub end_of_turn: TokenEndOfTurnCleanup,
}

impl TokenCreationFlags {
    pub(crate) const fn plain() -> Self {
        Self {
            tapped: false,
            attacking: false,
            end_of_turn: TokenEndOfTurnCleanup::None,
        }
    }

    pub(crate) const fn tapped() -> Self {
        Self {
            tapped: true,
            attacking: false,
            end_of_turn: TokenEndOfTurnCleanup::None,
        }
    }

    pub(crate) const fn tapped_and_attacking() -> Self {
        Self {
            tapped: true,
            attacking: true,
            end_of_turn: TokenEndOfTurnCleanup::None,
        }
    }

    pub(crate) const fn with_end_of_turn(self, end_of_turn: TokenEndOfTurnCleanup) -> Self {
        Self {
            tapped: self.tapped,
            attacking: self.attacking,
            end_of_turn,
        }
    }

    pub(crate) const fn sacrifice_at_end_of_turn(self) -> Self {
        self.with_end_of_turn(TokenEndOfTurnCleanup::Sacrifice)
    }

    pub(crate) const fn exile_at_end_of_turn(self) -> Self {
        self.with_end_of_turn(TokenEndOfTurnCleanup::Exile)
    }

    pub(crate) const fn is_plain(self) -> bool {
        !self.tapped && !self.attacking && self.end_of_turn.is_none()
    }

    pub(crate) const fn requires_v6(self) -> bool {
        !self.is_plain()
    }

    pub(crate) fn from_wire_flags(
        tapped: bool,
        attacking: bool,
        sacrifice_at_end_of_turn: bool,
        exile_at_end_of_turn: bool,
    ) -> Result<Self, ArtifactError> {
        if sacrifice_at_end_of_turn && exile_at_end_of_turn {
            return Err(ArtifactError::new(
                "created token cannot specify both end-of-turn sacrifice and exile",
            ));
        }
        let end_of_turn = if sacrifice_at_end_of_turn {
            TokenEndOfTurnCleanup::Sacrifice
        } else if exile_at_end_of_turn {
            TokenEndOfTurnCleanup::Exile
        } else {
            TokenEndOfTurnCleanup::None
        };
        Ok(Self {
            tapped,
            attacking,
            end_of_turn,
        })
    }

    pub(crate) fn validate_for_pack(self, version: u16) -> Result<(), ArtifactError> {
        if self.requires_v6() && version < 6 {
            return Err(ArtifactError::new(
                "tapped, attacking, or end-of-turn token cleanup flags require schema-v6",
            ));
        }
        Ok(())
    }
}

#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TokenRuleModes {
    pub copy: TokenCopyMode,
    pub name: TokenNameMode,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub allow_extended_creation: bool,
}

impl TokenRuleModes {
    pub const fn established() -> Self {
        Self {
            copy: TokenCopyMode::NativeEstablished,
            name: TokenNameMode::NativeEstablished,
            allow_extended_creation: false,
        }
    }

    pub const fn current() -> Self {
        Self {
            copy: TokenCopyMode::CopyValue,
            name: TokenNameMode::DefinedName,
            allow_extended_creation: true,
        }
    }

    /// Stock readers used `get` for both markers. They kept explicit null or
    /// omission in the outer record, but either selects old live behavior.
    pub(crate) fn from_verified_stock(
        copy_value: MarkerPresence,
        predefined_name: MarkerPresence,
    ) -> Result<Self, ArtifactError> {
        fn current(marker: StateMarker, wire: MarkerPresence) -> Result<bool, ArtifactError> {
            match wire {
                MarkerPresence::Absent | MarkerPresence::Null => Ok(false),
                MarkerPresence::Version(value) if Some(value) == marker.supported_value() => {
                    Ok(true)
                }
                _ => Err(ArtifactError::new(format!(
                    "Unsupported {}",
                    marker.wire_name()
                ))),
            }
        }

        let copy = if current(StateMarker::TokenCopyValueVersion, copy_value)? {
            TokenCopyMode::CopyValue
        } else {
            TokenCopyMode::HistoricalStock
        };
        let name = if current(StateMarker::PredefinedTokenNameVersion, predefined_name)? {
            TokenNameMode::DefinedName
        } else {
            TokenNameMode::HistoricalStock
        };
        Ok(Self {
            copy,
            name,
            allow_extended_creation: false,
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn token_rule_modes_serde_defaults_extended_creation() {
        let legacy: TokenRuleModes =
            serde_json::from_str(r#"{"copy":"native_established","name":"native_established"}"#)
                .unwrap();
        assert_eq!(legacy, TokenRuleModes::established());
        assert!(!legacy.allow_extended_creation);
        assert!(TokenRuleModes::current().allow_extended_creation);

        let serialized = serde_json::to_string(&TokenRuleModes::established()).unwrap();
        assert!(!serialized.contains("allow_extended_creation"));
    }

    #[test]
    fn token_creation_flags_validate_and_reject_conflicting_cleanup() {
        assert!(TokenCreationFlags::plain().is_plain());
        assert!(TokenCreationFlags::plain().validate_for_pack(4).is_ok());

        let myriad = TokenCreationFlags::tapped_and_attacking().exile_at_end_of_turn();
        assert!(myriad.tapped && myriad.attacking);
        assert_eq!(myriad.end_of_turn, TokenEndOfTurnCleanup::Exile);
        assert!(myriad.validate_for_pack(5).is_err());
        assert!(myriad.validate_for_pack(6).is_ok());

        let sac = TokenCreationFlags::from_wire_flags(true, true, true, false).unwrap();
        assert_eq!(sac.end_of_turn, TokenEndOfTurnCleanup::Sacrifice);
        assert!(TokenCreationFlags::from_wire_flags(false, true, false, false).is_ok());
        assert!(TokenCreationFlags::from_wire_flags(true, true, true, true).is_err());

        let json = serde_json::to_string(&myriad).unwrap();
        assert_eq!(serde_json::from_str::<TokenCreationFlags>(&json).unwrap(), myriad);
        assert_eq!(
            serde_json::from_str::<TokenCreationFlags>("{}").unwrap(),
            TokenCreationFlags::plain()
        );
    }
}
