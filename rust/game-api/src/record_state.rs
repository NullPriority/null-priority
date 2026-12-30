//! Verify and reconstruct the authoritative state of a Game Record v3 checkpoint.

mod history;

use crate::checkpoint_io::{
    invalid, is_json_object, is_lowercase_hex_sha256, raw_empty_array, raw_empty_object,
};
use crate::{decision::CheckpointCapability, record_layout::RECORD_SCHEMA_VERSION};
use history::{
    OPPORTUNITIES, OpportunityHistory, OpportunityInput, OpportunityPrefix, authoritative_hash,
    read_opportunities,
};
use ring::digest::{Context, Digest};
use serde::{Deserialize, Serialize};
use serde_json::value::RawValue;
use serde_json::value::to_raw_value;
use std::collections::BTreeMap;
use std::io::{self, BufRead, Cursor};
use std::sync::OnceLock;

type StateMembers = BTreeMap<String, Box<RawValue>>;

#[derive(Deserialize)]
struct Checkpoint {
    schema_version: u32,
    kind: String,
    state_hash: String,
    #[serde(default, deserialize_with = "read_row_count")]
    opportunity_journal_rows: Option<usize>,
    state: StateMembers,
}

// Omitting the extension flag is valid, while a declared null is malformed.
fn read_row_count<'de, D: serde::Deserializer<'de>>(input: D) -> Result<Option<usize>, D::Error> {
    usize::deserialize(input).map(Some)
}

pub struct VerifiedCheckpoint {
    revision: u64,
    state_hash: String,
    members: StateMembers,
    opportunities: Option<OpportunityHistory>,
}

impl std::fmt::Debug for VerifiedCheckpoint {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("VerifiedCheckpoint")
            .field("revision", &self.revision)
            .field("state_hash", &self.state_hash)
            .finish()
    }
}

pub(crate) struct ResidentCheckpointUpdate {
    checkpoint: Checkpoint,
    revision: u64,
    added: Vec<Box<RawValue>>,
    prefix: OpportunityPrefix,
    journal_digest: Context,
}

impl std::fmt::Debug for ResidentCheckpointUpdate {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("ResidentCheckpointUpdate")
            .field("revision", &self.revision)
            .field("added_len", &self.added.len())
            .finish()
    }
}

impl ResidentCheckpointUpdate {
    pub(crate) fn expected_journal_digest(&self) -> Digest {
        self.journal_digest.clone().finish()
    }
}

impl VerifiedCheckpoint {
    pub fn revision(&self) -> u64 {
        self.revision
    }

    pub fn state_hash(&self) -> &str {
        &self.state_hash
    }

    /// Names present in the verified state, including an external opportunity journal.
    pub fn state_member_names(&self) -> impl Iterator<Item = &str> {
        self.members.keys().map(String::as_str).chain(
            self.opportunities
                .as_ref()
                .filter(|_| !self.members.contains_key(OPPORTUNITIES))
                .map(|_| OPPORTUNITIES),
        )
    }

    pub fn state_member(&self, name: &str) -> Option<&RawValue> {
        if name == OPPORTUNITIES
            && let Some(history) = &self.opportunities
        {
            return Some(history.materialized.get_or_init(|| {
                to_raw_value(&history.rows).expect("verified journal rows are JSON")
            }));
        }
        self.members.get(name).map(Box::as_ref)
    }

    pub(crate) fn use_matching_opportunity_journal<R: BufRead>(
        &mut self,
        open_journal: impl FnOnce() -> io::Result<Option<R>>,
    ) -> io::Result<()> {
        let Some(inline) = self.members.get(OPPORTUNITIES) else {
            return Ok(());
        };
        let Ok(rows) = serde_json::from_str::<Vec<&RawValue>>(inline.get()) else {
            return Ok(());
        };
        let mut members = member_refs(&self.members);
        members.remove(OPPORTUNITIES);
        match load_opportunity_history(members, open_journal()?, rows.len(), &self.state_hash) {
            Ok(history) if history.file.line_boundary => {
                self.members.remove(OPPORTUNITIES);
                self.opportunities = Some(history);
            }
            Ok(_) => {}
            // Historical inline records can have an absent or different journal.
            // Keep their verified inline representation in that case.
            Err(error) if error.kind() == io::ErrorKind::InvalidData => {}
            Err(error) => return Err(error),
        }
        Ok(())
    }

