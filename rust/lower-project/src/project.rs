//! Parallel strict single-card lowering projection and JSONL capture loader.

/// Pure fixtures and projection probes for conformance harnesses.
/// This opt-in surface has no runtime dependency and is absent from normal builds.
#[cfg(any(test, feature = "test-support"))]
#[doc(hidden)]
pub mod test_support;

mod token_sources;
mod cast_prices;

use self::token_sources::{exact_triggered_derivative_sibling, modal_sacrifice_mana_source, role_derivative_sources, sacrifice_mana_child_span};
use self::cast_prices::{ravenous_printed_x_entry, verified_authored_spell_price, verified_keyword_cast_price};

use np_lowering::lowering::context::keyword_from_name;
use np_lowering::lowering::input::{CardProgram, CardRecord};
use np_lowering::lowering::{AbilityFinding, CardProjection, CardStatus, lower_card_record};
use np_card_program::artifacts::cast_watch::SagaCastRiderExt;
use np_card_program::artifacts::sticker_sheet::StickerSheet;
use np_card_program::artifacts::projection::{
    self, DerivativeAbilityKind, ProjectionCardSlots, ProjectionSlotRepresentation, ProjectionSourceSlot,
    ProjectionSourceSlotReceipt,
};
use np_card_program::artifacts::{
    self, CapabilityProfile, CardDefinition, CardType, DeckDefinition, DeckEntry, Keyword,
    PackProvenance, TokenDefinition,
};
use ring::digest::{SHA256, digest};
use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::collections::{BTreeMap, BTreeSet};
use std::fmt::Write as _;
use std::fs::File;
use std::io::{BufRead, BufReader};
use std::path::Path;

/// One card record paired with its captured CardProgram V2 payload.
#[derive(Clone, Debug, Deserialize, Serialize)]
pub struct ProjectionInput {
    pub record: CardRecord,
    pub program: CardProgram,
}

/// Execution parameters for parallel strict card projection.
#[derive(Clone, Copy, Debug)]
pub struct ProjectionOptions {
    pub schema_version: u16,
    pub profile: CapabilityProfile,
    pub threads: usize,
}

mod siege;

/// Sidecar metadata captured from raw `CardProgram` JSON without changing `CardProgram`.
#[derive(Clone, Debug, Default, Eq, PartialEq)]
pub struct ProgramMetadata {
    /// Derived independently from the physical front's printed cost before
    /// receipt emission. Never infer X multiplicity from the lowered spell.
    pub printed_front_x: Option<(String, artifacts::ManaCost, u16)>,
    printed_special_prices: Vec<np_lowering::lowering::printed_mana::PrintedSpecialPrice>,
    printed_siege: Option<siege::PrintedSiege>,
    multikicker_price: Option<(String, u32, artifacts::ManaCost)>,
    keyword_cast_price: Option<(String, u32, projection::KeywordCastPrice, artifacts::CostSpec)>,
    authored_spell_price: Option<(String, u32, artifacts::CostSpec)>,
    bargain_reduction: Option<(String, u32, u16)>,
    nonlegendary_partner: Option<(String, u32, String)>,
    pub compiler_version: Option<String>,
    pub schema_version: Option<u16>,
    pub capability_profile: Option<String>,
    pub capability_registry_fingerprint: Option<String>,
    pub stock_preflight_program_fingerprint: Option<String>,
    pub token_trigger: Option<TokenTriggerSource>,
    pub derivative_abilities: Vec<DerivativeAbilitySource>,
    station_keyword_lines: BTreeMap<u32, (u32, BTreeSet<Keyword>)>,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct TokenTriggerSource {
    key: String,
    parent: String,
    token: String,
    amount: i32,
    wire_sha256: String,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct DerivativeAbilitySource {
    key: String,
    face: String,
    line: u32,
    parent: String,
    token: String,
    child: DerivativeAbilityKind,
    wire_sha256: String,
}

/// Full lowered card payload retained only when emitting a verified `pack.json`.
#[derive(Clone, Debug)]
pub struct ProjectedPackCard {
    pub row: ProjectedCardRow,
    pub card: Option<CardDefinition>,
    pub derivatives: Vec<TokenDefinition>,
    pub metadata: ProgramMetadata,
}

/// Card inclusion scope for `emit_verified_pack`.
#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub enum PackScope {
    #[default]
    Lowered,
    DecksOnly,
}

/// Caller-supplied provenance inputs for `emit_verified_pack` (fail-closed; no zero stubs).
#[derive(Clone, Debug, Default, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PackProvenanceInput {
    pub source_revision: Option<String>,
    pub compiler_version: Option<String>,
    pub card_program_schema_version: Option<u16>,
    pub profile: Option<String>,
    pub rules_source_sha256: Option<String>,
    pub oracle_source_sha256: Option<String>,
    pub rulings_source_sha256: Option<String>,
    pub capability_registry_fingerprint: Option<String>,
    pub capability_evidence_fingerprint: Option<String>,
    pub authoring_inputs_sha256: Option<String>,
    pub producer_extension_sha256: Option<String>,
}

/// One deck list entry referencing a card by exact `oracle_id` or unique case-folded name.
#[derive(Clone, Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DeckEntryInput {
    pub card: String,
    pub quantity: u16,
}

/// Input deck definition resolved into `artifacts::DeckDefinition` during pack emission.
#[derive(Clone, Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct DeckConfigInput {
    pub name: String,
    pub commander: String,
    pub main: Vec<DeckEntryInput>,
}

