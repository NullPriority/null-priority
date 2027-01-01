//! Typed values crossing the authoritative game boundary.

use super::artifacts::{AbilityId, ArtifactError, ManaBundle, ManaColor};
use super::events::{Event, EventError};
use super::state::{ObjectRef, SeatId, StackId, StateError};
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

#[derive(Clone, Copy, Debug, Eq, Ord, PartialEq, PartialOrd)]
pub enum ManaModeId {
    Fixed,
    Color(ManaColor),
    Bundle(ManaBundle),
    Zero,
}

#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields, rename_all = "snake_case", tag = "kind")]
enum ManaModeIdWire {
    Fixed,
    Color { color: ManaColor },
    Bundle { bundle: ManaBundle },
    Zero,
}

impl Serialize for ManaModeId {
    fn serialize<S: serde::Serializer>(&self, serializer: S) -> Result<S::Ok, S::Error> {
        let wire = match *self {
            Self::Fixed => ManaModeIdWire::Fixed,
            Self::Color(color) => ManaModeIdWire::Color { color },
            Self::Bundle(bundle) => ManaModeIdWire::Bundle { bundle },
            Self::Zero => ManaModeIdWire::Zero,
        };
        wire.serialize(serializer)
    }
}

impl<'de> Deserialize<'de> for ManaModeId {
    fn deserialize<D: serde::Deserializer<'de>>(deserializer: D) -> Result<Self, D::Error> {
        Ok(match ManaModeIdWire::deserialize(deserializer)? {
            ManaModeIdWire::Fixed => Self::Fixed,
            ManaModeIdWire::Color { color } => Self::Color(color),
            ManaModeIdWire::Bundle { bundle } => Self::Bundle(bundle),
            ManaModeIdWire::Zero => Self::Zero,
        })
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields, rename_all = "snake_case", tag = "kind")]
pub enum ChoiceValue {
    Target {
        target: Target,
    },
    CostObject {
        object: ObjectRef,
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
    WideNumber {
        #[serde(with = "decimal_u64")]
        value: u64,
    },
    WideNumberRange {
        #[serde(with = "decimal_u64")]
        minimum: u64,
        #[serde(with = "decimal_u64")]
        maximum: u64,
        #[serde(default, skip_serializing_if = "Option::is_none", with = "optional_decimal_u64")]
        suggested: Option<u64>,
    },
    NonEmptyText,
    Text {
        text: String,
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
    PaidManaSource {
        source: ObjectRef,
        ability: AbilityId,
        mode: ManaModeId,
        input: ManaColor,
    },
    ManaOutput {
        mode: ManaModeId,
    },
}

/// Decimal strings retain all turn bits across JavaScript clients and native CLI JSON.
pub(crate) fn parse_decimal_u64(text: &str) -> Option<u64> {
    if text.is_empty()
        || !text.bytes().all(|byte| byte.is_ascii_digit())
        || text.len() > 1 && text.starts_with('0')
    {
        return None;
    }
    text.parse().ok()
}

fn deserialize_decimal_u64<'de, D: serde::Deserializer<'de>>(text: &str) -> Result<u64, D::Error> {
    parse_decimal_u64(text)
        .ok_or_else(|| serde::de::Error::custom("Expected a canonical u64 decimal"))
}

mod decimal_u64 {
    use serde::{Deserialize, Deserializer, Serializer};

    pub(super) fn serialize<S: Serializer>(value: &u64, serializer: S) -> Result<S::Ok, S::Error> {
        serializer.collect_str(value)
    }

    pub(super) fn deserialize<'de, D: Deserializer<'de>>(decoder: D) -> Result<u64, D::Error> {
        let text = String::deserialize(decoder)?;
        super::deserialize_decimal_u64::<D>(&text)
    }
}

mod optional_decimal_u64 {
    use serde::{Deserialize, Deserializer, Serialize, Serializer};

    pub(super) fn serialize<S: Serializer>(value: &Option<u64>, serializer: S) -> Result<S::Ok, S::Error> {
        value.map(|value| value.to_string()).serialize(serializer)
    }

    pub(super) fn deserialize<'de, D: Deserializer<'de>>(decoder: D) -> Result<Option<u64>, D::Error> {
        Option::<String>::deserialize(decoder)?
            .map(|text| super::deserialize_decimal_u64::<D>(&text))
            .transpose()
    }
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
    ExileForLater {
        source: ObjectRef,
        designation: ExileForLaterKind,
    },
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
    /// CR 116.2b, 701.34b. Only a currently authorized manifest occurrence.
    TurnFaceUp {
        source: ObjectRef,
    },
    UndoMana {
        source: ObjectRef,
    },
    UnlockRoom {
        source: ObjectRef,
        door: super::state::RoomDoor,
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

/// A hand special action that pays now to designate a card in exile.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ExileForLaterKind {
    Foretell,
    Plot,
    Suspend,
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
        if matches!(
            value,
            ChoiceValue::NumberRange { .. }
                | ChoiceValue::WideNumberRange { .. }
                | ChoiceValue::NonEmptyText
        ) {
            return false;
        }
        self.options.iter().any(|option| match (option, value) {
            (
                ChoiceValue::NumberRange {
                    minimum, maximum, ..
                },
                ChoiceValue::Number { value },
            ) => (*minimum..=*maximum).contains(value),
            (
                ChoiceValue::WideNumberRange { minimum, maximum, .. },
                ChoiceValue::WideNumber { value },
            ) => (*minimum..=*maximum).contains(value),
            (ChoiceValue::NonEmptyText, ChoiceValue::Text { text }) => !text.trim().is_empty(),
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
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub context: Option<ErrorContext>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
pub struct UnsupportedContext {
    pub capability: String,
    pub source: String,
}

/// Trusted rule provenance. Player adapters project their authorized error fields.
#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(default, deny_unknown_fields)]
pub struct ErrorContext {
    #[serde(skip_serializing_if = "Option::is_none")]
    pub slot: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub source: Option<ObjectRef>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub ability: Option<AbilityId>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub controller: Option<SeatId>,
}

impl Error {
    pub fn new(code: ErrorCode, detail: impl Into<String>) -> Self {
        Self {
            code,
            detail: detail.into(),
            unsupported: None,
            context: None,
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
            context: None,
        }
    }

    /// Add context from the caller, preserving more specific inner context.
    pub fn with_context(mut self, context: ErrorContext) -> Self {
        let current = self.context.get_or_insert_with(ErrorContext::default);
        current.slot = current.slot.take().or(context.slot);
        current.source = current.source.or(context.source);
        current.ability = current.ability.take().or(context.ability);
        current.controller = current.controller.or(context.controller);
        self
    }
}

impl From<StateError> for Error {
    fn from(error: StateError) -> Self {
        match error {
            StateError::Deck(error) => error,
            original @ StateError::Unsupported(capability) => {
                Self::unsupported(capability, "state", original.to_string())
            }
            other => Self::new(ErrorCode::InvalidState, other.to_string()),
        }
    }
}

impl From<EventError> for Error {
    fn from(error: EventError) -> Self {
        match error {
            EventError::State(error) => error.into(),
            EventError::Dependency(error) => error,
            original @ EventError::Unsupported(capability) => {
                Self::unsupported(capability, "events", original.to_string())
            }
            other => Self::new(ErrorCode::InvalidState, other.to_string()),
        }
    }
}

impl From<ArtifactError> for Error {
    fn from(error: ArtifactError) -> Self {
        Self::new(ErrorCode::InvalidArtifact, error.to_string())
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
    use crate::game::state::ObjectId;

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
