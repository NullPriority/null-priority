//! Checked compiler façade for lowering, single-card validation, and pack self-load verification.
//!
//! # Public vs. `pub(crate)` Boundary (Section 2.2 Step 5)
//!
//! External compiler crates (such as the relocated `rust/lowering` crate) MUST go through
//! this façade instead of accessing internal pack-building, receipt-forging, or traversal
//! APIs inside `np-card-program`.
//!
//! ## Exposed (`pub`) by this façade
//! - Diagnostic and stage types: [`ProjectionStage`], [`ProjectionIssue`]
//! - Opaque validated-card handles (never carrying a playable `Catalog`):
//!   [`CheckedCardBundle`], [`ProjectionReceipt`], [`CompiledCardArtifact`]
//! - Opaque verified-pack handles: [`CheckedPackBytes`], [`SelfLoadReceipt`], [`PackAssemblySummary`]
//! - Opaque checked source-slot handles: [`ProjectionSourceSlot`],
//!   [`ProjectionSlotRepresentation`], [`ProjectionCardSlots`], [`ProjectionSourceSlotReceipt`]
//! - Entrypoints:
//!   - [`validate_lowered_card`]
//!   - [`validate_lowered_card_for_profile`]
//!   - [`visit_card_issues`]
//!   - [`assemble_verified_pack_json`]
//!   - [`assemble_and_verify_pack`]
//!   - [`check_pack_bytes`]
//!   - [`canonical_json_sha256`]
//!   - [`is_admitted_slot_face`], [`is_cycling_ability`], [`ability_has_scry`],
//!     [`is_ordinary_equip_ability`], [`build_card_source_slots`], [`build_source_slot_receipt`]
//!   - [`derivative_id`], [`modal_derivative_id`]
//!
//! ## Kept `pub(crate)` (MUST NOT be exposed outside `np-card-program`)
//! - `Catalog::from_lowered_card` — synthetic catalog builder (could bypass pack receipts if leaked)
//! - `artifacts::assemble_verified_pack_json` — raw pack assembler taking internal `SourceSlotReceipt`
//! - `artifacts::canonical_fingerprint` — raw internal fingerprint helper (use [`canonical_json_sha256`])
//! - `artifacts::source_slots::*` — kept `pub(crate)` behind opaque source-slot façade wrappers
//! - `artifacts::validation::*` (`visit_issues`, `canonical_hex`, `materialize_tokens`, ...)
//! - Raw receipt construction and mutable normalized indexes remain private.
//! - `artifacts::derivative_address::*` (including `derivative_id` / `derivative_id_for_mode`)
//! - `artifacts::token::{PREDEFINED_TOKENS, predefined_ability_token_by_subtype}`
//! - Private library and selection validation helpers; public descriptors and read-only
//!   shape queries are shared with the runtime.
//!
//! ## Minimally widened `pub` pure-data helpers for `np-lowering`
//! - `artifacts::instruction_path::visit_instruction_paths` — pure AST walk for keyword evidence
//! - `artifacts::token::{PredefinedTokenKind, PredefinedTokenSpec, predefined_token_by_profile,
//!   blood_discard_cost}` — read-only predefined token specs and canonical Blood discard cost

pub use super::source_slots::{DerivativeAbilityKind, KeywordCastPrice, ModalSacrificeManaChoice, PrintedCombatKeyword, StaticComposition};

use super::{
    AbilityDefinition, AbilityId, CapabilityProfile, CardDefinition, CardId, Catalog,
    DeckDefinition, InstructionPath, Keyword, ManaCost, PACK_SCHEMA_VERSION, PackProvenance,
    TokenDefinition, assemble_verified_pack_json as raw_assemble_verified_pack_json,
    build_synthetic_catalog, derivative_id_for_mode, fingerprint, prepare_synthetic_catalog,
    sha256_hex, source_slots, stamp_token_digests, validation,
};
use super::derivative_address::derivative_id as raw_derivative_id;
use serde::{Deserialize, Serialize};
use std::fmt;

/// Stage where a checked compiler-façade operation rejected input.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ProjectionStage {
    CardValidation,
    DerivativeValidation,
    Digest,
    SourceSlots,
    PackAssembly,
    PackSelfLoad,
}

/// Opaque diagnostic emitted by checked projection and pack self-load entrypoints.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
pub struct ProjectionIssue {
    stage: ProjectionStage,
    card: Option<CardId>,
    ability: Option<AbilityId>,
    code: Option<String>,
    detail: String,
}

impl ProjectionIssue {
    fn new(
        stage: ProjectionStage,
        card: Option<CardId>,
        ability: Option<AbilityId>,
        code: Option<String>,
        detail: impl Into<String>,
    ) -> Self {
        Self {
            stage,
            card,
            ability,
            code,
            detail: detail.into(),
        }
    }

    fn card_validation(card: Option<CardId>, detail: impl Into<String>) -> Self {
        Self::new(ProjectionStage::CardValidation, card, None, None, detail)
    }

    fn derivative_validation(card: Option<CardId>, detail: impl Into<String>) -> Self {
        Self::new(
            ProjectionStage::DerivativeValidation,
            card,
            None,
            None,
            detail,
        )
    }

    fn digest(detail: impl Into<String>) -> Self {
        Self::new(ProjectionStage::Digest, None, None, None, detail)
    }

    fn source_slots(card: Option<CardId>, detail: impl Into<String>) -> Self {
        Self::new(ProjectionStage::SourceSlots, card, None, None, detail)
    }

    fn pack_assembly(detail: impl Into<String>) -> Self {
        Self::new(ProjectionStage::PackAssembly, None, None, None, detail)
    }

    fn pack_self_load(detail: impl Into<String>) -> Self {
        Self::new(ProjectionStage::PackSelfLoad, None, None, None, detail)
    }

    pub fn stage(&self) -> ProjectionStage {
        self.stage
    }

    pub fn card(&self) -> Option<&str> {
        self.card.as_deref()
    }

    pub fn ability(&self) -> Option<&str> {
        self.ability.as_deref()
    }

    pub fn code(&self) -> Option<&str> {
        self.code.as_deref()
    }

    pub fn detail(&self) -> &str {
        &self.detail
    }
}

impl fmt::Display for ProjectionIssue {
    fn fmt(&self, out: &mut fmt::Formatter<'_>) -> fmt::Result {
        if let Some(card) = &self.card {
            write!(out, "{card}: ")?;
        }
        out.write_str(&self.detail)
    }
}

impl std::error::Error for ProjectionIssue {}

/// Opaque summary receipt for a single validated lowered card bundle.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
pub struct ProjectionReceipt {
    card_id: CardId,
    schema_version: u16,
    profile: CapabilityProfile,
    definition_sha256: String,
    ability_count: usize,
    derivative_count: usize,
}

impl ProjectionReceipt {
    pub fn card_id(&self) -> &str {
        &self.card_id
    }

    pub fn schema_version(&self) -> u16 {
        self.schema_version
    }

    pub fn profile(&self) -> CapabilityProfile {
        self.profile
    }

    pub fn definition_sha256(&self) -> &str {
        &self.definition_sha256
    }

    pub fn ability_count(&self) -> usize {
        self.ability_count
    }

    pub fn derivative_count(&self) -> usize {
        self.derivative_count
    }
}

/// Validated lowered card and derivative definitions produced by [`validate_lowered_card`].
///
/// This type intentionally never holds or returns a playable [`Catalog`].
#[derive(Clone, Debug)]
pub struct CheckedCardBundle {
    card: CardDefinition,
    derivatives: Vec<TokenDefinition>,
    receipt: ProjectionReceipt,
}

impl CheckedCardBundle {
    pub fn card(&self) -> &CardDefinition {
        &self.card
    }