    pub(crate) fn prepare_resident_update(
        &self,
        staged: &EncodedCheckpoint,
        game_id: &str,
        opportunity_suffix: &[u8],
    ) -> io::Result<Option<ResidentCheckpointUpdate>> {
        let Some(history) = self
            .opportunities
            .as_ref()
            .filter(|history| history.file.line_boundary)
        else {
            return Ok(None);
        };
        if !opportunity_suffix.is_empty() && !opportunity_suffix.ends_with(b"\n") {
            return Err(invalid(
                "Opportunity journal suffix must end on a line boundary",
            ));
        }
        let (checkpoint, revision) = parse_checkpoint(&staged.bytes, game_id, &staged.state_hash)?;
        let expected = checkpoint
            .opportunity_journal_rows
            .and_then(|count| count.checked_sub(history.rows.len()))
            .ok_or_else(|| invalid("Opportunity journal does not extend its verified prefix"))?;
        let (added, _) = read_opportunities(Some(Cursor::new(opportunity_suffix)), expected)?;
        let members = member_refs(&checkpoint.state);
        let (hash, prefix) = authoritative_hash(
            &members,
            Some(OpportunityInput {
                prior: &history.rows,
                added: &added,
                cached: Some(&history.prefix),
            }),
        )?;
        check_state_hash(&checkpoint.state_hash, &hash)?;
        let mut journal_digest = history.file.digest.clone();
        journal_digest.update(opportunity_suffix);
        Ok(Some(ResidentCheckpointUpdate {
            checkpoint,
            revision,
            added,
            prefix: prefix.expect("external opportunities produce a digest prefix"),
            journal_digest,
        }))
    }

    pub(crate) fn apply_resident_update(&mut self, update: ResidentCheckpointUpdate) {
        let history = self
            .opportunities
            .as_mut()
            .expect("validated resident journal update");
        history.rows.extend(update.added);
        history.materialized.take();
        history.prefix = update.prefix;
        history.file.digest = update.journal_digest;
        self.revision = update.revision;
        self.state_hash = update.checkpoint.state_hash;
        self.members = update.checkpoint.state;
    }

    /// Start a draft from the verified authoritative state. Unknown
    /// compatibility fields carry through without interpretation.
    pub fn draft(&self) -> CheckpointDraft<'_> {
        CheckpointDraft {
            previous: self,
            edits: BTreeMap::new(),
            additions: Vec::new(),
            last_step_skip: None,
        }
    }
}

pub struct CheckpointDraft<'a> {
    previous: &'a VerifiedCheckpoint,
    edits: BTreeMap<String, Option<Box<RawValue>>>,
    additions: Vec<Box<RawValue>>,
    // The event journal is external to checkpoint state. Keep the cursor for
    // consecutive proposals in this draft only, never as a new v3 wire field.
    pub(crate) last_step_skip: Option<(u64, u64)>,
}

pub struct EncodedCheckpoint {
    pub state_hash: String,
    pub bytes: Vec<u8>,
}

