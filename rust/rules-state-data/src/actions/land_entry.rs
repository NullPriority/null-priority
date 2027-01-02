//! Extracted pure data types from `rules-runtime/src/game/actions/land_entry.rs`.

use crate::artifacts::{
    AbilityKind, CardDefinition, CardType, CastPermission, Catalog, TopOfLibraryFilter};
use crate::events::{EventKind, ZoneContinuation, ZoneProposal};
use crate::state::{Card, ObjectRef, PlayPermissionId, Player, SeatId, State, Zone};
use crate::wire::Error;
use serde::{Deserialize, Serialize};

/// Persist only the exact live grant ID. State re-prepares it against its
/// current ledger on the actual commit, including entry-choice continuations.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct LandAnnouncement {
    pub actor: SeatId,
    pub source: ObjectRef,
    pub permission: Option<PlayPermissionId>}
