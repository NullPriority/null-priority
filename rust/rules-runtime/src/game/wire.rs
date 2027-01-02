//! Typed values crossing the authoritative game boundary.

use super::events::Event;
pub use np_game_catalog::wire::{
    Action, ChoiceInput, ChoiceSlot, ChoiceValue, Command, Decision, DecisionId, DecisionKind,
    Error, ErrorCode, ErrorContext, ExileForLaterKind, ManaModeId, Offer, OfferId,
    PaymentQuoteRequest, Selection, Target, UnsupportedContext, Viewer, parse_decimal_u64,
};

/// Trusted transition data. Use an observation to deliver events to a viewer.
pub type Transition = np_game_catalog::wire::Transition<Event>;

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use crate::game::events::EventError;
    use crate::game::state::{ObjectId, ObjectRef, SeatId, StateError};

    #[test]
    fn nested_errors_keep_original_capability_and_precise_context() {
        let source = ObjectRef {
            id: ObjectId(7),
            incarnation: 2,
        };
        let exact =
            Error::unsupported("cost.reservation", "test:ability", "choice not represented")
                .with_context(ErrorContext {
                    slot: Some("cost_0".into()),
                    source: Some(source),
                    ability: Some("test:ability".into()),
                    controller: None,
                });

        let state_error = EventError::State(StateError::Deck(exact.clone()));
        assert_eq!(Error::from(state_error), exact);
        let converted =
            Error::from(EventError::Dependency(exact.clone())).with_context(ErrorContext {
                slot: Some("other_slot".into()),
                controller: Some(SeatId(1)),
                ..ErrorContext::default()
            });
        let mut expected = exact;
        expected.context.as_mut().unwrap().controller = Some(SeatId(1));
        assert_eq!(converted, expected);
    }
}