impl CheckpointDraft<'_> {
    pub(crate) fn base_state_hash(&self) -> &str {
        self.previous.state_hash()
    }

    pub fn state_member(&self, name: &str) -> Option<&RawValue> {
        self.edits
            .get(name)
            .map_or_else(|| self.previous.state_member(name), |edit| edit.as_deref())
    }

    pub fn set(&mut self, name: &str, value: &impl Serialize) -> io::Result<()> {
        self.update(name, Some(to_raw_value(value).map_err(io::Error::other)?))
    }

    pub fn remove(&mut self, name: &str) -> io::Result<()> {
        self.update(name, None)
    }

    fn update(&mut self, name: &str, value: Option<Box<RawValue>>) -> io::Result<()> {
        if matches!(name, "game_id" | "events" | "capabilities" | OPPORTUNITIES)
            || (name == "revision" && value.is_none())
        {
            return Err(invalid("The checkpoint owner manages this field"));
        }
        self.edits.insert(name.into(), value);
        Ok(())
    }

    pub fn append_opportunity(&mut self, row: &impl Serialize) -> io::Result<()> {
        let raw = to_raw_value(row).map_err(io::Error::other)?;
        if !is_json_object(raw.get()) {
            return Err(invalid("An opportunity journal row must be an object"));
        }
        self.additions.push(raw);
        Ok(())
    }

    /// Retain an existing journal-backed layout. Its new rows must be
    /// committed atomically with this draft before the checkpoint can load.
    pub fn encode(&self) -> io::Result<EncodedCheckpoint> {
        self.encode_with_capabilities(&[])
    }

    pub(crate) fn encode_with_capabilities(
        &self,
        active_capabilities: &[CheckpointCapability<'_>],
    ) -> io::Result<EncodedCheckpoint> {
        let mut members = member_refs(&self.previous.members);
        for (name, value) in &self.edits {
            match value {
                Some(value) => {
                    members.insert(name.as_str(), value.as_ref());
                }
                None => {
                    members.remove(name.as_str());
                }
            }
        }
        let revision: u64 = members
            .get("revision")
            .and_then(|value| serde_json::from_str(value.get()).ok())
            .ok_or_else(|| invalid("Checkpoint revision must be a nonnegative integer"))?;
        if revision < self.previous.revision {
            return Err(invalid("Checkpoint revision cannot go backwards"));
        }
        members.insert("events", raw_empty_array());
        members.insert("capabilities", raw_empty_object());
        let inline;
        let external = self.previous.opportunities.as_ref();
        if external.is_none() && !self.additions.is_empty() {
            let mut rows: Vec<&RawValue> = members
                .get(OPPORTUNITIES)
                .map(|value| serde_json::from_str(value.get()))
                .transpose()
                .map_err(|_| invalid("Invalid opportunity array in the prior checkpoint"))?
                .unwrap_or_default();
            rows.extend(self.additions.iter().map(Box::as_ref));
            inline = to_raw_value(&rows).map_err(io::Error::other)?;
            members.insert(OPPORTUNITIES, inline.as_ref());
        }
        let (state_hash, prefix) = authoritative_hash(
            &members,
            external.map(|history| OpportunityInput {
                prior: &history.rows,
                added: &self.additions,
                cached: Some(&history.prefix),
            }),
        )?;
        let external_rows = prefix.map(|prefix| prefix.count);
        #[derive(Serialize)]
        struct Envelope<'a> {
            schema_version: u32,
            kind: &'static str,
            state_hash: &'a str,
            active_capabilities: &'a [CheckpointCapability<'a>],
            #[serde(skip_serializing_if = "Option::is_none")]
            opportunity_journal_rows: Option<usize>,
            state: BTreeMap<&'a str, &'a RawValue>,
        }
        let bytes = serde_json::to_vec(&Envelope {
            schema_version: RECORD_SCHEMA_VERSION,
            kind: "authoritative-checkpoint",
            state_hash: &state_hash,
            active_capabilities,
            opportunity_journal_rows: external_rows,
            state: members,
        })
        .map_err(io::Error::other)?;
        Ok(EncodedCheckpoint { state_hash, bytes })
    }
}

