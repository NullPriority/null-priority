//! Canonical identities for the saved rules and their compatibility view.

use super::invalid;
use crate::fingerprint::write_value;
use _quorune_rules_native::canonical_wire::write_string;
use ring::digest::{Context, SHA256};
use serde::{
    Deserialize, Deserializer,
    de::{Error, MapAccess, Visitor},
};
use serde_json::value::RawValue;
use std::{collections::BTreeMap, fmt, io};

pub(super) type Object<'a> = BTreeMap<String, &'a RawValue>;

pub(super) fn object(raw: &RawValue) -> io::Result<Object<'_>> {
    serde_json::from_str::<UniqueObject<'_>>(raw.get())
        .map(|value| value.0)
        .map_err(io::Error::other)
}

struct UniqueObject<'a>(Object<'a>);

impl<'de> Deserialize<'de> for UniqueObject<'de> {
    fn deserialize<D: Deserializer<'de>>(source: D) -> Result<Self, D::Error> {
        struct ObjectVisitor;
        impl<'de> Visitor<'de> for ObjectVisitor {
            type Value = UniqueObject<'de>;

            fn expecting(&self, out: &mut fmt::Formatter<'_>) -> fmt::Result {
                out.write_str("a saved rules object with unique fields")
            }

            fn visit_map<A: MapAccess<'de>>(self, mut map: A) -> Result<Self::Value, A::Error> {
                let mut fields = Object::new();
                while let Some((name, value)) = map.next_entry()? {
                    if fields.insert(name, value).is_some() {
                        return Err(A::Error::custom("duplicate saved rules field"));
                    }
                }
                Ok(UniqueObject(fields))
            }
        }
        source.deserialize_map(ObjectVisitor)
    }
}

pub(super) fn field<'a>(fields: &Object<'a>, name: &str) -> io::Result<&'a RawValue> {
    fields
        .get(name)
        .copied()
        .ok_or_else(|| invalid("Missing saved rules field"))
}

pub(super) fn text(raw: &RawValue) -> io::Result<String> {
    serde_json::from_str(raw.get()).map_err(io::Error::other)
}

pub(super) fn same(left: &RawValue, right: &RawValue) -> io::Result<bool> {
    if left.get() == right.get() {
        return Ok(true);
    }
    let mut left_wire = String::new();
    let mut right_wire = String::new();
    append(&mut left_wire, left)?;
    append(&mut right_wire, right)?;
    Ok(left_wire == right_wire)
}

pub(super) fn verify_alias(fields: &Object<'_>, alias: &RawValue) -> io::Result<()> {
    let saved = object(alias)?;
    if fields.len() != saved.len() {
        return Err(invalid("CardProgram and legacy semantic views disagree"));
    }
    for (key, value) in fields {
        if !same(value, field(&saved, key)?)? {
            return Err(invalid("CardProgram and legacy semantic views disagree"));
        }
    }
    Ok(())
}

pub(super) fn hash_fields(fields: &Object<'_>) -> io::Result<String> {
    let mut digest = Context::new(&SHA256);
    let mut buffer = String::new();
    write_fields(&mut digest, &mut buffer, fields)?;
    Ok(hex(digest))
}

pub(super) fn hash_joined(
    abilities: &[Object<'_>],
    faces: &RawValue,
    residuals: &RawValue,
) -> io::Result<String> {
    let mut digest = Context::new(&SHA256);
    let mut buffer = String::new();
    digest.update(b"{\"abilities\":[");
    for (index, ability) in abilities.iter().enumerate() {
        if index != 0 {
            digest.update(b",");
        }
        write_fields(&mut digest, &mut buffer, ability)?;
    }
    digest.update(b"],\"faces\":");
    append(&mut buffer, faces)?;
    buffer.push_str(",\"residuals\":");
    append(&mut buffer, residuals)?;
    buffer.push('}');
    digest.update(buffer.as_bytes());
    Ok(hex(digest))
}

fn write_fields(digest: &mut Context, buffer: &mut String, fields: &Object<'_>) -> io::Result<()> {
    digest.update(b"{");
    for (index, (key, value)) in fields.iter().enumerate() {
        if index != 0 {
            buffer.push(',');
        }
        write_string(buffer, key);
        buffer.push(':');
        append(buffer, value)?;
        digest.update(buffer.as_bytes());
        buffer.clear();
    }
    digest.update(b"}");
    Ok(())
}

fn append(output: &mut String, value: &RawValue) -> io::Result<()> {
    write_value(output, value).map_err(|_| invalid("Saved rules contain a noncanonical value"))
}

fn hex(digest: Context) -> String {
    digest
        .finish()
        .as_ref()
        .iter()
        .map(|byte| format!("{byte:02x}"))
        .collect()
}

pub(super) fn require_hash(pinned: &str, observed: &str, message: &'static str) -> io::Result<()> {
    if pinned != observed {
        return Err(invalid(message));
    }
    Ok(())
}
