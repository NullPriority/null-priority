//! Thin shim forwarding to np_rules_events_departures::events::death_observers.


pub use np_card_program::event_spec::death_observers::*;
pub use np_rules_events_departures::events::death_observers::{DiesOwnerRelationRuntime, DiesControllerRelationRuntime};
pub use np_rules_events_departures::events::death_observers::has_required_counter;
pub use np_rules_events_departures::events::death_observers::matches_attached_creature_dies;
pub use np_rules_events_departures::events::death_observers::matches_self_incarnation_dies;
pub use np_rules_events_departures::events::death_observers::matches_dies_observer;
pub use np_rules_events_departures::events::death_observers::matches_dies_observer_with_chosen_type;

