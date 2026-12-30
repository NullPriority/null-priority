//! Admit a verified Stock v3 record before its first ordinary Keep decision.

use std::{
    collections::BTreeMap,
    io::{self, Cursor, Read},
    sync::Arc,
};

use _quorune_rules_native::game::{
    Game,
    artifacts::{CardPrinting, Catalog, RegisteredDeckEntry, RegistrationRole, RulesSetupProfile},
    rules_profile::{RulesProfile, VerifiedStockRuleModes},
    state::{
        GameConfig, OrderedMatchSetup, OrderedSeatSetup, RegisteredCopy, SeatId, Snapshot,
        StockImportOrigin, StockOpeningProof, TraceLevel,
    },
};
use serde::Deserialize;
use serde_json::{Value, json};

use super::{
    dialect::{ConfigMarker, StateMarker},
    verify_manifest_hash_and_game_id,
};
use crate::{
    GameRecordDirectory, VerifiedCheckpoint,
    checkpoint_io::{active, sha256_hex},
    native_record::admission::continuations::opening::read::MulliganStatus,
    native_record_state::{malformed, raw_member, unsupported},
    priority_pump::is_lower_hex,
    record_state::decode_verified,
};

const MAX_CAPSULE_BYTES: usize = 8 * 1024 * 1024;

