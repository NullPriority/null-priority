//! Extracted pure data types from `rules-runtime/src/game/events/entry_precommit/mana_spend.rs`.

use std::collections::BTreeSet;
use crate::artifacts::activation::CreatureCastManaRider;
use crate::artifacts::{CardType, Catalog, Keyword, ManaSpendRestriction};
use crate::events::{EventError, EventKind};
use crate::layers::{self};
use crate::state::{ObjectRef, State};
use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum PaidEntryHaste {
    UntilEndOfTurn,
    ZoneObject}
