//! Extracted pure data types from `rules-runtime/src/game/layers/state_marks.rs`.

use serde::{Deserialize, Serialize};
use crate::wire::{Error, ErrorCode};

#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PermanentStatuses {
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub monstrous_value: Option<u32>,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub renowned: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub harnessed: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub class_level: Option<u8>,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub unearthed: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub saddled: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub case_solved: bool,
}

impl PermanentStatuses {
    pub fn is_empty(&self) -> bool {
        *self == Self::default()
    }
}
