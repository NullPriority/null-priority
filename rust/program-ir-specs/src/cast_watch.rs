//! Source-sealed recurring cast watcher discriminator referenced by `DelayedScheduleTiming`.

use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum SagaCastRider {
    Counter,
    DoubleStrike,
}