    pub fn derivatives(&self) -> &[TokenDefinition] {
        &self.derivatives
    }

    pub fn card_id(&self) -> &str {
        self.receipt.card_id()
    }

    pub fn schema_version(&self) -> u16 {
        self.receipt.schema_version()
    }

    pub fn profile(&self) -> CapabilityProfile {
        self.receipt.profile()
    }

    pub fn definition_sha256(&self) -> &str {
        self.receipt.definition_sha256()
    }

    pub fn ability_count(&self) -> usize {
        self.receipt.ability_count()
    }

    pub fn derivative_count(&self) -> usize {
        self.receipt.derivative_count()
    }

    pub fn receipt(&self) -> &ProjectionReceipt {
        &self.receipt
    }

    pub fn into_parts(self) -> (CardDefinition, Vec<TokenDefinition>) {
        (self.card, self.derivatives)
    }

    pub fn into_compiled(self) -> CompiledCardArtifact {
        CompiledCardArtifact { bundle: self }
    }
}

/// Opaque compiled card artifact guaranteed to have passed checked validation.
#[derive(Clone, Debug)]
pub struct CompiledCardArtifact {
    bundle: CheckedCardBundle,
}

impl CompiledCardArtifact {
    pub fn from_checked(bundle: CheckedCardBundle) -> Self {
        Self { bundle }
    }

    pub fn card(&self) -> &CardDefinition {
        self.bundle.card()
    }

    pub fn derivatives(&self) -> &[TokenDefinition] {
        self.bundle.derivatives()
    }

    pub fn receipt(&self) -> &ProjectionReceipt {
        self.bundle.receipt()
    }

    pub fn into_bundle(self) -> CheckedCardBundle {
        self.bundle
    }
}

/// Opaque proof returned after reloading and verifying serialized pack bytes.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
pub struct SelfLoadReceipt {
    fingerprint: String,
    schema_version: u16,
    profile: String,
    cards_loaded: usize,
    derivatives_loaded: usize,
    abilities_loaded: usize,
    decks_loaded: usize,
    registered_decks_loaded: usize,
}

impl SelfLoadReceipt {
    pub fn fingerprint(&self) -> &str {
        &self.fingerprint
    }

    pub fn schema_version(&self) -> u16 {
        self.schema_version
    }

    pub fn profile(&self) -> &str {
        &self.profile
    }

    pub fn cards_loaded(&self) -> usize {
        self.cards_loaded
    }

    pub fn derivatives_loaded(&self) -> usize {
        self.derivatives_loaded
    }

    pub fn abilities_loaded(&self) -> usize {
        self.abilities_loaded
    }

    pub fn decks_loaded(&self) -> usize {
        self.decks_loaded
    }

    pub fn registered_decks_loaded(&self) -> usize {
        self.registered_decks_loaded
    }
}

/// Opaque serialized pack bytes paired with the [`SelfLoadReceipt`] proving they loaded cleanly.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct CheckedPackBytes {
    bytes: Vec<u8>,
    receipt: SelfLoadReceipt,
}

impl CheckedPackBytes {
    pub fn as_bytes(&self) -> &[u8] {
        &self.bytes
    }

    pub fn into_bytes(self) -> Vec<u8> {
        self.bytes
    }

    pub fn receipt(&self) -> &SelfLoadReceipt {
        &self.receipt
    }
}

/// Compute a canonical JSON SHA-256 hex digest using the artifact canonicalizer.
///
/// When `omitted_field` is non-empty, `value` must serialize as a JSON object and that
/// top-level field is omitted before hashing (matching pack/token fingerprint rules).
pub fn canonical_json_sha256<T: Serialize>(
    value: &T,
    omitted_field: &str,
) -> Result<String, ProjectionIssue> {
    let mut payload = serde_json::to_value(value).map_err(|error| {
        ProjectionIssue::digest(format!(
            "cannot serialize canonical digest payload: {error}"
        ))
    })?;
    if !omitted_field.is_empty() {
        let object = payload.as_object_mut().ok_or_else(|| {
            ProjectionIssue::digest(format!(
                "cannot omit field {omitted_field:?} from non-object digest payload"
            ))
        })?;
        object.remove(omitted_field);
    }
    let mut canonical = Vec::new();
    validation::write_canonical(&payload, &mut canonical).map_err(|error| {
        ProjectionIssue::digest(format!("cannot canonicalize digest payload: {error}"))
    })?;
    Ok(sha256_hex(&canonical))
}

/// Validate a single lowered card and its derivative token definitions under the
/// default `commander_review` profile, returning a checked bundle with canonical
/// `definition_sha256` digest without ever exposing a playable synthetic `Catalog`.
pub fn validate_lowered_card(
    card: &CardDefinition,
    derivatives: &[TokenDefinition],
    schema_version: u16,
) -> Result<CheckedCardBundle, ProjectionIssue> {
    validate_lowered_card_for_profile(
        card,
        derivatives,
        schema_version,
        CapabilityProfile::CommanderReview,
    )
}

/// Validate a single lowered card and its derivative token definitions for an
/// explicit [`CapabilityProfile`], returning a checked bundle with canonical
/// `definition_sha256` digest without ever exposing a playable synthetic `Catalog`.
pub fn validate_lowered_card_for_profile(
    card: &CardDefinition,
    derivatives: &[TokenDefinition],
    schema_version: u16,
    profile: CapabilityProfile,
) -> Result<CheckedCardBundle, ProjectionIssue> {
    if !(2..=PACK_SCHEMA_VERSION).contains(&schema_version) {
        return Err(ProjectionIssue::card_validation(
            Some(card.id.clone()),
            format!(
                "unsupported native card pack schema {schema_version}; expected 2..={PACK_SCHEMA_VERSION}"
            ),
        ));
    }
    if card.token {
        return Err(ProjectionIssue::card_validation(
            Some(card.id.clone()),
            "token definitions must use the derivative inventory",
        ));
    }

    let mut checked_derivatives = derivatives.to_vec();
    stamp_token_digests(&mut checked_derivatives).map_err(|error| {
        ProjectionIssue::derivative_validation(Some(card.id.clone()), error.to_string())
    })?;

    // Validate through the authoritative synthetic validation walk and drop the
    // resulting Catalog immediately so it can never be returned to start a match.
    let validated_catalog = build_synthetic_catalog(
        vec![card.clone()],
        checked_derivatives.clone(),
        schema_version,
        profile,
    )
    .map_err(|error| {
        let detail = error.to_string();
        if detail.starts_with("Token ") || detail.contains("derivative closure missing") {
            ProjectionIssue::derivative_validation(Some(card.id.clone()), detail)
        } else {
            ProjectionIssue::card_validation(Some(card.id.clone()), detail)
        }
    })?;
    drop(validated_catalog);

    let definition_sha256 = fingerprint(card, "").map_err(|error| {
        ProjectionIssue::new(
            ProjectionStage::Digest,
            Some(card.id.clone()),
            None,
            None,
            error.to_string(),
        )
    })?;

    let receipt = ProjectionReceipt {
        card_id: card.id.clone(),
        schema_version,
        profile,
        definition_sha256,
        ability_count: card.abilities.len(),
        derivative_count: checked_derivatives.len(),
    };

    Ok(CheckedCardBundle {
        card: card.clone(),
        derivatives: checked_derivatives,
        receipt,
    })
}

