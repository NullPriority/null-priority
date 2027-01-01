//! Authored mana outputs, spell prices, and activation payment descriptors.
//!
//! This package validates immutable price shapes. Live legality, payment choices,
//! mutation and rollback remain execution responsibilities.

#![forbid(unsafe_code)]

pub mod activation;
pub mod activation_requirements;
pub mod cost;
pub mod mana_combination;
pub mod mana_rider;
pub mod selected_cost;
pub mod static_payment;

pub use activation::{
    ActivationAccess, ActivationCost, ActivationResult, ActivationSpec, ActivationTiming,
    ManaBundle, ManaColorDomain, ManaOutput, ManaSpendRestriction,
};
pub use activation_requirements::{
    ActivationManaAdjustment, ActivationManaScaling, ActivationRequirements,
    ManaAdjustmentDirection,
};
pub use cost::{CostSpec, ModeId};
pub use mana_rider::ImmediateManaRider;
pub use np_program_queries::{
    CardType, ControllerRelation, CounterKind, Keyword, ManaColor, ManaCost, ObjectPredicate,
    object_predicate, quantity,
};
