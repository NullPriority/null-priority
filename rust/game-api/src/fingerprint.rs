//! Game Record v3-compatible idempotency fingerprints.

use crate::CommandEnvelope;
use crate::checkpoint_io::{
    hex_decode_sha256, hex_encode, sha256_bytes, write_canonical_json,
};
use _quorune_rules_native::canonical_wire::write_string;
use serde_json::value::RawValue;
use std::fmt;

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct RequestFingerprint([u8; 32]);

#[derive(Debug, Eq, PartialEq)]
pub struct FingerprintError;

impl fmt::Display for RequestFingerprint {
    fn fmt(&self, out: &mut fmt::Formatter<'_>) -> fmt::Result {
        out.write_str(&hex_encode(&self.0))
    }
}

impl RequestFingerprint {
    pub fn from_hex(text: &str) -> Option<Self> {
        hex_decode_sha256(text).map(Self)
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

        Ok(RequestFingerprint(sha256_bytes(normalized.as_bytes())))
    }
}

pub(crate) fn write_value(output: &mut String, value: &RawValue) -> Result<(), FingerprintError> {
    write_canonical_json(output, value).map_err(|()| FingerprintError)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::checkpoint_io::sha256_hex;

    fn raw(text: &str) -> &RawValue {
        serde_json::from_str(text).expect("valid raw JSON")
    }

    #[test]
    fn hex_round_trip_and_rejection() {
        let digest = sha256_hex(b"null-priority");
        let parsed = RequestFingerprint::from_hex(&digest).expect("lowercase 64-hex digest");
        assert_eq!(parsed.to_string(), digest);
        assert!(RequestFingerprint::from_hex(&digest.to_ascii_uppercase()).is_none());
        assert!(RequestFingerprint::from_hex(&digest[..63]).is_none());
        assert!(RequestFingerprint::from_hex(&format!("{digest}00")).is_none());
        assert!(RequestFingerprint::from_hex(&format!("{}z", &digest[..63])).is_none());
    }

    #[test]
    fn canonical_json_sorts_keys_normalizes_neg_zero_and_rejects_non_finite() {
        let mut out = String::new();
        write_value(
            &mut out,
            raw(r#"{"z": [true, false, null, -0, 1.5], "a": {"d": 2, "b": "hi"}}"#),
        )
        .expect("canonical value");
        assert_eq!(
            out,
            r#"{"a":{"b":"hi","d":2},"z":[true,false,null,0,1.5]}"#
        );

        let mut overflow = String::new();
        assert_eq!(
            write_value(&mut overflow, raw("1e999")),
            Err(FingerprintError)
        );
    }

    #[test]
    fn request_fingerprint_is_key_order_invariant() {
        let first = CommandEnvelope::decode(
            br#"{
                "protocol_version": "3.0",
                "game_id": "game-1234",
                "command_id": "cmd-1",
                "decision_id": "dec-1",
                "action_id": "pass",
                "capability": "secret-cap-a",
                "expected_view_revision": 4,
                "choices": {"b": 2, "a": -0}
            }"#,
        )
        .expect("valid first envelope");
        let second = CommandEnvelope::decode(
            br#"{
                "choices": {"a": 0, "b": 2},
                "expected_view_revision": 4,
                "capability": "secret-cap-b",
                "action_id": "pass",
                "decision_id": "dec-1",
                "command_id": "cmd-1",
                "game_id": "game-1234",
                "protocol_version": "3.0"
            }"#,
        )
        .expect("valid second envelope");
        assert_eq!(
            first.request_fingerprint().unwrap(),
            second.request_fingerprint().unwrap()
        );
    }
}