/// Validate a single lowered card and its derivative token definitions,
/// returning all collected [`ProjectionIssue`] diagnostics without exposing
/// a playable `Catalog` or raw validation traversal.
pub fn visit_card_issues(
    card: &CardDefinition,
    derivatives: &[TokenDefinition],
    schema_version: u16,
    profile: CapabilityProfile,
) -> Vec<ProjectionIssue> {
    if !(2..=PACK_SCHEMA_VERSION).contains(&schema_version) {
        return vec![ProjectionIssue::card_validation(
            Some(card.id.clone()),
            format!(
                "unsupported native card pack schema {schema_version}; expected 2..={PACK_SCHEMA_VERSION}"
            ),
        )];
    }
    if card.token {
        return vec![ProjectionIssue::card_validation(
            Some(card.id.clone()),
            "token definitions must use the derivative inventory",
        )];
    }

    let mut checked_derivatives = derivatives.to_vec();
    if let Err(error) = stamp_token_digests(&mut checked_derivatives) {
        return vec![ProjectionIssue::derivative_validation(
            Some(card.id.clone()),
            error.to_string(),
        )];
    }

    let catalog = match prepare_synthetic_catalog(
        vec![card.clone()],
        checked_derivatives,
        schema_version,
        profile,
    ) {
        Ok(catalog) => catalog,
        Err(error) => {
            let detail = error.to_string();
            let issue =
                if detail.starts_with("Token ") || detail.contains("derivative closure missing") {
                    ProjectionIssue::derivative_validation(Some(card.id.clone()), detail)
                } else {
                    ProjectionIssue::card_validation(Some(card.id.clone()), detail)
                };
            return vec![issue];
        }
    };

    let mut issues = Vec::new();
    if let Err(error) = validation::visit_issues(
        &catalog,
        |issue| {
            issues.push(ProjectionIssue::new(
                ProjectionStage::CardValidation,
                issue.card.or_else(|| Some(card.id.clone())),
                issue.ability,
                Some(format!("{:?}", issue.code)),
                issue.detail,
            ));
            Ok(())
        },
        |_, _, _, _| {},
    ) {
        issues.push(ProjectionIssue::card_validation(
            Some(card.id.clone()),
            error.to_string(),
        ));
    }
    drop(catalog);
    issues
}

/// Public source-slot input item for [`build_card_source_slots`].
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct ProjectionSourceSlot {
    pub key: String,
    pub face_id: String,
    pub source_line: Option<u32>,
    pub representation: ProjectionSlotRepresentation,
}

/// Public source-slot representation input for [`build_card_source_slots`].
#[derive(Clone, Debug, Eq, PartialEq)]
pub enum ProjectionSlotRepresentation {
    PrintedSpecialMana {
        spell: String,
        ordinary: super::ManaCost,
        x_units: u16,
        extended: super::cost::ExtendedManaCost,
        spell_wire_sha256: String,
    },
    PrintedXEntry {
        printed_mana: ManaCost,
        x_units: u16,
        wire_sha256: String,
        spell_wire_sha256: String,
    },
    Ability {
        keywords: Vec<Keyword>,
        equip: bool,
        scry: bool,
        cycling: bool,
        wire_sha256: String,
    },
    PrintedKeywords {
        keywords: Vec<Keyword>,
        equip: bool,
    },
    AuraEnchant,
    /// Printed keyword text enclosed by one executable level band.
    LevelerBandKeywords {
        owner: String,
        band: u8,
        keywords: Vec<Keyword>,
        wire_sha256: String,
    },
    /// Printed keywords that execute only inside one Station threshold.
    StationSymbolKeywords {
        owner: String,
        minimum: u32,
        keywords: Vec<Keyword>,
        wire_sha256: String,
    },
    /// A printed trigger that executes on the sole token created by the parent.
    TokenGrantedTrigger {
        parent: String,
        token: String,
        amount: i32,
        wire_sha256: String,
    },
    DerivativeAbility {
        parent: String,
        token: String,
        child: DerivativeAbilityKind,
        wire_sha256: String,
    },
    SpellGrantedTrigger {
        parent: String,
        wire_sha256: String,
    },
    EnchantedEquipmentStatic {
        parent: String,
        wire_sha256: String,
    },
    SpellGrantedLandMana {
        parent: String,
        wire_sha256: String,
    },
    SpellGrantedBounceActivation {
        parent: String,
        wire_sha256: String,
    },
    PrintedCombatTrigger {
        keyword: PrintedCombatKeyword,
        wire_sha256: String,
    },
    CastCost {
        ability: String,
        price: ManaCost,
    },
    BargainPriceReduction {
        spell_wire_sha256: String,
    },
    AuthoredSpellPrice {
        ability: String,
        price: super::CostSpec,
        spell_wire_sha256: String,
    },
    RepeatableCastPrice {
        ability: String,
        price: ManaCost,
        spell_wire_sha256: String,
    },
    KeywordCastPrice {
        keyword: KeywordCastPrice,
        price: ManaCost,
        spell_wire_sha256: String,
        entry_wire_sha256: Option<String>,
    },
    DiscardSquadPrice {
        wire_sha256: String,
        spell_wire_sha256: String,
    },
    ConspireCost {
        spell_wire_sha256: String,
    },
    PermanentGiftPrice {
        wire_sha256: String,
        spell_wire_sha256: String,
    },
    OpponentDerivedStat {
        metric: super::quantity::OpponentCharacteristicMetric,
        power_sha256: String,
        toughness_sha256: String,
    },
    TappedTimeEntry {
        tapped_sha256: String,
        counters_sha256: String,
    },
    NonlegendaryPartnerWith {
        companion: String,
        partner: String,
        wire_sha256: String,
    },
    DerivedStat {
        power_sha256: Option<String>,
        toughness_sha256: Option<String>,
    },
    TappedColorEntry {
        tapped_sha256: String,
        color_sha256: String,
        excluded: Option<super::ManaColor>,
    },
    TappedDepletionEntry {
        tapped_sha256: String,
        counters_sha256: String,
    },
    /// A checked source line whose static components have distinct native owners.
    StaticComposition {
        composition: StaticComposition,
        wire_sha256: Vec<String>,
    },
    CyclingCatalog {
        ability: String,
    },
    MiracleAsDrawnReveal {
        trigger: String,
        trigger_wire_sha256: String,
        spell_wire_sha256: String,
    },
    SharedRoomDoors {
        spell_wire_sha256: [String; 2],
    },
    SecondaryPermanentSpell {
        wire_sha256: String,
    },
    IntrinsicSiegeDefeat {
        defense_entry: String,
        printed_defense: u32,
        reverse_spell: String,
        trigger_wire_sha256: String,
        spell_wire_sha256: String,
    },
}

/// Find the exact trigger and paid spell bound by an intrinsic Miracle clause.
pub fn miracle_source_members<'a>(
    card: &'a CardDefinition, reveal: &str, face: &str, line: u32, version: u16,
) -> Option<(&'a AbilityDefinition, &'a AbilityDefinition)> {
    source_slots::miracle_source_members(card, reveal, face, line, version)
}

/// Find the checked native Station threshold and activation for one printed keyword row.
pub fn station_keyword_members<'a>(
    card: &'a CardDefinition,
    key: &str,
    face: &str,
    line: u32,
    version: u16,
) -> Option<(&'a super::AbilityDefinition, u32, &'a super::AbilityDefinition, u32,
    &'a super::continuous::StationSymbol)>
{
    source_slots::station_keyword_members(card, key, face, line, version)
}

/// Resolve only the admitted, face-local bodies contributed by this static source.
pub fn static_composition_members<'a>(
    card: &'a CardDefinition,
    key: &str,
    face: &str,
    line: u32,
    composition: StaticComposition,
    version: u16,
) -> Option<Vec<&'a super::AbilityDefinition>> {
    source_slots::static_composition_members(card, key, face, line, composition, version)
}

/// Opaque validated per-card source-slot entry constructed by [`build_card_source_slots`].
#[derive(Clone, Debug)]
pub struct ProjectionCardSlots(source_slots::CardSlots);

