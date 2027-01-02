//! Immutable, source-pinned gameplay input emitted by the offline CardProgram exporter.
//!
//! Core IR types, mechanics helpers, admission logic, and validation routines
//! live in `np-program-{ir,mechanics,admission-ops,admission,validation}`. This
//! module re-exports their public API and owns `ProgramRegistry` (`Catalog`),
//! verified pack decoding/assembly, inspection models, and trait bindings.

pub use np_program_ir::artifacts::*;
pub use np_program_mechanics::artifacts::{
    attachment, awaken, cast_permissions, cast_watch, deck_construction, derivative_address,
    effect_operands, entry, fingerprint, reanimation_departure, sha256_hex, stamp_token_digests,
    sticker_sheet, target_plan, temporary_activation, write_canonical,
};
pub use np_program_mechanics::artifacts::target_plan::{
    optional_destroy_player_mill_body, optional_destroy_player_mill_groups,
    optional_exile_power_life_body, optional_exile_power_life_groups,
};
pub use np_program_validation::registration::{
    CardPrinting, OriginalCardIdentity, PrintingMarks, RegisteredDeck, RegisteredDeckEntry,
    RegistrationCatalog, RegistrationRole, RegistrationScope, RulesSetupProfile,
};
pub use np_program_validation::validation::{
    AdmissionStage, ArtifactIssue, ValidationCatalog,
};
pub use np_program_validation::token::{
    blood_discard_cost, exact_three_of_one_color, is_exact_ability_token,
    is_exact_ability_token_for_pack, is_sacrifice_for_colorless, virtuous_role_quantity,
};
pub use np_program_validation::validation::CardDefinitionValidateExt;
pub use np_program_validation::{
    OperationValidateExt, TokenValidateExt, canonical_hex, is_cast_entry_graveyard_exchange,
    operation_requires_v4, operation_requires_v5, operation_requires_v6, oracle_id,
    registration, requires_v4_recipient, source_slots, validate_emblem_definition,
    validate_operation, validate_token_for_pack, validate_token_shape, validation,
};

#[cfg(test)]
pub(crate) use self::derivative_address::derivative_id;
pub(crate) use self::derivative_address::derivative_id_for_mode;
pub use np_program_mechanics::artifacts::MechanicsCatalog;

mod dungeon;
mod inspection;
mod legacy;
pub mod projection;
pub mod variant_setup;

pub use inspection::{InspectionCatalog, VerifiedPack};

use np_game_types::error::{Error, ErrorCode};
use np_program_admission::{AdmissionCatalog, AdmissionHost};
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;

#[derive(Debug, Serialize)]
pub struct ArtifactAdmissionReport {
    pub fingerprint: String,
    pub schema_version: u16,
    pub cards_checked: usize,
    pub derivatives_checked: usize,
    pub abilities_checked: usize,
    pub decks_checked: usize,
    pub issues: Vec<ArtifactIssue>,
}

#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct Pack {
    schema_version: u16,
    fingerprint: String,
    provenance: PackProvenance,
    cards: Vec<CardDefinition>,
    decks: Vec<DeckDefinition>,
    token_definitions: Vec<TokenDefinition>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    source_slots: Option<source_slots::SourceSlotReceipt>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    registered_decks: Vec<RegisteredDeck>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub emblems: Vec<EmblemDefinition>,
}

#[derive(Clone, Copy, Debug)]
enum ProgramLocation {
    Primary(usize),
    Secondary(usize),
}

#[derive(Clone, Debug)]
pub struct ProgramRegistry {
    schema_version: u16,
    profile: CapabilityProfile,
    pack_fingerprint: String,
    provenance: PackProvenance,
    cards: Vec<CardDefinition>,
    pack_len: usize,
    card_index: BTreeMap<CardId, usize>,
    ability_index: BTreeMap<AbilityId, (usize, ProgramLocation)>,
    effect_index: EffectIndex,
    reanimation_companions: reanimation_departure::Companions,
    decks: Vec<DeckDefinition>,
    registered_decks: Vec<RegisteredDeck>,
    emblems: Vec<EmblemDefinition>,
    tracks_upkeep_boundaries: bool,
    tracks_permanent_activations: bool,
    tracks_expend: bool,
    tracks_player_speed: bool,
    form_sources: std::collections::BTreeSet<String>,
}

pub(crate) type Catalog = ProgramRegistry;

type EffectIndex = BTreeMap<
    AbilityId,
    BTreeMap<Option<ModeId>, BTreeMap<InstructionPath, effect_operands::CanonicalEffect>>,
>;

impl MechanicsCatalog for ProgramRegistry {
    fn schema_version(&self) -> u16 {
        self.schema_version
    }

    fn card_for_ability(&self, id: &str) -> Option<&CardDefinition> {
        ProgramRegistry::card_for_ability(self, id)
    }

    fn face_for_ability(&self, id: &str) -> Option<CardFaceRef<'_>> {
        ProgramRegistry::face_for_ability(self, id)
    }

    fn token(&self, id: &str) -> Option<&CardDefinition> {
        ProgramRegistry::token(self, id)
    }

    fn token_at_instruction_root(
        &self,
        id: &str,
        parent_ability: &str,
        root: usize,
    ) -> Option<&CardDefinition> {
        ProgramRegistry::token_at_instruction_root(self, id, parent_ability, root)
    }
}

impl AdmissionCatalog for ProgramRegistry {
    fn card(&self, id: &str) -> Option<&CardDefinition> {
        ProgramRegistry::card(self, id)
    }

    fn ability(&self, id: &str) -> Option<&AbilityDefinition> {
        ProgramRegistry::ability(self, id)
    }

