//! Shared internal helpers for checkpoint field decoding, I/O errors, serde defaults, and SHA-256 digests.

use crate::record_state::{CheckpointDraft, VerifiedCheckpoint};
use ring::digest::{SHA256, digest};
use serde::Deserialize;
use serde::de::DeserializeOwned;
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
    let raw = checkpoint
        .state_member(name)
        .ok_or_else(|| invalid(missing))?;
    serde_json::from_str(raw.get()).map_err(io::Error::other)
}

pub(crate) fn read_optional_member<T: DeserializeOwned>(
    checkpoint: &VerifiedCheckpoint,
    name: &str,
) -> io::Result<Option<T>> {
    checkpoint
        .state_member(name)
        .map(|raw| serde_json::from_str(raw.get()))
        .transpose()
        .map_err(io::Error::other)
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
    draft
        .state_member(name)
        .map(|raw| serde_json::from_str(raw.get()))
        .transpose()
        .map_err(io::Error::other)
}

pub(crate) fn hex_encode(bytes: &[u8]) -> String {
    bytes.iter().map(|byte| format!("{byte:02x}")).collect()
}

pub(crate) fn sha256_hex(bytes: &[u8]) -> String {
    hex_encode(digest(&SHA256, bytes).as_ref())
}
