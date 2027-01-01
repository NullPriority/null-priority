//! Immutable object predicates, quantities, keywords and counter vocabulary.
//!
//! These descriptors own structural validation over supplied immutable facts.
//! They have no dependency on card assembly, admission, or live execution.

#![forbid(unsafe_code)]

pub mod counters;
pub mod damage_filter;
pub mod keywords;
pub mod land_type_override;
pub mod land_types;
pub mod object_predicate;
pub mod quantity;
pub mod subtypes;

pub use counters::{CounterKeyword, CounterKind};
pub use keywords::Keyword;
pub use np_game_types::card::{CardType, ManaColor, ManaCost};
pub use object_predicate::{
    CombatStateFilter, ControllerRelation, ControllerSeatBinding, CounterMinimumFilter,
    DamageHistoryFilter, KindredTypeFilter, MAX_ANY_OF_BRANCHES, ObjectPredicate,
    ObjectStatePredicate, PowerBound, SeatRelation, TargetPredicateFilter, ToughnessBound,
};

pub fn unique<T: Ord>(values: &[T]) -> bool {
    values
        .iter()
        .collect::<std::collections::BTreeSet<_>>()
        .len()
        == values.len()
}

pub use damage_filter::{
    DamageDealtContext, DamageDealtFilter, DamageRecipientFilter, DamageSourceRelation,
};
