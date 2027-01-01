//! Immutable filter operand for authored hand-inspection selections.

use serde::{Deserialize, Serialize};
use crate::artifacts::CardType;

/// Closed filter predicate for selecting cards from a revealed hand.
#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum HandCardFilter {
    /// Any card in hand (no type restriction).
    #[default]
    Any,
    /// Thoughtseize-style: any nonland card.
    Nonland,
    /// Duress-style: any noncreature, nonland card.
    NoncreatureNonland,
    /// Matches if the card has at least one of the listed card types.
    AnyOfTypes { types: Vec<CardType> },
    /// Matches if the card has none of the listed card types.
    NoneOfTypes { types: Vec<CardType> },
}
