use serde::{Deserialize, Serialize};

/// A closed result table for a d20 rolled while resolving a token ability.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum D20TokenResult {
    FaceValue,
    ThreeBands,
}

impl D20TokenResult {
    pub(crate) fn quantity(self, face: u32) -> u32 {
        debug_assert!((1..=20).contains(&face));
        match self {
            Self::FaceValue => face,
            Self::ThreeBands if face < 10 => 1,
            Self::ThreeBands if face < 20 => 2,
            Self::ThreeBands => 3,
        }
    }
}
