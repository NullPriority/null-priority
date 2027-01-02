//! Canonical JSON serialization and SHA-256 hashing helpers.

use ring::digest::{Context as DigestContext, SHA256};
use serde::Serialize;
use serde_json::Value;

/// Computes the canonical SHA-256 hex digest of any serializable value.
pub fn canonical_value_sha256(value: &impl Serialize) -> String {
    let json = serde_json::to_value(value).expect("serializable value converts to JSON");
    let mut canonical = Vec::new();
    write_canonical_json(&json, &mut canonical)
        .expect("canonical JSON serialization into Vec<u8> succeeds");
    let mut context = DigestContext::new(&SHA256);
    context.update(&canonical);
    digest_to_hex(context.finish().as_ref())
}

pub fn write_canonical_json(value: &Value, bytes: &mut Vec<u8>) -> serde_json::Result<()> {
    match value {
        Value::Object(map) => {
            bytes.push(b'{');
            let mut fields: Vec<_> = map.iter().collect();
            fields.sort_unstable_by(|(left, _), (right, _)| left.cmp(right));
            for (index, (key, entry)) in fields.into_iter().enumerate() {
                if index != 0 {
                    bytes.push(b',');
                }
                serde_json::to_writer(&mut *bytes, key)?;
                bytes.push(b':');
                write_canonical_json(entry, bytes)?;
            }
            bytes.push(b'}');
            Ok(())
        }
        Value::Array(items) => {
            bytes.push(b'[');
            for (index, item) in items.iter().enumerate() {
                if index != 0 {
                    bytes.push(b',');
                }
                write_canonical_json(item, bytes)?;
            }
            bytes.push(b']');
            Ok(())
        }
        _ => serde_json::to_writer(bytes, value),
    }
}

pub fn digest_to_hex(bytes: &[u8]) -> String {
    const HEX: &[u8; 16] = b"0123456789abcdef";
    let mut out = String::with_capacity(bytes.len() * 2);
    for &byte in bytes {
        out.push(HEX[usize::from(byte >> 4)] as char);
        out.push(HEX[usize::from(byte & 0x0f)] as char);
    }
    out
}
