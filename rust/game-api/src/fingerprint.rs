//! Game Record v3-compatible idempotency fingerprints.

use crate::CommandEnvelope;
use crate::envelope::{is_integer, python_decimal};
use _quorune_rules_native::canonical_wire::write_string;
use ring::digest::{Context, SHA256};
use serde_json::value::RawValue;
use std::collections::BTreeMap;
use std::fmt::{self, Write};

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct RequestFingerprint([u8; 32]);

#[derive(Debug, Eq, PartialEq)]
pub struct FingerprintError;

impl fmt::Display for RequestFingerprint {
    fn fmt(&self, out: &mut fmt::Formatter<'_>) -> fmt::Result {
        for byte in self.0 {
            write!(out, "{byte:02x}")?;
        }
        Ok(())
    }
}

impl RequestFingerprint {
    pub fn from_hex(text: &str) -> Option<Self> {
        let text = text.as_bytes();
        let pairs: &[[u8; 2]; 32] = text.as_chunks::<2>().0.try_into().ok()?;
        if text.len() != 64 {
            return None;
        }
        let mut bytes = [0; 32];
        for (pair, byte) in pairs.iter().zip(&mut bytes) {
            *byte = hex_digit(pair[0])? << 4 | hex_digit(pair[1])?;
        }
        Some(Self(bytes))
    }
}

fn hex_digit(byte: u8) -> Option<u8> {
    match byte {
        b'0'..=b'9' => Some(byte - b'0'),
        b'a'..=b'f' => Some(byte - b'a' + 10),
        _ => None,
    }
}

impl CommandEnvelope {
    pub fn request_fingerprint(&self) -> Result<RequestFingerprint, FingerprintError> {
        let mut normalized = String::from("{\"action_id\":");
        write_string(&mut normalized, &self.action_id);
        normalized.push_str(",\"choices\":");
        write_value(&mut normalized, &self.choices)?;
        for (name, value) in [
            ("command_id", self.command_id.as_str()),
            ("decision_id", self.decision_id.as_str()),
            (
                "expected_view_revision",
                self.expected_view_revision.as_str(),
            ),
            ("game_id", self.game_id.as_str()),
            ("protocol_version", self.protocol_version.as_str()),
        ] {
            normalized.push(',');
            write_string(&mut normalized, name);
            normalized.push(':');
            if name == "expected_view_revision" {
                normalized.push_str(value);
            } else {
                write_string(&mut normalized, value);
            }
        }
        normalized.push('}');

        let mut digest = Context::new(&SHA256);
        digest.update(normalized.as_bytes());
        Ok(RequestFingerprint(
            digest
                .finish()
                .as_ref()
                .try_into()
                .expect("SHA-256 is 32 bytes"),
        ))
    }
}

pub(crate) fn write_value(output: &mut String, value: &RawValue) -> Result<(), FingerprintError> {
    let raw = value.get();
    match raw.as_bytes()[0] {
        b'{' => {
            let fields: BTreeMap<String, &RawValue> =
                serde_json::from_str(raw).map_err(|_| FingerprintError)?;
            output.push('{');
            for (index, (key, value)) in fields.into_iter().enumerate() {
                if index != 0 {
                    output.push(',');
                }
                write_string(output, &key);
                output.push(':');
                write_value(output, value)?;
            }
            output.push('}');
        }
        b'[' => {
            let items: Vec<&RawValue> = serde_json::from_str(raw).map_err(|_| FingerprintError)?;
            output.push('[');
            for (index, item) in items.into_iter().enumerate() {
                if index != 0 {
                    output.push(',');
                }
                write_value(output, item)?;
            }
            output.push(']');
        }
        b'"' => {
            let text: String = serde_json::from_str(raw).map_err(|_| FingerprintError)?;
            write_string(output, &text);
        }
        _ if matches!(raw, "true" | "false" | "null") => output.push_str(raw),
        _ if is_integer(raw) => output.push_str(if raw == "-0" { "0" } else { raw }),
        _ => {
            let number = raw.parse::<f64>().map_err(|_| FingerprintError)?;
            if !number.is_finite() {
                return Err(FingerprintError);
            }
            output.push_str(&python_decimal(number).ok_or(FingerprintError)?);
        }
    }
    Ok(())
}
