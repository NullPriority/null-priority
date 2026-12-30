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

#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TokenRuleModes {
    pub copy: TokenCopyMode,
    pub name: TokenNameMode,
}

impl TokenRuleModes {
    pub const fn established() -> Self {
        Self {
            copy: TokenCopyMode::NativeEstablished,
            name: TokenNameMode::NativeEstablished,
        }
    }

    pub const fn current() -> Self {
        Self {
            copy: TokenCopyMode::CopyValue,
            name: TokenNameMode::DefinedName,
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
        Ok(Self { copy, name })
    }
}