/// Opaque signed source-slot receipt constructed by [`build_source_slot_receipt`].
#[derive(Clone, Debug)]
pub struct ProjectionSourceSlotReceipt(source_slots::SourceSlotReceipt);

/// Public summary returned alongside verified pack bytes from [`assemble_verified_pack_json`].
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct PackAssemblySummary {
    pub fingerprint: String,
    pub schema_version: u16,
    pub profile: CapabilityProfile,
    pub cards: usize,
    pub token_definitions: usize,
    pub decks: usize,
}

/// Check whether `face_id` is admitted as a source-slot face under `schema_version`.
pub fn is_admitted_slot_face(face_id: &str, schema_version: u16) -> bool {
    source_slots::is_admitted_face(face_id, schema_version)
}

/// Read the same primary identity used when verifying source-slot receipts.
pub fn primary_slot_face(
    card: &CardDefinition,
    schema_version: u16,
) -> Result<&str, super::ArtifactError> {
    source_slots::primary_slot_face(card, schema_version)
}

/// Return the only primary spell key eligible for synthesized spell coverage.
pub fn implicit_spell_id(
    card: &CardDefinition,
    schema_version: u16,
) -> Result<String, super::ArtifactError> {
    source_slots::implicit_spell_id(card, schema_version)
}

/// The authored Prepared inset and its exact source-local delayed copy companion.
pub fn prepared_next_cast_pair(card: &CardDefinition) -> Option<(&AbilityDefinition, &AbilityDefinition)> {
    card.prepared_next_cast_pair()
}

/// Check the exact authored parent/child shape for a scheduled linked return.
/// This read-only predicate does not expose or construct source-slot receipts.
pub fn verify_scheduled_linked_return(
    parent: &AbilityDefinition, child: &AbilityDefinition, index: u32,
) -> bool {
    source_slots::verify_scheduled_linked_return(parent, child, index)
}

/// Find the exact printed-defense entry, intrinsic defeat trigger and its reverse spell.
pub fn intrinsic_siege_source_members<'a>(
    card: &'a CardDefinition, primary_face: &str, schema_version: u16,
) -> Option<(&'a AbilityDefinition, &'a AbilityDefinition, &'a AbilityDefinition, u32)> {
    source_slots::siege::source_members(card, primary_face, schema_version)
}

/// The canonical empty spell of a separately castable modal permanent back.
pub fn secondary_permanent_spell(card: &CardDefinition) -> Option<&AbilityDefinition> {
    source_slots::secondary_permanent_spell(card)
}

/// The exact embedded grant and its instruction index in an admitted spell body.
pub fn granted_spell_trigger(spell: &AbilityDefinition) -> Option<(usize, &super::GrantedAbility)> {
    source_slots::granted_spell_trigger(spell)
}

/// Read the exact modifier that represents an Aura's quoted Equipment static.
pub fn enchanted_equipment_static_modifier<'a>(
    card: &CardDefinition,
    parent: &'a AbilityDefinition,
    face: &str,
    line: u32,
    schema_version: u16,
) -> Option<&'a super::ContinuousModifier> {
    source_slots::enchanted_equipment_static_modifier(card, parent, face, line, schema_version)
}

/// Check whether an ability definition is a Cycling hand activation.
pub fn is_cycling_ability(definition: &AbilityDefinition) -> bool {
    source_slots::is_cycling(definition)
}

/// Check whether any instruction path of an ability performs a positive Scry.
pub fn ability_has_scry(definition: &AbilityDefinition) -> Result<bool, ProjectionIssue> {
    source_slots::has_scry(definition)
        .map_err(|error| ProjectionIssue::source_slots(None, error.to_string()))
}

/// Check one exact axis of a life-total characteristic definition.
pub fn is_life_total_stat_definition(
    ability: &AbilityDefinition, axis: super::EffectiveStat,
) -> bool {
    source_slots::is_life_total_stat_definition(ability, axis)
}

/// Check whether an ability definition matches the ordinary Equip activation shape.
pub fn conspire_instance_matches(ability: &AbilityDefinition, line: u32) -> bool {
    super::source_slots::static_sources::conspire_instance_matches(ability, line)
}

pub fn permanent_gift_pair(entry: &AbilityDefinition, spell: &AbilityDefinition) -> bool {
    super::source_slots::static_sources::permanent_gift_pair(entry, spell)
}

pub fn time_counter_mana(ability: &AbilityDefinition, version: u16) -> bool {
    super::source_slots::static_sources::time_counter_mana(ability, version)
}

pub fn is_opponent_stat_definition(
    ability: &AbilityDefinition,
    axis: super::EffectiveStat,
    metric: super::quantity::OpponentCharacteristicMetric,
) -> bool {
    super::source_slots::static_sources::is_opponent_stat_definition(ability, axis, metric)
}

pub fn is_ordinary_equip_ability(ability: &AbilityDefinition) -> bool {
    source_slots::ordinary_equip_flag(ability)
}

/// Validate and wrap one card's source-slot entries without exposing `artifacts::source_slots`.
pub fn is_kicked_targeted_entry_result(ability: &super::AbilityDefinition) -> bool {
    super::source_slots::entry_payments::is_kicked_targeted_entry_result(ability)
}