pub(crate) fn decode_verified<R: BufRead>(
    bytes: &[u8],
    game_id: &str,
    manifest_hash: &str,
    open_opportunities: impl FnOnce() -> io::Result<Option<R>>,
) -> io::Result<VerifiedCheckpoint> {
    let (checkpoint, revision) = parse_checkpoint(bytes, game_id, manifest_hash)?;
    let members = member_refs(&checkpoint.state);
    let opportunities = if let Some(count) = checkpoint.opportunity_journal_rows {
        Some(load_opportunity_history(
            members,
            open_opportunities()?,
            count,
            &checkpoint.state_hash,
        )?)
    } else {
        let (hash, _) = authoritative_hash(&members, None)?;
        check_state_hash(&checkpoint.state_hash, &hash)?;
        None
    };
    Ok(VerifiedCheckpoint {
        revision,
        state_hash: checkpoint.state_hash,
        members: checkpoint.state,
        opportunities,
    })
}

fn load_opportunity_history<R: BufRead>(
    members: BTreeMap<&str, &RawValue>,
    journal: Option<R>,
    count: usize,
    expected_hash: &str,
) -> io::Result<OpportunityHistory> {
    let (rows, file) = read_opportunities(journal, count)?;
    let (hash, prefix) = authoritative_hash(
        &members,
        Some(OpportunityInput {
            prior: &rows,
            added: &[],
            cached: None,
        }),
    )?;
    check_state_hash(expected_hash, &hash)?;
    Ok(OpportunityHistory {
        rows,
        materialized: OnceLock::new(),
        prefix: prefix.expect("external opportunities produce a digest prefix"),
        file,
    })
}

fn parse_checkpoint(
    bytes: &[u8],
    game_id: &str,
    manifest_hash: &str,
) -> io::Result<(Checkpoint, u64)> {
    let checkpoint: Checkpoint =
        serde_json::from_slice(bytes).map_err(|_| invalid("Invalid Game Record checkpoint"))?;
    if checkpoint.schema_version != RECORD_SCHEMA_VERSION
        || checkpoint.kind != "authoritative-checkpoint"
        || !is_lowercase_hex_sha256(manifest_hash)
        || checkpoint.state_hash != manifest_hash
    {
        return Err(invalid(
            "Checkpoint metadata differs from its committed manifest",
        ));
    }
    let saved_game: String = state_member(&checkpoint.state, "game_id")?;
    if saved_game != game_id {
        return Err(invalid("Checkpoint belongs to a different game"));
    }
    let revision = state_member(&checkpoint.state, "revision")?;
    if checkpoint.opportunity_journal_rows.is_some() && checkpoint.state.contains_key(OPPORTUNITIES)
    {
        return Err(invalid(
            "Checkpoint stores opportunities inline and in a journal",
        ));
    }
    Ok((checkpoint, revision))
}

fn check_state_hash(expected: &str, hash: &str) -> io::Result<()> {
    if hash != expected {
        return Err(invalid(
            "Checkpoint state hash does not match its committed payload",
        ));
    }
    Ok(())
}

fn member_refs(members: &StateMembers) -> BTreeMap<&str, &RawValue> {
    members
        .iter()
        .map(|(key, value)| (key.as_str(), value.as_ref()))
        .collect()
}

