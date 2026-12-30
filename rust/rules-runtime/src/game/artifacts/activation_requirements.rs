//! Closed activation prerequisites and authenticated counter payment data.

use super::CounterKind;
use super::quantity::PublicCondition;
use crate::game::events::EventId;
use crate::game::state::ObjectRef;
use crate::game::wire::{Error, ErrorCode};
use serde::{Deserialize, Serialize};

#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationRequirements {
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub condition: Option<PublicCondition>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub source_counter: Option<SourceCounterCost>,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SourceCounterCost {
    pub counter: CounterKind,
    pub amount: u32,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PaidCounterCost {
    pub object: ObjectRef,
    pub counter: CounterKind,
    pub amount: u32,
    pub removal: EventId,
}

impl ActivationRequirements {
    pub fn is_empty(&self) -> bool {
        self.condition.is_none() && self.source_counter.is_none()
    }

    pub fn validate(&self) -> Result<(), Error> {
        if self.source_counter.is_some_and(|cost| cost.amount == 0) {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "Source counter payment must remove a positive exact count",
            ));
        }
        // Catalog also validates the shared PublicCondition ingredients and
        // admits only the observed condition or source-cost profiles.
        Ok(())
    }
}
