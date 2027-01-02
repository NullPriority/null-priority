//! Extracted pure data types from `rules-runtime/src/game/events/replacement_order.rs`.

use super::{EventError, EventId, ModifierId};
use crate::artifacts::{
    AbilityId, CardType, Keyword, ManaColor, TokenCreationReplacementRule,
    TokenReplacementController, TokenReplacementEffect, TokenReplacementFilter,
    TokenReplacementQuantity, TokenReplacementSpec,
};
use crate::state::{ObjectRef, SeatId};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

#[derive(Clone, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(deny_unknown_fields)]
pub struct EventPath {
    pub root: EventId,
    pub members: Vec<u16>,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum IntrinsicRule {
    CommanderDestination,
}

#[derive(Clone, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum RuleOccurrence {
    Artifact {
        provider: ObjectRef,
        ability: AbilityId,
    },
    Modifier {
        id: ModifierId,
    },
    Receipt {
        event: EventId,
    },
    Intrinsic {
        subject: ObjectRef,
        rule: IntrinsicRule,
    },
}

#[derive(Clone, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Application {
    pub event: EventPath,
    pub rule: RuleOccurrence,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ReplacementChoice {
    Apply,
    Decline,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Selection {
    pub actor: SeatId,
    pub application: Application,
    pub choice: ReplacementChoice,
}