/// Exact private receipt inputs checked against a digest from the trusted owner.
/// Only a trusted offline record or replay operator supplies the approved digest.
pub struct VerifiedStockOpeningInputs {
    data: OpeningInputs,
    proof: StockOpeningProof,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct OpeningInputs {
    schema: u32,
    source_commit: String,
    source_tree: String,
    capture_sha256: String,
    game_id: String,
    initial_state_hash: String,
    initial_checkpoint: String,
    final_state_hash: String,
    semantics_fingerprint: String,
    record_sha256: BTreeMap<String, String>,
    seats: [SourceSeat; 2],
    chance: Value,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct SourceSeat {
    key: String,
    label: String,
    entries: Vec<RegisteredDeckEntry>,
    objects: Vec<String>,
}

#[derive(Deserialize)]
struct StockPlayer {
    name: String,
    #[serde(default = "active")]
    in_game: bool,
    life: i32,
    max_hand_size: usize,
    mulligans_taken: u32,
    mulligan_penalty: u32,
    mulligan_status: String,
    kept_hand: bool,
    turns_begun: u64,
    zones: BTreeMap<String, Vec<String>>,
}

fn deserialize_present_value<'de, D>(deserializer: D) -> Result<Option<Value>, D::Error>
where
    D: serde::Deserializer<'de>,
{
    Value::deserialize(deserializer).map(Some)
}

#[derive(Deserialize)]
struct StockCard {
    owner: String,
    oracle_id: String,
    zone: String,
    zone_change_counter: u32,
    is_commander: bool,
    commander_designation_id: Option<String>,
    printing: Option<CardPrinting>,
    #[serde(default)]
    is_token: bool,
    #[serde(default)]
    face_down: bool,
    #[serde(default, deserialize_with = "deserialize_present_value")]
    object_kind: Option<Value>,
}

impl VerifiedStockOpeningInputs {
    pub fn verify(bytes: &[u8], approved_sha256: &str) -> io::Result<Self> {
        if bytes.len() > MAX_CAPSULE_BYTES || sha256_hex(bytes) != approved_sha256 {
            return Err(malformed("unapproved stock opening capsule"));
        }
        let data: OpeningInputs = serde_json::from_slice(bytes).map_err(io::Error::other)?;
        if data.schema != 1
            || !is_lower_hex(&data.source_commit, 40)
            || !is_lower_hex(&data.source_tree, 40)
            || !is_lower_hex(&data.capture_sha256, 64)
            || !is_lower_hex(&data.initial_state_hash, 64)
            || !is_lower_hex(&data.final_state_hash, 64)
            || !is_lower_hex(&data.semantics_fingerprint, 64)
            || data.record_sha256.len() != 4
            || ![
                "initial-checkpoint.json.gz",
                "manifest.json",
                "commands.jsonl",
                "events.jsonl",
            ]
            .iter()
            .all(|name| {
                data.record_sha256
                    .get(*name)
                    .is_some_and(|digest| is_lower_hex(digest, 64))
            })
        {
            return Err(malformed("stock opening capsule identity"));
        }
        let proof = serde_json::from_value(data.chance.clone()).map_err(io::Error::other)?;
        Ok(Self { data, proof })
    }
}

/// Establish a fresh stock-compatible registered opening from a sealed record.
pub fn open_verified_stock_opening(
    directory: &GameRecordDirectory,
    catalog: Arc<Catalog>,
    verified: &VerifiedStockOpeningInputs,
) -> io::Result<Game> {
    let data = &verified.data;
    let manifest = bind_archive(directory, data)?;
    let initial = decode_verified::<Cursor<&[u8]>>(
        data.initial_checkpoint.as_bytes(),
        &data.game_id,
        &data.initial_state_hash,
        || Ok(None),
    )?;
    let (seed, modes) = verify_fresh_profile(&initial, &manifest, &catalog, &data.seats)?;
    verify_original_registration(&initial, &data.seats, &data.chance)?;
    let setup = OrderedMatchSetup {
        game_id: data.game_id.clone(),
        first_player: SeatId(0),
        seed,
        config: GameConfig {
            starting_life: 40,
            opening_hand_size: 7,
            max_hand_size: 7,
            free_mulligans: Some(0),
            first_player_draws_on_turn_one: Some(false),
            priority_controls: true,
            auto_pass_empty_priority: Some(true),
            manual_active_main_phase: Some(true),
            realistic_mulligan_guard: false,
            trace_level: TraceLevel::Debug,
            setup_profile: RulesSetupProfile::CommanderDuel,
            ..GameConfig::default()
        },
        players: data
            .seats
            .iter()
            .map(|seat| OrderedSeatSetup {
                label: seat.label.clone(),
                entries: seat.entries.clone(),
            })
            .collect(),
    };
    let origin = StockImportOrigin::new(initial.state_hash().to_owned(), initial.revision())
        .map_err(io::Error::other)?;
    Game::from_verified_stock_opening(catalog, setup, origin, modes, verified.proof.clone())
        .map_err(io::Error::other)
}

/// Restore a native snapshot against the separately re-established stock opening.
pub fn restore_verified_stock_opening_snapshot(
    directory: &GameRecordDirectory,
    catalog: Arc<Catalog>,
    verified: &VerifiedStockOpeningInputs,
    snapshot: Snapshot,
) -> io::Result<Game> {
    let anchor = open_verified_stock_opening(directory, Arc::clone(&catalog), verified)?;
    Game::restore_with_verified_stock_anchor(catalog, snapshot, &anchor).map_err(io::Error::other)
}

fn bind_archive(directory: &GameRecordDirectory, data: &OpeningInputs) -> io::Result<Value> {
    let manifest = directory.read_manifest()?;
    verify_manifest_hash_and_game_id(
        &manifest,
        &data.game_id,
        &data.final_state_hash,
        "stock opening archive lineage",
    )?;
    if manifest["semantics_fingerprint"] != data.semantics_fingerprint
        || manifest["record_schema_version"] != 3
        || manifest["replay"]["mode"] != "command_replay"
        || sha256_hex(&directory.read_initial_checkpoint()?)
            != data.record_sha256["initial-checkpoint.json.gz"]
        || directory.read_verified_checkpoint()?.state_hash() != data.final_state_hash
    {
        return Err(malformed("stock opening archive lineage"));
    }
    for name in ["commands.jsonl", "events.jsonl"] {
        let journal = directory
            .open_journal(name)?
            .ok_or_else(|| malformed("stock opening journal"))?;
        let mut bytes = Vec::new();
        journal
            .take(MAX_CAPSULE_BYTES as u64 + 1)
            .read_to_end(&mut bytes)?;
        if bytes.len() > MAX_CAPSULE_BYTES || sha256_hex(&bytes) != data.record_sha256[name] {
            return Err(malformed("stock opening journal digest"));
        }
    }
    Ok(manifest)
}

fn verify_fresh_profile(
    checkpoint: &VerifiedCheckpoint,
    manifest: &Value,
    catalog: &Catalog,
    seats: &[SourceSeat; 2],
) -> io::Result<(u64, VerifiedStockRuleModes)> {
    let config: Value = raw_member(checkpoint, "config")?;
    let pending: Value = raw_member(checkpoint, "pending_decision")?;
    let seed = config["seed"]
        .as_u64()
        .ok_or_else(|| malformed("stock opening seed"))?;
    let turn_order = json!([seats[0].key, seats[1].key]);
    if checkpoint.revision() != 0
        || raw_member::<u64>(checkpoint, "turn_sequence")? != 0
        || raw_member::<u64>(checkpoint, "mulligan_round")? != 1
        || raw_member::<Value>(checkpoint, "current_turn")? != Value::Null
        || raw_member::<Value>(checkpoint, "turn_order")? != turn_order
        || manifest["turn_order"] != turn_order
        || manifest["seed"] != seed
        || manifest["format"]["first_player_draws"] != false
        || manifest["format"]["free_mulligans"] != 0
        || pending["actors"] != json!([seats[0].key])
        || pending["kind"] != "mulligan.declare"
        || pending["role"] != "pilot"
        || pending["created_revision"] != 0
        || pending["allowed_actions"] != json!(["keep", "mulligan"])
        || !raw_member::<Vec<Value>>(checkpoint, "stack")?.is_empty()
        || !raw_member::<Vec<String>>(checkpoint, "eliminated_players")?.is_empty()
    {
        return Err(unsupported("verified stock fresh opening boundary"));
    }
    for (key, expected) in [
        ("format_name", json!("commander")),
        ("profile", json!("commander_duel")),
        ("review_profile", json!("commander_review")),
        ("starting_life", json!(40)),
        ("opening_hand_size", json!(7)),
        ("free_mulligans", Value::Null),
        ("first_player_draws_on_turn_one", Value::Null),
        ("commander_damage_to_lose", json!(21)),
        ("poison_to_lose", json!(10)),
        ("max_players", json!(6)),
        ("semantic_policy", json!("trusted_only")),
        ("trace_level", json!("debug")),
        ("hidden_information_mode", json!("seat-projected")),
        ("priority_optimization", json!("conservative-yield")),
        ("realistic_mulligan_guard", json!(false)),
        // Aligned with `ConfigMarker::MulliganBottomOnKeepVersion.supported_value() == Some(1)`.
        (
            ConfigMarker::MulliganBottomOnKeepVersion.wire_name(),
            json!(
                ConfigMarker::MulliganBottomOnKeepVersion
                    .supported_value()
                    .ok_or_else(|| unsupported("stock opening mulligan_bottom_on_keep_version"))?
            ),
        ),
        (
            ConfigMarker::OpeningDrawStepVersion.wire_name(),
            json!(
                ConfigMarker::OpeningDrawStepVersion
                    .supported_value()
                    .ok_or_else(|| unsupported("stock opening opening_draw_step_version"))?
            ),
        ),
        (
            ConfigMarker::IdenticalTriggerOrderVersion.wire_name(),
            json!(
                ConfigMarker::IdenticalTriggerOrderVersion
                    .supported_value()
                    .ok_or_else(|| unsupported("stock opening identical_trigger_order_version"))?
            ),
        ),
        (
            ConfigMarker::PrioritySpecialActionsVersion.wire_name(),
            json!(
                ConfigMarker::PrioritySpecialActionsVersion
                    .supported_value()
                    .ok_or_else(|| unsupported("stock opening priority_special_actions_version"))?
            ),
        ),
        (
            ConfigMarker::TokenAttackHistoryVersion.wire_name(),
            json!(
                ConfigMarker::TokenAttackHistoryVersion
                    .supported_value()
                    .ok_or_else(|| unsupported("stock opening token_attack_history_version"))?
            ),
        ),
        ("manual_active_main_phase", json!(true)),
        ("auto_pass_empty_priority", json!(true)),
        ("auto_resolve_registered_semantics", json!(true)),
        ("auto_draw", json!(true)),
        ("auto_untap", json!(true)),
        ("strict_mana", json!(true)),
        ("strict_timing", json!(true)),
    ] {
        if config.get(key) != Some(&expected) {
            return Err(unsupported(&format!("stock opening config.{key}")));
        }
    }
    for (key, expected) in [
        (StateMarker::RegisteredIdentityVersion.wire_name(), 1),
        (StateMarker::ControlHistoryVersion.wire_name(), 2),
        (StateMarker::LibrarySelectionKnowledgeVersion.wire_name(), 1),
        (StateMarker::PermanentEntryIdentityVersion.wire_name(), 1),
        (StateMarker::KeywordCounterTimestampVersion.wire_name(), 2),
        (StateMarker::CommanderDamageIdentityVersion.wire_name(), 2),
        (StateMarker::AttackingEntryPublicationVersion.wire_name(), 2),
        (StateMarker::BlockCharacteristicsVersion.wire_name(), 1),
        (StateMarker::UnblockedAttackerEventVersion.wire_name(), 2),
        (StateMarker::NinjutsuBandRetentionVersion.wire_name(), 1),
        (StateMarker::PriorityConcessionStabilizationVersion.wire_name(), 1),
        (StateMarker::PostResolutionPriorityVersion.wire_name(), 1),
        (StateMarker::CastSourcePlacementVersion.wire_name(), 1),
        (StateMarker::TargetAnnouncementTimingVersion.wire_name(), 1),
        (StateMarker::PhasingLifecycleVersion.wire_name(), 3),
        (StateMarker::TokenCopyValueVersion.wire_name(), 1),
        (StateMarker::PredefinedTokenNameVersion.wire_name(), 1),
    ] {
        if raw_member::<u64>(checkpoint, key)? != expected || manifest["format"][key] != expected {
            return Err(unsupported(&format!("stock opening version {key}")));
        }
    }
    if raw_member::<u64>(checkpoint, "qualified_attack_facts_version")? != 3
        || raw_member::<u64>(checkpoint, "legendary_sorcery_rule_version")? != 1
        || manifest["format"]["opening_draw_step_version"] != 1
        || manifest["format"]["upkeep_completion_version"] != 1
        || catalog.schema_version() < 6
    {
        return Err(unsupported("stock opening rule modes"));
    }
    let current = RulesProfile::for_catalog_schema(catalog.schema_version());
    Ok((
        seed,
        VerifiedStockRuleModes {
            state_modes: *current.state_modes(),
            combat_modes: *current.combat_modes(),
            scheduler_modes: *current.scheduler_modes(),
            action_modes: *current.action_modes(),
            layers_modes: *current.layers_modes(),
            token_modes: *current.token_modes(),
        },
    ))
}

fn verify_original_registration(
    initial: &VerifiedCheckpoint,
    seats: &[SourceSeat; 2],
    chance: &Value,
) -> io::Result<()> {
    let players: BTreeMap<String, StockPlayer> = raw_member(initial, "players")?;
    let cards: BTreeMap<String, StockCard> = raw_member(initial, "cards")?;
    if players.len() != 2 || cards.len() != 200 {
        return Err(malformed("stock opening roster size"));
    }
    for (index, seat) in seats.iter().enumerate() {
        let Some(player) = players.get(&seat.key) else {
            return Err(malformed("stock opening registration seat"));
        };
        if player.name != seat.label
            || !player.in_game
            || player.life != 40
            || player.max_hand_size != 7
            || player.mulligans_taken != 0
            || player.mulligan_penalty != 0
            || MulliganStatus::parse_exact(&player.mulligan_status) != Some(MulliganStatus::Pending)
            || player.kept_hand
            || player.turns_begun != 0
            || seat.objects.len() != 100
            || chance["seats"][index]["key"] != seat.key
        {
            return Err(malformed("stock opening player identity or scope"));
        }
        let mut all = BTreeMap::new();
        let copies = seat
            .entries
            .iter()
            .flat_map(|entry| (0..entry.quantity).map(move |copy| (entry, copy)));
        let commander_designation = format!("commander:{}:1", seat.key);
        for ((entry, copy), object) in copies.zip(&seat.objects) {
            let Some(card) = cards.get(object) else {
                return Err(malformed("missing stock physical object"));
            };
            if card.is_token || card.face_down {
                return Err(unsupported(
                    "stock opening cannot contain tokens or face-down cards",
                ));
            }
            // Key omitted -> None (allowed); explicit JSON null -> Some(Value::Null) (malformed).
            match card.object_kind.as_ref() {
                None => {}
                Some(Value::String(kind)) if kind == "card" => {}
                Some(Value::String(kind))
                    if matches!(
                        kind.as_str(),
                        "token" | "copy" | "spell_copy" | "card_copy" | "emblem" | "dungeon"
                    ) =>
                {
                    return Err(unsupported("stock opening object_kind"));
                }
                Some(_) => return Err(malformed("stock opening object_kind")),
            }
            let commander = entry.role == (RegistrationRole::Commander { ordinal: 0 });
            if card.owner != seat.key
                || card.oracle_id != entry.card
                || card.printing != entry.printing
                || card.is_commander != commander
                || card.commander_designation_id.as_deref()
                    != commander.then_some(commander_designation.as_str())
                || all
                    .insert(
                        object,
                        (
                            RegisteredCopy {
                                slot: entry.slot,
                                copy,
                            },
                            card,
                        ),
                    )
                    .is_some()
            {
                return Err(malformed(
                    "stock opening physical card or commander designation",
                ));
            }
        }
        if all.len() != 100
            || seat
                .entries
                .iter()
                .map(|entry| usize::from(entry.quantity))
                .sum::<usize>()
                != 100
        {
            return Err(malformed("stock opening registration width"));
        }
        for zone in ["hand", "library", "command"] {
            let ordered = player
                .zones
                .get(zone)
                .ok_or_else(|| malformed("stock opening dealt zone"))?;
            let expected = &chance["seats"][index][zone];
            let matched = ordered
                .iter()
                .map(|object| {
                    let (copy, card) = all
                        .remove(object)
                        .ok_or_else(|| malformed("stock opening dealt member"))?;
                    if card.zone != zone || card.zone_change_counter != u32::from(zone == "hand") {
                        return Err(malformed("wrong dealt stock occurrence"));
                    }
                    Ok(copy)
                })
                .collect::<io::Result<Vec<_>>>()?;
            if json!(matched) != *expected {
                return Err(malformed("stock opening dealt order"));
            }
        }
        if !all.is_empty()
            || player.zones.iter().any(|(zone, cards)| {
                !matches!(zone.as_str(), "hand" | "library" | "command") && !cards.is_empty()
            })
        {
            return Err(malformed("stock opening unexpected zone contents"));
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn opening_inputs_verify_rejects_bad_digest_schema_and_missing_journal() {
        let hex40 = "a".repeat(40);
        let hex64 = "b".repeat(64);
        let bad_bytes = b"{}";
        assert_eq!(
            VerifiedStockOpeningInputs::verify(bad_bytes, "0000")
                .err()
                .map(|err| err.kind()),
            Some(io::ErrorKind::InvalidData)
        );

        let missing_journal = json!({
            "schema": 1,
            "source_commit": hex40,
            "source_tree": hex40,
            "capture_sha256": hex64,
            "game_id": "g-open",
            "initial_state_hash": hex64,
            "initial_checkpoint": "{}",
            "final_state_hash": hex64,
            "semantics_fingerprint": hex64,
            "record_sha256": {
                "initial-checkpoint.json.gz": hex64,
                "manifest.json": hex64,
                "commands.jsonl": hex64,
            },
            "seats": [
                {"key": "p1", "label": "p1", "entries": [], "objects": []},
                {"key": "p2", "label": "p2", "entries": [], "objects": []},
            ],
            "chance": {},
        });
        let raw = serde_json::to_vec(&missing_journal).unwrap();
        let digest = sha256_hex(&raw);
        assert_eq!(
            VerifiedStockOpeningInputs::verify(&raw, &digest)
                .err()
                .map(|err| err.kind()),
            Some(io::ErrorKind::InvalidData)
        );

        let mut bad_schema = missing_journal;
        bad_schema["schema"] = json!(2);
        let raw2 = serde_json::to_vec(&bad_schema).unwrap();
        let digest2 = sha256_hex(&raw2);
        assert_eq!(
            VerifiedStockOpeningInputs::verify(&raw2, &digest2)
                .err()
                .map(|err| err.kind()),
            Some(io::ErrorKind::InvalidData)
        );
    }

    #[test]
    fn opening_config_markers_match_dialect_supported_values() {
        assert_eq!(ConfigMarker::MulliganBottomOnKeepVersion.supported_value(), Some(1));
        assert_eq!(ConfigMarker::OpeningDrawStepVersion.supported_value(), Some(1));
        assert_eq!(ConfigMarker::IdenticalTriggerOrderVersion.supported_value(), Some(2));
        assert_eq!(ConfigMarker::PrioritySpecialActionsVersion.supported_value(), Some(1));
        assert_eq!(ConfigMarker::TokenAttackHistoryVersion.supported_value(), Some(1));
    }
}
