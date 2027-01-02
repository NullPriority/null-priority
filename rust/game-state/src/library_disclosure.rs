//! Public disclosure of the exact current library top.

use np_game_types::identity::{EventId, ObjectRef};
use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct LibraryTopDisclosure {
    pub occurrence: ObjectRef,
    pub event: EventId,
}

impl LibraryTopDisclosure {
    pub fn new(occurrence: ObjectRef, event: EventId) -> Self {
        Self { occurrence, event }
    }

    pub fn event(self) -> EventId {
        self.event
    }
}
