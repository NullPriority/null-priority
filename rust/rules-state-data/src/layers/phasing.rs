//! Extracted pure data types from `rules-runtime/src/game/layers/phasing.rs`.

use std::collections::{BTreeMap, BTreeSet};
use serde::{Deserialize, Serialize};
use super::{SourceContinuitySnapshot};
use crate::artifacts::{Catalog, Keyword};
use crate::rules_profile::{MarkerPresence, RulesEdition};
use crate::state::{AttachmentTarget, Card, ObjectRef, SeatId, State, Zone};
use crate::wire::{Error, ErrorCode};

#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct LayersRuleModes {
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub phasing: Option<PhasingLifecycle>}

impl LayersRuleModes {
    pub const fn established() -> Self {
        Self { phasing: None }
    }

    pub const fn current() -> Self {
        Self {
            phasing: Some(PhasingLifecycle::PreparedPhaseIn),
        }
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum PhasingLifecycle {
    Original,
    TriggerObservers,
    PreparedPhaseIn}

#[derive(Clone, Copy, Debug, Deserialize, Serialize, Eq, PartialEq)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum PhaseReturn {
    Untap,
    FollowHost,
    UntilSourceLeaves { source: ObjectRef, tapped: bool },
    WhileSourceControlled {
        source: ObjectRef,
        controller: SeatId,
        continuity: SourceContinuitySnapshot}}

#[derive(Clone, Copy, Debug, Deserialize, Serialize, Eq, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct PhasingRecord {
    pub return_seat: SeatId,
    pub remembered_attachment: Option<AttachmentTarget>,
    pub return_rule: PhaseReturn,
    pub departed_ready: bool}
