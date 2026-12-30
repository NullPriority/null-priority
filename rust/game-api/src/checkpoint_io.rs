//! Shared internal helpers for checkpoint field decoding, I/O errors, serde defaults,
//! SHA-256 digests, canonical JSON writing, and atomic file replacement.

use crate::record_state::{CheckpointDraft, VerifiedCheckpoint};
use _quorune_rules_native::canonical_wire::write_string;
use ring::digest::{Context, Digest, SHA256, digest};
use serde::Deserialize;
use serde::de::DeserializeOwned;
use serde_json::value::RawValue;
use std::collections::BTreeMap;
use std::fs::{self, File, Metadata, OpenOptions};
use std::io::{self, BufRead, Write};
use std::path::Path;
use tempfile::Builder;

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
    hex_decode_sha256(value).is_some()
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

fn hex_digit(byte: u8) -> Option<u8> {
    match byte {
        b'0'..=b'9' => Some(byte - b'0'),
        b'a'..=b'f' => Some(byte - b'a' + 10),
        _ => None,
    }
}

pub(crate) fn hex_decode_sha256(text: &str) -> Option<[u8; 32]> {
    let text = text.as_bytes();
    if text.len() != 64 {
        return None;
    }
    let pairs: &[[u8; 2]; 32] = text.as_chunks::<2>().0.try_into().ok()?;
    let mut bytes = [0_u8; 32];
    for (pair, byte) in pairs.iter().zip(&mut bytes) {
        *byte = hex_digit(pair[0])? << 4 | hex_digit(pair[1])?;
    }
    Some(bytes)
}

pub(crate) fn sha256_bytes(bytes: &[u8]) -> [u8; 32] {
    digest(&SHA256, bytes)
        .as_ref()
        .try_into()
        .expect("SHA-256 is 32 bytes")
}

pub(crate) fn sha256_hex(bytes: &[u8]) -> String {
    hex_encode(&sha256_bytes(bytes))
}

pub(crate) fn sha256_reader(reader: &mut impl BufRead) -> io::Result<Digest> {
    let mut hasher = Context::new(&SHA256);
    loop {
        let chunk = reader.fill_buf()?;
        if chunk.is_empty() {
            break;
        }
        hasher.update(chunk);
        let consumed = chunk.len();
        reader.consume(consumed);
    }
    Ok(hasher.finish())
}

pub(crate) fn is_integer(value: &str) -> bool {
    let digits = value.strip_prefix('-').unwrap_or(value);
    !digits.is_empty() && digits.bytes().all(|byte| byte.is_ascii_digit())
}

pub(crate) fn python_decimal(number: f64) -> Option<String> {
    let text = format!("{number:?}");
    if let Some((mantissa, exponent)) = text.split_once('e') {
        let exp = exponent.parse::<i32>().ok()?;
        Some(format!(
            "{mantissa}e{}{:02}",
            if exp < 0 { '-' } else { '+' },
            exp.unsigned_abs()
        ))
    } else {
        Some(text)
    }
}

pub(crate) fn write_canonical_json(output: &mut String, value: &RawValue) -> Result<(), ()> {
    let raw = value.get().trim();
    let Some(&first) = raw.as_bytes().first() else {
        return Err(());
    };
    match first {
        b'{' => {
            let fields: BTreeMap<String, &RawValue> =
                serde_json::from_str(raw).map_err(|_| ())?;
            output.push('{');
            for (index, (key, value)) in fields.into_iter().enumerate() {
                if index != 0 {
                    output.push(',');
                }
                write_string(output, &key);
                output.push(':');
                write_canonical_json(output, value)?;
            }
            output.push('}');
        }
        b'[' => {
            let items: Vec<&RawValue> = serde_json::from_str(raw).map_err(|_| ())?;
            output.push('[');
            for (index, item) in items.into_iter().enumerate() {
                if index != 0 {
                    output.push(',');
                }
                write_canonical_json(output, item)?;
            }
            output.push(']');
        }
        b'"' => {
            let text: String = serde_json::from_str(raw).map_err(|_| ())?;
            write_string(output, &text);
        }
        _ if matches!(raw, "true" | "false" | "null") => output.push_str(raw),
        _ if is_integer(raw) => output.push_str(if raw == "-0" { "0" } else { raw }),
        _ => {
            let number = raw.parse::<f64>().map_err(|_| ())?;
            if !number.is_finite() {
                return Err(());
            }
            output.push_str(&python_decimal(number).ok_or(())?);
        }
    }
    Ok(())
}