/// Configuration for `emit_verified_pack`.
pub struct PackEmitConfig {
    pub schema_version: u16,
    pub profile: CapabilityProfile,
    pub scope: PackScope,
    pub allow_partial: bool,
    pub provenance: PackProvenanceInput,
    pub decks: Vec<DeckConfigInput>,
}

/// Summary receipt returned alongside verified `pack.json` bytes.
#[derive(Clone, Debug, Serialize)]
pub struct PackEmitReceipt {
    pub fingerprint: String,
    pub schema_version: u16,
    pub profile: String,
    pub cards_included: usize,
    pub tokens_included: usize,
    pub decks_included: usize,
    pub cards_skipped: usize,
    pub included_oracle_ids: Vec<String>,
    pub skipped_oracle_ids: Vec<(String, String)>,
}

fn is_zero_usize(value: &usize) -> bool {
    *value == 0
}

/// Deterministic per-card blocker classification shared by `project.rs` and `rank.rs`.
#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum BlockerClass {
    #[default]
    None,
    SoloNative,
    SharedNative,
    CardLevelNative,
    SoloUpstream,
    SharedUpstream,
    MixedNativeUpstream,
    CardLevelUpstream,
}

impl BlockerClass {
    pub const fn is_none(&self) -> bool {
        matches!(self, Self::None)
    }
}

/// Classify a projected card row's blocker bucket without silently dropping mixed cards.
pub fn classify_blocker(
    status: CardStatus,
    rejected_native_count: usize,
    rejected_upstream_count: usize,
) -> (bool, BlockerClass) {
    match status {
        CardStatus::Lowered => (false, BlockerClass::None),
        CardStatus::BlockedNative => {
            if rejected_upstream_count > 0 {
                (false, BlockerClass::MixedNativeUpstream)
            } else if rejected_native_count == 0 {
                (true, BlockerClass::CardLevelNative)
            } else if rejected_native_count == 1 {
                (false, BlockerClass::SoloNative)
            } else {
                (false, BlockerClass::SharedNative)
            }
        }
        CardStatus::BlockedUpstream => {
            if rejected_native_count > 0 {
                (false, BlockerClass::MixedNativeUpstream)
            } else if rejected_upstream_count == 0 {
                (true, BlockerClass::CardLevelUpstream)
            } else if rejected_upstream_count == 1 {
                (false, BlockerClass::SoloUpstream)
            } else {
                (false, BlockerClass::SharedUpstream)
            }
        }
    }
}

/// Projected outcome for a single Oracle card after optional strict validation.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
pub struct ProjectedCardRow {
    pub oracle_id: String,
    pub name: String,
    pub commander_legal: bool,
    pub status: CardStatus,
    pub card_issue: Option<String>,
    pub findings: Vec<AbilityFinding>,
    pub strict_issues: Vec<String>,
    pub definition_sha256: Option<String>,
    /// Separate outside-game metadata. The row retains its deck-admission refusal.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub sticker_sheet: Option<StickerSheet>,
    pub derivative_count: usize,
    #[serde(default, skip_serializing_if = "is_zero_usize")]
    pub rejected_native_count: usize,
    #[serde(default, skip_serializing_if = "is_zero_usize")]
    pub rejected_upstream_count: usize,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub card_level_only: bool,
    #[serde(default, skip_serializing_if = "BlockerClass::is_none")]
    pub blocker_class: BlockerClass,
}

/// Canonical, deterministically ordered summary of a projection run.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
pub struct ProjectionSummary {
    pub schema_version: u16,
    pub profile: String,
    pub cards_total: usize,
    pub lowered: usize,
    pub blocked_native: usize,
    pub blocked_upstream: usize,
    pub strict_validation_failed: usize,
    pub sha256: String,
    pub cards: Vec<ProjectedCardRow>,
}

/// Lower all cards in parallel using `std::thread::scope`, validate every
/// `CardStatus::Lowered` result via `artifacts::projection::visit_card_issues`,
/// sort rows deterministically by `oracle_id`, and attach a canonical SHA-256.

mod capture;
mod lowering;
mod pack;
mod slots;

pub use self::capture::{
    decode_capture_value, decode_capture_value_with_metadata, finalize_summary,
    for_each_capture_jsonl, for_each_capture_jsonl_with_metadata, load_baseline_summary,
    load_capture_jsonl, project_batch_for_pack_parallel, project_batch_parallel,
    project_cards_parallel,
};
use self::capture::{
    extract_program_metadata, load_baseline_jsonl, normalize_corpus_program_abilities,
    run_scoped_chunks,
};

pub(crate) use self::lowering::{canonical_sha256_hex, compute_summary_sha256};
use self::lowering::{
    compute_definition_sha256, derivative_ability_sources, front_static_source, is_lower_hex,
    printed_front_x, printed_station_keyword_lines, project_one, project_one_full,
    project_sticker_sheet, require_hex_field, sha256_hex, token_trigger_source,
    validate_lowered_card,
};

pub use self::pack::emit_verified_pack;
use self::pack::{resolve_decks, resolve_pack_provenance};

use self::slots::{
    attached_goad_slots, build_card_slots_for_projection, checked_static_composition,
    printed_combat_keyword, printed_equip_source,
};

#[cfg(test)]
mod tests_capture_and_slots;
#[cfg(test)]
mod tests_pack_and_modal;
#[cfg(test)]
mod tests_prices_and_tokens;