pub fn build_card_source_slots(
    card: &CardDefinition,
    stock_preflight_program_fingerprint: String,
    implicit_permanent_spell: bool,
    slots: Vec<ProjectionSourceSlot>,
    schema_version: u16,
) -> Result<ProjectionCardSlots, ProjectionIssue> {
    let internal_slots = slots
        .into_iter()
        .map(|slot| source_slots::SourceSlot {
            key: slot.key,
            face_id: slot.face_id,
            source_line: slot.source_line,
            representation: match slot.representation {
                ProjectionSlotRepresentation::PrintedSpecialMana {
                    spell, ordinary, x_units, extended, spell_wire_sha256,
                } => source_slots::SlotRepresentation::PrintedSpecialMana {
                    spell, ordinary, x_units, extended, spell_wire_sha256,
                },
                ProjectionSlotRepresentation::PrintedXEntry {
                    printed_mana, x_units, wire_sha256, spell_wire_sha256,
                } => source_slots::SlotRepresentation::PrintedXEntry {
                    printed_mana, x_units, wire_sha256, spell_wire_sha256,
                },
                ProjectionSlotRepresentation::Ability {
                    keywords,
                    equip,
                    scry,
                    cycling,
                    wire_sha256,
                } => source_slots::SlotRepresentation::Ability {
                    keywords,
                    equip,
                    scry,
                    cycling,
                    wire_sha256,
                },
                ProjectionSlotRepresentation::PrintedKeywords { keywords, equip } => {
                    source_slots::SlotRepresentation::PrintedKeywords { keywords, equip }
                }
                ProjectionSlotRepresentation::LevelerBandKeywords {
                    owner,
                    band,
                    keywords,
                    wire_sha256,
                } => source_slots::SlotRepresentation::LevelerBandKeywords {
                    owner,
                    band,
                    keywords,
                    wire_sha256,
                },
                ProjectionSlotRepresentation::AuraEnchant => {
                    source_slots::SlotRepresentation::AuraEnchant
                }
                ProjectionSlotRepresentation::StationSymbolKeywords {
                    owner, minimum, keywords, wire_sha256,
                } => source_slots::SlotRepresentation::StationSymbolKeywords {
                    owner, minimum, keywords, wire_sha256,
                },
                ProjectionSlotRepresentation::TokenGrantedTrigger { parent, token, amount, wire_sha256 } => {
                    source_slots::SlotRepresentation::TokenGrantedTrigger { parent, token, amount, wire_sha256 }
                }
                ProjectionSlotRepresentation::DerivativeAbility { parent, token, child, wire_sha256 } => {
                    source_slots::SlotRepresentation::DerivativeAbility { parent, token, child, wire_sha256 }
                }
                ProjectionSlotRepresentation::EnchantedEquipmentStatic { parent, wire_sha256 } =>
                    source_slots::SlotRepresentation::EnchantedEquipmentStatic { parent, wire_sha256 },
                ProjectionSlotRepresentation::SpellGrantedBounceActivation { parent, wire_sha256 } =>
                    source_slots::SlotRepresentation::SpellGrantedBounceActivation { parent, wire_sha256 },
                ProjectionSlotRepresentation::SpellGrantedLandMana { parent, wire_sha256 } =>
                    source_slots::SlotRepresentation::SpellGrantedLandMana { parent, wire_sha256 },
                ProjectionSlotRepresentation::SpellGrantedTrigger { parent, wire_sha256 } => {
                    source_slots::SlotRepresentation::SpellGrantedTrigger { parent, wire_sha256 }
                }
                ProjectionSlotRepresentation::PrintedCombatTrigger { keyword, wire_sha256 } => {
                    source_slots::SlotRepresentation::PrintedCombatTrigger { keyword, wire_sha256 }
                }
                ProjectionSlotRepresentation::CastCost { ability, price } => {
                    source_slots::SlotRepresentation::CastCost { ability, price }
                }
                ProjectionSlotRepresentation::BargainPriceReduction { spell_wire_sha256 } =>
                    source_slots::SlotRepresentation::BargainPriceReduction { spell_wire_sha256 },
                ProjectionSlotRepresentation::AuthoredSpellPrice { ability, price, spell_wire_sha256 } =>
                    source_slots::SlotRepresentation::AuthoredSpellPrice { ability, price, spell_wire_sha256 },
                ProjectionSlotRepresentation::RepeatableCastPrice { ability, price, spell_wire_sha256 } =>
                    source_slots::SlotRepresentation::RepeatableCastPrice { ability, price, spell_wire_sha256 },
                ProjectionSlotRepresentation::KeywordCastPrice { keyword, price, spell_wire_sha256, entry_wire_sha256 } =>
                    source_slots::SlotRepresentation::KeywordCastPrice { keyword, price, spell_wire_sha256, entry_wire_sha256 },
                ProjectionSlotRepresentation::DiscardSquadPrice { wire_sha256, spell_wire_sha256 } =>
                    source_slots::SlotRepresentation::DiscardSquadPrice { wire_sha256, spell_wire_sha256 },
                ProjectionSlotRepresentation::ConspireCost { spell_wire_sha256 } =>
                    source_slots::SlotRepresentation::ConspireCost { spell_wire_sha256 },
                ProjectionSlotRepresentation::PermanentGiftPrice { wire_sha256, spell_wire_sha256 } =>
                    source_slots::SlotRepresentation::PermanentGiftPrice { wire_sha256, spell_wire_sha256 },
                ProjectionSlotRepresentation::OpponentDerivedStat { metric, power_sha256, toughness_sha256 } =>
                    source_slots::SlotRepresentation::OpponentDerivedStat { metric, power_sha256, toughness_sha256 },
                ProjectionSlotRepresentation::TappedTimeEntry { tapped_sha256, counters_sha256 } =>
                    source_slots::SlotRepresentation::TappedTimeEntry { tapped_sha256, counters_sha256 },
                ProjectionSlotRepresentation::NonlegendaryPartnerWith { companion, partner, wire_sha256 } =>
                    source_slots::SlotRepresentation::NonlegendaryPartnerWith { companion, partner, wire_sha256 },
                ProjectionSlotRepresentation::DerivedStat { power_sha256, toughness_sha256 } =>
                    source_slots::SlotRepresentation::DerivedStat { power_sha256, toughness_sha256 },
                ProjectionSlotRepresentation::TappedColorEntry { tapped_sha256, color_sha256, excluded } =>
                    source_slots::SlotRepresentation::TappedColorEntry { tapped_sha256, color_sha256, excluded },
                ProjectionSlotRepresentation::TappedDepletionEntry { tapped_sha256, counters_sha256 } =>
                    source_slots::SlotRepresentation::TappedDepletionEntry { tapped_sha256, counters_sha256 },
                ProjectionSlotRepresentation::StaticComposition { composition, wire_sha256 } =>
                    source_slots::SlotRepresentation::StaticComposition { composition, wire_sha256 },
                ProjectionSlotRepresentation::SharedRoomDoors { spell_wire_sha256 } =>
                    source_slots::SlotRepresentation::SharedRoomDoors { spell_wire_sha256 },
                ProjectionSlotRepresentation::SecondaryPermanentSpell { wire_sha256 } =>
                    source_slots::SlotRepresentation::SecondaryPermanentSpell { wire_sha256 },
                ProjectionSlotRepresentation::IntrinsicSiegeDefeat {
                    defense_entry, printed_defense, reverse_spell, trigger_wire_sha256, spell_wire_sha256,
                } => source_slots::SlotRepresentation::IntrinsicSiegeDefeat {
                    defense_entry, printed_defense, reverse_spell, trigger_wire_sha256, spell_wire_sha256,
                },
                ProjectionSlotRepresentation::MiracleAsDrawnReveal {
                    trigger, trigger_wire_sha256, spell_wire_sha256,
                } => source_slots::SlotRepresentation::MiracleAsDrawnReveal {
                    trigger, trigger_wire_sha256, spell_wire_sha256,
                },
                ProjectionSlotRepresentation::CyclingCatalog { ability } => {
                    source_slots::SlotRepresentation::CyclingCatalog { ability }
                }
            },
        })
        .collect();
    source_slots::build_card_slots(
        card,
        stock_preflight_program_fingerprint,
        implicit_permanent_spell,
        internal_slots,
        schema_version,
    )
    .map(ProjectionCardSlots)
    .map_err(|error| ProjectionIssue::source_slots(Some(card.id.clone()), error.to_string()))
}

/// Stamp and wrap validated per-card source slots into an opaque receipt.
pub fn build_source_slot_receipt(
    profile: CapabilityProfile,
    cards: Vec<ProjectionCardSlots>,
) -> Result<ProjectionSourceSlotReceipt, ProjectionIssue> {
    let internal_cards = cards.into_iter().map(|entry| entry.0).collect();
    source_slots::build_receipt(profile, internal_cards)
        .map(ProjectionSourceSlotReceipt)
        .map_err(|error| ProjectionIssue::source_slots(None, error.to_string()))
}

/// Assemble a canonical `Pack`, stamp its derived digests, serialize it to JSON,
/// and self-verify the emitted bytes through `Catalog::from_json_for`.
pub fn assemble_verified_pack_json(
    schema_version: u16,
    profile: CapabilityProfile,
    provenance: PackProvenance,
    cards: Vec<CardDefinition>,
    token_definitions: Vec<TokenDefinition>,
    decks: Vec<DeckDefinition>,
    source_slots: Option<ProjectionSourceSlotReceipt>,
) -> Result<(Vec<u8>, PackAssemblySummary), ProjectionIssue> {
    let (bytes, receipt) = raw_assemble_verified_pack_json(
        schema_version,
        profile,
        provenance,
        cards,
        token_definitions,
        decks,
        source_slots.map(|entry| entry.0),
    )
    .map_err(|error| ProjectionIssue::pack_assembly(error.to_string()))?;
    Ok((
        bytes,
        PackAssemblySummary {
            fingerprint: receipt.fingerprint,
            schema_version: receipt.schema_version,
            profile: receipt.profile,
            cards: receipt.cards,
            token_definitions: receipt.token_definitions,
            decks: receipt.decks,
        },
    ))
}

