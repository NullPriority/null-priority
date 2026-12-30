//! Decode requests at the Rust-owned game API boundary.

use crate::checkpoint_io::{is_integer, is_json_object, python_decimal};
use _quorune_rules_native::command::{ENVELOPE_FIELDS, command_id_is_valid};
use serde_json::{Number, value::RawValue};
use std::collections::BTreeMap;
use std::fmt;

type Fields = BTreeMap<String, Box<RawValue>>;

pub struct CommandEnvelope {
    pub protocol_version: String,
    pub game_id: String,
    pub command_id: String,
    pub decision_id: String,
    pub action_id: String,
    pub capability: String,
    pub expected_view_revision: Number,
    pub choices: Box<RawValue>,
}

#[derive(Debug, PartialEq, Eq)]
pub enum EnvelopeError {
    Object,
    InvalidJson,
    UnknownFields(Vec<String>),
    MissingFields(Vec<&'static str>),
    Choices,
    Revision,
    CommandId,
    NonemptyString(&'static str),
}

impl fmt::Display for EnvelopeError {
    fn fmt(&self, out: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Object => out.write_str("Command envelope must be an object"),
            Self::InvalidJson => out.write_str("Command body is invalid JSON"),
            Self::UnknownFields(keys) => {
                write!(
                    out,
                    "Command envelope contains unknown field(s): {}",
                    keys.join(", ")
                )
            }
            Self::MissingFields(keys) => {
                write!(
                    out,
                    "Command envelope is missing field(s): {}",
                    keys.join(", ")
                )
            }
            Self::Choices => out.write_str("Command choices must be a JSON object"),
            Self::Revision => out.write_str("expected_view_revision must be an integer"),
            Self::CommandId => out.write_str("command_id has an invalid format"),
            Self::NonemptyString(name) => write!(out, "{name} must be a nonempty string"),
        }
    }
}

impl CommandEnvelope {
    pub fn decode(body: &[u8]) -> Result<Self, EnvelopeError> {
        if body
            .iter()
            .copied()
            .find(|byte| !matches!(byte, b' ' | b'\r' | b'\n' | b'\t'))
            != Some(b'{')
        {
            serde_json::from_slice::<&RawValue>(body).map_err(|_| EnvelopeError::InvalidJson)?;
            return Err(EnvelopeError::Object);
        }
        let mut fields: Fields =
            serde_json::from_slice(body).map_err(|_| EnvelopeError::InvalidJson)?;

        let unknown: Vec<_> = fields
            .keys()
            .filter(|name| !ENVELOPE_FIELDS.contains(&name.as_str()))
            .cloned()
            .collect();
        if !unknown.is_empty() {
            return Err(EnvelopeError::UnknownFields(unknown));
        }
        let missing: Vec<_> = ENVELOPE_FIELDS
            .into_iter()
            .filter(|name| !fields.contains_key(*name))
            .collect();
        if !missing.is_empty() {
            return Err(EnvelopeError::MissingFields(missing));
        }

        let choices = fields
            .remove("choices")
            .filter(|value| is_json_object(value.get()))
            .ok_or(EnvelopeError::Choices)?;
        let expected_view_revision = fields
            .remove("expected_view_revision")
            .and_then(|value| {
                is_integer(value.get())
                    .then(|| {
                        if value.get() == "-0" {
                            Some(Number::from(0_u64))
                        } else {
                            value.get().parse::<Number>().ok()
                        }
                    })
                    .flatten()
            })
            .ok_or(EnvelopeError::Revision)?;
        let command_id = fields
            .remove("command_id")
            .and_then(|value| legacy_command_id(value.get()))
            .filter(|value| command_id_is_valid(value))
            .ok_or(EnvelopeError::CommandId)?;

        Ok(Self {
            protocol_version: take_text(&mut fields, "protocol_version")?,
            game_id: take_text(&mut fields, "game_id")?,
            command_id,
            decision_id: take_text(&mut fields, "decision_id")?,
            action_id: take_text(&mut fields, "action_id")?,
            capability: take_text(&mut fields, "capability")?,
            expected_view_revision,
            choices,
        })
    }
}

fn legacy_command_id(value: &str) -> Option<String> {
    if value.starts_with('"') {
        return serde_json::from_str(value).ok();
    }
    if value == "true" {
        return Some("True".into());
    }
    if is_integer(value) {
        return (!matches!(value, "0" | "-0")).then(|| value.to_owned());
    }
    let number = value.parse::<f64>().ok()?;
    if number == 0.0 {
        return None;
    }
    python_decimal(number)
}

fn take_text(fields: &mut Fields, name: &'static str) -> Result<String, EnvelopeError> {
    fields
        .remove(name)
        .and_then(|value| serde_json::from_str::<String>(value.get()).ok())
        .filter(|value| !value.is_empty())
        .ok_or(EnvelopeError::NonemptyString(name))
}
