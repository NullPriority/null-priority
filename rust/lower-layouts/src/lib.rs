//! Lowering owners for non-standard card layouts: extra layouts (split/room/class/case/prepare),
//! transform/DFC/meld/flip layouts, battles/vehicles/sieges, and sagas.

#![forbid(unsafe_code)]
#![recursion_limit = "256"]

pub mod battles_vehicles;
pub mod layouts_extra;
pub mod saga;
pub mod transform_layouts;