/// Compute the canonical nonmodal derivative identifier for an authored path.
///
/// Delegates to the artifact loader's address implementation without exposing
/// derivative-address internals or granting pack admission authority.
pub fn derivative_id(
    ability: &str,
    path: &InstructionPath,
) -> Result<String, ProjectionIssue> {
    raw_derivative_id(ability, path)
        .map_err(|error| ProjectionIssue::digest(error.to_string()))
}

/// Compute the canonical v6 modal derivative identifier (`"token:v6m:<sha256>"`)
/// matching the artifact loader's address scheme byte-for-byte.
///
/// Exposed for `np-lowering` parity verification without leaking `derivative_address`.
pub fn modal_derivative_id(
    ability: &str,
    mode_index: usize,
    path: &InstructionPath,
) -> Result<String, ProjectionIssue> {
    derivative_id_for_mode(ability, mode_index, path)
        .map_err(|error| ProjectionIssue::digest(error.to_string()))
}

/// Reload and verify serialized pack bytes through [`Catalog::from_json_for`],
/// checking profile identity, schema bounds, and canonical fingerprint format.
pub fn assemble_and_verify_pack(
    pack_bytes: &[u8],
    profile: &str,
) -> Result<SelfLoadReceipt, ProjectionIssue> {
    let expected_profile = CapabilityProfile::from_name(profile)
        .map_err(|error| ProjectionIssue::pack_self_load(error.to_string()))?;
    let catalog = Catalog::from_json_for(pack_bytes, expected_profile)
        .map_err(|error| ProjectionIssue::pack_self_load(error.to_string()))?;

    if catalog.profile() != expected_profile {
        return Err(ProjectionIssue::pack_self_load(format!(
            "expected capability profile {} but loaded {}",
            expected_profile.name(),
            catalog.profile().name()
        )));
    }
    let schema_version = catalog.schema_version();
    if !(1..=PACK_SCHEMA_VERSION).contains(&schema_version) {
        return Err(ProjectionIssue::pack_self_load(format!(
            "unsupported native card pack schema {schema_version}"
        )));
    }
    let fingerprint_hex = catalog.fingerprint();
    if !validation::canonical_hex(fingerprint_hex, 64) {
        return Err(ProjectionIssue::pack_self_load(
            "loaded native card pack has invalid canonical fingerprint",
        ));
    }

    let total_cards = catalog.cards().len();
    let derivatives_loaded = catalog.cards().filter(|card| card.token).count();
    let cards_loaded = total_cards.saturating_sub(derivatives_loaded);

    Ok(SelfLoadReceipt {
        fingerprint: fingerprint_hex.to_owned(),
        schema_version,
        profile: catalog.profile().name().to_owned(),
        cards_loaded,
        derivatives_loaded,
        abilities_loaded: catalog.ability_index.len(),
        decks_loaded: catalog.decks().len(),
        registered_decks_loaded: catalog.registered_decks().len(),
    })
}

