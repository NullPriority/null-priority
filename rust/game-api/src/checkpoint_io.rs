//! Shared internal helpers for checkpoint field decoding, I/O errors, serde defaults, and SHA-256 digests.

use crate::record_state::{CheckpointDraft, VerifiedCheckpoint};
use ring::digest::{SHA256, digest};
use serde::Deserialize;
use serde::de::DeserializeOwned;
use serde_json::value::RawValue;
use std::io;

pub(crate) fn invalid(detail: &'static str) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, detail)
}

pub(crate) fn unsupported(detail: &'static str) -> io::Error {
    io::Error::new(io::ErrorKind::Unsupported, detail)
}

pub(crate) fn active() -> bool {
    true
}

pub(crate) fn is_false(value: &bool) -> bool {
    !*value
}

pub(crate) fn declared_true<'de, D: serde::Deserializer<'de>>(input: D) -> Result<bool, D::Error> {
    if bool::deserialize(input)? {
        Ok(true)
    } else {
        Err(serde::de::Error::custom("a declared marker must be true"))
    }
}

pub(crate) fn read_member<T: DeserializeOwned>(
    checkpoint: &VerifiedCheckpoint,
    name: &str,
    missing: &'static str,
) -> io::Result<T> {
    read_member_with(checkpoint, name, || invalid(missing))
}

pub(crate) fn read_member_with<T: DeserializeOwned>(
    checkpoint: &VerifiedCheckpoint,
    name: &str,
    on_missing: impl FnOnce() -> io::Error,
) -> io::Result<T> {
    let raw = checkpoint.state_member(name).ok_or_else(on_missing)?;
    parse_raw(raw)
}

pub(crate) fn read_optional_member<T: DeserializeOwned>(
    checkpoint: &VerifiedCheckpoint,
    name: &str,
) -> io::Result<Option<T>> {
    checkpoint.state_member(name).map(parse_raw).transpose()
}

pub(crate) fn read_draft_field<T: DeserializeOwned>(
    draft: &CheckpointDraft<'_>,
    name: &str,
    missing: &'static str,
) -> io::Result<T> {
    read_draft_optional(draft, name)?.ok_or_else(|| invalid(missing))
}

pub(crate) fn read_draft_optional<T: DeserializeOwned>(
    draft: &CheckpointDraft<'_>,
    name: &str,
) -> io::Result<Option<T>> {
    draft.state_member(name).map(parse_raw).transpose()
}

fn parse_raw<T: DeserializeOwned>(raw: &RawValue) -> io::Result<T> {
    serde_json::from_str(raw.get()).map_err(io::Error::other)
}

pub(crate) fn is_json_object(raw: &str) -> bool {
    raw.as_bytes()
        .iter()
        .find(|byte| !byte.is_ascii_whitespace())
        == Some(&b'{')
}

pub(crate) fn is_lowercase_hex_sha256(value: &str) -> bool {
    value.len() == 64
        && value
            .bytes()
            .all(|byte| byte.is_ascii_digit() || (b'a'..=b'f').contains(&byte))
}

pub(crate) fn pilot_principal(seat: &str) -> String {
    format!("pilot:{seat}")
}

pub(crate) fn pilot_seat(principal: &str) -> Option<&str> {
    principal.strip_prefix("pilot:")
}

pub(crate) fn pilot_matches(principal: &str, seat: &str) -> bool {
    pilot_seat(principal) == Some(seat)
}

pub(crate) fn raw_empty_array() -> &'static RawValue {
    serde_json::from_str("[]").expect("empty array is valid JSON")
}

pub(crate) fn raw_empty_object() -> &'static RawValue {
    serde_json::from_str("{}").expect("empty object is valid JSON")
}

pub(crate) fn hex_encode(bytes: &[u8]) -> String {
    bytes.iter().map(|byte| format!("{byte:02x}")).collect()
}

pub(crate) fn sha256_hex(bytes: &[u8]) -> String {
    hex_encode(digest(&SHA256, bytes).as_ref())
}
