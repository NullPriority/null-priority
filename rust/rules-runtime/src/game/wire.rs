//! Typed values crossing the authoritative game boundary.

use super::artifacts::{AbilityId, ManaColor};
use super::events::Event;
use super::state::{ObjectRef, SeatId, StackId};
use serde::{Deserialize, Serialize};
use std::fmt;

#[derive(Clone, Copy, Debug, Deserialize, Eq, Hash, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(transparent)]
pub struct DecisionId(pub u64);

#[derive(Clone, Copy, Debug, Deserialize, Eq, Hash, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(transparent)]
pub struct OfferId(pub u32);

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", tag = "kind", content = "seat")]
pub enum Viewer {
    Seat(SeatId),
    Spectator,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Command {
    pub pilot: SeatId,
    pub expected_revision: u64,
    pub decision_id: DecisionId,
    pub offer_id: OfferId,
    pub selection: Selection,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PaymentQuoteRequest {
    pub expected_revision: u64,
    pub decision_id: DecisionId,
    pub offer_id: OfferId,
    pub prefix: Selection,
}

#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Selection {
    pub choices: Vec<ChoiceInput>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ChoiceInput {
    pub slot: String,
    pub values: Vec<ChoiceValue>,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(
    deny_unknown_fields,
    rename_all = "snake_case",
    tag = "kind",
    content = "color"
)]
pub enum ManaModeId {
    Fixed,
    Color(ManaColor),
    Zero,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields, rename_all = "snake_case", tag = "kind")]
pub enum ChoiceValue {
    Target {
        target: Target,
    },
    Number {
        value: u32,
    },
    NumberRange {
        minimum: u32,
        maximum: u32,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        suggested: Option<u32>,
    },
    Option {
        id: String,
    },
    ManaSource {
        source: ObjectRef,
        ability: AbilityId,
    },
    ManaSourceMode {
        source: ObjectRef,
        ability: AbilityId,
        mode: ManaModeId,
    },
    ManaOutput {
        mode: ManaModeId,
    },
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, Hash, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(deny_unknown_fields, rename_all = "snake_case", tag = "kind")]
pub enum Target {
    Player { seat: SeatId },
    Object { object: ObjectRef },
    Stack { stack: StackId },
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields, rename_all = "snake_case", tag = "kind")]
pub enum Action {
    Pass,
    Keep,
    Mulligan,
    Concede,
    PlayLand {
        source: ObjectRef,
    },
    Cast {
        source: ObjectRef,
        ability: AbilityId,
    },
    Activate {
        source: ObjectRef,
        ability: AbilityId,
    },
    DeclareAttackers,
    DeclareBlockers,
    AssignCombatDamage,
    CommanderZone {
        source: ObjectRef,
    },
    ChooseTriggerTargets {
        ability: AbilityId,
    },
    Choose,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum DecisionKind {
    Priority,
    Choice,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
pub struct Decision {
    pub id: DecisionId,
    pub actor: SeatId,
    pub revision: u64,
    pub kind: DecisionKind,
    pub offers: Vec<Offer>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
pub struct Offer {
    pub id: OfferId,
    pub action: Action,
    pub choices: Vec<ChoiceSlot>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
pub struct ChoiceSlot {
    pub id: String,
    pub min: u16,
    pub max: u16,
    pub options: Vec<ChoiceValue>,
}

impl ChoiceSlot {
    /// Checks a submitted value against this slot's closed offer domain.
    pub fn accepts(&self, value: &ChoiceValue) -> bool {
        if matches!(value, ChoiceValue::NumberRange { .. }) {
            return false;
        }
        self.options.iter().any(|option| match (option, value) {
            (
                ChoiceValue::NumberRange {
                    minimum, maximum, ..
                },
                ChoiceValue::Number { value },
            ) => (*minimum..=*maximum).contains(value),
            _ => option == value,
        })
    }
}

/// Trusted transition data. Use an observation to deliver events to a viewer.
#[derive(Clone, Debug, Serialize)]
pub struct Transition {
    pub revision: u64,
    pub events: Vec<Event>,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ErrorCode {
    StaleRevision,
    StaleDecision,
    ForeignPilot,
    UnknownOffer,
    InvalidSelection,
    IllegalAction,
    InvalidState,
    InvalidArtifact,
    UnsupportedCapability,
    TerminalGame,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
pub struct Error {
    pub code: ErrorCode,
    pub detail: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub unsupported: Option<UnsupportedContext>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
pub struct UnsupportedContext {
    pub capability: String,
    pub source: String,
}

impl Error {
    pub fn new(code: ErrorCode, detail: impl Into<String>) -> Self {
        Self {
            code,
            detail: detail.into(),
            unsupported: None,
        }
    }

    pub fn unsupported(
        capability: impl Into<String>,
        source: impl Into<String>,
        detail: impl Into<String>,
    ) -> Self {
        Self {
            code: ErrorCode::UnsupportedCapability,
            detail: detail.into(),
            unsupported: Some(UnsupportedContext {
                capability: capability.into(),
                source: source.into(),
            }),
        }
    }
}

impl fmt::Display for Error {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        if let Some(context) = &self.unsupported {
            return write!(
                formatter,
                "{:?} ({} at {}): {}",
                self.code, context.capability, context.source, self.detail,
            );
        }
        write!(formatter, "{:?}: {}", self.code, self.detail)
    }
}

impl std::error::Error for Error {}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn bounded_choice_accepts_submitted_numbers_and_rejects_ranges() {
        let range = ChoiceValue::NumberRange {
            minimum: 2,
            maximum: u32::MAX,
            suggested: Some(2),
        };
        let slot = ChoiceSlot {
            id: "payment".into(),
            min: 1,
            max: 1,
            options: vec![range.clone()],
        };

        assert!(slot.accepts(&ChoiceValue::Number { value: 2 }));
        assert!(slot.accepts(&ChoiceValue::Number { value: u32::MAX }));
        assert!(!slot.accepts(&ChoiceValue::Number { value: 1 }));
        assert!(!slot.accepts(&range));
    }

    #[test]
    fn command_rejects_unknown_authority_fields() {
        let command = r#"{
            "pilot":0, "expected_revision":1, "decision_id":2, "offer_id":3,
            "selection":{"choices":[]}, "assume_legal":true
        }"#;
        assert!(serde_json::from_str::<Command>(command).is_err());
    }

    #[test]
    fn payment_quote_admits_legacy_and_mode_bearing_funding_without_a_pilot_field() {
        let source = serde_json::json!({"id": 17, "incarnation": 2});
        let old_choice = serde_json::json!({
            "kind": "mana_source", "source": source, "ability": "source:mana",
        });
        let new_choice = serde_json::json!({
            "kind": "mana_source_mode", "source": source, "ability": "source:mana",
            "mode": {"kind": "color", "color": "red"},
        });
        let mut wire = serde_json::json!({
            "expected_revision": 3, "decision_id": 4, "offer_id": 1,
            "prefix": {"choices": [{"slot": "mana_sources", "values": [old_choice, new_choice]}]},
        });

        let quote: PaymentQuoteRequest = serde_json::from_value(wire.clone()).unwrap();
        assert_eq!(serde_json::to_value(quote).unwrap(), wire);
        wire["pilot"] = serde_json::json!(0);
        assert!(serde_json::from_value::<PaymentQuoteRequest>(wire).is_err());
    }
}