    fn validate_operation(&self, operation: &Operation) -> Result<(), Error> {
        validate_operation(operation)
    }

    fn is_exact_treasure(&self, card: &CardDefinition) -> bool {
        np_program_validation::token::is_exact_treasure(card)
    }

    fn is_exact_ability_token(&self, card: &CardDefinition) -> bool {
        np_program_validation::token::is_exact_ability_token(card)
    }

    fn is_exact_ability_token_for_pack(&self, card: &CardDefinition, version: u16) -> bool {
        np_program_validation::token::is_exact_ability_token_for_pack(card, version)
    }
}

impl AdmissionHost for ProgramRegistry {
    fn operation_requires_v4(&self, operation: &Operation) -> bool {
        operation_requires_v4(operation)
    }

    fn operation_requires_v5(&self, operation: &Operation) -> bool {
        operation_requires_v5(operation)
    }

    fn operation_requires_v6(&self, operation: &Operation) -> bool {
        operation_requires_v6(operation)
    }

    fn validate_token_for_pack(&self, token: &TokenDefinition, version: u16) -> bool {
        validate_token_for_pack(token, version)
    }
}

impl RegistrationCatalog for ProgramRegistry {
    fn profile(&self) -> CapabilityProfile {
        self.profile
    }
}

impl ValidationCatalog for ProgramRegistry {
    fn cards(&self) -> &[CardDefinition] {
        &self.cards
    }

    fn decks(&self) -> &[DeckDefinition] {
        &self.decks
    }

    fn registered_decks(&self) -> &[RegisteredDeck] {
        &self.registered_decks
    }

    fn reanimation_companions(&self) -> &reanimation_departure::Companions {
        &self.reanimation_companions
    }
}

// This is an exclusion test only. A qualifying source anywhere in the
// catalog still requires the full battlefield walk and per-object predicates.
// Check the final catalog including materialized derivative tokens.
fn form_sources(cards: &[CardDefinition]) -> std::collections::BTreeSet<String> {
    cards
        .iter()
        .filter(|card| {
            card.all_face_abilities().any(|ability| match &ability.kind {
                AbilityKind::ControlledEnchantmentAnimation => true,
                AbilityKind::QualifiedContinuous { modifier } => !modifier.form_changes.is_empty(),
                AbilityKind::QualifiedContinuousGroup { modifiers } => {
                    modifiers.iter().any(|modifier| !modifier.form_changes.is_empty())
                }
                _ => false,
            })
        })
        .map(|card| card.id.clone())
        .collect()
}

impl Catalog {
    pub fn from_json(bytes: &[u8]) -> Result<Self, ArtifactError> {
        Self::from_json_for(bytes, CapabilityProfile::CommanderReview)
    }

    pub fn from_json_for(bytes: &[u8], expected: CapabilityProfile) -> Result<Self, ArtifactError> {
        let mut catalog = Self::decode_verified(bytes, expected)?;
        let mut index = EffectIndex::new();
        validation::visit_issues(
            &catalog,
            |issue| Err(ArtifactError::new(issue.detail)),
            |ability, mode, path, effect| {
                index
                    .entry(ability.into())
                    .or_default()
                    .entry(mode)
                    .or_default()
                    .insert(path, effect);
            },
        )?;
        catalog.effect_index = index;
        Ok(catalog)
    }

    /// Inspect all independently validated cards and abilities in one verified pack.
    /// Digest, source, index or derivative-closure failures stop before the walk.
    /// This API never returns a catalog that could start a match.
    pub fn diagnose_json(bytes: &[u8]) -> Result<ArtifactAdmissionReport, ArtifactError> {
        Self::diagnose_json_for(bytes, CapabilityProfile::CommanderReview)
    }

    pub fn diagnose_json_for(
        bytes: &[u8],
        expected: CapabilityProfile,
    ) -> Result<ArtifactAdmissionReport, ArtifactError> {
        let catalog = Self::decode_verified(bytes, expected)?;
        let mut issues = Vec::new();
        validation::visit_issues(
            &catalog,
            |issue| {
                issues.push(issue);
                Ok(())
            },
            |_, _, _, _| {},
        )?;
        let derivatives_checked = catalog.cards.iter().filter(|card| card.token).count();
        Ok(ArtifactAdmissionReport {
            fingerprint: catalog.pack_fingerprint,
            schema_version: catalog.schema_version,
            cards_checked: catalog.cards.len() - derivatives_checked,
            derivatives_checked,
            abilities_checked: catalog.ability_index.len(),
            decks_checked: catalog.decks.len() + catalog.registered_decks.len(),
            issues,
        })
    }

    fn decode_verified(bytes: &[u8], expected: CapabilityProfile) -> Result<Self, ArtifactError> {
        // Recursive operation variants can exhaust the small Windows debug
        // caller stack during serde decoding. Keep the exact same validation
        // and recursion limits as the release and browser paths.
        #[cfg(all(windows, debug_assertions))]
        {
            std::thread::scope(|scope| {
                std::thread::Builder::new()
                    .name("native-pack-decode".into())
                    .stack_size(16 * 1024 * 1024)
                    .spawn_scoped(scope, || Self::decode_pack(bytes, expected))
                    .map_err(|e| ArtifactError::new(format!("Cannot start pack decoder: {e}")))?
                    .join()
                    .unwrap_or_else(|e| std::panic::resume_unwind(e))
            })
        }
        #[cfg(not(all(windows, debug_assertions)))]
        Self::decode_pack(bytes, expected)
    }

