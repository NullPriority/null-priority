//! Authored event contracts; event emission, observation and journals remain runtime.

pub mod death_observers;
pub mod draw_replacement;
pub mod event_time;
pub mod life_replacement;
pub mod subscriptions;
pub mod tap;

pub use death_observers::*;
pub use draw_replacement::DrawReplacementSpec;
pub use event_time::EventTimePhase;
pub use life_replacement::{LifeReplacementPlayerScope, LifeReplacementRule};
pub use subscriptions::*;
pub use tap::TapManaScope;
