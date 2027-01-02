//! Shared error values and context for program validation and runtime boundaries.

use serde::{Deserialize, Serialize};
use std::fmt::{self, Display, Formatter};

use crate::identity::{AbilityId, CardId, ObjectId, ObjectRef, SeatId};
use crate::object::Zone;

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

pub fn invalid_artifact(detail: impl Into<String>) -> Error {
    Error::new(ErrorCode::InvalidArtifact, detail)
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

#[derive(Clone, Debug, Eq, PartialEq)]
pub enum StateError {
    InvalidSetup(&'static str),
    Deck(Error),
    InvalidSnapshot(&'static str),
    Unsupported(&'static str),
    UnknownSeat(SeatId),
    UnknownObject(ObjectId),
    StaleObject(ObjectRef),
    UnknownCard(CardId),
    WrongZone(Zone),
    InvalidMutation(&'static str),
    Limit(&'static str),
}

impl Display for StateError {
    fn fmt(&self, out: &mut Formatter<'_>) -> fmt::Result {
        match self {
            Self::InvalidSetup(reason) => write!(out, "invalid game setup: {reason}"),
            Self::Deck(error) => Display::fmt(error, out),
            Self::InvalidSnapshot(reason) => write!(out, "invalid native snapshot: {reason}"),
            Self::Unsupported(reason) => write!(out, "unsupported native state: {reason}"),
            Self::UnknownSeat(seat) => write!(out, "unknown seat {}", seat.0),
            Self::UnknownObject(id) => write!(out, "unknown object {}", id.0),
            Self::StaleObject(reference) => {
                write!(
                    out,
                    "stale object {}@{}",
                    reference.id.0, reference.incarnation
                )
            }
            Self::UnknownCard(definition) => write!(out, "unknown card definition {definition}"),
            Self::WrongZone(zone) => write!(out, "object cannot move from or to {zone:?}"),
            Self::InvalidMutation(reason) => write!(out, "invalid state mutation: {reason}"),
            Self::Limit(resource) => write!(out, "{resource} limit exhausted"),
        }
    }
}

impl std::error::Error for StateError {}

#[derive(Debug)]
pub enum EventError {
    Invalid(&'static str),
    Unsupported(&'static str),
    State(StateError),
    Dependency(Error),
}

impl Display for EventError {
    fn fmt(&self, formatter: &mut Formatter<'_>) -> fmt::Result {
        match self {
            Self::Invalid(message) => write!(formatter, "invalid event transaction: {message}"),
            Self::Unsupported(message) => {
                write!(formatter, "unsupported event capability: {message}")
            }
            Self::State(error) => write!(formatter, "{error}"),
            Self::Dependency(error) => write!(formatter, "event dependency: {error}"),
        }
    }
}

impl std::error::Error for EventError {}

impl From<StateError> for EventError {
    fn from(error: StateError) -> Self {
        Self::State(error)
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