    fn decode_pack(bytes: &[u8], expected: CapabilityProfile) -> Result<Self, ArtifactError> {
        #[derive(Deserialize)]
        struct Header {
            schema_version: u16,
        }
        let header: Header = serde_json::from_slice(bytes).map_err(|error| {
            ArtifactError::new(format!("Invalid native card pack header: {error}"))
        })?;
        let (mut pack, source_wire) = match header.schema_version {
            1 => (legacy::load_v1(bytes)?, None),
            2 | 3 | 4 | 5 | PACK_SCHEMA_VERSION => {
                let pack: Pack = serde_json::from_slice(bytes).map_err(|error| {
                    ArtifactError::new(format!("Invalid native card pack: {error}"))
                })?;
                let wire: serde_json::Value = serde_json::from_slice(bytes).map_err(|error| {
                    ArtifactError::new(format!("Invalid native card pack wire: {error}"))
                })?;
                verify_fingerprint(&wire, &pack.fingerprint)?;
                if header.schema_version < 6 {
                    validation::reject_v6_wire_fields(&wire)?;
                }
                if header.schema_version < EMBLEM_DEFINITION_SCHEMA_VERSION
                    && wire.get("emblems").is_some()
                {
                    return Err(ArtifactError::new(format!(
                        "Emblem definitions require schema-v{EMBLEM_DEFINITION_SCHEMA_VERSION}"
                    )));
                }
                if header.schema_version < 5
                    && (wire.get("registered_decks").is_some()
                        || wire["cards"].as_array().is_some_and(|cards| {
                            cards.iter().any(|card| card.get("snow").is_some())
                        }))
                {
                    return Err(ArtifactError::new(
                        "Registered deck or Snow metadata requires schema-v5",
                    ));
                }
                (pack, (header.schema_version >= 4).then_some(wire))
            }
            version => {
                return Err(ArtifactError::new(format!(
                    "Unsupported native card pack schema {version}"
                )));
            }
        };
        validation::validate_provenance(&pack.provenance, pack.schema_version)?;
        let profile = CapabilityProfile::from_name(&pack.provenance.profile)?;
        if expected != profile {
            return Err(profile_mismatch(expected, profile));
        }
        validation::verify_profile_receipt(
            pack.schema_version,
            &pack.provenance,
            &pack.cards,
            &pack.decks,
            profile,
        )?;
        source_slots::verify(
            pack.schema_version,
            pack.source_slots.as_ref(),
            &pack.cards,
            &pack.token_definitions,
            profile,
            source_wire.as_ref(),
        )?;
        if pack.cards.is_empty() {
            return Err(ArtifactError::new(
                "Native card pack has no card definitions",
            ));
        }
        let token_rows = validation::materialize_tokens(
            &pack.cards,
            &pack.token_definitions,
            pack.schema_version,
        )?;
        if pack.cards.iter().any(|card| card.token) {
            return Err(ArtifactError::new(
                "Token definitions must use the derivative inventory",
            ));
        }
        pack.cards.extend(token_rows);
        let pack_len = pack.cards.len();
        np_program_mechanics::artifacts::dungeon::append_for_pack(
            &mut pack.cards,
            pack.schema_version,
            validation::materialize_tokens,
        )?;
        let (card_index, ability_index, tracks_upkeep_boundaries) =
            index_pack_cards(&pack.cards, pack.schema_version)?;
        validate_emblems(&pack.emblems, pack.schema_version)?;
        let reanimation_companions = if pack.schema_version == 6 {
            reanimation_departure::derive(&pack.cards, &ability_index)?
        } else {
            Default::default()
        };
        Ok(Self {
            schema_version: pack.schema_version,
            profile,
            pack_fingerprint: pack.fingerprint,
            provenance: pack.provenance,
            tracks_permanent_activations: tracks_permanent_activations(&pack.cards),
            tracks_expend: tracks_expend(&pack.cards),
            tracks_player_speed: tracks_player_speed(&pack.cards),
            form_sources: form_sources(&pack.cards),
            cards: pack.cards,
            pack_len,
            card_index,
            ability_index,
            effect_index: EffectIndex::new(),
            reanimation_companions,
            decks: pack.decks,
            registered_decks: pack.registered_decks,
            emblems: pack.emblems,
            tracks_upkeep_boundaries,
        })
    }

    pub fn normalized_effect(
        &self,
        ability: &str,
        path: &InstructionPath,
    ) -> Option<&effect_operands::CanonicalEffect> {
        self.effect_index.get(ability)?.get(&None)?.get(path)
    }

    pub fn normalized_effect_in_mode(
        &self,
        ability: &str,
        mode: ModeId,
        path: &InstructionPath,
    ) -> Option<&effect_operands::CanonicalEffect> {
        self.effect_index.get(ability)?.get(&Some(mode))?.get(path)
    }

    pub fn card(&self, id: &str) -> Option<&CardDefinition> {
        self.card_index.get(id).map(|&index| &self.cards[index])
    }

    pub fn ability(&self, id: &str) -> Option<&AbilityDefinition> {
        self.ability_index
            .get(id)
            .and_then(|&(card, location)| match location {
                ProgramLocation::Primary(index) => self.cards[card].abilities.get(index),
                ProgramLocation::Secondary(index) => {
                    self.cards[card].secondary_face.as_ref()?.abilities.get(index)
                }
            })
            .or_else(|| self.reanimation_companions.get(id).map(|(_, ability)| ability))
    }

    pub fn reanimation_companion(&self, card: &str, id: &str) -> Option<&AbilityDefinition> {
        let (index, ability) = self.reanimation_companions.get(id)?;
        (self.cards[*index].id == card).then_some(ability)
    }

