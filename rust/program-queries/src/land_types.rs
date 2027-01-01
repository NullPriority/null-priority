//! Closed basic-land vocabulary for immutable program descriptors.

use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum BasicLandType {
    Plains,
    Island,
    Swamp,
    Mountain,
    Forest,
}

impl BasicLandType {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Plains => "plains",
            Self::Island => "island",
            Self::Swamp => "swamp",
            Self::Mountain => "mountain",
            Self::Forest => "forest",
        }
    }

    pub fn parse(name: &str) -> Option<Self> {
        match name {
            "plains" => Some(Self::Plains),
            "island" => Some(Self::Island),
            "swamp" => Some(Self::Swamp),
            "mountain" => Some(Self::Mountain),
            "forest" => Some(Self::Forest),
            _ => None,
        }
    }
}