pub(crate) fn regular_file(path: &Path) -> io::Result<Option<Metadata>> {
    match fs::symlink_metadata(path) {
        Ok(metadata) if metadata.is_file() && !is_alias(&metadata) => Ok(Some(metadata)),
        Ok(_) => Err(invalid("A Game Record component is not a regular file")),
        Err(error) if error.kind() == io::ErrorKind::NotFound => Ok(None),
        Err(error) => Err(error),
    }
}

#[cfg(windows)]
pub(crate) fn is_alias(metadata: &Metadata) -> bool {
    use std::os::windows::fs::MetadataExt;
    const FILE_ATTRIBUTE_REPARSE_POINT: u32 = 0x400;
    metadata.file_attributes() & FILE_ATTRIBUTE_REPARSE_POINT != 0
}

#[cfg(not(windows))]
pub(crate) fn is_alias(metadata: &Metadata) -> bool {
    metadata.file_type().is_symlink()
}

pub(crate) fn retain_file(source: &Path, destination: &Path, copy: bool) -> io::Result<()> {
    if !copy && fs::hard_link(source, destination).is_ok() {
        return Ok(());
    }
    let mut target = OpenOptions::new()
        .create_new(true)
        .write(true)
        .open(destination)?;
    io::copy(&mut File::open(source)?, &mut target)?;
    target.sync_all()
}

pub(crate) fn write_new_synced(path: &Path, bytes: &[u8]) -> io::Result<()> {
    let mut file = OpenOptions::new().create_new(true).write(true).open(path)?;
    file.write_all(bytes)?;
    file.sync_all()
}

#[cfg(unix)]
pub(crate) fn sync_parent_dir(directory: &Path) -> io::Result<()> {
    File::open(directory)?.sync_all()
}

#[cfg(not(unix))]
pub(crate) fn sync_parent_dir(_directory: &Path) -> io::Result<()> {
    Ok(())
}

pub(crate) fn atomic_replace_file(
    scratch: &Path,
    directory: &Path,
    name: &str,
    bytes: &[u8],
) -> io::Result<()> {
    let staged = scratch.join(name);
    let current = directory.join(name);
    regular_file(&current)?;
    write_new_synced(&staged, bytes)?;
    fs::rename(staged, current)?;
    sync_parent_dir(directory)
}

pub(crate) fn atomic_write_file(path: &Path, bytes: &[u8]) -> io::Result<()> {
    let parent = path
        .parent()
        .filter(|dir| !dir.as_os_str().is_empty())
        .ok_or_else(|| invalid("Atomic write target requires a parent directory"))?;
    let name = path
        .file_name()
        .and_then(|value| value.to_str())
        .ok_or_else(|| invalid("Atomic write target requires a UTF-8 file name"))?;
    let scratch = Builder::new().prefix(".atomic-").tempdir_in(parent)?;
    atomic_replace_file(scratch.path(), parent, name, bytes)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::Cursor;

    #[test]
    fn sha256_helpers_agree_across_bytes_hex_and_reader() {
        let payload = b"checkpoint-payload-v3";
        let bytes = sha256_bytes(payload);
        let hex = sha256_hex(payload);
        let streamed = sha256_reader(&mut Cursor::new(payload)).expect("reader digest");
        assert_eq!(streamed.as_ref(), bytes.as_slice());
        assert_eq!(hex_encode(streamed.as_ref()), hex);
        assert_eq!(hex_decode_sha256(&hex), Some(bytes));
        assert!(is_lowercase_hex_sha256(&hex));
        assert!(!is_lowercase_hex_sha256(&hex.to_ascii_uppercase()));
    }

    #[test]
    fn atomic_write_file_creates_and_replaces_content() {
        let dir = tempfile::tempdir().expect("tempdir");
        let target = dir.path().join("manifest.json");
        atomic_write_file(&target, br#"{"v":1}"#).expect("initial write");
        assert_eq!(fs::read(&target).expect("read initial"), br#"{"v":1}"#);
        atomic_write_file(&target, br#"{"v":2}"#).expect("replacement write");
        assert_eq!(fs::read(&target).expect("read replaced"), br#"{"v":2}"#);
    }

    #[test]
    fn write_canonical_json_rejects_non_finite_number() {
        let raw: &RawValue = serde_json::from_str("1e999").expect("raw arbitrary precision");
        let mut out = String::new();
        assert!(write_canonical_json(&mut out, raw).is_err());
    }
}
