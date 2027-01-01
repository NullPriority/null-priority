//! Shared error values and context, independent of runtime error conversions.

use serde::{Deserialize, Serialize};
use std::fmt;

use crate::identity::{AbilityId, ObjectRef, SeatId};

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
