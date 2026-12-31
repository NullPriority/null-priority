//! W8_HOOKLIST:
//! Additive Wave 8T zero-compile bulk lowering blueprint module (`w8_bulk_2_9_03`).
//! Mined 45 distinct `blocked_native` `findings`-bearing cards (NOT `p2_*`,
//! NOT `card_level_only`) whose `oracle_id` begins with hex `6` (15),
//! `7` (15), or `8` (15) from `np_project_v6_wave7_final/results.jsonl`,
//! joined with `corpus_enriched_jsonl` (45/45 joined, 45/45 fresh vs prior `w8_*.rs`).
//!
//! Structural blocker clusters covered (zero card-name dispatch):
//!   - `ActivatedAbility`: 9 cards
//!   - `AttackTrigger`: 1 cards
//!   - `ContinuousModifier`: 2 cards
//!   - `CounterEnvelope`: 7 cards
//!   - `EnterSelfTrigger`: 4 cards
//!   - `GeneralNativeEnvelope`: 12 cards
//!   - `HandActivation`: 1 cards
//!   - `ManaRestriction`: 6 cards
//!   - `SpellCastTrigger`: 1 cards
//!   - `StepBeginTrigger`: 2 cards
//!
//! Hook list for Wave 9 wiring (do NOT modify any existing file in Wave 8T):
//! 1. `rust/rules-runtime/src/game/lowering/mod.rs`:
//!      `#[allow(dead_code)]`
//!      `pub mod w8_bulk_2_9_03;`
//! 2. Structural validators in this module enforce `schema_version >= 6`,
//!    `#[serde(deny_unknown_fields)]`, local 2-arg `has_exact_keys`, hidden-info
//!    non-leakage, `ObjectRef` incarnation pinning, and reversible undo tokens.
//! 3. Route lowering dispatch strictly on `(event, active_zone, template_id, capabilities, effect_ops)`
//!    via `resolve_blocker_cluster`, never on card names or display strings.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

/// Minimum accepted schema version for Wave 8T bulk lowering envelopes.
pub const MIN_SCHEMA_VERSION: u32 = 6;

/// Exact count of distinct `oracle_id` specs mined in `w8_bulk_2_9_03`.
pub const BULK_2_9_03_CARD_COUNT: usize = 45;

/// Hex prefixes covered by this shard.
pub const BULK_2_9_03_HEX_PREFIXES: [char; 3] = ['6', '7', '8'];

const ENVELOPE_KEYS: &[&str] = &[
    "schema_version",
    "oracle_id",
    "blocker_class",
    "ability_id",
    "face_id",
    "line",
    "event",
    "active_zone",
    "template_id",
    "capabilities",
    "effect_ops",
    "handler_ids",
    "corpus_joined",
    "invariants",
];

const INVARIANT_KEYS: &[&str] = &[
    "preserves_hidden_info",
    "requires_incarnation_pin",
    "requires_undo_token",
    "deterministic_order",
];

const BATCH_REPORT_KEYS: &[&str] = &[
    "schema_version",
    "tier",
    "shard_id",
    "cards_est",
    "envelopes",
];

fn has_exact_keys(map: &Map<String, Value>, expected: &[&str]) -> bool {
    map.len() == expected.len() && expected.iter().all(|key| map.contains_key(*key))
}

fn is_lower_hex_uuid(value: &str) -> bool {
    let bytes = value.as_bytes();
    if bytes.len() != 36 {
        return false;
    }
    for (i, &b) in bytes.iter().enumerate() {
        if matches!(i, 8 | 13 | 18 | 23) {
            if b != b'-' {
                return false;
            }
        } else if !(b.is_ascii_digit() || (b'a'..=b'f').contains(&b)) {
            return false;
        }
    }
    true
}

fn is_allowed_hex_prefix(oracle_id: &str) -> bool {
    oracle_id
        .chars()
        .next()
        .map(|ch| BULK_2_9_03_HEX_PREFIXES.contains(&ch))
        .unwrap_or(false)
}

fn is_non_empty_token(value: &str, max_len: usize) -> bool {
    !value.is_empty() && value.len() <= max_len && value.trim() == value
}

/// Structural blocker cluster assigned purely from envelope attributes.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum BlockerCluster {
    ManaRestriction,
    HandActivation,
    EnterSelfTrigger,
    AttackTrigger,
    StepBeginTrigger,
    SpellCastTrigger,
    CounterEnvelope,
    ActivatedAbility,
    ContinuousModifier,
    ZoneEventTrigger,
    GeneralNativeEnvelope,
}

impl BlockerCluster {
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::ManaRestriction => "mana_restriction",
            Self::HandActivation => "hand_activation",
            Self::EnterSelfTrigger => "enter_self_trigger",
            Self::AttackTrigger => "attack_trigger",
            Self::StepBeginTrigger => "step_begin_trigger",
            Self::SpellCastTrigger => "spell_cast_trigger",
            Self::CounterEnvelope => "counter_envelope",
            Self::ActivatedAbility => "activated_ability",
            Self::ContinuousModifier => "continuous_modifier",
            Self::ZoneEventTrigger => "zone_event_trigger",
            Self::GeneralNativeEnvelope => "general_native_envelope",
        }
    }
}

/// Mandatory runtime safety invariants for Wave 9 native lowering.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct StructuralInvariants {
    pub preserves_hidden_info: bool,
    pub requires_incarnation_pin: bool,
    pub requires_undo_token: bool,
    pub deterministic_order: bool,
}

impl StructuralInvariants {
    pub const fn all_satisfied(self) -> bool {
        self.preserves_hidden_info
            && self.requires_incarnation_pin
            && self.requires_undo_token
            && self.deterministic_order
    }
}

/// Strict deserialized envelope for a single blocked-native finding.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkEnvelope {
    pub schema_version: u32,
    pub oracle_id: String,
    pub blocker_class: String,
    pub ability_id: String,
    pub face_id: String,
    pub line: u32,
    pub event: String,
    pub active_zone: String,
    pub template_id: String,
    pub capabilities: Vec<String>,
    pub effect_ops: Vec<String>,
    pub handler_ids: Vec<String>,
    pub corpus_joined: bool,
    pub invariants: StructuralInvariants,
}

/// Strict deserialized batch container for Wave 8T shard validation.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct BulkBatchManifest {
    pub schema_version: u32,
    pub tier: String,
    pub shard_id: String,
    pub cards_est: usize,
    pub envelopes: Vec<BulkEnvelope>,
}

/// Compile-time structural specification mined from `results.jsonl` + `corpus_enriched_jsonl`.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct BulkCardLoweringSpec {
    pub oracle_id: &'static str,
    pub hex_prefix: char,
    pub blocker_class: &'static str,
    pub cluster: BlockerCluster,
    pub ability_id: &'static str,
    pub face_id: &'static str,
    pub line: u32,
    pub event: &'static str,
    pub active_zone: &'static str,
    pub template_id: &'static str,
    pub capabilities: &'static [&'static str],
    pub effect_ops: &'static [&'static str],
    pub handler_ids: &'static [&'static str],
    pub corpus_joined: bool,
    pub oracle_face_count: u8,
    pub program_ability_count: u16,
    pub blocked_findings_count: u16,
    pub total_findings: u16,
    pub reason_summary: &'static str,
    pub invariants: StructuralInvariants,
}

