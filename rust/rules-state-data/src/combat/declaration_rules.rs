//! Extracted pure data types from `rules-runtime/src/game/combat/declaration_rules.rs`.

use super::{AttackRecipient, AttackedPermanentKind};
use crate::artifacts::{
    AbilityDefinition, AbilityKind, CardType, Keyword, ManaColor};
use crate::layers::{
    CharacteristicFacts};
use crate::state::{ObjectRef, SeatId};
use crate::wire::{Error, ErrorCode};
use std::collections::BTreeSet;
pub use np_card_program::combat_spec::{ControllerCreatureStatRequirement, DeclarationRestriction, DefendingPlayerEvasion};
pub use np_card_program::combat_spec::basic_landwalk_type;
use crate::combat::{BlockAssignment};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap};
pub use np_card_program::combat_spec::BandQuality;

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct AttackBand {
    /// The original exact members, even if some subsequently leave combat.
    pub members: Vec<ObjectRef>}