/// Verify owned pack bytes through [`assemble_and_verify_pack`] and wrap them
/// in an opaque [`CheckedPackBytes`] paired with its [`SelfLoadReceipt`].
pub fn check_pack_bytes(
    pack_bytes: Vec<u8>,
    profile: &str,
) -> Result<CheckedPackBytes, ProjectionIssue> {
    let receipt = assemble_and_verify_pack(&pack_bytes, profile)?;
    Ok(CheckedPackBytes {
        bytes: pack_bytes,
        receipt,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::artifacts::{
        AbilityKind, CardType, ManaColor, ManaCost, Operation, assemble_verified_pack_json,
        canonical_fingerprint, fixture_ability, fixture_card_provenance, source_slots,
        synthetic_provenance,
    };

    const CARD_ID: &str = "00000000-0000-0000-0000-000000000001";
    const ABILITY_ID: &str = "00000000-0000-0000-0000-000000000001:spell:0";
    const TOKEN_ID: &str = "token:00000000-0000-0000-0000-000000000001:spell:0:0";

    fn sample_token_maker_card(
        id: &str,
        name: &str,
        ability_id: &str,
        token_id: &str,
    ) -> CardDefinition {
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: id.to_owned(),
            name: name.to_owned(),
            card_types: vec![CardType::Instant],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: Vec::new(),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: vec![ManaColor::White],
            color_identity: vec![ManaColor::White],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [1, 0, 0, 0, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![fixture_ability(
                ability_id,
                AbilityKind::Spell,
                Vec::new(),
                vec![Operation::CreateToken {
                    token: token_id.to_owned(),
                    count: 1,
                    recipient: None,
                    tapped: false,
                    attacking: false,
                    cleanup: None,
                }],
            )],
            source: fixture_card_provenance(),
            saga_final_chapter: None,
        }
    }

    fn sample_soldier_token(token_id: &str, card_id: &str, ability_id: &str) -> TokenDefinition {
        TokenDefinition {
            id: token_id.to_owned(),
            parent_card: card_id.to_owned(),
            parent_ability: ability_id.to_owned(),
            instruction_path: None,
            definition_sha256: String::new(),
            name: "Soldier".to_owned(),
            card_types: vec![CardType::Creature],
            subtypes: vec!["Soldier".to_owned()],
            colors: vec![ManaColor::White],
            power: Some(1),
            toughness: Some(1),
            keywords: Vec::new(),
            abilities: Vec::new(),
            legendary: false,
        }
    }

    #[test]
    fn leveler_projection_preserves_the_band_receipt_and_rejects_the_wrong_band() {
        use crate::artifacts::continuous::QualifiedContinuousModifier;

        let owner = format!("{CARD_ID}:static:front:n2");
        let child = format!("{CARD_ID}:static:front:n6");
        let modifier: QualifiedContinuousModifier = serde_json::from_value(serde_json::json!({
            "base": {
                "recipients": {"kind": "source_object", "predicate": {
                    "zones": ["battlefield"], "types_all": ["creature"]
                }},
                "modifier": {"power": 0, "toughness": 0}
            },
            "leveler_bands": {"bands": [
                {"minimum_level": 1, "maximum_level": 3, "power": 2, "toughness": 2},
                {"minimum_level": 4, "power": 4, "toughness": 4, "keywords": [Keyword::Flying],
                 "semantic_keys": [child]}
            ]}
        }))
        .unwrap();
        let mut card = sample_token_maker_card(CARD_ID, "Leveler", ABILITY_ID, TOKEN_ID);
        card.card_types = vec![CardType::Creature];
        card.power = Some(1);
        card.toughness = Some(1);
        card.abilities[0].id = format!("{CARD_ID}:spell:front");
        card.abilities[0].instructions.clear();
        card.abilities.push(fixture_ability(
            &owner,
            AbilityKind::QualifiedContinuous { modifier },
            vec![],
            vec![],
        ));
        let digest = canonical_json_sha256(&card.abilities[1], "").unwrap();
        let build = |band, wire_sha256| {
            build_card_source_slots(
                &card,
                card.source.card_program_fingerprint.clone(),
                true,
                vec![
                    ProjectionSourceSlot {
                        key: owner.clone(),
                        face_id: "front".into(),
                        source_line: Some(2),
                        representation: ProjectionSlotRepresentation::Ability {
                            keywords: vec![],
                            equip: false,
                            scry: false,
                            cycling: false,
                            wire_sha256: digest.clone(),
                        },
                    },
                    ProjectionSourceSlot {
                        key: child.clone(),
                        face_id: "front".into(),
                        source_line: Some(6),
                        representation: ProjectionSlotRepresentation::LevelerBandKeywords {
                            owner: owner.clone(),
                            band,
                            keywords: vec![Keyword::Flying],
                            wire_sha256,
                        },
                    },
                ],
                6,
            )
        };
        let slots = build(1, digest.clone()).unwrap();
        let wire = serde_json::to_value(slots.0).unwrap();
        assert_eq!(
            wire["slots"][1]["representation"],
            serde_json::json!({
                "kind": "leveler_band_keywords", "owner": owner, "band": 1,
                "keywords": [Keyword::Flying], "wire_sha256": digest
            })
        );
        assert!(build(0, digest.clone()).is_err());
        assert!(build(1, "0".repeat(64)).is_err());
    }

    #[test]
    fn station_symbol_projection_binds_threshold_activation_and_rejects_forged_slots() {
        use crate::artifacts::activation::{
            ActivationAccess, ActivationCost, ActivationResult, ActivationSpec, ActivationTiming,
        };
        use crate::artifacts::continuous::QualifiedContinuousModifier;
        use crate::artifacts::cost::{CostSpec, ObjectCost};
        use crate::artifacts::selected_cost::{PayerAccess, SelectedCost, SelectedOperation, SourceRelation};
        use crate::artifacts::ObjectPredicate;
        use np_game_types::object::Zone;

        let owner = format!("{CARD_ID}:static:front:n2:station-symbol-scope");
        let child = format!("{CARD_ID}:static:front:n3");
        let producer = format!("{CARD_ID}:ability:ab1");
        let modifier: QualifiedContinuousModifier = serde_json::from_value(serde_json::json!({
            "base": {
                "recipients": {"kind":"source_object", "predicate":{"zones":["battlefield"]}},
                "modifier":{"power":0,"toughness":0}
            },
            "station_symbols":{"symbols":[{"minimum":4},
                {"minimum":8,"power":3,"toughness":4,"keywords":[Keyword::Flying],
                    "semantic_keys":[child]}]}
        })).unwrap();
        let mut card = sample_token_maker_card(CARD_ID, "Station fixture", ABILITY_ID, TOKEN_ID);
        card.card_types = vec![CardType::Artifact];
        card.subtypes = vec!["spacecraft".into()];
        card.power = Some(3);
        card.toughness = Some(4);
        card.keywords.clear();
        card.abilities[0].id = format!("{CARD_ID}:spell:front");
        card.abilities[0].instructions.clear();
        let mut activate = fixture_ability(&producer, AbilityKind::Activated {
            activation: ActivationSpec {
                access: ActivationAccess::BattlefieldController, timing: ActivationTiming::Sorcery,
                cost: ActivationCost { mana: ManaCost { generic:0, colored:[0;6] },
                    tap_source:false, untap_source:false, sacrifice_source:false, exile_source:false,
                    discard_source:false, life_payment:0, energy_payment:0, loyalty_delta:None,
                    crew_power:None, selected_cost:None, station:None },
                result: ActivationResult::Stack, spend_restriction: None, requirements: Default::default(),
            },
        }, vec![], vec![Operation::Station]);
        activate.costs = Some(CostSpec {
            objects: vec![ObjectCost::Selected { term: SelectedCost {
                operation: SelectedOperation::Tap, access: PayerAccess::ControlledBattlefield,
                source_relation: SourceRelation::Another, count: 1,
                predicate: Some(ObjectPredicate {
                    zones: vec![Zone::Battlefield], types_any: vec![CardType::Creature], ..Default::default()
                }),
            } }],
            ..Default::default()
        });
        card.abilities.push(activate);
        card.abilities.push(fixture_ability(&owner, AbilityKind::QualifiedContinuous { modifier },
            vec![], vec![]));
        let digest = canonical_json_sha256(&card.abilities[2], "").unwrap();
        let build = |candidate: &CardDefinition, slot: Option<ProjectionSourceSlot>| {
            let native_slots = candidate.abilities[1..].iter().zip([1, 2]).map(|(native, line)| {
                ProjectionSourceSlot {
                    key: native.id.clone(), face_id: "front".into(), source_line: Some(line),
                    representation: ProjectionSlotRepresentation::Ability {
                        keywords: vec![], equip: false, cycling: false, scry: false,
                        wire_sha256: canonical_json_sha256(native, "").unwrap(),
                    },
                }
            });
            build_card_source_slots(candidate, candidate.source.card_program_fingerprint.clone(),
                true, native_slots.chain(slot).collect(), 6)
        };
        let slot = |line, minimum, keyword, wire_sha256| ProjectionSourceSlot {
            key: child.clone(), face_id: "front".into(), source_line: Some(line),
            representation: ProjectionSlotRepresentation::StationSymbolKeywords {
                owner: owner.clone(), minimum, keywords: vec![keyword], wire_sha256,
            },
        };
        let valid = slot(3, 8, Keyword::Flying, digest.clone());
        let checked = build(&card, Some(valid.clone())).unwrap();
        let wire = serde_json::to_value(checked.0).unwrap();
        assert_eq!(wire["slots"][2]["representation"]["kind"], "station_symbol_keywords");
        assert!(build(&card, None).is_err());
        assert!(build(&card, Some(slot(2, 8, Keyword::Flying, digest.clone()))).is_err());
        assert!(build(&card, Some(slot(3, 4, Keyword::Flying, digest.clone()))).is_err());
        assert!(build(&card, Some(slot(3, 8, Keyword::Trample, digest))).is_err());
        assert!(build(&card, Some(slot(3, 8, Keyword::Flying, "0".repeat(64)))).is_err());
        let [ObjectCost::Selected { term }] =
            card.abilities[1].costs.as_mut().unwrap().objects.as_mut_slice() else { panic!("Station payment") };
        term.source_relation = SourceRelation::Eligible;
        assert!(build(&card, Some(valid)).is_err());
    }

    fn sample_source_slot_receipt(card: &CardDefinition) -> source_slots::SourceSlotReceipt {
        let ability = &card.abilities[0];
        let ability_wire = serde_json::to_value(ability).expect("serialize ability");
        let wire_sha256 = canonical_fingerprint(&ability_wire, "").expect("ability wire hash");
        let mut receipt = serde_json::json!({
            "schema_version": 1,
            "stock_preflight_schema_version": 3,
            "profile": "commander_review",
            "cards": [{
                "oracle_id": card.id,
                "card_program_fingerprint": card.source.card_program_fingerprint,
                "stock_preflight_program_fingerprint": card.source.card_program_fingerprint,
                "implicit_permanent_spell": false,
                "slots": [{
                    "key": ability.id,
                    "face_id": "front",
                    "source_line": 1,
                    "representation": {
                        "kind": "ability",
                        "keywords": [],
                        "equip": false,
                        "scry": false,
                        "cycling": false,
                        "wire_sha256": wire_sha256
                    }
                }]
            }],
            "receipt_sha256": ""
        });
        let receipt_sha256 =
            canonical_fingerprint(&receipt, "receipt_sha256").expect("receipt hash");
        receipt["receipt_sha256"] = serde_json::Value::String(receipt_sha256);
        serde_json::from_value(receipt).expect("deserialize source slot receipt")
    }

    #[test]
    fn validate_lowered_card_accepts_valid_card_and_stamps_derivative_digest() {
        let card = sample_token_maker_card(CARD_ID, "Test Token Maker", ABILITY_ID, TOKEN_ID);
        let token = sample_soldier_token(TOKEN_ID, CARD_ID, ABILITY_ID);

        let bundle = validate_lowered_card(&card, &[token], PACK_SCHEMA_VERSION)
            .expect("valid lowered card should pass checked façade");
        assert_eq!(bundle.card_id(), CARD_ID);
        assert_eq!(bundle.schema_version(), PACK_SCHEMA_VERSION);
        assert_eq!(bundle.profile(), CapabilityProfile::CommanderReview);
        assert_eq!(bundle.ability_count(), 1);
        assert_eq!(bundle.derivative_count(), 1);
        assert_eq!(bundle.definition_sha256().len(), 64);
        assert_eq!(bundle.derivatives()[0].definition_sha256.len(), 64);

        let compiled = bundle.into_compiled();
        assert_eq!(compiled.card().id, CARD_ID);
        assert_eq!(compiled.receipt().derivative_count(), 1);
        assert_eq!(compiled.receipt().ability_count(), 1);
    }

    #[test]
    fn validate_lowered_card_rejects_forged_derivative_digest() {
        let card = sample_token_maker_card(CARD_ID, "Forged Token Maker", ABILITY_ID, TOKEN_ID);
        let mut forged = sample_soldier_token(TOKEN_ID, CARD_ID, ABILITY_ID);
        forged.definition_sha256 = "f".repeat(64);

        let issue = validate_lowered_card(&card, &[forged], PACK_SCHEMA_VERSION)
            .expect_err("forged derivative digest must be rejected");
        assert_eq!(issue.stage(), ProjectionStage::DerivativeValidation);
        assert_eq!(issue.card(), Some(CARD_ID));
        assert!(issue.detail().contains("fingerprint mismatch"));
    }

    #[test]
    fn validate_lowered_card_rejects_invalid_and_orphan_derivative() {
        let card = sample_token_maker_card(CARD_ID, "Orphan Token Maker", ABILITY_ID, TOKEN_ID);
        let orphan = sample_soldier_token(
            "token:00000000-0000-0000-0000-000000000001:spell:missing:0",
            CARD_ID,
            "00000000-0000-0000-0000-000000000001:spell:missing",
        );

        let issue = validate_lowered_card(&card, &[orphan], PACK_SCHEMA_VERSION)
            .expect_err("orphan derivative must be rejected");
        assert_eq!(issue.stage(), ProjectionStage::DerivativeValidation);
        assert_eq!(issue.card(), Some(CARD_ID));
        assert!(issue.detail().contains("parent ability unavailable"));
    }

    #[test]
    fn validate_lowered_card_rejects_invalid_card_and_unsupported_schema() {
        let mut token_card =
            sample_token_maker_card(CARD_ID, "Illegal Top-Level Token", ABILITY_ID, TOKEN_ID);
        token_card.token = true;
        let token_issue = validate_lowered_card(&token_card, &[], PACK_SCHEMA_VERSION)
            .expect_err("top-level token card must be rejected");
        assert_eq!(token_issue.stage(), ProjectionStage::CardValidation);
        assert_eq!(token_issue.card(), Some(CARD_ID));

        let card = sample_token_maker_card(CARD_ID, "Missing Derivative", ABILITY_ID, TOKEN_ID);
        let low_schema_issue =
            validate_lowered_card(&card, &[], 1).expect_err("schema version 1 must be rejected");
        assert_eq!(low_schema_issue.stage(), ProjectionStage::CardValidation);

        let high_schema_issue = validate_lowered_card(&card, &[], PACK_SCHEMA_VERSION + 1)
            .expect_err("unsupported future schema version must be rejected");
        assert_eq!(high_schema_issue.stage(), ProjectionStage::CardValidation);

        let missing_derivative_issue = validate_lowered_card(&card, &[], PACK_SCHEMA_VERSION)
            .expect_err("card referencing missing derivative must be rejected");
        assert_eq!(
            missing_derivative_issue.stage(),
            ProjectionStage::DerivativeValidation
        );
        assert!(
            missing_derivative_issue
                .detail()
                .contains("exact derivative closure missing")
        );
    }

    #[test]
    fn validate_lowered_card_definition_sha256_is_deterministic() {
        let card = sample_token_maker_card(CARD_ID, "Deterministic Card", ABILITY_ID, TOKEN_ID);
        let token = sample_soldier_token(TOKEN_ID, CARD_ID, ABILITY_ID);

        let first = validate_lowered_card(&card, std::slice::from_ref(&token), PACK_SCHEMA_VERSION)
            .expect("first validation");
        let second = validate_lowered_card(&card, &[token.clone()], PACK_SCHEMA_VERSION)
            .expect("second validation");
        let direct = canonical_json_sha256(&card, "").expect("direct canonical digest");

        assert_eq!(first.definition_sha256(), second.definition_sha256());
        assert_eq!(first.definition_sha256(), direct);
        assert!(validation::canonical_hex(first.definition_sha256(), 64));

        let mut mutated = card;
        mutated.name = "Deterministic Card Renamed".to_owned();
        let third = validate_lowered_card(&mutated, &[token], PACK_SCHEMA_VERSION)
            .expect("mutated validation");
        assert_ne!(first.definition_sha256(), third.definition_sha256());
    }

    #[test]
    fn assemble_and_verify_pack_round_trips_and_rejects_tampering_or_wrong_profile() {
        let card = sample_token_maker_card(CARD_ID, "Pack Card", ABILITY_ID, TOKEN_ID);
        let token = sample_soldier_token(TOKEN_ID, CARD_ID, ABILITY_ID);
        let source_slots = sample_source_slot_receipt(&card);
        let provenance =
            synthetic_provenance(&[], CapabilityProfile::CommanderReview, "oracle-ir-v1301")
                .expect("synthetic provenance");

        let (bytes, assembly) = assemble_verified_pack_json(
            PACK_SCHEMA_VERSION,
            CapabilityProfile::CommanderReview,
            provenance,
            vec![card],
            vec![token],
            Vec::new(),
            Some(source_slots),
        )
        .expect("pack assembly should succeed");

        let receipt = assemble_and_verify_pack(&bytes, "commander_review")
            .expect("self-load verification should succeed");
        assert_eq!(receipt.fingerprint(), assembly.fingerprint);
        assert_eq!(receipt.schema_version(), PACK_SCHEMA_VERSION);
        assert_eq!(receipt.profile(), "commander_review");
        assert_eq!(receipt.cards_loaded(), 1);
        assert_eq!(receipt.derivatives_loaded(), 1);
        assert_eq!(receipt.abilities_loaded(), 1);
        assert_eq!(receipt.decks_loaded(), 0);
        assert_eq!(receipt.registered_decks_loaded(), 0);

        let checked = check_pack_bytes(bytes.clone(), "commander_review")
            .expect("checked pack bytes should succeed");
        assert_eq!(checked.receipt(), &receipt);
        assert_eq!(checked.as_bytes(), bytes.as_slice());

        let unknown_profile = assemble_and_verify_pack(&bytes, "no_such_profile")
            .expect_err("unknown profile must fail");
        assert_eq!(unknown_profile.stage(), ProjectionStage::PackSelfLoad);

        let wrong_profile = assemble_and_verify_pack(&bytes, "commander_duel")
            .expect_err("mismatched profile must fail");
        assert_eq!(wrong_profile.stage(), ProjectionStage::PackSelfLoad);

        let mut tampered_value: serde_json::Value =
            serde_json::from_slice(&bytes).expect("parse pack json");
        tampered_value["cards"][0]["name"] = serde_json::Value::String("Tampered".to_owned());
        let tampered_bytes = serde_json::to_vec(&tampered_value).expect("serialize tampered pack");
        let tampered_err = assemble_and_verify_pack(&tampered_bytes, "commander_review")
            .expect_err("tampered pack bytes must fail fingerprint verification");
        assert_eq!(tampered_err.stage(), ProjectionStage::PackSelfLoad);
        assert!(tampered_err.detail().contains("fingerprint"));
    }
}

/// Check a definition's schema shape without granting pack or execution authority.
pub fn validate_definition_shape(card: &CardDefinition, schema_version: u16) -> Result<(), super::ArtifactError> {
    validation::validate_card(card, schema_version)
}

/// Pure shape queries shared with runtime admission consumers.
pub use np_program_ir::artifacts::{opponent_attachment_activation, opponent_attachment_target};
pub use super::validation::validate_saga_final_chapter;
