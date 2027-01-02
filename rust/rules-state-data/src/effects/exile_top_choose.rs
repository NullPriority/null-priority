//! Extracted pure data types from `rules-runtime/src/game/effects/exile_top_choose.rs`.

use std::collections::{BTreeMap, BTreeSet};
use serde::{Deserialize, Serialize};
use super::{
    PendingInstruction};
use crate::artifacts::Catalog;
use crate::artifacts::instruction_path::InstructionPath;
use crate::artifacts::library::ImpulseDuration;
use crate::events::{self, ZoneArrival, ZoneProposal};
use crate::scheduler::StackEntry;
use crate::state::{
    PermittedPlayPrice, PlayPermissionDuration, SeatId, State, Zone};
use crate::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};

/// Held state while waiting for the controller to choose which exiled card gets
/// play permission for `duration`.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseExiledForPlayRequest {
    pub actor: SeatId,
    #[serde(default, skip_serializing_if = "is_default_impulse_duration")]
    pub duration: ImpulseDuration,
    #[serde(with = "zone_arrival_vec")]
    pub arrivals: Vec<ZoneArrival>,
    pub path: InstructionPath}

pub fn is_default_impulse_duration(duration: &ImpulseDuration) -> bool {
    matches!(duration, ImpulseDuration::UntilEndOfNextTurn)
}

pub mod zone_arrival_vec {
    use serde::{Deserialize, Deserializer, Serialize, Serializer};

    use crate::events::{EventId, ZoneArrival, ZoneDeparture};
    use crate::state::{ObjectRef, Zone};

    #[derive(Serialize, Deserialize)]
    #[serde(deny_unknown_fields)]
    struct ZoneArrivalWire {
        previous: ObjectRef,
        object: ObjectRef,
        destination: Zone,
        event: EventId,
        departure: ZoneDeparture}

    pub(super) fn serialize<S>(arrivals: &[ZoneArrival], serializer: S) -> Result<S::Ok, S::Error>
    where
        S: Serializer,
    {
        let wire: Vec<ZoneArrivalWire> = arrivals
            .iter()
            .map(|a| ZoneArrivalWire {
                previous: a.previous,
                object: a.object,
                destination: a.destination,
                event: a.event,
                departure: a.departure.clone()})
            .collect();
        wire.serialize(serializer)
    }

    pub(super) fn deserialize<'de, D>(deserializer: D) -> Result<Vec<ZoneArrival>, D::Error>
    where
        D: Deserializer<'de>,
    {
        let wire = Vec::<ZoneArrivalWire>::deserialize(deserializer)?;
        Ok(wire
            .into_iter()
            .map(|w| ZoneArrival {
                previous: w.previous,
                object: w.object,
                destination: w.destination,
                event: w.event,
                departure: w.departure})
            .collect())
    }
}
