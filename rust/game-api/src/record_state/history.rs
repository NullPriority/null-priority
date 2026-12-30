//! Canonical checkpoint hashing and verified opportunity journal history.

use super::invalid;
use crate::checkpoint_io::{
    hex_encode, is_json_object, raw_empty_array, raw_empty_object, write_canonical_json,
};
use _quorune_rules_native::canonical_wire::write_string;
use ring::digest::{Context, SHA256};
use serde_json::value::RawValue;
use std::collections::BTreeMap;
use std::io::{self, BufRead};
use std::sync::OnceLock;

pub(super) const OPPORTUNITIES: &str = "action_opportunities";

pub(super) struct OpportunityHistory {
    pub(super) rows: Vec<Box<RawValue>>,
    pub(super) materialized: OnceLock<Box<RawValue>>,
    pub(super) prefix: OpportunityPrefix,
    pub(super) file: OpportunityJournal,
}

pub(super) struct OpportunityJournal {
    pub(super) digest: Context,
    pub(super) line_boundary: bool,
}

// A digest of the canonical state through the last opportunity array element.
// Fields sorted before the array must match before reusing the digest.
#[derive(Clone)]
pub(super) struct OpportunityPrefix {
    opening: String,
    digest: Context,
    pub(super) count: usize,
}

pub(super) struct OpportunityInput<'a> {
    pub(super) prior: &'a [Box<RawValue>],
    pub(super) added: &'a [Box<RawValue>],
    pub(super) cached: Option<&'a OpportunityPrefix>,
}

pub(super) fn read_opportunities<R: BufRead>(
    journal: Option<R>,
    expected: usize,
) -> io::Result<(Vec<Box<RawValue>>, OpportunityJournal)> {
    let mut rows = Vec::new();
    let mut file = OpportunityJournal {
        digest: Context::new(&SHA256),
        line_boundary: true,
    };
    if let Some(mut journal) = journal {
        let mut line = String::new();
        while journal.read_line(&mut line)? != 0 {
            file.digest.update(line.as_bytes());
            file.line_boundary = line.ends_with('\n');
            let row = line.trim();
            if !row.is_empty() {
                if rows.len() == expected || !is_json_object(row) {
                    return Err(invalid(
                        "Checkpoint opportunity journal is incomplete or malformed",
                    ));
                }
                rows.push(serde_json::from_str(row).map_err(|_| {
                    invalid("Checkpoint opportunity journal is incomplete or malformed")
                })?);
            }
            line.clear();
        }
    }
    if rows.len() != expected {
        return Err(invalid(
            "Checkpoint opportunity journal is incomplete or malformed",
        ));
    }
    Ok((rows, file))
}

pub(super) fn authoritative_hash(
    members: &BTreeMap<&str, &RawValue>,
    external: Option<OpportunityInput<'_>>,
) -> io::Result<(String, Option<OpportunityPrefix>)> {
    let mut normalized = members.clone();
    normalized.insert("events", raw_empty_array());
    normalized.insert("capabilities", raw_empty_object());
    if normalized
        .get("monarch")
        .is_some_and(|value| value.get() == "null")
    {
        normalized.remove("monarch");
    }

    let mut members = normalized.into_iter().peekable();
    let (mut digest, prefix) = if let Some(input) = external {
        let mut opening = String::from("{");
        while members
            .peek()
            .is_some_and(|(name, _)| *name < OPPORTUNITIES)
        {
            let (name, value) = members.next().expect("peeked state member");
            if opening.len() > 1 {
                opening.push(',');
            }
            write_member(&mut opening, name, value)?;
        }
        if members.peek().is_some_and(|(name, _)| *name == OPPORTUNITIES) {
            return Err(invalid(
                "Checkpoint stores opportunities inline and in a journal",
            ));
        }
        if opening.len() > 1 {
            opening.push(',');
        }
        write_string(&mut opening, OPPORTUNITIES);
        opening.push_str(":[");
        let prefix = build_opportunity_prefix(opening, input)?;
        let mut digest = prefix.digest.clone();
        digest.update(b"]");
        (digest, Some(prefix))
    } else {
        let mut digest = Context::new(&SHA256);
        digest.update(b"{");
        (digest, None)
    };

    let mut buffer = String::new();
    for (index, (name, value)) in members.enumerate() {
        if prefix.is_some() || index != 0 {
            buffer.push(',');
        }
        write_member(&mut buffer, name, value)?;
        digest.update(buffer.as_bytes());
        buffer.clear();
    }
    digest.update(b"}");
    let hash = hex_encode(digest.finish().as_ref());
    Ok((hash, prefix))
}

fn write_member(output: &mut String, name: &str, value: &RawValue) -> io::Result<()> {
    write_string(output, name);
    output.push(':');
    write_canonical_json(output, value)
        .map_err(|()| invalid("Checkpoint contains an invalid canonical value"))
}

fn build_opportunity_prefix(
    opening: String,
    input: OpportunityInput<'_>,
) -> io::Result<OpportunityPrefix> {
    let count = input
        .prior
        .len()
        .checked_add(input.added.len())
        .ok_or_else(|| invalid("Opportunity count overflowed"))?;
    let mut buffer = String::new();
    let mut append = |digest: &mut Context, first: bool, row: &RawValue| {
        if !first {
            digest.update(b",");
        }
        write_canonical_json(&mut buffer, row)
            .map_err(|()| invalid("Invalid canonical opportunity row"))?;
        digest.update(buffer.as_bytes());
        buffer.clear();
        Ok::<_, io::Error>(())
    };
    let mut digest = if let Some(cached) = input
        .cached
        .filter(|cache| cache.count == input.prior.len() && cache.opening == opening)
    {
        cached.digest.clone()
    } else {
        let mut digest = Context::new(&SHA256);
        digest.update(opening.as_bytes());
        for (index, row) in input.prior.iter().enumerate() {
            append(&mut digest, index == 0, row)?;
        }
        digest
    };
    for (index, row) in input.added.iter().enumerate() {
        append(&mut digest, input.prior.is_empty() && index == 0, row)?;
    }
    Ok(OpportunityPrefix {
        opening,
        digest,
        count,
    })
}