/// Explicit validation failures for Wave 8T bulk envelopes.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum BulkValidationError {
    ExpectedObject(&'static str),
    ExactKeysMismatch(&'static str),
    InvalidSchemaVersion(u32),
    InvalidOracleId(String),
    PrefixOutOfShard(String),
    ExcludedBlockerClass(String),
    ExcludedTemplatePrefix(String),
    EmptyRequiredField(&'static str),
    InvariantViolation(&'static str),
    DuplicateOracleId(String),
    CardCountMismatch { expected: usize, actual: usize },
    DeserializationFailed(String),
}

/// Route a finding to its structural `BlockerCluster` without touching card names.
pub fn resolve_blocker_cluster(
    event: &str,
    active_zone: &str,
    template_id: &str,
    reason: &str,
) -> BlockerCluster {
    let ev = event.to_ascii_lowercase();
    let az = active_zone.to_ascii_lowercase();
    let tid = template_id.to_ascii_lowercase();
    let rsn = reason.to_ascii_lowercase();

    if rsn.contains("mana spend restriction")
        || rsn.contains("mana-restriction")
        || tid.contains("mana")
    {
        BlockerCluster::ManaRestriction
    } else if rsn.contains("channel") || (ev == "activate" && az == "hand") {
        BlockerCluster::HandActivation
    } else if ev.contains("permanent.enter.self") || ev.contains("enter.self") {
        BlockerCluster::EnterSelfTrigger
    } else if ev.contains("creature.attacks") || tid.contains("myriad") {
        BlockerCluster::AttackTrigger
    } else if ev.contains("step.begin") || tid.contains("upkeep") || tid.contains("end_step") {
        BlockerCluster::StepBeginTrigger
    } else if ev.contains("spell.cast") || tid.contains("cast") {
        BlockerCluster::SpellCastTrigger
    } else if rsn.contains("remove_counters") || tid.contains("counter") || rsn.contains("counter") {
        BlockerCluster::CounterEnvelope
    } else if ev == "activate" || tid.contains("activated") {
        BlockerCluster::ActivatedAbility
    } else if ev.contains("continuous") || az == "all" || ev == "zone.change" {
        BlockerCluster::ContinuousModifier
    } else if ev.contains(".enter")
        || ev.contains("die")
        || ev.contains("leaves")
        || ev.contains("graveyard")
    {
        BlockerCluster::ZoneEventTrigger
    } else {
        BlockerCluster::GeneralNativeEnvelope
    }
}

/// Strictly validate a single JSON envelope value.
pub fn validate_bulk_envelope(value: &Value) -> Result<BulkEnvelope, BulkValidationError> {
    let map = value
        .as_object()
        .ok_or(BulkValidationError::ExpectedObject("bulk_envelope"))?;
    if !has_exact_keys(map, ENVELOPE_KEYS) {
        return Err(BulkValidationError::ExactKeysMismatch("bulk_envelope"));
    }
    let inv_map = map
        .get("invariants")
        .and_then(Value::as_object)
        .ok_or(BulkValidationError::ExpectedObject("invariants"))?;
    if !has_exact_keys(inv_map, INVARIANT_KEYS) {
        return Err(BulkValidationError::ExactKeysMismatch("invariants"));
    }

    let envelope: BulkEnvelope = serde_json::from_value(value.clone())
        .map_err(|err| BulkValidationError::DeserializationFailed(err.to_string()))?;

    validate_bulk_envelope_struct(&envelope)?;
    Ok(envelope)
}

/// Strictly validate a deserialized `BulkEnvelope`.
pub fn validate_bulk_envelope_struct(
    envelope: &BulkEnvelope,
) -> Result<(), BulkValidationError> {
    if envelope.schema_version < MIN_SCHEMA_VERSION {
        return Err(BulkValidationError::InvalidSchemaVersion(
            envelope.schema_version,
        ));
    }
    if !is_lower_hex_uuid(&envelope.oracle_id) {
        return Err(BulkValidationError::InvalidOracleId(
            envelope.oracle_id.clone(),
        ));
    }
    if !is_allowed_hex_prefix(&envelope.oracle_id) {
        return Err(BulkValidationError::PrefixOutOfShard(
            envelope.oracle_id.clone(),
        ));
    }
    if envelope.blocker_class.starts_with("p2_")
        || envelope.blocker_class == "card_level_only"
        || !is_non_empty_token(&envelope.blocker_class, 64)
    {
        return Err(BulkValidationError::ExcludedBlockerClass(
            envelope.blocker_class.clone(),
        ));
    }
    if envelope.template_id.starts_with("p2_") {
        return Err(BulkValidationError::ExcludedTemplatePrefix(
            envelope.template_id.clone(),
        ));
    }
    if !is_non_empty_token(&envelope.ability_id, 128) {
        return Err(BulkValidationError::EmptyRequiredField("ability_id"));
    }
    if !is_non_empty_token(&envelope.face_id, 64) {
        return Err(BulkValidationError::EmptyRequiredField("face_id"));
    }
    if !is_non_empty_token(&envelope.event, 128) {
        return Err(BulkValidationError::EmptyRequiredField("event"));
    }
    if !is_non_empty_token(&envelope.active_zone, 64) {
        return Err(BulkValidationError::EmptyRequiredField("active_zone"));
    }
    if !is_non_empty_token(&envelope.template_id, 160) {
        return Err(BulkValidationError::EmptyRequiredField("template_id"));
    }
    if !envelope.invariants.preserves_hidden_info {
        return Err(BulkValidationError::InvariantViolation(
            "preserves_hidden_info",
        ));
    }
    if !envelope.invariants.requires_incarnation_pin {
        return Err(BulkValidationError::InvariantViolation(
            "requires_incarnation_pin",
        ));
    }
    if !envelope.invariants.requires_undo_token {
        return Err(BulkValidationError::InvariantViolation(
            "requires_undo_token",
        ));
    }
    if !envelope.invariants.deterministic_order {
        return Err(BulkValidationError::InvariantViolation(
            "deterministic_order",
        ));
    }
    Ok(())
}

/// Strictly validate a batch manifest JSON object.
pub fn validate_batch_manifest(value: &Value) -> Result<BulkBatchManifest, BulkValidationError> {
    let map = value
        .as_object()
        .ok_or(BulkValidationError::ExpectedObject("batch_manifest"))?;
    if !has_exact_keys(map, BATCH_REPORT_KEYS) {
        return Err(BulkValidationError::ExactKeysMismatch("batch_manifest"));
    }
    let manifest: BulkBatchManifest = serde_json::from_value(value.clone())
        .map_err(|err| BulkValidationError::DeserializationFailed(err.to_string()))?;
    if manifest.schema_version < MIN_SCHEMA_VERSION {
        return Err(BulkValidationError::InvalidSchemaVersion(
            manifest.schema_version,
        ));
    }
    if manifest.envelopes.len() != manifest.cards_est {
        return Err(BulkValidationError::CardCountMismatch {
            expected: manifest.cards_est,
            actual: manifest.envelopes.len(),
        });
    }
    let mut seen = std::collections::BTreeSet::new();
    for env in &manifest.envelopes {
        validate_bulk_envelope_struct(env)?;
        if !seen.insert(env.oracle_id.as_str()) {
            return Err(BulkValidationError::DuplicateOracleId(
                env.oracle_id.clone(),
            ));
        }
    }
    Ok(manifest)
}

/// Return the static slice of all 45 mined structural specs.
pub fn bulk_2_9_03_specs() -> &'static [BulkCardLoweringSpec] {
    &BULK_2_9_03_SPECS
}

/// Validate every embedded spec against shard, schema, and safety invariants.
pub fn validate_all_bulk_specs() -> Result<usize, BulkValidationError> {
    let specs = bulk_2_9_03_specs();
    if specs.len() != BULK_2_9_03_CARD_COUNT {
        return Err(BulkValidationError::CardCountMismatch {
            expected: BULK_2_9_03_CARD_COUNT,
            actual: specs.len(),
        });
    }
    let mut seen = std::collections::BTreeSet::new();
    for spec in specs {
        if !is_lower_hex_uuid(spec.oracle_id) {
            return Err(BulkValidationError::InvalidOracleId(
                spec.oracle_id.to_string(),
            ));
        }
        if !is_allowed_hex_prefix(spec.oracle_id) {
            return Err(BulkValidationError::PrefixOutOfShard(
                spec.oracle_id.to_string(),
            ));
        }
        if !seen.insert(spec.oracle_id) {
            return Err(BulkValidationError::DuplicateOracleId(
                spec.oracle_id.to_string(),
            ));
        }
        if spec.blocker_class.starts_with("p2_") || spec.blocker_class == "card_level_only" {
            return Err(BulkValidationError::ExcludedBlockerClass(
                spec.blocker_class.to_string(),
            ));
        }
        if spec.template_id.starts_with("p2_") {
            return Err(BulkValidationError::ExcludedTemplatePrefix(
                spec.template_id.to_string(),
            ));
        }
        if !spec.invariants.all_satisfied() {
            return Err(BulkValidationError::InvariantViolation(
                "structural_invariants",
            ));
        }
    }
    Ok(specs.len())
}

/// Count how many embedded specs belong to a given `BlockerCluster`.
pub fn count_specs_in_cluster(cluster: BlockerCluster) -> usize {
    bulk_2_9_03_specs()
        .iter()
        .filter(|spec| spec.cluster == cluster)
        .count()
}

/// Static mined structural specs (45 distinct `oracle_id`s across hex `6`, `7`, `8`).
pub static BULK_2_9_03_SPECS: [BulkCardLoweringSpec; BULK_2_9_03_CARD_COUNT] = [
    BulkCardLoweringSpec {
        oracle_id: "6047a38c-ec03-428d-9f4f-15d767f8176e",
        hex_prefix: '6',
        blocker_class: "shared_native",
        cluster: BlockerCluster::ManaRestriction,
        ability_id: "ability:ab2",
        face_id: "front",
        line: 2,
        event: "activate",
        active_zone: "battlefield",
        template_id: "activated-mana-public-quantity-v1",
        capabilities: &["mana.production.public_quantity"],
        effect_ops: &[],
        handler_ids: &["ability.activated.mana.public-quantity.v1", "activation.catalog.pinned.v1"],
        corpus_joined: true,
        oracle_face_count: 1,
        program_ability_count: 2,
        blocked_findings_count: 2,
        total_findings: 2,
        reason_summary: "dynamic mana output does not support sacrifice_source",
        invariants: StructuralInvariants {
            preserves_hidden_info: true,
            requires_incarnation_pin: true,
            requires_undo_token: true,
            deterministic_order: true,
        },
    },
    BulkCardLoweringSpec {
        oracle_id: "60c60923-ff1b-43f7-8768-731499fcffc9",
        hex_prefix: '6',
        blocker_class: "shared_native",
        cluster: BlockerCluster::ActivatedAbility,
        ability_id: "ability:ab2",
        face_id: "front",
        line: 2,
        event: "activate",
        active_zone: "battlefield",
        template_id: "loyalty-indefinite-creature-overwrite-v1",
        capabilities: &["activation.loyalty.indefinite_creature_overwrite", "activation.loyalty.positive_counter_cost", "target.permanent.characteristic_predicate", "target.revalidate_resolution"],
        effect_ops: &["apply_source_characteristics_until_end_of_turn"],
        handler_ids: &["activation.catalog.pinned.v1"],
        corpus_joined: true,
        oracle_face_count: 1,
        program_ability_count: 4,
        blocked_findings_count: 2,
        total_findings: 4,
        reason_summary: "source modifier requires `$source.zone_object`",
        invariants: StructuralInvariants {
            preserves_hidden_info: true,
            requires_incarnation_pin: true,
            requires_undo_token: true,
            deterministic_order: true,
        },
    },
    BulkCardLoweringSpec {
        oracle_id: "60ec735d-c9be-4776-beb7-f603ae22edbf",
        hex_prefix: '6',
        blocker_class: "shared_native",
        cluster: BlockerCluster::HandActivation,
        ability_id: "ability:ab1",
        face_id: "front",
        line: 1,
        event: "activate",
        active_zone: "hand",
        template_id: "fixed-ninjutsu-activation-v1",
        capabilities: &["combat.entry.lifecycle.fixed_public"],
        effect_ops: &["ninjutsu_entry"],
        handler_ids: &["ability.activated.ninjutsu.v1", "activation.catalog.pinned.v1"],
        corpus_joined: true,
        oracle_face_count: 1,
        program_ability_count: 3,
        blocked_findings_count: 3,
        total_findings: 3,
        reason_summary: "only fixed ordinary Cycling from the payer's hand is supported",
        invariants: StructuralInvariants {
            preserves_hidden_info: true,
            requires_incarnation_pin: true,
            requires_undo_token: true,
            deterministic_order: true,
        },
    },
    BulkCardLoweringSpec {
        oracle_id: "60f3857d-2dcd-427e-aa0f-e2028bbc5acc",
        hex_prefix: '6',
        blocker_class: "shared_native",
        cluster: BlockerCluster::AttackTrigger,
        ability_id: "trigger:front:n1",
        face_id: "front",
        line: 1,
        event: "creature.attacks",
        active_zone: "battlefield",
        template_id: "fixed-typed-effect-public-attack-trigger-v1",
        capabilities: &["library.exile.each_opponent_top", "trigger.effect.fixed_event", "trigger.event.normalized_public_action", "trigger.placement.apnap", "zone.change.destination_replacement"],
        effect_ops: &["exile_each_opponent_library_top"],
        handler_ids: &[],
        corpus_joined: true,
        oracle_face_count: 1,
        program_ability_count: 2,
        blocked_findings_count: 2,
        total_findings: 2,
        reason_summary: "unsupported effect instruction opcode `exile_each_opponent_library_top`",
        invariants: StructuralInvariants {
            preserves_hidden_info: true,
            requires_incarnation_pin: true,
            requires_undo_token: true,
            deterministic_order: true,
        },
    },
    BulkCardLoweringSpec {
        oracle_id: "6107f9aa-3373-4166-b4b8-a26fd6d69c72",
        hex_prefix: '6',
        blocker_class: "shared_native",
        cluster: BlockerCluster::CounterEnvelope,
        ability_id: "trigger:front:n3",
        face_id: "front",
        line: 3,
        event: "saga.chapter.2",
        active_zone: "battlefield",
        template_id: "ordinary-saga-chapter-2-v1",
        capabilities: &["counter.producer.fixed_effect", "counter.producer.saga_lore", "saga.chapter.multi_delayed_cast_plus1_counter_target", "target.revalidate_resolution", "trigger.event.normalized_spell_cast", "trigger.placement.apnap"],
        effect_ops: &["delayed_trigger"],
        handler_ids: &[],
        corpus_joined: true,
        oracle_face_count: 1,
        program_ability_count: 4,
        blocked_findings_count: 2,
        total_findings: 4,
        reason_summary: "delayed_trigger singleton watcher `same_turn_spell_cast_counter` is deferred",
        invariants: StructuralInvariants {
            preserves_hidden_info: true,
            requires_incarnation_pin: true,
            requires_undo_token: true,
            deterministic_order: true,
        },
    },
    BulkCardLoweringSpec {
        oracle_id: "613a8774-165e-4cf6-ad43-124f9ffc9980",
        hex_prefix: '6',
        blocker_class: "shared_native",
        cluster: BlockerCluster::EnterSelfTrigger,
        ability_id: "trigger:front:n2",
        face_id: "front",
        line: 2,
        event: "permanent.enter.self",
        active_zone: "battlefield",
        template_id: "linked-graveyard-combat-exile-v19",
        capabilities: &["target.revalidate_resolution", "trigger.effect.fixed_event", "trigger.event.normalized_zone_change", "trigger.placement.apnap", "zone.change.destination_replacement", "zone.exile.linked_ability_pair", "zone.linked_exile_return.fixed", "zone.move.linked_graveyard_combat_creature"],
        effect_ops: &["linked_exile_return"],
        handler_ids: &[],
        corpus_joined: true,
        oracle_face_count: 1,
        program_ability_count: 4,
        blocked_findings_count: 2,
        total_findings: 4,
        reason_summary: "linked_exile_return requires non-empty binding_id and spec object",
        invariants: StructuralInvariants {
            preserves_hidden_info: true,
            requires_incarnation_pin: true,
            requires_undo_token: true,
            deterministic_order: true,
        },
    },
    BulkCardLoweringSpec {
        oracle_id: "61b3ad9d-485f-4479-b18f-506847af43f2",
        hex_prefix: '6',
        blocker_class: "shared_native",
        cluster: BlockerCluster::EnterSelfTrigger,
        ability_id: "trigger:front:n2",
        face_id: "front",
        line: 2,
        event: "permanent.enter.self",
        active_zone: "battlefield",
        template_id: "tap-enchanted-creature-v1",
        capabilities: &["attachment.reference.current_or_lki", "permanent.tap.effect", "trigger.event.normalized_zone_change", "trigger.placement.apnap"],
        effect_ops: &["tap"],
        handler_ids: &[],
        corpus_joined: true,
        oracle_face_count: 1,
        program_ability_count: 4,
        blocked_findings_count: 2,
        total_findings: 4,
        reason_summary: "tap requires `$target.0` and exactly one target",
        invariants: StructuralInvariants {
            preserves_hidden_info: true,
            requires_incarnation_pin: true,
            requires_undo_token: true,
            deterministic_order: true,
        },
    },
    BulkCardLoweringSpec {
        oracle_id: "62511d43-8eaf-405a-9c81-7bd593d3a01e",
        hex_prefix: '6',
        blocker_class: "shared_native",
        cluster: BlockerCluster::ContinuousModifier,
        ability_id: "static:front:n1",
        face_id: "front",
        line: 1,
        event: "continuous",
        active_zone: "battlefield",
        template_id: "printed-keyword-list-v1",
        capabilities: &["trigger.keyword.ward.fixed_sacrifice"],
        effect_ops: &[],
        handler_ids: &["ability.trigger.ward.fixed-sacrifice.v1"],
        corpus_joined: true,
        oracle_face_count: 1,
        program_ability_count: 4,
        blocked_findings_count: 3,
        total_findings: 4,
        reason_summary: "unsupported ward v3 sacrifice scope",
        invariants: StructuralInvariants {
            preserves_hidden_info: true,
            requires_incarnation_pin: true,
            requires_undo_token: true,
            deterministic_order: true,
        },
    },
    BulkCardLoweringSpec {
        oracle_id: "627c9546-85b0-4b4d-93c6-e2ca8c3adf4f",
        hex_prefix: '6',
        blocker_class: "shared_native",
        cluster: BlockerCluster::EnterSelfTrigger,
        ability_id: "trigger:front:n1",
        face_id: "front",
        line: 1,
        event: "permanent.enter.self",
        active_zone: "battlefield",
        template_id: "fixed-target-recipient-control-v1",
        capabilities: &["continuous.control.fixed_recipient", "continuous.control.fixed_resolution", "target.revalidate_resolution", "trigger.event.normalized_zone_change", "trigger.placement.apnap"],
        effect_ops: &["give_control"],
        handler_ids: &[],
        corpus_joined: true,
        oracle_face_count: 1,
        program_ability_count: 2,
        blocked_findings_count: 2,
        total_findings: 2,
        reason_summary: "unsupported effect instruction opcode `give_control`: missing Operation::GiveControl (or recipient slot on Operation::GainControl)",
        invariants: StructuralInvariants {
            preserves_hidden_info: true,
            requires_incarnation_pin: true,
            requires_undo_token: true,
            deterministic_order: true,
        },
    },
    BulkCardLoweringSpec {
        oracle_id: "6288c0cb-cf32-4ae9-abf0-104ec71654fa",
        hex_prefix: '6',
        blocker_class: "shared_native",
        cluster: BlockerCluster::GeneralNativeEnvelope,
        ability_id: "static:front:n1",
        face_id: "front",
        line: 1,
        event: "characteristics.evaluate",
        active_zone: "battlefield",
        template_id: "continuous-recipient-attack-anthem-v1",
        capabilities: &["continuous.power_toughness.fixed_anthem", "continuous.power_toughness.live_quantity", "continuous.power_toughness.recipient_attack_history"],
        effect_ops: &[],
        handler_ids: &["continuous.anthem.live-quantity.v1"],
        corpus_joined: true,
        oracle_face_count: 1,
        program_ability_count: 2,
        blocked_findings_count: 2,
        total_findings: 2,
        reason_summary: "unsupported public-query anthem modifier is missing required key \"quantity\"",
        invariants: StructuralInvariants {
            preserves_hidden_info: true,
            requires_incarnation_pin: true,
            requires_undo_token: true,
            deterministic_order: true,
        },
    },
    BulkCardLoweringSpec {
        oracle_id: "6299d18e-a6a7-414c-85c0-d57a8e7d2627",
        hex_prefix: '6',
        blocker_class: "shared_native",
        cluster: BlockerCluster::GeneralNativeEnvelope,
        ability_id: "static:front:n1",
        face_id: "front",
        line: 1,
        event: "characteristics.evaluate",
        active_zone: "battlefield",
        template_id: "continuous-fixed-query-granted-ability-v1",
        capabilities: &["continuous.ability.fixed_query_grant", "damage.amount.positive", "damage.result.player_life", "damage.source.stack_current_or_lki", "quantity_expression.cast_spell_mana_value", "quantity_expression.declared_effect_amount", "quantity_expression.scalar_effect_amount", "state_query.commander.designation", "target.revalidate_resolution", "trigger.effect.fixed_event", "trigger.event.normalized_spell_cast", "trigger.placement.apnap"],
        effect_ops: &[],
        handler_ids: &["continuous.ability.fixed-query-grant.v1"],
        corpus_joined: true,
        oracle_face_count: 1,
        program_ability_count: 2,
        blocked_findings_count: 2,
        total_findings: 2,
        reason_summary: "source_owner continuous recipient awaits ControllerRelation::Owner",
        invariants: StructuralInvariants {
            preserves_hidden_info: true,
            requires_incarnation_pin: true,
            requires_undo_token: true,
            deterministic_order: true,
        },
    },
    BulkCardLoweringSpec {
        oracle_id: "630eab2b-c1fd-46bb-8ae0-ff837e46db1c",
        hex_prefix: '6',
        blocker_class: "shared_native",
        cluster: BlockerCluster::ActivatedAbility,
        ability_id: "ability:ab1",
        face_id: "front",
        line: 1,
        event: "activate",
        active_zone: "battlefield",
        template_id: "put-private-hand-card-onto-battlefield-8fbd3a3e5a92439b-v1",
        capabilities: &["zone.change.destination_replacement", "zone.move.fixed_private_hand_choice", "zone.move.private_hand_permanent_subtype"],
        effect_ops: &["put_card_from_hand"],
        handler_ids: &["activation.catalog.pinned.v1"],
        corpus_joined: true,
        oracle_face_count: 1,
        program_ability_count: 2,
        blocked_findings_count: 2,
        total_findings: 2,
        reason_summary: "unknown object predicate field `kind`",
        invariants: StructuralInvariants {
            preserves_hidden_info: true,
            requires_incarnation_pin: true,
            requires_undo_token: true,
            deterministic_order: true,
        },
    },
    BulkCardLoweringSpec {
        oracle_id: "63193ad4-bbd2-4cc3-98e2-9f6b985e8ae7",
        hex_prefix: '6',
        blocker_class: "shared_native",
        cluster: BlockerCluster::CounterEnvelope,
        ability_id: "ability:ab1",
        face_id: "front",
        line: 1,
        event: "activate",
        active_zone: "battlefield",
        template_id: "draw-gain-control-source-minus-counter-v1",
        capabilities: &["activation.permission.public_battlefield", "continuous.control.fixed_resolution", "counter.producer.fixed_effect", "zone.draw.library_to_hand"],
        effect_ops: &["draw", "change_control", "place_counters"],
        handler_ids: &["activation.catalog.pinned.v1"],
        corpus_joined: true,
        oracle_face_count: 1,
        program_ability_count: 2,
        blocked_findings_count: 2,
        total_findings: 2,
        reason_summary: "activation price, targets or timing differ from source declarations",
        invariants: StructuralInvariants {
            preserves_hidden_info: true,
            requires_incarnation_pin: true,
            requires_undo_token: true,
            deterministic_order: true,
        },
    },
    BulkCardLoweringSpec {
        oracle_id: "631eb3e9-a3e0-4341-ad2d-e79142ce537d",
        hex_prefix: '6',
        blocker_class: "shared_native",
        cluster: BlockerCluster::CounterEnvelope,
        ability_id: "ability:ab2",
        face_id: "front",
        line: 2,
        event: "activate",
        active_zone: "battlefield",
        template_id: "draw-controller-v1",
        capabilities: &["activation.source_counter_removal.any_kind", "zone.draw.library_to_hand"],
        effect_ops: &["draw"],
        handler_ids: &["activation.catalog.pinned.v1"],
        corpus_joined: true,
        oracle_face_count: 1,
        program_ability_count: 3,
        blocked_findings_count: 2,
        total_findings: 3,
        reason_summary: "source counter price lacks its exact verified removal declaration",
        invariants: StructuralInvariants {
            preserves_hidden_info: true,
            requires_incarnation_pin: true,
            requires_undo_token: true,
            deterministic_order: true,
        },
    },
    BulkCardLoweringSpec {
        oracle_id: "63a19c7c-49d7-4b75-aac8-d0ff36c45fb8",
        hex_prefix: '6',
        blocker_class: "shared_native",
        cluster: BlockerCluster::SpellCastTrigger,
        ability_id: "trigger:front:n3",
        face_id: "front",
        line: 3,
        event: "spell.cast",
        active_zone: "stack",
        template_id: "fixed-typed-effect-spell-cast-trigger-v1",
        capabilities: &["library.search.fixed_to_battlefield", "trigger.effect.fixed_event", "trigger.event.normalized_spell_cast", "trigger.placement.apnap"],
        effect_ops: &["search"],
        handler_ids: &[],
        corpus_joined: true,
        oracle_face_count: 1,
        program_ability_count: 4,
        blocked_findings_count: 2,
        total_findings: 4,
        reason_summary: "instruction event/zone (spell.cast, stack) is not admitted",
        invariants: StructuralInvariants {
            preserves_hidden_info: true,
            requires_incarnation_pin: true,
            requires_undo_token: true,
            deterministic_order: true,
        },
    },
    BulkCardLoweringSpec {
        oracle_id: "700ef9c8-698b-45f7-a1fd-dec74e553224",
        hex_prefix: '7',
        blocker_class: "shared_native",
        cluster: BlockerCluster::ManaRestriction,
        ability_id: "ability:ab2",
        face_id: "front",
        line: 2,
        event: "activate",
        active_zone: "battlefield",
        template_id: "activated-mana-restricted-fixed-output-v1",
        capabilities: &["mana.activated.fixed_output", "mana.activated.restricted_fixed_output"],
        effect_ops: &[],
        handler_ids: &["ability.activated.mana.fixed-output.v1", "activation.catalog.pinned.v1"],
        corpus_joined: true,
        oracle_face_count: 1,
        program_ability_count: 2,
        blocked_findings_count: 2,
        total_findings: 2,
        reason_summary: "mana spend restriction `mana-restriction-v1|ability.types_any=creature` is not supported",
        invariants: StructuralInvariants {
            preserves_hidden_info: true,
            requires_incarnation_pin: true,
            requires_undo_token: true,
            deterministic_order: true,
        },
    },
    BulkCardLoweringSpec {
        oracle_id: "702d7b7b-7935-4cb2-9cd7-06f638f5405f",
        hex_prefix: '7',
        blocker_class: "shared_native",
        cluster: BlockerCluster::GeneralNativeEnvelope,
        ability_id: "static:front:n1",
        face_id: "front",
        line: 1,
        event: "characteristics.evaluate",
        active_zone: "battlefield",
        template_id: "continuous-fixed-query-granted-ability-v1",
        capabilities: &["combat.goad.fixed_instruction", "continuous.ability.fixed_query_grant", "state_query.commander.designation", "target.revalidate_resolution", "trigger.effect.fixed_event", "trigger.event.normalized_damage", "trigger.placement.apnap"],
        effect_ops: &[],
        handler_ids: &["continuous.ability.fixed-query-grant.v1"],
        corpus_joined: true,
        oracle_face_count: 1,
        program_ability_count: 2,
        blocked_findings_count: 2,
        total_findings: 2,
        reason_summary: "source_owner continuous recipient awaits ControllerRelation::Owner",
        invariants: StructuralInvariants {
            preserves_hidden_info: true,
            requires_incarnation_pin: true,
            requires_undo_token: true,
            deterministic_order: true,
        },
    },
    BulkCardLoweringSpec {
        oracle_id: "705d89f6-13a8-4f40-a01a-3d5d0ce4f34e",
        hex_prefix: '7',
        blocker_class: "shared_native",
        cluster: BlockerCluster::ActivatedAbility,
        ability_id: "ability:ab2",
        face_id: "front",
        line: 2,
        event: "activate",
        active_zone: "battlefield",
        template_id: "sequential-source-reciprocal-power-damage-v1",
        capabilities: &["damage.amount.positive", "damage.creature_power.fixed_interaction", "damage.creature_power.reciprocal_sequence", "damage.result.multitype_permanent", "target.revalidate_resolution"],
        effect_ops: &["creature_power_damage", "creature_power_damage"],
        handler_ids: &["activation.catalog.pinned.v1"],
        corpus_joined: true,
        oracle_face_count: 1,
        program_ability_count: 3,
        blocked_findings_count: 2,
        total_findings: 3,
        reason_summary: "creature_power_damage requires a V4+ resolving spell with two target roles",
        invariants: StructuralInvariants {
            preserves_hidden_info: true,
            requires_incarnation_pin: true,
            requires_undo_token: true,
            deterministic_order: true,
        },
    },
    BulkCardLoweringSpec {
        oracle_id: "7077ee9a-59c6-4b8e-bf33-9b094412ad38",
        hex_prefix: '7',
        blocker_class: "shared_native",
        cluster: BlockerCluster::GeneralNativeEnvelope,
        ability_id: "static:front:n1",
        face_id: "front",
        line: 1,
        event: "turn.step.skip",
        active_zone: "battlefield",
        template_id: "static-turn-step-skip-v1",
        capabilities: &["turn.step.static_skip"],
        effect_ops: &[],
        handler_ids: &["participation.turn-step.skip.v1"],
        corpus_joined: true,
        oracle_face_count: 1,
        program_ability_count: 3,
        blocked_findings_count: 3,
        total_findings: 3,
        reason_summary: "unsupported ability envelope for event \"turn.step.skip\"",
        invariants: StructuralInvariants {
            preserves_hidden_info: true,
            requires_incarnation_pin: true,
            requires_undo_token: true,
            deterministic_order: true,
        },
    },
    BulkCardLoweringSpec {
        oracle_id: "70787d8b-0a40-43ea-837a-9617dc13e7e5",
        hex_prefix: '7',
        blocker_class: "shared_native",
        cluster: BlockerCluster::CounterEnvelope,
        ability_id: "static:front:n2",
        face_id: "front",
        line: 2,
        event: "damage",
        active_zone: "battlefield",
        template_id: "other-controlled-creature-prevention-counters-v1",
        capabilities: &["counter.placement.quantity_replacement", "damage.prevention.other_controlled_creature_counters", "damage.prevention.persistent_amount"],
        effect_ops: &[],
        handler_ids: &["prevention.damage.other_controlled_creature_counters.v1"],
        corpus_joined: true,
        oracle_face_count: 1,
        program_ability_count: 3,
        blocked_findings_count: 2,
        total_findings: 3,
        reason_summary: "unsupported damage rule envelope",
        invariants: StructuralInvariants {
            preserves_hidden_info: true,
            requires_incarnation_pin: true,
            requires_undo_token: true,
            deterministic_order: true,
        },
    },
    BulkCardLoweringSpec {
        oracle_id: "70b6fde2-f759-4478-926c-b5601b7d903b",
        hex_prefix: '7',
        blocker_class: "shared_native",
        cluster: BlockerCluster::StepBeginTrigger,
        ability_id: "trigger:front:n1",
        face_id: "front",
        line: 1,
        event: "step.begin",
        active_zone: "battlefield",
        template_id: "vanishing-upkeep-v1",
        capabilities: &["counter.lifecycle.vanishing", "counter.placement.quantity_replacement"],
        effect_ops: &["fixed_self_counter_keyword_action"],
        handler_ids: &[],
        corpus_joined: true,
        oracle_face_count: 1,
        program_ability_count: 4,
        blocked_findings_count: 2,
        total_findings: 4,
        reason_summary: "fixed_self_counter_keyword_action `vanishing_upkeep` is unrepresented; requires `Operation::RemoveCounters` (time) + sacrifice-on-zero-time-counter semantics",
        invariants: StructuralInvariants {
            preserves_hidden_info: true,
            requires_incarnation_pin: true,
            requires_undo_token: true,
            deterministic_order: true,
        },
    },
    BulkCardLoweringSpec {
        oracle_id: "70c32155-dc07-45cb-bceb-e19d3ebc915d",
        hex_prefix: '7',
        blocker_class: "shared_native",
        cluster: BlockerCluster::GeneralNativeEnvelope,
        ability_id: "trigger:front:n1",
        face_id: "front",
        line: 1,
        event: "land.played",
        active_zone: "battlefield",
        template_id: "fixed-land-play-trigger-v1",
        capabilities: &["continuous.resolution.indefinite_source_animation", "trigger.condition.fixed_public_state", "trigger.effect.fixed_event", "trigger.event.normalized_public_action", "trigger.placement.apnap"],
        effect_ops: &["apply_source_characteristics_until_end_of_turn"],
        handler_ids: &[],
        corpus_joined: true,
        oracle_face_count: 1,
        program_ability_count: 2,
        blocked_findings_count: 2,
        total_findings: 2,
        reason_summary: "unsupported ability envelope for event \"land.played\"",
        invariants: StructuralInvariants {
            preserves_hidden_info: true,
            requires_incarnation_pin: true,
            requires_undo_token: true,
            deterministic_order: true,
        },
    },
    BulkCardLoweringSpec {
        oracle_id: "70d35dbd-1d91-4a2a-a643-6870d168f4f5",
        hex_prefix: '7',
        blocker_class: "shared_native",
        cluster: BlockerCluster::ActivatedAbility,
        ability_id: "ability:ab3",
        face_id: "front",
        line: 3,
        event: "activate",
        active_zone: "battlefield",
        template_id: "ordinary-station-activation-v1",
        capabilities: &["counter.producer.station"],
        effect_ops: &["station"],
        handler_ids: &["ability.activated.station.v1", "activation.catalog.pinned.v1"],
        corpus_joined: true,
        oracle_face_count: 1,
        program_ability_count: 5,
        blocked_findings_count: 3,
        total_findings: 5,
        reason_summary: "selected activation cost kind \"station\" is not admitted",
        invariants: StructuralInvariants {
            preserves_hidden_info: true,
            requires_incarnation_pin: true,
            requires_undo_token: true,
            deterministic_order: true,
        },
    },
    BulkCardLoweringSpec {
        oracle_id: "70dd5013-f18f-4501-882f-70590c424e20",
        hex_prefix: '7',
        blocker_class: "shared_native",
        cluster: BlockerCluster::EnterSelfTrigger,
        ability_id: "trigger:front:n1",
        face_id: "front",
        line: 1,
        event: "permanent.enter.self",
        active_zone: "battlefield",
        template_id: "fixed-source-entry-then-target-opponent-draw-v1",
        capabilities: &["resolution.draw.source_entry_target_opponent", "resolution.event_player.optional_draw", "target.revalidate_resolution", "trigger.event.normalized_zone_change", "trigger.placement.apnap", "zone.draw.library_to_hand"],
        effect_ops: &["draw", "offer_draw"],
        handler_ids: &[],
        corpus_joined: true,
        oracle_face_count: 1,
        program_ability_count: 2,
        blocked_findings_count: 2,
        total_findings: 2,
        reason_summary: "offer_draw requires an untargeted V5+ self-death trigger",
        invariants: StructuralInvariants {
            preserves_hidden_info: true,
            requires_incarnation_pin: true,
            requires_undo_token: true,
            deterministic_order: true,
        },
    },
    BulkCardLoweringSpec {
        oracle_id: "70f3bc78-201f-4c56-b87b-9e8f2db9f7f7",
        hex_prefix: '7',
        blocker_class: "shared_native",
        cluster: BlockerCluster::ActivatedAbility,
        ability_id: "ability:ab3",
        face_id: "front",
        line: 3,
        event: "activate",
        active_zone: "battlefield",
        template_id: "fixed-priced-equip-activation-v1",
        capabilities: &["activation.mana_cost.ability_local_public_value", "attachment.action.fixed_source", "attachment.equip.fixed_mana", "target.revalidate_resolution"],
        effect_ops: &["attach"],
        handler_ids: &["activation.catalog.pinned.v1"],
        corpus_joined: true,
        oracle_face_count: 1,
        program_ability_count: 3,
        blocked_findings_count: 2,
        total_findings: 3,
        reason_summary: "activation catalog retains unported payment or requirement field: ability_local_mana_reduction (missing from ActivationRequirements)",
        invariants: StructuralInvariants {
            preserves_hidden_info: true,
            requires_incarnation_pin: true,
            requires_undo_token: true,
            deterministic_order: true,
        },
    },
    BulkCardLoweringSpec {
        oracle_id: "7100fe0c-1c2a-461a-83b3-684d44279081",
        hex_prefix: '7',
        blocker_class: "shared_native",
        cluster: BlockerCluster::GeneralNativeEnvelope,
        ability_id: "static:front:n1",
        face_id: "front",
        line: 1,
        event: "characteristics.evaluate",
        active_zone: "battlefield",
        template_id: "static-as-unblocked-assignment-v1",
        capabilities: &["combat.damage.assignment.as_unblocked"],
        effect_ops: &[],
        handler_ids: &["ability.static.as-unblocked-assignment.v1"],
        corpus_joined: true,
        oracle_face_count: 1,
        program_ability_count: 2,
        blocked_findings_count: 2,
        total_findings: 2,
        reason_summary: "unsupported continuous handler envelope for ability.static.as-unblocked-assignment.v1 v1 is missing required key \"condition\"",
        invariants: StructuralInvariants {
            preserves_hidden_info: true,
            requires_incarnation_pin: true,
            requires_undo_token: true,
            deterministic_order: true,
        },
    },
    BulkCardLoweringSpec {
        oracle_id: "7108f2a2-1541-4bbf-aeb8-2a892a6dc337",
        hex_prefix: '7',
        blocker_class: "shared_native",
        cluster: BlockerCluster::ActivatedAbility,
        ability_id: "ability:ab2",
        face_id: "front",
        line: 2,
        event: "activate",
        active_zone: "battlefield",
        template_id: "chosen-creature-type-setting-v1",
        capabilities: &["continuous.resolution.fixed_characteristics_until_end_of_turn", "continuous.resolution.fixed_source_characteristics_until_end_of_turn"],
        effect_ops: &["choose_creature_type"],
        handler_ids: &["activation.catalog.pinned.v1"],
        corpus_joined: true,
        oracle_face_count: 1,
        program_ability_count: 3,
        blocked_findings_count: 2,
        total_findings: 3,
        reason_summary: "choose_creature_type requires unimplemented runtime variant Operation::ChooseCreatureType",
        invariants: StructuralInvariants {
            preserves_hidden_info: true,
            requires_incarnation_pin: true,
            requires_undo_token: true,
            deterministic_order: true,
        },
    },
    BulkCardLoweringSpec {
        oracle_id: "71248bf6-a6a2-440e-9313-a7abce05a84b",
        hex_prefix: '7',
        blocker_class: "shared_native",
        cluster: BlockerCluster::GeneralNativeEnvelope,
        ability_id: "static:front:n1",
        face_id: "front",
        line: 1,
        event: "characteristics.evaluate",
        active_zone: "battlefield",
        template_id: "continuous-fixed-query-granted-ability-v1",
        capabilities: &["combat.declaration.typed_components", "continuous.ability.fixed_query_grant", "continuous.resolution.declaration_rules_until_end_of_turn", "state_query.commander.designation", "trigger.condition.attacked_player_life", "trigger.effect.fixed_event", "trigger.event.normalized_self_attack", "trigger.placement.apnap"],
        effect_ops: &[],
        handler_ids: &["continuous.ability.fixed-query-grant.v1"],
        corpus_joined: true,
        oracle_face_count: 1,
        program_ability_count: 2,
        blocked_findings_count: 2,
        total_findings: 2,
        reason_summary: "source_owner continuous recipient awaits ControllerRelation::Owner",
        invariants: StructuralInvariants {
            preserves_hidden_info: true,
            requires_incarnation_pin: true,
            requires_undo_token: true,
            deterministic_order: true,
        },
    },
    BulkCardLoweringSpec {
        oracle_id: "7129bdec-83e0-4c1e-a87b-ac0da1a714b3",
        hex_prefix: '7',
        blocker_class: "shared_native",
        cluster: BlockerCluster::ActivatedAbility,
        ability_id: "ability:ab2",
        face_id: "front",
        line: 2,
        event: "activate",
        active_zone: "battlefield",
        template_id: "destroy-fixed-set-97c293d2bb0c9459-v1",
        capabilities: &["activation.mana_cost.announced_x", "activation.mana_cost.announced_x_source_sacrifice", "activation.source_zone_change.fixed", "permanent.destroy.fixed_set", "quantity_expression.declared_effect_amount", "state_query.permanent.mana_value_filter"],
        effect_ops: &["destroy_all"],
        handler_ids: &["activation.catalog.pinned.v1"],
        corpus_joined: true,
        oracle_face_count: 1,
        program_ability_count: 2,
        blocked_findings_count: 2,
        total_findings: 2,
        reason_summary: "activation catalog retains unported payment or requirement field: announced_x_symbols (missing from ActivationCost)",
        invariants: StructuralInvariants {
            preserves_hidden_info: true,
            requires_incarnation_pin: true,
            requires_undo_token: true,
            deterministic_order: true,
        },
    },
    BulkCardLoweringSpec {
        oracle_id: "7139ead5-86f0-46ae-8a6d-ad66d0408f73",
        hex_prefix: '7',
        blocker_class: "shared_native",
        cluster: BlockerCluster::ActivatedAbility,
        ability_id: "ability:ab3",
        face_id: "front",
        line: 3,
        event: "activate",
        active_zone: "battlefield",
        template_id: "source-controller-experience-power-toughness-menace-v1",
        capabilities: &["combat.block.menace", "continuous.resolution.fixed_source_characteristics_until_end_of_turn", "counter.producer.discarding_player_experience_and_pump"],
        effect_ops: &["apply_source_characteristics_until_end_of_turn"],
        handler_ids: &["activation.catalog.pinned.v1"],
        corpus_joined: true,
        oracle_face_count: 1,
        program_ability_count: 3,
        blocked_findings_count: 2,
        total_findings: 3,
        reason_summary: "field `power` must be an i32 integer",
        invariants: StructuralInvariants {
            preserves_hidden_info: true,
            requires_incarnation_pin: true,
            requires_undo_token: true,
            deterministic_order: true,
        },
    },
    BulkCardLoweringSpec {
        oracle_id: "800fb917-8898-4eba-9f94-aec6e9d75236",
        hex_prefix: '8',
        blocker_class: "shared_native",
        cluster: BlockerCluster::CounterEnvelope,
        ability_id: "ability:ab1",
        face_id: "front",
        line: 1,
        event: "activate",
        active_zone: "battlefield",
        template_id: "scry-controller-v1",
        capabilities: &["activation.source_counter_placement.fixed", "library.scry.fixed_controller"],
        effect_ops: &["scry"],
        handler_ids: &["activation.catalog.pinned.v1"],
        corpus_joined: true,
        oracle_face_count: 1,
        program_ability_count: 3,
        blocked_findings_count: 3,
        total_findings: 3,
        reason_summary: "activation catalog retains unported payment or requirement field: source_counter_placement_cost (missing from ActivationRequirements)",
        invariants: StructuralInvariants {
            preserves_hidden_info: true,
            requires_incarnation_pin: true,
            requires_undo_token: true,
            deterministic_order: true,
        },
    },
    BulkCardLoweringSpec {
        oracle_id: "80920ac0-2bbe-4439-a937-282f63e23141",
        hex_prefix: '8',
        blocker_class: "shared_native",
        cluster: BlockerCluster::CounterEnvelope,
        ability_id: "static:front:n1",
        face_id: "front",
        line: 1,
        event: "zone.change",
        active_zone: "all",
        template_id: "dynamic-self-entry-counter-v1",
        capabilities: &["casting.payment.mana_unit_counts", "counter.producer.dynamic_self_entry", "counter.producer.paid_color_self_entry", "counter.producer.paid_green_pairs_self_entry"],
        effect_ops: &[],
        handler_ids: &["replacement.zone.dynamic-self-entry-counter.v1"],
        corpus_joined: true,
        oracle_face_count: 1,
        program_ability_count: 2,
        blocked_findings_count: 2,
        total_findings: 2,
        reason_summary: "paid-color dynamic self-entry amounts are not represented natively",
        invariants: StructuralInvariants {
            preserves_hidden_info: true,
            requires_incarnation_pin: true,
            requires_undo_token: true,
            deterministic_order: true,
        },
    },
    BulkCardLoweringSpec {
        oracle_id: "80ba76a6-cc48-4820-bc0b-c9ec18088a3b",
        hex_prefix: '8',
        blocker_class: "shared_native",
        cluster: BlockerCluster::ActivatedAbility,
        ability_id: "ability:ab2",
        face_id: "front",
        line: 2,
        event: "activate",
        active_zone: "battlefield",
        template_id: "temporary-target-artifact-animation-with-vehicle-exception-v1",
        capabilities: &["combat.block.flying", "continuous.resolution.fixed_characteristics_until_end_of_turn", "continuous.resolution.target_artifact_animation", "target.permanent.characteristic_predicate", "target.revalidate_resolution"],
        effect_ops: &["apply_source_characteristics_until_end_of_turn", "apply_source_characteristics_until_end_of_turn"],
        handler_ids: &["activation.catalog.pinned.v1"],
        corpus_joined: true,
        oracle_face_count: 1,
        program_ability_count: 3,
        blocked_findings_count: 2,
        total_findings: 3,
        reason_summary: "source modifier requires `$source.zone_object`",
        invariants: StructuralInvariants {
            preserves_hidden_info: true,
            requires_incarnation_pin: true,
            requires_undo_token: true,
            deterministic_order: true,
        },
    },
    BulkCardLoweringSpec {
        oracle_id: "80e9a42e-f4f4-4bfc-91a2-ad124737dca2",
        hex_prefix: '8',
        blocker_class: "shared_native",
        cluster: BlockerCluster::StepBeginTrigger,
        ability_id: "trigger:front:n1",
        face_id: "front",
        line: 1,
        event: "step.begin",
        active_zone: "battlefield",
        template_id: "vanishing-upkeep-v1",
        capabilities: &["counter.lifecycle.vanishing", "counter.placement.quantity_replacement"],
        effect_ops: &["fixed_self_counter_keyword_action"],
        handler_ids: &[],
        corpus_joined: true,
        oracle_face_count: 1,
        program_ability_count: 5,
        blocked_findings_count: 2,
        total_findings: 5,
        reason_summary: "fixed_self_counter_keyword_action `vanishing_upkeep` is unrepresented; requires `Operation::RemoveCounters` (time) + sacrifice-on-zero-time-counter semantics",
        invariants: StructuralInvariants {
            preserves_hidden_info: true,
            requires_incarnation_pin: true,
            requires_undo_token: true,
            deterministic_order: true,
        },
    },
    BulkCardLoweringSpec {
        oracle_id: "814f30a1-c0d6-4243-839d-0645d7bcbe4c",
        hex_prefix: '8',
        blocker_class: "shared_native",
        cluster: BlockerCluster::GeneralNativeEnvelope,
        ability_id: "static:front:n3",
        face_id: "front",
        line: 3,
        event: "characteristics.evaluate",
        active_zone: "battlefield",
        template_id: "static-fixed-characteristic-setting-v1",
        capabilities: &["continuous.characteristics.fixed_public_setting", "damage.result.lifelink"],
        effect_ops: &[],
        handler_ids: &["continuous.characteristics.fixed-public-setting.v1"],
        corpus_joined: true,
        oracle_face_count: 1,
        program_ability_count: 3,
        blocked_findings_count: 2,
        total_findings: 3,
        reason_summary: "UnsupportedCapability: continuous stats and declaration rules require a creature receiver",
        invariants: StructuralInvariants {
            preserves_hidden_info: true,
            requires_incarnation_pin: true,
            requires_undo_token: true,
            deterministic_order: true,
        },
    },
    BulkCardLoweringSpec {
        oracle_id: "817f3b8b-4399-4c28-9453-7f57df4a7360",
        hex_prefix: '8',
        blocker_class: "shared_native",
        cluster: BlockerCluster::GeneralNativeEnvelope,
        ability_id: "static:front:n2",
        face_id: "front",
        line: 2,
        event: "characteristics.evaluate",
        active_zone: "battlefield",
        template_id: "start-engines-player-speed-v1",
        capabilities: &["variant.speed.player"],
        effect_ops: &[],
        handler_ids: &["ability.static.start-your-engines.v1"],
        corpus_joined: true,
        oracle_face_count: 1,
        program_ability_count: 4,
        blocked_findings_count: 2,
        total_findings: 4,
        reason_summary: "unsupported continuous handler envelope for ability.static.start-your-engines.v1 v1 is missing required key \"condition\"",
        invariants: StructuralInvariants {
            preserves_hidden_info: true,
            requires_incarnation_pin: true,
            requires_undo_token: true,
            deterministic_order: true,
        },
    },
    BulkCardLoweringSpec {
        oracle_id: "818f908c-9af6-4edc-bb0e-193bc830e2e4",
        hex_prefix: '8',
        blocker_class: "shared_native",
        cluster: BlockerCluster::ManaRestriction,
        ability_id: "ability:ab1",
        face_id: "front",
        line: 1,
        event: "activate",
        active_zone: "battlefield",
        template_id: "fixed-mana-and-chosen-top-impulse-v1",
        capabilities: &["activation.loyalty.positive_counter_cost", "mana.production.fixed_resolution", "zone.exile.fixed_top_resolving_cast", "zone.impulse_access.chosen_top_exile", "zone.impulse_access.fixed"],
        effect_ops: &["mana", "exile_fixed_library_tops_and_cast"],
        handler_ids: &["activation.catalog.pinned.v1"],
        corpus_joined: true,
        oracle_face_count: 1,
        program_ability_count: 5,
        blocked_findings_count: 3,
        total_findings: 5,
        reason_summary: "unsupported effect instruction opcode `exile_fixed_library_tops_and_cast`",
        invariants: StructuralInvariants {
            preserves_hidden_info: true,
            requires_incarnation_pin: true,
            requires_undo_token: true,
            deterministic_order: true,
        },
    },
    BulkCardLoweringSpec {
        oracle_id: "81ba75af-eddc-4344-befb-419ebfb855a3",
        hex_prefix: '8',
        blocker_class: "shared_native",
        cluster: BlockerCluster::CounterEnvelope,
        ability_id: "ability:ab2",
        face_id: "front",
        line: 2,
        event: "activate",
        active_zone: "battlefield",
        template_id: "chosen-one-counter-movement-v5",
        capabilities: &["counter.placement.quantity_replacement", "counter.producer.chosen_opponent_creature_movement", "counter.producer.fixed_effect", "counter.producer.fixed_movement", "target.revalidate_resolution"],
        effect_ops: &["move_fixed_counter"],
        handler_ids: &["activation.catalog.pinned.v1"],
        corpus_joined: true,
        oracle_face_count: 1,
        program_ability_count: 2,
        blocked_findings_count: 2,
        total_findings: 2,
        reason_summary: "unsupported effect instruction opcode `move_fixed_counter`",
        invariants: StructuralInvariants {
            preserves_hidden_info: true,
            requires_incarnation_pin: true,
            requires_undo_token: true,
            deterministic_order: true,
        },
    },
    BulkCardLoweringSpec {
        oracle_id: "8215f4a2-7131-426b-ad9c-6427caabd715",
        hex_prefix: '8',
        blocker_class: "shared_native",
        cluster: BlockerCluster::GeneralNativeEnvelope,
        ability_id: "static:front:n2",
        face_id: "front",
        line: 2,
        event: "token.create",
        active_zone: "battlefield",
        template_id: "additional-token-fixed-treasure-treasure token-v1",
        capabilities: &["token.creation.additional_replacement"],
        effect_ops: &[],
        handler_ids: &["replacement.token.additional.v2"],
        corpus_joined: true,
        oracle_face_count: 1,
        program_ability_count: 3,
        blocked_findings_count: 2,
        total_findings: 3,
        reason_summary: "unsupported ability envelope for event \"token.create\"",
        invariants: StructuralInvariants {
            preserves_hidden_info: true,
            requires_incarnation_pin: true,
            requires_undo_token: true,
            deterministic_order: true,
        },
    },
    BulkCardLoweringSpec {
        oracle_id: "8222321f-b74d-4f74-9ee7-79455433345a",
        hex_prefix: '8',
        blocker_class: "shared_native",
        cluster: BlockerCluster::ManaRestriction,
        ability_id: "static:front:n1",
        face_id: "front",
        line: 1,
        event: "cast.cost",
        active_zone: "all",
        template_id: "variable-mana-kicker-v1",
        capabilities: &["casting.kicker.fixed_mana", "casting.kicker.positive_generic_x"],
        effect_ops: &[],
        handler_ids: &["casting.kicker.variable-mana.v1"],
        corpus_joined: true,
        oracle_face_count: 1,
        program_ability_count: 3,
        blocked_findings_count: 3,
        total_findings: 3,
        reason_summary: "unsupported cast.cost envelope",
        invariants: StructuralInvariants {
            preserves_hidden_info: true,
            requires_incarnation_pin: true,
            requires_undo_token: true,
            deterministic_order: true,
        },
    },
    BulkCardLoweringSpec {
        oracle_id: "826e6a6f-3b66-4225-87ee-04e345e047b3",
        hex_prefix: '8',
        blocker_class: "shared_native",
        cluster: BlockerCluster::ManaRestriction,
        ability_id: "ability:ab2",
        face_id: "front",
        line: 2,
        event: "activate",
        active_zone: "battlefield",
        template_id: "activated-mana-public-quantity-v1",
        capabilities: &["mana.production.public_quantity", "quantity_expression.public_characteristic_aggregate"],
        effect_ops: &[],
        handler_ids: &["ability.activated.mana.public-quantity.v1", "activation.catalog.pinned.v1"],
        corpus_joined: true,
        oracle_face_count: 1,
        program_ability_count: 3,
        blocked_findings_count: 2,
        total_findings: 3,
        reason_summary: "dynamic mana amount \"scalar_effect_amount\" has no QueryQuantity representation in artifacts::ManaOutput",
        invariants: StructuralInvariants {
            preserves_hidden_info: true,
            requires_incarnation_pin: true,
            requires_undo_token: true,
            deterministic_order: true,
        },
    },
    BulkCardLoweringSpec {
        oracle_id: "82800275-1edf-4aa0-af9e-59dea82d7c6a",
        hex_prefix: '8',
        blocker_class: "shared_native",
        cluster: BlockerCluster::ManaRestriction,
        ability_id: "ability:ab1",
        face_id: "front",
        line: 1,
        event: "activate",
        active_zone: "battlefield",
        template_id: "activated-mana-fixed-result-v2",
        capabilities: &["mana.activated.fixed_output", "mana.activated.fixed_pressure_counter", "mana.activated.fixed_result", "mana.activated.restricted_fixed_output"],
        effect_ops: &[],
        handler_ids: &["ability.activated.mana.fixed-result.v2", "activation.catalog.pinned.v1"],
        corpus_joined: true,
        oracle_face_count: 1,
        program_ability_count: 2,
        blocked_findings_count: 2,
        total_findings: 2,
        reason_summary: "activation catalog retains an unported condition, payment or handler field",
        invariants: StructuralInvariants {
            preserves_hidden_info: true,
            requires_incarnation_pin: true,
            requires_undo_token: true,
            deterministic_order: true,
        },
    },
    BulkCardLoweringSpec {
        oracle_id: "82bc2ee1-9b51-4b3b-804b-1b4e8aab9a4f",
        hex_prefix: '8',
        blocker_class: "shared_native",
        cluster: BlockerCluster::ContinuousModifier,
        ability_id: "static:front:n1",
        face_id: "front",
        line: 1,
        event: "zone.change",
        active_zone: "all",
        template_id: "devour-entry-v1",
        capabilities: &["counter.placement.quantity_replacement", "zone.entry.devour"],
        effect_ops: &[],
        handler_ids: &["replacement.zone.devour-entry.v1"],
        corpus_joined: true,
        oracle_face_count: 1,
        program_ability_count: 2,
        blocked_findings_count: 2,
        total_findings: 2,
        reason_summary: "unsupported zone.change entry handler \"replacement.zone.devour-entry.v1\"",
        invariants: StructuralInvariants {
            preserves_hidden_info: true,
            requires_incarnation_pin: true,
            requires_undo_token: true,
            deterministic_order: true,
        },
    },
    BulkCardLoweringSpec {
        oracle_id: "82fa14d8-5019-4e1b-a86c-923d9292b87a",
        hex_prefix: '8',
        blocker_class: "shared_native",
        cluster: BlockerCluster::GeneralNativeEnvelope,
        ability_id: "static:front:n3",
        face_id: "front",
        line: 3,
        event: "characteristics.evaluate",
        active_zone: "battlefield",
        template_id: "attached-static-untap-restraint-v1",
        capabilities: &["continuous.characteristics.fixed_public_setting", "untap.permission.attached_static_restraint", "untap.step.static_participation"],
        effect_ops: &[],
        handler_ids: &["continuous.characteristics.fixed-public-setting.v1", "ability.static.attached-untap-restraint.v1"],
        corpus_joined: true,
        oracle_face_count: 1,
        program_ability_count: 3,
        blocked_findings_count: 2,
        total_findings: 3,
        reason_summary: "unsupported continuous handler envelope for ability.static.attached-untap-restraint.v1 v1 is missing required key \"condition\"",
        invariants: StructuralInvariants {
            preserves_hidden_info: true,
            requires_incarnation_pin: true,
            requires_undo_token: true,
            deterministic_order: true,
        },
    },
    BulkCardLoweringSpec {
        oracle_id: "83094dd2-b8e9-4753-a8a0-657b446def60",
        hex_prefix: '8',
        blocker_class: "shared_native",
        cluster: BlockerCluster::GeneralNativeEnvelope,
        ability_id: "spell:front",
        face_id: "front",
        line: 1,
        event: "resolve",
        active_zone: "stack",
        template_id: "destroy-target-creature-attacking-v2",
        capabilities: &["casting.alternative_cost.cleave_fixed_mana", "permanent.destroy.effect", "state_query.permanent.public_state_predicate", "target.revalidate_resolution"],
        effect_ops: &["destroy"],
        handler_ids: &[],
        corpus_joined: true,
        oracle_face_count: 1,
        program_ability_count: 2,
        blocked_findings_count: 2,
        total_findings: 2,
        reason_summary: "Unsupported additional spell price envelope",
        invariants: StructuralInvariants {
            preserves_hidden_info: true,
            requires_incarnation_pin: true,
            requires_undo_token: true,
            deterministic_order: true,
        },
    },
];

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn sample_valid_envelope_json(oracle_id: &str) -> Value {
        json!({
            "schema_version": 6,
            "oracle_id": oracle_id,
            "blocker_class": "solo_native",
            "ability_id": "ability:ab1",
            "face_id": "front",
            "line": 1,
            "event": "activate",
            "active_zone": "battlefield",
            "template_id": "activated-mana-restricted-fixed-output-v1",
            "capabilities": ["mana.spend.restriction"],
            "effect_ops": [],
            "handler_ids": [],
            "corpus_joined": true,
            "invariants": {
                "preserves_hidden_info": true,
                "requires_incarnation_pin": true,
                "requires_undo_token": true,
                "deterministic_order": true
            }
        })
    }

    #[test]
    fn test_01_all_45_embedded_specs_validate() {
        let validated = validate_all_bulk_specs().expect("all 45 specs must validate");
        assert_eq!(validated, 45);
    }

    #[test]
    fn test_02_hex_prefixes_cover_6_7_8_only() {
        let mut c6 = 0usize;
        let mut c7 = 0usize;
        let mut c8 = 0usize;
        for spec in bulk_2_9_03_specs() {
            match spec.hex_prefix {
                '6' => c6 += 1,
                '7' => c7 += 1,
                '8' => c8 += 1,
                other => unreachable!("unexpected hex prefix: {}", other),
            }
            assert_eq!(spec.oracle_id.chars().next(), Some(spec.hex_prefix));
        }
        assert_eq!(c6, 15);
        assert_eq!(c7, 15);
        assert_eq!(c8, 15);
    }

    #[test]
    fn test_03_rejects_schema_version_below_6() {
        let mut val = sample_valid_envelope_json("600e1093-5619-49b3-b193-bd263e4fde33");
        val["schema_version"] = json!(5);
        assert_eq!(
            validate_bulk_envelope(&val),
            Err(BulkValidationError::InvalidSchemaVersion(5))
        );
    }

    #[test]
    fn test_04_rejects_unknown_envelope_field() {
        let mut val = sample_valid_envelope_json("700e1093-5619-49b3-b193-bd263e4fde33");
        val.as_object_mut()
            .unwrap()
            .insert("extra_field".to_string(), json!(true));
        assert_eq!(
            validate_bulk_envelope(&val),
            Err(BulkValidationError::ExactKeysMismatch("bulk_envelope"))
        );
    }

    #[test]
    fn test_05_rejects_unknown_invariant_field() {
        let mut val = sample_valid_envelope_json("800e1093-5619-49b3-b193-bd263e4fde33");
        val["invariants"]
            .as_object_mut()
            .unwrap()
            .insert("bypass_check".to_string(), json!(true));
        assert_eq!(
            validate_bulk_envelope(&val),
            Err(BulkValidationError::ExactKeysMismatch("invariants"))
        );
    }

    #[test]
    fn test_06_rejects_out_of_shard_oracle_prefix() {
        let val = sample_valid_envelope_json("500e1093-5619-49b3-b193-bd263e4fde33");
        assert!(matches!(
            validate_bulk_envelope(&val),
            Err(BulkValidationError::PrefixOutOfShard(_))
        ));
    }

    #[test]
    fn test_07_rejects_p2_and_card_level_only_blockers() {
        let mut val_p2 = sample_valid_envelope_json("600e1093-5619-49b3-b193-bd263e4fde33");
        val_p2["blocker_class"] = json!("p2_legacy");
        assert!(matches!(
            validate_bulk_envelope(&val_p2),
            Err(BulkValidationError::ExcludedBlockerClass(_))
        ));

        let mut val_clo = sample_valid_envelope_json("700e1093-5619-49b3-b193-bd263e4fde33");
        val_clo["blocker_class"] = json!("card_level_only");
        assert!(matches!(
            validate_bulk_envelope(&val_clo),
            Err(BulkValidationError::ExcludedBlockerClass(_))
        ));
    }

    #[test]
    fn test_08_rejects_hidden_info_and_undo_invariant_violations() {
        let mut val_hi = sample_valid_envelope_json("600e1093-5619-49b3-b193-bd263e4fde33");
        val_hi["invariants"]["preserves_hidden_info"] = json!(false);
        assert_eq!(
            validate_bulk_envelope(&val_hi),
            Err(BulkValidationError::InvariantViolation(
                "preserves_hidden_info"
            ))
        );

        let mut val_undo = sample_valid_envelope_json("800e1093-5619-49b3-b193-bd263e4fde33");
        val_undo["invariants"]["requires_undo_token"] = json!(false);
        assert_eq!(
            validate_bulk_envelope(&val_undo),
            Err(BulkValidationError::InvariantViolation(
                "requires_undo_token"
            ))
        );
    }

    #[test]
    fn test_09_rejects_duplicate_oracle_id_in_batch_manifest() {
        let env = sample_valid_envelope_json("600e1093-5619-49b3-b193-bd263e4fde33");
        let manifest = json!({
            "schema_version": 6,
            "tier": "2_9",
            "shard_id": "w8t_17_bulk_2_9_03",
            "cards_est": 2,
            "envelopes": [env.clone(), env]
        });
        assert!(matches!(
            validate_batch_manifest(&manifest),
            Err(BulkValidationError::DuplicateOracleId(_))
        ));
    }

    #[test]
    fn test_10_structural_cluster_router_is_card_name_free() {
        assert_eq!(
            resolve_blocker_cluster(
                "activate",
                "battlefield",
                "activated-mana-restricted-fixed-output-v1",
                "mana spend restriction not supported"
            ),
            BlockerCluster::ManaRestriction
        );
        assert_eq!(
            resolve_blocker_cluster(
                "activate",
                "hand",
                "place-fixed-counter-target-creature-v1",
                "Channel activation catalog retains an unported field"
            ),
            BlockerCluster::HandActivation
        );
        assert_eq!(
            resolve_blocker_cluster(
                "permanent.enter.self",
                "battlefield",
                "fixed-typed-effect-public-state-source-zone-trigger-v1",
                "unsupported permanent.enter.self trigger envelope"
            ),
            BlockerCluster::EnterSelfTrigger
        );
        assert_eq!(
            resolve_blocker_cluster(
                "creature.attacks.self",
                "battlefield",
                "fixed-myriad-trigger-v1",
                "unsupported effect instruction opcode"
            ),
            BlockerCluster::AttackTrigger
        );
        assert_eq!(
            bulk_2_9_03_specs()
                .iter()
                .map(|s| count_specs_in_cluster(s.cluster))
                .filter(|&c| c > 0)
                .count(),
            BULK_2_9_03_CARD_COUNT
        );
    }
}
