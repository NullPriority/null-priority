//! Source face identifiers and canonical authored text validation.

use serde::{Deserialize, Serialize};

/// Authored card face owning a derived token or source slot.
#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum DerivativeFace {
    #[default]
    Front,
    Back,
    Transform,
    Melded,
    Adventure,
}

impl DerivativeFace {
    pub const fn wire_name(self) -> &'static str {
        match self {
            Self::Front => "front",
            Self::Back => "back",
            Self::Transform => "transform",
            Self::Melded => "melded",
            Self::Adventure => "adventure",
        }
    }

    pub fn parse(raw: &str) -> Option<Self> {
        match raw {
            "front" => Some(Self::Front),
            "back" => Some(Self::Back),
            "transform" => Some(Self::Transform),
            "melded" => Some(Self::Melded),
            "adventure" => Some(Self::Adventure),
            _ => None,
        }
    }

    pub const fn requires_v6(self) -> bool {
        !matches!(self, Self::Front)
    }
}

pub fn is_trimmed_no_control(value: &str) -> bool {
    !value.is_empty() && value.trim() == value && !value.contains(char::is_control)
}