fn state_member<T: serde::de::DeserializeOwned>(
    members: &StateMembers,
    name: &str,
) -> io::Result<T> {
    members
        .get(name)
        .and_then(|value| serde_json::from_str(value.get()).ok())
        .ok_or_else(|| invalid("Checkpoint is missing a typed state identity"))
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::{Value, json};

    fn wrap_state(state: &Value) -> (String, Vec<u8>) {
        let encoded_state = serde_json::to_vec(state).expect("state JSON");
        let members_owned: StateMembers =
            serde_json::from_slice(&encoded_state).expect("state object");
        let refs = member_refs(&members_owned);
        let (state_hash, _) = authoritative_hash(&refs, None).expect("authoritative hash");
        let envelope = json!({
            "schema_version": RECORD_SCHEMA_VERSION,
            "kind": "authoritative-checkpoint",
            "state_hash": state_hash,
            "active_capabilities": [],
            "state": state,
        });
        let bytes = serde_json::to_vec(&envelope).expect("envelope JSON");
        (state_hash, bytes)
    }

    fn base_state(game_id: &str) -> Value {
        json!({
            "game_id": game_id,
            "revision": 3,
            "events": [{"id": 1, "code": "card.draw.private"}],
            "capabilities": {"p1": "secret-cap-token"},
            "eliminated_players": ["p2"],
            "departed_life": {"p2": -4},
            "exile_links": [{
                "source": {"id": 10, "incarnation": 1},
                "subject": {"id": 11, "incarnation": 2},
                "arrival_event": 7,
                "lifetime": "return_on_source_departure"
            }],
            "event_time_index": {
                "version": "v1",
                "segments": [{"first": 1, "time": {"revision": 1, "turn_sequence": 1, "active_player": 0, "step": "precombat_main", "step_occurrence": 1}}]
            },
            "players": {
                "p1": {
                    "in_game": true,
                    "life": 35,
                    "counters": {"experience": 2, "rad": 1},
                    "commander_damage_received": {"commander:p2:1": 7},
                    "last_upkeep_timestamp": 5
                },
                "p2": {
                    "in_game": false,
                    "life": 0,
                    "counters": {},
                    "commander_damage_received": {},
                    "last_upkeep_timestamp": 2
                }
            },
            "cards": {
                "c1": {"face_down_form": "manifest", "chosen_color": "blue"},
                "c2": {"face_down_form": "morph", "turn_face_up_cost": {"generic": 3}, "chosen_siege_mode": "khans"},
                "c3": {"face_down_form": "disguise", "turn_face_up_cost": {"generic": 2}, "goaded_by": [{"goader": 0, "expiry": {"kind": "rest_of_game"}}]},
                "c4": {"face_down_form": "cloak", "discard_actor": 1},
                "c5": {"face_down_form": "megamorph", "turn_face_up_cost": {"generic": 4}, "madness_redirect": {"mana": {"generic": 1}, "entry_ability": "m1"}},
                "c6": {"object_kind": "card_copy", "types": ["kindred", "enchantment"], "subtypes": ["saga"], "supertypes": ["world"], "keywords": ["ward", "battle_cry"], "counters": {"lore": 2}},
                "c7": {"object_kind": "spell_copy", "types": ["battle"], "battle_protector": "p2", "counters": {"defense": 5}, "alternate_cast": {"cost_option": "escape", "cast_origin": "graveyard", "escape_exiled_ids": ["e1", "e2"]}}
            },
            "action_opportunities": [{"seq": 1}]
        })
    }

    #[test]
    fn inline_round_trip_preserves_extended_fields_and_strips_capabilities() {
        let game_id = "game-state-test";
        let state = base_state(game_id);
        let (hash, bytes) = wrap_state(&state);
        let verified = decode_verified(&bytes, game_id, &hash, || Ok(None::<Cursor<&[u8]>>))
            .expect("verified checkpoint");
        assert_eq!(verified.revision(), 3);
        assert_eq!(verified.state_hash(), hash);

        let mut draft = verified.draft();
        assert!(draft.set("capabilities", &json!({"p1": "x"})).is_err());
        assert!(draft.set("game_id", &json!("other")).is_err());
        assert!(draft.remove("revision").is_err());
        draft.set("revision", &4_u64).expect("bump revision");
        let encoded = draft.encode().expect("encode draft");
        let encoded_text = std::str::from_utf8(&encoded.bytes).expect("utf8");
        assert!(!encoded_text.contains("secret-cap-token"));

        let reopened = decode_verified(
            &encoded.bytes,
            game_id,
            &encoded.state_hash,
            || Ok(None::<Cursor<&[u8]>>),
        )
        .expect("cold reopen");
        assert_eq!(reopened.revision(), 4);
        assert_eq!(
            serde_json::from_str::<Value>(reopened.state_member("eliminated_players").unwrap().get()).unwrap(),
            json!(["p2"])
        );
        assert_eq!(
            serde_json::from_str::<Value>(reopened.state_member("departed_life").unwrap().get()).unwrap(),
            json!({"p2": -4})
        );
        assert_eq!(
            serde_json::from_str::<Value>(reopened.state_member("exile_links").unwrap().get()).unwrap(),
            state["exile_links"]
        );
        assert_eq!(
            serde_json::from_str::<Value>(reopened.state_member("event_time_index").unwrap().get()).unwrap(),
            state["event_time_index"]
        );
        assert_eq!(
            serde_json::from_str::<Value>(reopened.state_member("cards").unwrap().get()).unwrap(),
            state["cards"]
        );
        assert_eq!(
            serde_json::from_str::<Value>(reopened.state_member("players").unwrap().get()).unwrap(),
            state["players"]
        );
        assert_eq!(
            reopened.state_member("capabilities").unwrap().get(),
            "{}"
        );
        assert_eq!(reopened.state_member("events").unwrap().get(), "[]");
    }

    #[test]
    fn tampered_payload_uppercase_hash_and_duplicate_opportunities_rejected() {
        let game_id = "game-state-bad";
        let state = base_state(game_id);
        let (hash, bytes) = wrap_state(&state);
        assert_eq!(
            decode_verified(
                &bytes,
                game_id,
                &hash.to_ascii_uppercase(),
                || Ok(None::<Cursor<&[u8]>>)
            )
            .unwrap_err()
            .kind(),
            io::ErrorKind::InvalidData
        );

        let tampered = String::from_utf8(bytes)
            .expect("utf8")
            .replace("\"life\":35", "\"life\":99");
        assert_eq!(
            decode_verified(tampered.as_bytes(), game_id, &hash, || Ok(None::<Cursor<&[u8]>>))
                .unwrap_err()
                .kind(),
            io::ErrorKind::InvalidData
        );

        let collision = json!({
            "schema_version": RECORD_SCHEMA_VERSION,
            "kind": "authoritative-checkpoint",
            "state_hash": hash,
            "opportunity_journal_rows": 1,
            "state": state,
        });
        let collision_bytes = serde_json::to_vec(&collision).expect("json");
        assert_eq!(
            decode_verified(&collision_bytes, game_id, &hash, || Ok(None::<Cursor<&[u8]>>))
                .unwrap_err()
                .kind(),
            io::ErrorKind::InvalidData
        );
    }

    #[test]
    fn journal_backed_opportunities_round_trip_and_check_line_boundary() {
        let game_id = "game-journal-01";
        let state = base_state(game_id);
        let (hash, bytes) = wrap_state(&state);
        let mut verified = decode_verified(&bytes, game_id, &hash, || Ok(None::<Cursor<&[u8]>>))
            .expect("inline load");
        let initial_journal = b"{\"seq\":1}\n";
        verified
            .use_matching_opportunity_journal(|| Ok(Some(Cursor::new(initial_journal.as_slice()))))
            .expect("switch to external journal");

        let mut draft = verified.draft();
        draft.set("revision", &4_u64).expect("revision");
        draft
            .append_opportunity(&json!({"seq": 2}))
            .expect("append opportunity");
        let encoded = draft.encode().expect("encode journal-backed draft");

        assert_eq!(
            verified
                .prepare_resident_update(&encoded, game_id, br#"{"seq":2}"#)
                .unwrap_err()
                .kind(),
            io::ErrorKind::InvalidData
        );

        let update = verified
            .prepare_resident_update(&encoded, game_id, b"{\"seq\":2}\n")
            .expect("prepare resident update")
            .expect("external journal active");
        verified.apply_resident_update(update);
        assert_eq!(verified.revision(), 4);
        assert_eq!(
            serde_json::from_str::<Value>(
                verified.state_member(OPPORTUNITIES).unwrap().get()
            )
            .unwrap(),
            json!([{"seq": 1}, {"seq": 2}])
        );
    }
}