    pub fn face_for_ability(&self, id: &str) -> Option<CardFaceRef<'_>> {
        let &(index, location) = self.ability_index.get(id)?;
        let card = self.cards.get(index)?;
        let secondary = match location {
            ProgramLocation::Primary(_) => None,
            ProgramLocation::Secondary(_) => Some(card.secondary_face.as_ref()?),
        };
        Some(match secondary {
            None => CardFaceRef {
                name: &card.name,
                card_types: &card.card_types,
                legendary: card.legendary,
                basic: card.basic,
                snow: card.snow,
                world: card.world,
                subtypes: &card.subtypes,
                power: card.power,
                toughness: card.toughness,
                keywords: &card.keywords,
                colors: &card.colors,
                mana_cost: card.mana_cost,
                aura_enchant: card.aura_enchant.as_ref(),
                saga_final_chapter: card.saga_final_chapter,
                abilities: &card.abilities,
            },
            Some(face) => CardFaceRef {
                name: &face.name,
                card_types: &face.card_types,
                legendary: face.legendary,
                basic: face.basic,
                snow: face.snow,
                world: face.world,
                subtypes: &face.subtypes,
                power: face.power,
                toughness: face.toughness,
                keywords: &face.keywords,
                colors: &face.colors,
                mana_cost: face.mana_cost,
                aura_enchant: face.aura_enchant.as_ref(),
                saga_final_chapter: face.saga_final_chapter,
                abilities: &face.abilities,
            },
        })
    }

    pub fn card_for_ability(&self, id: &str) -> Option<&CardDefinition> {
        self.ability_index
            .get(id)
            .map(|&(card, _)| &self.cards[card])
    }

    pub fn token(&self, id: &str) -> Option<&CardDefinition> {
        self.card(id).filter(|definition| definition.token)
    }

    /// Return a pack token only at the canonical non-modal root of its parent ability.
    pub fn token_at_instruction_root(
        &self,
        id: &str,
        parent_ability: &str,
        root: usize,
    ) -> Option<&CardDefinition> {
        let path = derivative_address::require_derivative_path(
            id,
            parent_ability,
            self.schema_version,
            None,
        )
        .ok()?;
        (path.root() == root).then(|| self.token(id)).flatten()
    }

    pub fn schema_version(&self) -> u16 {
        self.schema_version
    }

    pub fn profile(&self) -> CapabilityProfile {
        self.profile
    }

    pub fn require_profile(&self, expected: CapabilityProfile) -> Result<(), ArtifactError> {
        if expected != self.profile {
            return Err(profile_mismatch(expected, self.profile));
        }
        Ok(())
    }

    pub fn cards(&self) -> impl ExactSizeIterator<Item = &CardDefinition> {
        self.cards[..self.pack_len].iter()
    }

    pub fn decks(&self) -> &[DeckDefinition] {
        &self.decks
    }

    pub fn registered_deck(&self, id: &str) -> Option<&RegisteredDeck> {
        self.registered_decks.iter().find(|deck| deck.id == id)
    }

    pub fn original_card_identity(&self, id: &str) -> Option<OriginalCardIdentity<'_>> {
        self.card(id)
            .and_then(OriginalCardIdentity::from_definition)
    }

    pub fn registered_decks(&self) -> &[RegisteredDeck] {
        &self.registered_decks
    }

    pub fn emblem(&self, id: &str) -> Option<&EmblemDefinition> {
        self.emblems.iter().find(|emblem| emblem.id == id)
    }

    pub fn emblems(&self) -> &[EmblemDefinition] {
        &self.emblems
    }

    pub fn validate_registered_deck_match(
        &self,
        id: &str,
        expected_scope: RegistrationScope,
        expected_profile: CapabilityProfile,
        entries: &[RegisteredDeckEntry],
    ) -> Result<&RegisteredDeck, Error> {
        self.require_profile(expected_profile)
            .map_err(|error| Error::new(ErrorCode::InvalidArtifact, error.to_string()))?;
        self.registered_deck(id)
            .filter(|deck| deck.scope == expected_scope && deck.entries == entries)
            .ok_or_else(|| {
                Error::new(
                    ErrorCode::InvalidArtifact,
                    "ordered physical deck does not match its exact registration",
                )
            })
    }

    pub fn lookup_registered_deck(
        &self,
        expected_scope: RegistrationScope,
        expected_profile: CapabilityProfile,
        entries: &[RegisteredDeckEntry],
    ) -> Result<&RegisteredDeck, Error> {
        self.require_profile(expected_profile)
            .map_err(|error| Error::new(ErrorCode::InvalidArtifact, error.to_string()))?;
        let mut matches = self
            .registered_decks
            .iter()
            .filter(|deck| deck.scope == expected_scope && deck.entries == entries);
        let Some(deck) = matches.next() else {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "ordered physical deck has no exact registration",
            ));
        };
        if matches.next().is_some() {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "ordered physical deck has multiple matching registrations",
            ));
        }
        Ok(deck)
    }

    pub fn tracks_permanent_activations(&self) -> bool {
        self.tracks_permanent_activations
    }
    pub fn tracks_expend(&self) -> bool {
        self.tracks_expend
    }
    pub fn tracks_player_speed(&self) -> bool {
        self.tracks_player_speed
    }

    pub fn tracks_upkeep_boundaries(&self) -> bool {
        self.tracks_upkeep_boundaries
    }

    pub fn has_form_sources(&self) -> bool {
        !self.form_sources.is_empty()
    }

    /// Negative prefilter only. Activation, controller, current face and
    /// recipient matching are still evaluated on the live battlefield.
    pub fn may_supply_global_form(&self, definition: &str) -> bool {
        self.form_sources.contains(definition)
    }

    pub fn validate_deck(&self, commanders: &[CardId], library: &[CardId]) -> Result<(), Error> {
        let [commander] = commanders else {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "Expected one supported commander",
            ));
        };
        validation::validate_deck(
            self,
            commander,
            library.iter().map(|id| (id.as_str(), 1usize)),
        )
        .map_err(|error| Error::new(ErrorCode::InvalidArtifact, error.to_string()))
    }

    pub fn fingerprint(&self) -> &str {
        &self.pack_fingerprint
    }

    pub fn provenance(&self) -> &PackProvenance {
        &self.provenance
    }

    /// Validate a single lowered card and its derivative token definitions
    /// directly through `validation::visit_issues` without fabricating a V4+
    /// `SourceSlotReceipt`. Used by the Rust V6 projector (`lowering::project`).
    pub(crate) fn from_lowered_card(
        card: CardDefinition,
        token_definitions: Vec<TokenDefinition>,
        schema_version: u16,
        profile: CapabilityProfile,
    ) -> Result<Self, ArtifactError> {
        build_synthetic_catalog(vec![card], token_definitions, schema_version, profile)
    }
}

