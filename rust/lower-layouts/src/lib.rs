//! Lowering owners for non-standard card layouts: extra layouts (split/room/class/case/prepare),
//! transform/DFC/meld/flip layouts, battles/vehicles/sieges, and sagas.

#![forbid(unsafe_code)]
#![recursion_limit = "256"]

#[allow(unused_imports)]
pub(crate) use np_card_program::OperationValidateExt;
#[allow(unused_imports)]
pub(crate) use np_card_program::artifacts::entry::EntryRuleExt;

pub mod battles_vehicles;
pub mod layouts_extra;
pub mod saga;
pub mod transform_layouts;
