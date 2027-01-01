//! Participant operands for authored creature power damage.

use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CreatureDamageMode {
    OneSided,
    Fight,
    TrampleExcess,
    DoublePower,
}

/// Runtime participant selector for creature power-based damage.
/// Wire `Operation::CreaturePowerDamage` keeps its `u8` target-slot indices;
/// `CanonicalEffect::CreaturePowerDamage` widens them to this enum.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum PowerDamageParticipant {
    Target(u8),
    ControllerOfTarget(u8),
    Source,
    EachCreature,
    EachOtherCreature,
    Itself,
}
