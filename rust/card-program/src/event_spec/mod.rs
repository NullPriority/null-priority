//! Authored event contracts; event emission, observation and journals remain runtime.

pub mod subscriptions;
pub mod death_observers;
pub mod life_replacement;
pub mod draw_replacement;
pub mod tap;
pub mod event_time;

pub use subscriptions::*;
pub use death_observers::*;
pub use life_replacement::{LifeReplacementPlayerScope, LifeReplacementRule};
pub use draw_replacement::DrawReplacementSpec;
pub use tap::TapManaScope;
pub use event_time::EventTimePhase;
