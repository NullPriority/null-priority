//! Extracted pure data types from `rules-runtime/src/game/combat/restrictions.rs`.

use crate::artifacts::CardType;
use crate::combat::{AttackAssignment, AttackRecipient, AttackedPermanentKind};
use crate::layers::{CharacteristicFacts};
use crate::state::{ManaPool, SeatId, State};
use crate::wire::{Error, ErrorCode};
use serde::{Deserialize, Serialize};
pub use np_card_program::combat_spec::{AttackTaxScope, BlockerRestriction};

/// One active per-attacker generic-mana tax protecting `defender`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct AttackTaxSource {
    pub defender: SeatId,
    pub scope: AttackTaxScope,
    pub generic_mana_per_attacker: u32}
