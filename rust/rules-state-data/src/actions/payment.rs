//! Extracted pure data types from `rules-runtime/src/game/actions/payment.rs`.

use serde::{Deserialize, Serialize};
use crate::artifacts::{Catalog, ManaColor, ManaCost};
use crate::state::{ManaPool, ObjectRef, Player, State};
use crate::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection};
use np_mana::mana_search::{Pool, ordinary_mana_payment, unrestricted_snow_payment};
use np_mana::mana_solver::SolverDemand;

#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct QuotedManaPrice {
    pub generic: u64,
    pub colored: ManaPool}