fn profile_mismatch(expected: CapabilityProfile, actual: CapabilityProfile) -> ArtifactError {
    ArtifactError::new(format!(
        "Expected capability profile {} but pack proves {}",
        expected.name(),
        actual.name()
    ))
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct PackAssemblyReceipt {
    pub fingerprint: String,
    pub schema_version: u16,
    pub profile: CapabilityProfile,
    pub cards: usize,
    pub token_definitions: usize,
    pub decks: usize,
}

#[cfg(test)]
pub(crate) fn canonical_fingerprint(
    value: &impl Serialize,
    omitted_field: &str,
) -> Result<String, ArtifactError> {
    fingerprint(value, omitted_field)
}

/// Assemble a canonical `Pack`, stamp its derived digests, serialize it to JSON,
/// and self-verify the emitted bytes through `Catalog::from_json_for`.
pub(crate) fn assemble_verified_pack_json(
    schema_version: u16,
    profile: CapabilityProfile,
    mut provenance: PackProvenance,
    cards: Vec<CardDefinition>,
    mut token_definitions: Vec<TokenDefinition>,
    decks: Vec<DeckDefinition>,
    source_slots: Option<source_slots::SourceSlotReceipt>,
) -> Result<(Vec<u8>, PackAssemblyReceipt), ArtifactError> {
    if !(2..=PACK_SCHEMA_VERSION).contains(&schema_version) {
        return Err(ArtifactError::new(format!(
            "Unsupported native card pack schema {schema_version}; expected 2..={PACK_SCHEMA_VERSION}"
        )));
    }
    if cards.is_empty() {
        return Err(ArtifactError::new(
            "Native card pack has no card definitions",
        ));
    }
    if cards.windows(2).any(|pair| pair[0].id >= pair[1].id) {
        return Err(ArtifactError::new(
            "Native card pack cards must be strictly sorted by id",
        ));
    }
    stamp_token_digests(&mut token_definitions)?;
    if !decks.is_empty() && profile != CapabilityProfile::CommanderReview {
        return Err(ArtifactError::new(format!(
            "Decks are only admitted for profile {} (got {})",
            CapabilityProfile::CommanderReview.name(),
            profile.name()
        )));
    }
    if schema_version >= 3 {
        provenance.profile_receipt = Some(ProfileReceipt {
            profile,
            card_programs_sha256: validation::profile_program_fingerprint(&cards, profile)?,
        });
    } else if provenance.profile_receipt.is_some() {
        return Err(ArtifactError::new(
            "Profile receipt requires pack schema version 3 or newer",
        ));
    }
    if schema_version >= 4 && source_slots.is_none() {
        return Err(ArtifactError::new(
            "Source-slot receipt is required for pack schema version 4 or newer",
        ));
    }
    if schema_version < 4 && source_slots.is_some() {
        return Err(ArtifactError::new(
            "Source-slot receipt requires pack schema version 4 or newer",
        ));
    }
    let card_count = cards.len();
    let token_count = token_definitions.len();
    let deck_count = decks.len();
    let mut pack = Pack {
        schema_version,
        fingerprint: String::new(),
        provenance,
        cards,
        decks,
        token_definitions,
        source_slots,
        registered_decks: Vec::new(),
        emblems: Vec::new(),
    };
    pack.fingerprint = fingerprint(&pack, "fingerprint")?;
    let mut bytes = serde_json::to_vec_pretty(&pack).map_err(|error| {
        ArtifactError::new(format!("Cannot serialize native card pack: {error}"))
    })?;
    bytes.push(b'\n');
    let verified = Catalog::from_json_for(&bytes, profile)?;
    Ok((
        bytes,
        PackAssemblyReceipt {
            fingerprint: verified.fingerprint().to_owned(),
            schema_version,
            profile,
            cards: card_count,
            token_definitions: token_count,
            decks: deck_count,
        },
    ))
}

fn verify_fingerprint(value: &impl Serialize, expected: &str) -> Result<(), ArtifactError> {
    if fingerprint(value, "fingerprint")? != expected {
        return Err(ArtifactError::new("Native card pack fingerprint mismatch"));
    }
    Ok(())
}

#[cfg(test)]
mod fixture_definitions {
    include!(concat!(env!("CARGO_MANIFEST_DIR"), "/tests/support/definitions.rs"));
}
#[cfg(test)]
pub(crate) use fixture_definitions::{
    fixture_ability, fixture_card_provenance, test_instant_card,
};

#[cfg(test)]
pub(super) fn fixture_catalog(cards: Vec<CardDefinition>) -> Result<Catalog, ArtifactError> {
    fixture_catalog_with_tokens(cards, Vec::new())
}

#[cfg(test)]
pub(super) fn fixture_catalog_v6(cards: Vec<CardDefinition>) -> Result<Catalog, ArtifactError> {
    fixture_catalog_v6_with_tokens(cards, Vec::new())
}

#[cfg(test)]
pub(super) fn fixture_catalog_with_tokens(
    cards: Vec<CardDefinition>,
    token_definitions: Vec<TokenDefinition>,
) -> Result<Catalog, ArtifactError> {
    legacy_inspection_registry(cards, token_definitions)
}

fn legacy_inspection_registry(
    cards: Vec<CardDefinition>,
    mut token_definitions: Vec<TokenDefinition>,
) -> Result<Catalog, ArtifactError> {
    stamp_token_digests(&mut token_definitions)?;
    let provenance = synthetic_provenance(
        &cards,
        CapabilityProfile::CommanderReview,
        "oracle-ir-v0-test-fixture",
    )?;
    let mut pack = Pack {
        schema_version: 3,
        fingerprint: String::new(),
        provenance,
        cards,
        decks: Vec::new(),
        token_definitions,
        source_slots: None,
        registered_decks: Vec::new(),
        emblems: Vec::new(),
    };
    pack.fingerprint = fingerprint(&pack, "fingerprint")?;
    let bytes = serde_json::to_vec(&pack)
        .map_err(|error| ArtifactError::new(format!("Cannot serialize native fixture: {error}")))?;
    Catalog::from_json(&bytes)
}

/// Build a schema-v6 catalog for unit tests without fabricating a full V4+
/// `SourceSlotReceipt`. Still runs token materialization, index checks, and
/// `validation::visit_issues` under `PACK_SCHEMA_VERSION`.
#[cfg(test)]
pub(super) fn fixture_catalog_v6_with_tokens(
    cards: Vec<CardDefinition>,
    token_definitions: Vec<TokenDefinition>,
) -> Result<Catalog, ArtifactError> {
    build_synthetic_catalog(
        cards,
        token_definitions,
        PACK_SCHEMA_VERSION,
        CapabilityProfile::CommanderReview,
    )
}

fn synthetic_provenance(
    cards: &[CardDefinition],
    profile: CapabilityProfile,
    compiler_version: &str,
) -> Result<PackProvenance, ArtifactError> {
    Ok(PackProvenance {
        source_revision: "0".repeat(40),
        compiler_version: compiler_version.into(),
        card_program_schema_version: 2,
        profile: profile.name().into(),
        rules_source_sha256: "0".repeat(64),
        oracle_source_sha256: "0".repeat(64),
        rulings_source_sha256: "0".repeat(64),
        capability_registry_fingerprint: "0".repeat(64),
        capability_evidence_fingerprint: "0".repeat(64),
        authoring_inputs_sha256: Some("0".repeat(64)),
        producer_extension_sha256: Some("0".repeat(64)),
        profile_receipt: Some(ProfileReceipt {
            profile,
            card_programs_sha256: validation::profile_program_fingerprint(cards, profile)?,
        }),
    })
}

fn validate_emblems(
    emblems: &[EmblemDefinition],
    schema_version: u16,
) -> Result<(), ArtifactError> {
    if emblems.is_empty() {
        return Ok(());
    }
    if schema_version < EMBLEM_DEFINITION_SCHEMA_VERSION {
        return Err(ArtifactError::new(format!(
            "Emblem definitions require schema-v{EMBLEM_DEFINITION_SCHEMA_VERSION}"
        )));
    }
    let mut seen_ids = std::collections::BTreeSet::new();
    for emblem in emblems {
        if emblem.requires_v6() && schema_version < EMBLEM_DEFINITION_SCHEMA_VERSION {
            return Err(ArtifactError::new(format!(
                "Emblem definition {} requires schema-v{EMBLEM_DEFINITION_SCHEMA_VERSION}",
                emblem.id
            )));
        }
        validate_emblem_definition(emblem)
            .map_err(|error| ArtifactError::new(error.to_string()))?;
        if !seen_ids.insert(emblem.id.as_str()) {
            return Err(ArtifactError::new(format!(
                "Duplicate emblem definition {}",
                emblem.id
            )));
        }
    }
    Ok(())
}

fn tracks_expend(cards: &[CardDefinition]) -> bool {
    cards
        .iter()
        .flat_map(|card| {
            card.abilities
                .iter()
                .chain(card.secondary_face.iter().flat_map(|face| &face.abilities))
        })
        .any(|ability| {
            matches!(&ability.kind, AbilityKind::Triggered { event }
                if event.subscriptions().iter().any(|sub| matches!(sub.timing,
                    crate::event_spec::Timing::Expend { .. })))
        })
}

fn tracks_player_speed(cards: &[CardDefinition]) -> bool {
    cards.iter().any(|card| {
        card.abilities
            .iter()
            .chain(card.secondary_face.iter().flat_map(|face| &face.abilities))
            .any(|ability| matches!(ability.kind, AbilityKind::StartYourEngines))
    })
}

fn tracks_permanent_activations(cards: &[CardDefinition]) -> bool {
    cards.iter().flat_map(|card| &card.abilities).any(|ability| {
        matches!(&ability.kind, AbilityKind::Triggered { event }
            if event.subscriptions().iter().any(|sub| matches!(sub.timing,
                crate::event_spec::Timing::PermanentAbilityActivated { .. })))
    })
}

fn index_pack_cards(
    cards: &[CardDefinition],
    schema_version: u16,
) -> Result<
    (
        BTreeMap<CardId, usize>,
        BTreeMap<AbilityId, (usize, ProgramLocation)>,
        bool,
    ),
    ArtifactError,
> {
    let mut card_index = BTreeMap::new();
    let mut ability_index = BTreeMap::new();
    for (card_index_value, card) in cards.iter().enumerate() {
        if card_index
            .insert(card.id.clone(), card_index_value)
            .is_some()
        {
            return Err(ArtifactError::new(format!(
                "Duplicate card definition {}",
                card.id
            )));
        }
        let primary = card
            .abilities
            .iter()
            .enumerate()
            .map(|(i, a)| (ProgramLocation::Primary(i), a));
        let secondary = card
            .secondary_face
            .iter()
            .flat_map(|face| face.abilities.iter().enumerate())
            .map(|(i, a)| (ProgramLocation::Secondary(i), a));
        for (ability_index_value, ability) in primary.chain(secondary) {
            if ability_index
                .insert(ability.id.clone(), (card_index_value, ability_index_value))
                .is_some()
            {
                return Err(ArtifactError::new(format!(
                    "Duplicate ability definition {}",
                    ability.id
                )));
            }
        }
    }
    let tracks_upkeep_boundaries = schema_version >= 5
        && cards.iter().any(|card| {
            card.all_face_abilities().any(|ability| {
                ability
                    .instructions
                    .iter()
                    .any(|instruction| matches!(instruction, Operation::Echo { .. }))
            })
        });
    Ok((card_index, ability_index, tracks_upkeep_boundaries))
}

fn prepare_synthetic_catalog(
    mut cards: Vec<CardDefinition>,
    mut token_definitions: Vec<TokenDefinition>,
    schema_version: u16,
    profile: CapabilityProfile,
) -> Result<Catalog, ArtifactError> {
    stamp_token_digests(&mut token_definitions)?;
    let provenance = synthetic_provenance(&cards, profile, "oracle-ir-v0-synthetic")?;
    let token_rows = validation::materialize_tokens(&cards, &token_definitions, schema_version)?;
    if cards.iter().any(|card| card.token) {
        return Err(ArtifactError::new(
            "Token definitions must use the derivative inventory",
        ));
    }
    cards.extend(token_rows);
    let pack_len = cards.len();
    np_program_mechanics::artifacts::dungeon::append_for_pack(
        &mut cards,
        schema_version,
        validation::materialize_tokens,
    )?;
    let (card_index, ability_index, tracks_upkeep_boundaries) =
        index_pack_cards(&cards, schema_version)?;
    let reanimation_companions = if schema_version == 6 {
        reanimation_departure::derive(&cards, &ability_index)?
    } else {
        Default::default()
    };
    Ok(Catalog {
        schema_version,
        profile,
        pack_fingerprint: "0".repeat(64),
        provenance,
        tracks_permanent_activations: tracks_permanent_activations(&cards),
        tracks_expend: tracks_expend(&cards),
        tracks_player_speed: tracks_player_speed(&cards),
        form_sources: form_sources(&cards),
        cards,
        pack_len,
        card_index,
        ability_index,
        effect_index: EffectIndex::new(),
        reanimation_companions,
        decks: Vec::new(),
        registered_decks: Vec::new(),
        emblems: Vec::new(),
        tracks_upkeep_boundaries,
    })
}

fn build_synthetic_catalog(
    cards: Vec<CardDefinition>,
    token_definitions: Vec<TokenDefinition>,
    schema_version: u16,
    profile: CapabilityProfile,
) -> Result<Catalog, ArtifactError> {
    let mut catalog = prepare_synthetic_catalog(cards, token_definitions, schema_version, profile)?;
    let mut index = EffectIndex::new();
    validation::visit_issues(
        &catalog,
        |issue| Err(ArtifactError::new(issue.detail)),
        |ability, mode, path, effect| {
            index
                .entry(ability.into())
                .or_default()
                .entry(mode)
                .or_default()
                .insert(path, effect);
        },
    )?;
    catalog.effect_index = index;
    Ok(catalog)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn test_source_slot_receipt(card: &CardDefinition) -> source_slots::SourceSlotReceipt {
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
    fn assemble_verified_pack_json_round_trips_v6_with_source_slots_and_token() {
        let card_id = "00000000-0000-0000-0000-000000000001";
        let ability_id = "00000000-0000-0000-0000-000000000001:spell:0";
        let token_id = "token:00000000-0000-0000-0000-000000000001:spell:0:0";
        let card = test_instant_card(card_id, "Test Token Maker", ability_id, token_id);
        let token = TokenDefinition {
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
        };
        let source_slots = test_source_slot_receipt(&card);
        let provenance = synthetic_provenance(
            &[],
            CapabilityProfile::CommanderReview,
            "oracle-ir-v1301",
        )
        .expect("synthetic provenance");

        let (bytes, receipt) = assemble_verified_pack_json(
            PACK_SCHEMA_VERSION,
            CapabilityProfile::CommanderReview,
            provenance,
            vec![card],
            vec![token],
            Vec::new(),
            Some(source_slots),
        )
        .expect("pack assembly should succeed");

        assert_eq!(receipt.schema_version, PACK_SCHEMA_VERSION);
        assert_eq!(receipt.profile, CapabilityProfile::CommanderReview);
        assert_eq!(receipt.cards, 1);
        assert_eq!(receipt.token_definitions, 1);
        assert_eq!(receipt.decks, 0);
        assert_eq!(receipt.fingerprint.len(), 64);

        let catalog = Catalog::from_json_for(&bytes, CapabilityProfile::CommanderReview)
            .expect("reloading emitted pack should succeed");
        assert_eq!(catalog.fingerprint(), receipt.fingerprint);
        assert!(catalog.card(card_id).is_some());
        assert!(catalog.token(token_id).is_some());
    }

    #[test]
    fn assemble_verified_pack_json_rejects_decks_on_non_review_profile() {
        let card_id = "00000000-0000-0000-0000-000000000001";
        let ability_id = "00000000-0000-0000-0000-000000000001:spell:0";
        let card = test_instant_card(
            card_id,
            "Test Instant",
            ability_id,
            "token:00000000-0000-0000-0000-000000000001:spell:0:0",
        );
        let provenance = synthetic_provenance(
            &[],
            CapabilityProfile::CommanderDuel,
            "oracle-ir-v1301",
        )
        .expect("synthetic provenance");
        let deck = DeckDefinition {
            name: "Duel Deck".to_owned(),
            commander: card_id.to_owned(),
            main: Vec::new(),
        };

        let error = assemble_verified_pack_json(
            PACK_SCHEMA_VERSION,
            CapabilityProfile::CommanderDuel,
            provenance,
            vec![card],
            Vec::new(),
            vec![deck],
            None,
        )
        .expect_err("decks must be rejected on non-review profile");
        assert!(error.to_string().contains("commander_review"));
    }

    #[test]
    fn assemble_verified_pack_json_rejects_unsorted_or_empty_cards() {
        let provenance = synthetic_provenance(
            &[],
            CapabilityProfile::CommanderReview,
            "oracle-ir-v1301",
        )
        .expect("synthetic provenance");
        let empty_err = assemble_verified_pack_json(
            PACK_SCHEMA_VERSION,
            CapabilityProfile::CommanderReview,
            provenance.clone(),
            Vec::new(),
            Vec::new(),
            Vec::new(),
            None,
        )
        .expect_err("empty cards must be rejected");
        assert!(empty_err.to_string().contains("no card definitions"));

        let first = test_instant_card(
            "00000000-0000-0000-0000-000000000002",
            "Second",
            "00000000-0000-0000-0000-000000000002:spell:0",
            "token:00000000-0000-0000-0000-000000000002:spell:0:0",
        );
        let second = test_instant_card(
            "00000000-0000-0000-0000-000000000001",
            "First",
            "00000000-0000-0000-0000-000000000001:spell:0",
            "token:00000000-0000-0000-0000-000000000001:spell:0:0",
        );
        let unsorted_err = assemble_verified_pack_json(
            PACK_SCHEMA_VERSION,
            CapabilityProfile::CommanderReview,
            provenance,
            vec![first, second],
            Vec::new(),
            Vec::new(),
            None,
        )
        .expect_err("unsorted cards must be rejected");
        assert!(unsorted_err.to_string().contains("sorted by id"));
    }

    #[test]
    fn assemble_verified_pack_json_rejects_missing_source_slots_for_v4_plus() {
        let card_id = "00000000-0000-0000-0000-000000000001";
        let ability_id = "00000000-0000-0000-0000-000000000001:spell:0";
        let card = test_instant_card(
            card_id,
            "Test Instant",
            ability_id,
            "token:00000000-0000-0000-0000-000000000001:spell:0:0",
        );
        let provenance = synthetic_provenance(
            &[],
            CapabilityProfile::CommanderReview,
            "oracle-ir-v1301",
        )
        .expect("synthetic provenance");

        let error = assemble_verified_pack_json(
            4,
            CapabilityProfile::CommanderReview,
            provenance,
            vec![card],
            Vec::new(),
            Vec::new(),
            None,
        )
        .expect_err("v4+ packs must require source_slots");
        assert!(error.to_string().contains("Source-slot receipt is required"));
    }

    fn test_emblem_definition(id: &str) -> EmblemDefinition {
        EmblemDefinition {
            id: id.to_owned(),
            parent_card: "00000000-0000-0000-0000-000000000001".to_owned(),
            parent_ability: "00000000-0000-0000-0000-000000000001:loyalty:0".to_owned(),
            instruction_path: None,
            definition_sha256: "0".repeat(64),
            name: "Test Emblem".to_owned(),
            ability_ids: vec![format!("{id}:static:0")],
            static_only: true,
            abilities: Vec::new(),
        }
    }

    #[test]
    fn validate_emblems_enforces_v6_uniqueness_and_entry_validity() {
        assert!(validate_emblems(&[], 3).is_ok());

        let first = test_emblem_definition("emblem:test:0");
        let second = test_emblem_definition("emblem:test:1");
        assert!(validate_emblems(&[first.clone(), second], EMBLEM_DEFINITION_SCHEMA_VERSION).is_ok());

        let version_err =
            validate_emblems(&[first.clone()], EMBLEM_DEFINITION_SCHEMA_VERSION - 1)
                .expect_err("emblems must require schema-v6");
        assert!(version_err.to_string().contains("schema-v6"));

        let dup_err = validate_emblems(
            &[first.clone(), first.clone()],
            EMBLEM_DEFINITION_SCHEMA_VERSION,
        )
        .expect_err("duplicate emblem IDs must be rejected");
        assert!(dup_err.to_string().contains("Duplicate emblem definition"));

        let mut invalid = first;
        invalid.ability_ids.clear();
        assert!(validate_emblems(&[invalid], EMBLEM_DEFINITION_SCHEMA_VERSION).is_err());
    }
}
