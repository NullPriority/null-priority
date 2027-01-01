//! Authored trigger subscriptions and immutable event observer descriptors.
//!
//! Event journals, publication, matching against live state and scheduler mutation
//! remain runtime responsibilities. These contracts carry only pinned program data.

#![forbid(unsafe_code)]

pub mod dungeon;
pub mod event_spec;
pub mod trigger;

pub use np_program_queries::{
    CardType, ControllerRelation, CounterKind, DamageDealtFilter, DamageRecipientFilter,
    DamageSourceRelation, Keyword, ManaColor, ObjectPredicate, object_predicate, quantity,
};
pub use trigger::TriggerEvent;

pub mod turn_step_skip_rule;
pub mod untap_rule;
