//! Extracted pure data types from `rules-runtime/src/game/sba.rs`.

pub mod choices;
pub mod pass;

pub use self::choices::{CommanderZoneDecision, SbaChoice, SbaContinuation, SbaSelection};
pub use self::pass::{PassBasis, SbaDestructionContinuation};

use super::artifacts::Catalog;
use super::events::{self, EventKind};
use super::state::{AttachmentTarget, ObjectRef, SeatId, State, Zone};
use super::wire::{Error, ErrorCode};
use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum SbaPublicChoice {
    KeepLegend,
    MoveCommander,
    LeaveCommander,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", tag = "kind", deny_unknown_fields)]
pub enum SbaEvent {
    ChoiceAnnounced {
        actor: SeatId,
        public_ref: String,
        selection: SbaPublicChoice,
    },
    CommanderZone {
        owner: SeatId,
        object: ObjectRef,
        moved: bool,
    },
    BattleProtectorAnnounced {
        actor: SeatId,
        public_ref: String,
        protector: SeatId,
    },
    BattleProtectorAssigned {
        object: ObjectRef,
        protector: SeatId,
    },
    LegendKept {
        controller: SeatId,
        kept: ObjectRef,
    },
    ObjectCeased {
        object: ObjectRef,
        origin: Zone,
        owner: SeatId,
    },
    Detached {
        object: ObjectRef,
        target: AttachmentTarget,
    },
    UnattachedAuraDeath {
        aura: ObjectRef,
        host_death: events::EventId,
    },
    OpposedCountersCanceled {
        object: ObjectRef,
        each: u32,
    },
}
