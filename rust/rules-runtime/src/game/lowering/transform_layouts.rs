//! Closed face/header extraction, validation, and fail-closed `CardForm` admission
//! gates for two-face layouts: `transform`, `modal_dfc`, `adventure`, and `flip`.
//!
//! Enforces the invariants from `layout-transform-adventure-mdfc-flip.md`:
//! - Never reads `program.faces[0]` as primary (reversed on ~49.1% of corpus rows);
//!   always treats `record.faces[0]` as primary and matches `program.faces` by
//!   `face_id` + `name`.
//! - Never reads printed attributes (`mana_cost`, `power`, `toughness`, `loyalty`,
//!   `defense`, `colors`, `color_indicator`, `keywords`, `produced_mana`) from
//!   `program.faces[]` (empty across raw captures); always reads from
//!   `record.faces[]`.
//! - Keeps strict fail-closed rejection on unlowered secondary-face oracle text,
//!   secondary-face residuals, missing/unknown ability `face_id`s, asymmetric
//!   `mana_cost` / `color_indicator` violations, and any requirement that needs
//!   new `CardDefinition` / `CardForm` / `Operation` / `Keyword` / `Card` state
//!   additions.

use super::context::{
    LoweringContext, LoweringError, LoweringResult, mana_color_from_symbol,
};
use super::costs;
use super::input::{AbilityIR, CardProgram, CardRecord, FaceIR, parse_type_line};
use crate::game::artifacts::{
    AbilityDefinition, AbilityKind, CardType, EffectiveStat, ManaColor, ManaCost,
};
use serde_json::Value;
use std::collections::BTreeSet;
use std::fmt;

/// The four two-face layouts covered by this lowering module.
#[derive(Clone, Copy, Debug, Eq, Ord, PartialEq, PartialOrd)]
pub enum TwoFaceLayout {
    Transform,
    ModalDfc,
    Adventure,
    Flip,
}

impl TwoFaceLayout {
    /// Parse a Scryfall layout string belonging to this module's closed set.
    pub fn parse(raw: &str) -> Option<Self> {
        match raw.trim() {
            "transform" => Some(Self::Transform),
            "modal_dfc" => Some(Self::ModalDfc),
            "adventure" => Some(Self::Adventure),
            "flip" => Some(Self::Flip),
            _ => None,
        }
    }

    pub const fn as_str(self) -> &'static str {
        match self {
            Self::Transform => "transform",
            Self::ModalDfc => "modal_dfc",
            Self::Adventure => "adventure",
            Self::Flip => "flip",
        }
    }

    /// True for double-faced cards (CR 712); false for single-faced `flip` / `adventure`.
    pub const fn is_dfc(self) -> bool {
        matches!(self, Self::Transform | Self::ModalDfc)
    }

    /// True when the back face derives its mana value from the front face (CR 712.8e, CR 709.4).
    pub const fn uses_front_mana_value_on_back(self) -> bool {
        matches!(self, Self::Transform | Self::Flip)
    }

    /// True when the secondary face must never expose its characteristics outside the stack (CR 715.4).
    pub const fn secondary_characteristics_stack_only(self) -> bool {
        matches!(self, Self::Adventure)
    }

    /// True when `FaceState::Back` may legitimately exist on `Zone::Stack` (CR 712.11, CR 715.3b).
    pub const fn allows_back_face_on_stack(self) -> bool {
        matches!(self, Self::ModalDfc | Self::Adventure)
    }
}

/// Which printed face of a two-face card is being extracted or validated.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum FaceRole {
    Primary,
    Secondary,
}

impl FaceRole {
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::Primary => "primary",
            Self::Secondary => "secondary",
        }
    }
}

/// Verified pairing of authoritative `record.faces` with compiled `program.faces`.
///
/// `primary_printed` is strictly `record.faces[0]` and `secondary_printed` is
/// strictly `record.faces[1]`, independent of `program.faces` ordering.
#[derive(Clone, Copy, Debug)]
pub struct ResolvedTwoFacePair<'a> {
    pub layout: TwoFaceLayout,
    pub primary_printed: &'a FaceIR,
    pub secondary_printed: &'a FaceIR,
    pub primary_program: &'a FaceIR,
    pub secondary_program: &'a FaceIR,
}

impl<'a> ResolvedTwoFacePair<'a> {
    pub fn printed(self, role: FaceRole) -> &'a FaceIR {
        match role {
            FaceRole::Primary => self.primary_printed,
            FaceRole::Secondary => self.secondary_printed,
        }
    }

    pub fn program(self, role: FaceRole) -> &'a FaceIR {
        match role {
            FaceRole::Primary => self.primary_program,
            FaceRole::Secondary => self.secondary_program,
        }
    }
}

/// Abilities partitioned strictly by verified `face_id` into primary vs secondary face.
#[derive(Clone, Debug)]
pub struct PartitionedAbilities<'a> {
    pub primary: Vec<&'a AbilityIR>,
    pub secondary: Vec<&'a AbilityIR>,
}

/// Extracted and header-validated characteristics for a single face.
///
/// Printed fields originate exclusively from `record.faces[]`. `oracle_text`
/// prefers non-empty `printed.oracle_text` and falls back to `program.oracle_text`
/// only for completeness checking.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct ParsedFaceHeader {
    pub role: FaceRole,
    pub face_id: String,
    pub name: String,
    pub oracle_text: String,
    pub card_types: Vec<CardType>,
    pub subtypes: Vec<String>,
    pub legendary: bool,
    pub basic: bool,
    pub snow: bool,
    pub world: bool,
    pub is_land: bool,
    pub is_spell_form: bool,
    pub is_creature: bool,
    pub is_planeswalker: bool,
    pub is_battle: bool,
    pub is_saga: bool,
    pub is_adventure: bool,
    pub is_aura: bool,
    pub is_vehicle: bool,
    pub is_siege: bool,
    pub mana_cost: Option<ManaCost>,
    pub complex_symbols: Vec<String>,
    pub colors: Vec<ManaColor>,
    pub color_indicator: Option<Vec<ManaColor>>,
    pub power: Option<String>,
    pub toughness: Option<String>,
    pub loyalty: Option<u32>,
    pub defense: Option<u32>,
    pub produced_mana: Vec<ManaColor>,
    pub printed_keywords: Vec<String>,
}

/// Classification of top-level `record.keywords` entries across both faces.
///
/// Layout meta-tags are tracked explicitly so callers never silently strip
/// `"transform"`, `"daybound"`, `"nightbound"`, `"disturb"`, etc.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct TwoFaceKeywordAudit {
    pub declared_union: BTreeSet<String>,
    pub primary_face_keywords: BTreeSet<String>,
    pub secondary_face_keywords: BTreeSet<String>,
    pub layout_meta_tags: BTreeSet<String>,
}

/// Complete validated header for a two-face card before `CardDefinition` emission.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct ParsedTwoFaceHeader {
    pub layout: TwoFaceLayout,
    pub color_identity: Vec<ManaColor>,
    pub primary: ParsedFaceHeader,
    pub secondary: ParsedFaceHeader,
    pub keyword_audit: TwoFaceKeywordAudit,
}

/// Exact minimal `CardForm` / artifact / state / instruction additions still
/// missing in the repository before a given two-face card can be admitted.
#[derive(Clone, Copy, Debug, Eq, Ord, PartialEq, PartialOrd)]
pub enum MissingArtifactGap {
    /// `CardDefinition` needs `layout: CardLayout` and `secondary_face: Option<CardFaceDefinition>`.
    CardDefinitionSecondaryFace,
    /// `CardDefinition` / `CardFaceDefinition` need `loyalty: Option<u32>` and `defense: Option<u32>`.
    CardFaceLoyaltyDefense,
    /// `artifacts::validation` needs per-face validation with `transform`/`flip` `mana_cost: None`.
    ValidationSecondaryFace,
    /// `state::object_forms::validate_face_state` needs `ModalDfc` / `Adventure` non-transformed `Back` scope.
    ValidateFaceStateScope,
    /// `Card` needs `flipped: bool` (one-way permanent status, orthogonal to `FaceState`).
    CardFlippedStatus,
    /// `Operation` needs `Operation::Flip` for Kamigawa flip cards.
    OperationFlip,
    /// `lower_linked_exile_return` still rejects `phase: "exile"` even though `Operation::LinkedExileSetup` exists.
    LowerLinkedExileSetup,
    /// `Operation::ReturnLinkedExiled` lacks `transformed: bool` (currently ignored in lowering).
    ReturnLinkedExiledTransformed,
    /// `reanimate` effect nodes with `transformed_entry: true` are not lowered yet (CR 712.14a).
    ReanimateTransformedEntry,
    /// `lower_transform` only accepts `expected_transform_count: "$source.transform_count"`.
    TransformExpectedCountVariant,
    /// `artifacts::Keyword` lacks `"transform"` pseudo-keyword / layout tag contract.
    KeywordTransform,
    /// `artifacts::Keyword` lacks `Daybound` / `Nightbound` and turn-based sync wiring to single-def cards.
    KeywordDayboundNightbound,
    /// `CastPermission` lacks `Disturb { mana: ManaCost }` + self-graveyard-exile replacement lowering.
    CastPermissionDisturb,
    /// `artifacts::Keyword` lacks `Convert` / `MoreThanMeetsTheEye` handling.
    KeywordConvert,
    /// `artifacts::Keyword` lacks `Craft` handling.
    KeywordCraft,
    /// Adventure spell resolution exile replacement + cast primary face from exile are not wired.
    AdventureExileCastLoop,
    /// Omen spell resolution shuffle-into-library replacement (CR 715-style `layout: "adventure"`) is not wired.
    OmenShuffleLoop,
    /// Vengeance graveyard-only cast + exile replacement (`layout: "adventure"`) is not wired.
    VengeanceGraveyardCast,
    /// `modal_dfc` land-play / spell-cast face choice is not wired in `actions/`.
    ModalDfcFaceChoice,
    /// `Battle — Siege` `ChooseSiegeMode` validation + defeat exile-and-cast-back trigger are incomplete.
    BattleSiegeRuntime,
    /// Saga `chapter_numbers` / `final_chapter` need per-face storage for DFC Sagas.
    SagaPerFaceChapters,
    /// `grant_graveyard_adventure_permission` op lacks graveyard-adventure cast grant lowering.
    GraveyardAdventurePermission,
    /// `casting.alternative-cost.fixed-battlefield-grant.v1` lacks battlefield alternative-cost grant lowering.
    AdventureBattlefieldGrant,
    /// `rule.transform.opponent-designation.v1` lacks transform opponent-designation rule lowering.
    TransformOpponentDesignation,
    /// `exile_for_linked_loyalty_emblem` / `replacement.zone.entry.linked-loyalty-emblem.v1` lacks linked emblem lowering.
    LinkedLoyaltyEmblem,
}

impl MissingArtifactGap {
    pub const fn gap_code(self) -> &'static str {
        match self {
            Self::CardDefinitionSecondaryFace => "card_definition.secondary_face",
            Self::CardFaceLoyaltyDefense => "card_face.loyalty_defense",
            Self::ValidationSecondaryFace => "artifacts.validation.secondary_face",
            Self::ValidateFaceStateScope => "state.object_forms.validate_face_state",
            Self::CardFlippedStatus => "state.card.flipped",
            Self::OperationFlip => "artifacts.operation.flip",
            Self::LowerLinkedExileSetup => "lowering.linked_exile_setup",
            Self::ReturnLinkedExiledTransformed => "artifacts.return_linked_exiled.transformed",
            Self::ReanimateTransformedEntry => "artifacts.reanimate.transformed_entry",
            Self::TransformExpectedCountVariant => "lowering.transform.expected_count",
            Self::KeywordTransform => "artifacts.keyword.transform",
            Self::KeywordDayboundNightbound => "artifacts.keyword.daybound_nightbound",
            Self::CastPermissionDisturb => "artifacts.cast_permission.disturb",
            Self::KeywordConvert => "artifacts.keyword.convert",
            Self::KeywordCraft => "artifacts.keyword.craft",
            Self::AdventureExileCastLoop => "runtime.adventure.exile_cast_loop",
            Self::OmenShuffleLoop => "runtime.omen.shuffle_loop",
            Self::VengeanceGraveyardCast => "runtime.vengeance.graveyard_cast",
            Self::ModalDfcFaceChoice => "runtime.modal_dfc.face_choice",
            Self::BattleSiegeRuntime => "runtime.battle_siege.defeat_cast",
            Self::SagaPerFaceChapters => "card_face.saga_chapters",
            Self::GraveyardAdventurePermission => "lowering.adventure.graveyard_permission",
            Self::AdventureBattlefieldGrant => "lowering.adventure.battlefield_grant",
            Self::TransformOpponentDesignation => "lowering.transform.opponent_designation",
            Self::LinkedLoyaltyEmblem => "lowering.modal_dfc.linked_loyalty_emblem",
        }
    }

    pub const fn required_addition(self) -> &'static str {
        match self {
            Self::CardDefinitionSecondaryFace => {
                "add CardLayout enum + CardFaceDefinition struct + CardDefinition::{layout, secondary_face}"
            }
            Self::CardFaceLoyaltyDefense => {
                "add loyalty: Option<u32> and defense: Option<u32> to CardFaceDefinition/CardDefinition"
            }
            Self::ValidationSecondaryFace => {
                "factor validate_face_characteristics with transform/flip mana_cost == None rule in artifacts/validation.rs"
            }
            Self::ValidateFaceStateScope => {
                "allow FaceState::Back without transformed_timestamp for modal_dfc (battlefield/stack) and adventure (stack) in state/object_forms.rs"
            }
            Self::CardFlippedStatus => {
                "add flipped: bool (one-way, reset on zone leave) on state::Card orthogonal to FaceState"
            }
            Self::OperationFlip => "add Operation::Flip (source self-flip) in artifacts/instruction.rs",
            Self::LowerLinkedExileSetup => {
                "wire phase: \"exile\" to existing Operation::LinkedExileSetup in lowering/instructions.rs"
            }
            Self::ReturnLinkedExiledTransformed => {
                "add transformed: bool to Operation::ReturnLinkedExiled and reject/honor spec.transformed in lowering/instructions.rs"
            }
            Self::ReanimateTransformedEntry => {
                "add transformed_entry: bool handling for op \"reanimate\" graveyard-to-battlefield returns (CR 712.14a)"
            }
            Self::TransformExpectedCountVariant => {
                "support non-\"$source.transform_count\" expected_transform_count threshold variants in lower_transform"
            }
            Self::KeywordTransform => {
                "define explicit \"transform\" layout tag/keyword contract without silently stripping"
            }
            Self::KeywordDayboundNightbound => {
                "add Keyword::{Daybound, Nightbound} and wire designations::sync_daybound_nightbound to single-def two-face cards"
            }
            Self::CastPermissionDisturb => {
                "add CastPermission::Disturb { mana } and lower casting.cost.disturb.fixed-mana.v1 + replacement.zone.self-graveyard-exile.v1"
            }
            Self::KeywordConvert => {
                "add explicit Convert / More Than Meets the Eye keyword/cast-permission support"
            }
            Self::KeywordCraft => "wait on upstream Craft compilation and add Craft artifact support",
            Self::AdventureExileCastLoop => {
                "wire Adventure resolution exile replacement (ExileDesignationKind::Adventure) + cast primary face from exile (CR 715.3d)"
            }
            Self::OmenShuffleLoop => {
                "wire Omen spell resolution shuffle-into-owner's-library replacement for layout \"adventure\" Omen faces"
            }
            Self::VengeanceGraveyardCast => {
                "wire Vengeance cast-only-from-graveyard + exile replacement for layout \"adventure\" Vengeance faces"
            }
            Self::ModalDfcFaceChoice => {
                "wire FaceState::{Front, Back} selection in land-play and cast-spell action paths (CR 712.11/712.12)"
            }
            Self::BattleSiegeRuntime => {
                "finish EntryRule::ChooseSiegeMode validation and Battle defeat exile + cast back face without paying mana cost (CR 310.11b)"
            }
            Self::SagaPerFaceChapters => {
                "store Saga chapter_numbers/final_chapter per face on CardFaceDefinition"
            }
            Self::GraveyardAdventurePermission => {
                "lower grant_graveyard_adventure_permission for graveyard-castable Adventure faces"
            }
            Self::AdventureBattlefieldGrant => {
                "lower casting.alternative-cost.fixed-battlefield-grant.v1 for battlefield Adventure cast grants"
            }
            Self::TransformOpponentDesignation => {
                "lower rule.transform.opponent-designation.v1 for transform back-face opponent designations"
            }
            Self::LinkedLoyaltyEmblem => {
                "lower exile_for_linked_loyalty_emblem and replacement.zone.entry.linked-loyalty-emblem.v1"
            }
        }
    }
}

impl fmt::Display for MissingArtifactGap {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "{} ({})", self.gap_code(), self.required_addition())
    }
}

/// Known layout/mechanic meta-tags that appear in Scryfall top-level `record.keywords`.
const KNOWN_LAYOUT_META_TAGS: &[&str] = &[
    "transform",
    "daybound",
    "nightbound",
    "disturb",
    "convert",
    "more than meets the eye",
    "craft",
    "adventure",
    "omen",
    "vengeance",
    "flip",
    "saga",
    "living metal",
];

fn is_all_colors_cda(oracle_text: &str, face_name: &str) -> bool {
    let name = face_name.trim();
    if name.is_empty() {
        return false;
    }
    let expected = format!("{name} is all colors.");
    oracle_text.lines().any(|line| line.trim() == expected)
}

fn is_exact_five_colors(colors: &[ManaColor]) -> bool {
    colors.len() == 5
        && [
            ManaColor::White,
            ManaColor::Blue,
            ManaColor::Black,
            ManaColor::Red,
            ManaColor::Green,
        ]
        .iter()
        .all(|c| colors.contains(c))
}

fn validate_face_slice(layout: TwoFaceLayout, faces: &[FaceIR], source: &str) -> LoweringResult<()> {
    if faces.len() != 2 {
        return Err(LoweringError::native(format!(
            "two-face layout {:?} requires exactly 2 {source} faces (got {})",
            layout.as_str(),
            faces.len()
        )));
    }
    let mut seen_ids = BTreeSet::new();
    for face in faces {
        let fid = face.face_id.trim();
        if fid.is_empty() || !seen_ids.insert(fid) {
            return Err(LoweringError::native(format!(
                "two-face layout {:?} has empty or duplicate {source} face_id {:?}",
                layout.as_str(),
                face.face_id
            )));
        }
        if face.name.trim().is_empty() || face.type_line.trim().is_empty() {
            return Err(LoweringError::native(format!(
                "two-face layout {:?} {source} face {fid:?} is missing name or type_line metadata",
                layout.as_str()
            )));
        }
    }
    Ok(())
}

/// Strictly resolve and pair `record.faces` (authoritative order and printed stats)
/// with `program.faces` (compiled face identity, arbitrary order).
pub fn resolve_two_face_pair<'a>(
    record: &'a CardRecord,
    program: &'a CardProgram,
) -> LoweringResult<ResolvedTwoFacePair<'a>> {
    let layout = TwoFaceLayout::parse(&record.layout).ok_or_else(|| {
        LoweringError::native(format!(
            "layout {:?} is not a supported two-face layout (expected transform, modal_dfc, adventure, or flip)",
            record.layout
        ))
    })?;

    validate_face_slice(layout, &record.faces, "printed")?;
    validate_face_slice(layout, &program.faces, "program")?;

    let primary_printed = &record.faces[0];
    let secondary_printed = &record.faces[1];

    // Enforce exact face_id set match between record.faces and program.faces.
    let record_ids: BTreeSet<&str> = record.faces.iter().map(|f| f.face_id.trim()).collect();
    let program_ids: BTreeSet<&str> = program.faces.iter().map(|f| f.face_id.trim()).collect();
    if record_ids != program_ids {
        return Err(LoweringError::native(format!(
            "two-face layout {:?} printed faces {:?} do not match program faces {:?}",
            layout.as_str(),
            record_ids,
            program_ids
        )));
    }

    // Never trust program.faces[0] ordering: anchor primary/secondary strictly to record.name.
    let (front_name, back_name) = record.name.split_once(" // ").ok_or_else(|| {
        LoweringError::native(format!(
            "two-face layout {:?} record name {:?} must contain \" // \" face separator",
            layout.as_str(),
            record.name
        ))
    })?;
    if front_name.trim() != primary_printed.name.trim() {
        return Err(LoweringError::native(format!(
            "two-face layout {:?} primary printed face {:?} disagrees with record name front {:?}",
            layout.as_str(),
            primary_printed.name,
            front_name
        )));
    }
    if back_name.trim() != secondary_printed.name.trim() {
        return Err(LoweringError::native(format!(
            "two-face layout {:?} secondary printed face {:?} disagrees with record name back {:?}",
            layout.as_str(),
            secondary_printed.name,
            back_name
        )));
    }

    let find_program = |printed: &FaceIR, role: FaceRole| -> LoweringResult<&'a FaceIR> {
        let fid = printed.face_id.trim();
        let candidate = program
            .faces
            .iter()
            .find(|face| face.face_id.trim() == fid)
            .ok_or_else(|| {
                LoweringError::native(format!(
                    "two-face layout {:?} lacks program face matching {} face_id {fid:?}",
                    layout.as_str(),
                    role.as_str()
                ))
            })?;
        if candidate.name.trim() != printed.name.trim() {
            return Err(LoweringError::native(format!(
                "two-face layout {:?} program face {fid:?} name {:?} disagrees with printed name {:?}",
                layout.as_str(),
                candidate.name,
                printed.name
            )));
        }
        Ok(candidate)
    };

    let primary_program = find_program(primary_printed, FaceRole::Primary)?;
    let secondary_program = find_program(secondary_printed, FaceRole::Secondary)?;

    Ok(ResolvedTwoFacePair {
        layout,
        primary_printed,
        secondary_printed,
        primary_program,
        secondary_program,
    })
}

fn effective_oracle_text<'a>(printed: &'a FaceIR, program: &'a FaceIR) -> &'a str {
    let p = printed.oracle_text.trim();
    if !p.is_empty() {
        p
    } else {
        program.oracle_text.trim()
    }
}

/// Partition `program.abilities` strictly by verified `face_id` and fail closed
/// on missing/unknown `face_id`s, uncompiled secondary-face oracle text, or
/// residuals targeting the secondary face.
pub fn partition_two_face_abilities<'a>(
    pair: &ResolvedTwoFacePair<'a>,
    program: &'a CardProgram,
) -> LoweringResult<PartitionedAbilities<'a>> {
    let primary_id = pair.primary_printed.face_id.trim();
    let secondary_id = pair.secondary_printed.face_id.trim();
    let mut primary = Vec::new();
    let mut secondary = Vec::new();

    for ability in &program.abilities {
        match ability.resolved_face_id() {
            Some(fid) if fid == primary_id => primary.push(ability),
            Some(fid) if fid == secondary_id => secondary.push(ability),
            Some(fid) => {
                return Err(LoweringError::native(format!(
                    "ability {:?} on layout {:?} references unknown face_id {fid:?}",
                    ability.key,
                    pair.layout.as_str()
                )));
            }
            None => {
                return Err(LoweringError::native(format!(
                    "ability {:?} on layout {:?} lacks an explicit verified face_id",
                    ability.key,
                    pair.layout.as_str()
                )));
            }
        }
    }

    // Fail closed on residuals targeting the secondary face (upstream-incomplete).
    for residual in &program.residuals {
        if let Some(fid) = residual.get("face_id").and_then(Value::as_str) {
            if fid.trim() == secondary_id {
                return Err(LoweringError::upstream(format!(
                    "secondary face {secondary_id:?} in layout {:?} carries an uncompiled residual",
                    pair.layout.as_str()
                )));
            }
        }
    }

    // Fail closed if the secondary face has rules text with zero compiled abilities.
    let secondary_text = effective_oracle_text(pair.secondary_printed, pair.secondary_program);
    if !secondary_text.is_empty() && secondary.is_empty() {
        return Err(LoweringError::native(format!(
            "secondary face {secondary_id:?} in layout {:?} carries unlowered oracle text",
            pair.layout.as_str()
        )));
    }

    Ok(PartitionedAbilities { primary, secondary })
}

fn parse_unique_colors(raw: &[String], label: &str) -> LoweringResult<Vec<ManaColor>> {
    let mut parsed = Vec::with_capacity(raw.len());
    for sym in raw {
        let color = mana_color_from_symbol(sym).ok_or_else(|| {
            LoweringError::native(format!("unsupported mana color {sym:?} in {label}"))
        })?;
        if color == ManaColor::Colorless {
            return Err(LoweringError::native(format!(
                "colorless cannot appear in {label}"
            )));
        }
        if parsed.contains(&color) {
            return Err(LoweringError::native(format!(
                "duplicate mana color {sym:?} in {label}"
            )));
        }
        parsed.push(color);
    }
    parsed.sort();
    Ok(parsed)
}

fn parse_non_negative_counter(raw: Option<&str>, axis: &str, allowed: bool) -> LoweringResult<Option<u32>> {
    let Some(text) = raw.map(str::trim).filter(|s| !s.is_empty()) else {
        return Ok(None);
    };
    if !allowed {
        return Err(LoweringError::native(format!(
            "{axis} value requires a schema-v6 {} card form",
            if axis == "loyalty" { "planeswalker" } else { "battle" }
        )));
    }
    let value = text.parse::<u32>().map_err(|_| {
        LoweringError::native(format!(
            "unsupported non-integer printed {axis} value {text:?}"
        ))
    })?;
    Ok(Some(value))
}

fn is_allowed_face_type_combination(
    card_types: &[CardType],
    is_land: bool,
    is_spell_form: bool,
    basic: bool,
    schema_version: u16,
) -> Result<(), &'static str> {
    if card_types.is_empty() {
        return Err("printed card type header is empty");
    }
    if basic && !is_land {
        return Err("unsupported card type combination");
    }
    if card_types.contains(&CardType::Kindred) && (schema_version < 6 || card_types.len() < 2) {
        return Err("unsupported card type combination");
    }
    if is_spell_form {
        if card_types.contains(&CardType::Instant) && card_types.contains(&CardType::Sorcery) {
            return Err("unsupported card type combination");
        }
        let valid_spell = card_types.iter().all(|t| match t {
            CardType::Instant | CardType::Sorcery => true,
            CardType::Kindred => schema_version >= 6,
            _ => false,
        });
        if !valid_spell {
            return Err("unsupported card type combination");
        }
    }
    if is_land && card_types.len() > 1 {
        let valid_compound_land = schema_version >= 6
            && !basic
            && card_types.iter().all(|t| {
                matches!(
                    t,
                    CardType::Land
                        | CardType::Artifact
                        | CardType::Enchantment
                        | CardType::Creature
                        | CardType::Kindred
                )
            });
        if !valid_compound_land {
            return Err("unsupported card type combination");
        }
    }
    Ok(())
}

/// Extract and validate printed header attributes for a single face of a two-face card.
///
/// Always reads printed fields from `printed` (from `record.faces[]`), never from
/// `program.faces[]` (except `oracle_text` fallback).
pub fn extract_face_header(
    ctx: &LoweringContext<'_>,
    layout: TwoFaceLayout,
    role: FaceRole,
    printed: &FaceIR,
    program_face: &FaceIR,
    color_identity: &[ManaColor],
) -> LoweringResult<ParsedFaceHeader> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(format!(
            "two-face layout {:?} requires schema-v6 (got v{})",
            layout.as_str(),
            ctx.schema_version
        )));
    }
    if let Some(face_layout) = printed.layout.as_deref().map(str::trim).filter(|s| !s.is_empty()) {
        if face_layout != layout.as_str() {
            return Err(LoweringError::native(format!(
                "{} face {:?} layout {face_layout:?} disagrees with card layout {:?}",
                role.as_str(),
                printed.face_id,
                layout.as_str()
            )));
        }
    }

    let (supertypes, raw_types, raw_subtypes) = parse_type_line(&printed.type_line);
    let mut seen_super = BTreeSet::new();
    for s in &supertypes {
        if !seen_super.insert(s.as_str()) {
            return Err(LoweringError::native(format!(
                "duplicate printed supertype {s:?} on {} face {:?}",
                role.as_str(),
                printed.face_id
            )));
        }
    }
    let mut seen_types = BTreeSet::new();
    for t in &raw_types {
        if !seen_types.insert(t.as_str()) {
            return Err(LoweringError::native(format!(
                "duplicate printed card type {t:?} on {} face {:?}",
                role.as_str(),
                printed.face_id
            )));
        }
    }

    let card_types = ctx.parse_card_types(&raw_types)?;
    if card_types.is_empty() {
        return Err(LoweringError::native(format!(
            "printed card type header is empty on {} face {:?}",
            role.as_str(),
            printed.face_id
        )));
    }

    let is_land = card_types.contains(&CardType::Land);
    let is_creature = card_types.contains(&CardType::Creature);
    let is_planeswalker = card_types.contains(&CardType::Planeswalker);
    let is_battle = card_types.contains(&CardType::Battle);
    let is_spell_form =
        card_types.contains(&CardType::Instant) || card_types.contains(&CardType::Sorcery);

    let legendary = supertypes.iter().any(|s| s == "legendary");
    let basic = supertypes.iter().any(|s| s == "basic");
    let snow = supertypes.iter().any(|s| s == "snow");
    let world = supertypes.iter().any(|s| s == "world");

    for s in &supertypes {
        let supported = match s.as_str() {
            "basic" | "legendary" | "snow" => true,
            "world" => card_types == [CardType::Enchantment],
            _ => false,
        };
        if !supported {
            return Err(LoweringError::native(format!(
                "unsupported printed supertype {s:?} on {} face {:?}",
                role.as_str(),
                printed.face_id
            )));
        }
    }

    is_allowed_face_type_combination(&card_types, is_land, is_spell_form, basic, ctx.schema_version)
        .map_err(|msg| LoweringError::native(format!("{msg} on {} face {:?}", role.as_str(), printed.face_id)))?;

    let mut subtypes = raw_subtypes;
    subtypes.sort();
    subtypes.dedup();
    if subtypes.iter().any(|s| s.trim().is_empty()) {
        return Err(LoweringError::native(format!(
            "empty subtype on {} face {:?}",
            role.as_str(),
            printed.face_id
        )));
    }

    let is_saga = subtypes.iter().any(|s| s == "saga");
    let is_adventure = subtypes.iter().any(|s| s == "adventure");
    let is_omen = subtypes.iter().any(|s| s == "omen");
    let is_vengeance = subtypes.iter().any(|s| s == "vengeance");
    let is_aura = card_types.contains(&CardType::Enchantment) && subtypes.iter().any(|s| s == "aura");
    let is_vehicle =
        card_types.contains(&CardType::Artifact) && subtypes.iter().any(|s| s == "vehicle");
    let is_siege = is_battle && subtypes.iter().any(|s| s == "siege");

    if is_saga && !card_types.contains(&CardType::Enchantment) {
        return Err(LoweringError::native(format!(
            "Saga requires Enchantment card type on {} face {:?}",
            role.as_str(),
            printed.face_id
        )));
    }

    // Adventure-layout secondary face invariant (CR 715.2), including Omen and Vengeance
    // cards emitted under Scryfall layout "adventure".
    if layout == TwoFaceLayout::Adventure && role == FaceRole::Secondary {
        if !is_spell_form || !(is_adventure || is_omen || is_vengeance) {
            return Err(LoweringError::native(format!(
                "adventure secondary face {:?} must be an Instant or Sorcery with subtype \"adventure\", \"omen\", or \"vengeance\"",
                printed.face_id
            )));
        }
    }

    let loyalty = parse_non_negative_counter(printed.loyalty.as_deref(), "loyalty", is_planeswalker)?;
    let defense = parse_non_negative_counter(printed.defense.as_deref(), "defense", is_battle)?;

    // Asymmetric mana cost validation per layout and face role (CR 712.8e, 709.4, 712.11, 715.2).
    let raw_mana = printed.mana_cost.as_deref().unwrap_or("").trim();
    match (layout, role) {
        (TwoFaceLayout::Transform | TwoFaceLayout::Flip, FaceRole::Secondary) => {
            if !raw_mana.is_empty() {
                return Err(LoweringError::native(format!(
                    "{} secondary face {:?} must not carry a printed mana cost (CR 712.8e / 709.4)",
                    layout.as_str(),
                    printed.face_id
                )));
            }
        }
        (TwoFaceLayout::Adventure, FaceRole::Secondary) => {
            if raw_mana.is_empty() {
                return Err(LoweringError::native(format!(
                    "adventure secondary face {:?} requires a nonempty printed mana cost",
                    printed.face_id
                )));
            }
        }
        _ => {
            if is_land && !raw_mana.is_empty() {
                return Err(LoweringError::native(format!(
                    "land {} face {:?} cannot carry a nonempty printed mana cost",
                    role.as_str(),
                    printed.face_id
                )));
            }
            if !is_land && raw_mana.is_empty() {
                return Err(LoweringError::native(format!(
                    "nonland {} face {:?} requires a nonempty printed mana cost",
                    role.as_str(),
                    printed.face_id
                )));
            }
        }
    }

    let (parsed_cost, complex_symbols) =
        costs::parse_printed_mana_cost((!raw_mana.is_empty()).then_some(raw_mana))?;
    let mana_cost = (!raw_mana.is_empty()).then_some(parsed_cost);

    // Colors and color_indicator validation (CR 204.2, 709.4, 712.8).
    let raw_colors = parse_unique_colors(
        &printed.colors,
        &format!("{} face {:?} colors", role.as_str(), printed.face_id),
    )?;
    let parsed_indicator = match printed.color_indicator.as_deref() {
        None => None,
        Some(items) if items.is_empty() => None,
        Some(items) => Some(parse_unique_colors(
            items,
            &format!("{} face {:?} color_indicator", role.as_str(), printed.face_id),
        )?),
    };

    if let Some(ind) = &parsed_indicator {
        if !(layout == TwoFaceLayout::Transform && role == FaceRole::Secondary) {
            return Err(LoweringError::native(format!(
                "color_indicator is only permitted on transform secondary faces (got {} {:?} face {:?})",
                layout.as_str(),
                role.as_str(),
                printed.face_id
            )));
        }
        if !ind.iter().all(|c| color_identity.contains(c)) {
            return Err(LoweringError::native(format!(
                "transform secondary face {:?} color_indicator {:?} exceeds card color_identity {:?}",
                printed.face_id, ind, color_identity
            )));
        }
    }

    let colors = match (layout, role, &parsed_indicator) {
        (TwoFaceLayout::Transform, FaceRole::Secondary, Some(ind)) => {
            if !raw_colors.is_empty() && raw_colors != *ind {
                return Err(LoweringError::native(format!(
                    "transform secondary face {:?} colors {:?} disagree with color_indicator {:?}",
                    printed.face_id, raw_colors, ind
                )));
            }
            ind.clone()
        }
        (TwoFaceLayout::Transform, FaceRole::Secondary, None) => {
            if !raw_colors.is_empty() {
                let text = effective_oracle_text(printed, program_face);
                if is_exact_five_colors(&raw_colors) && is_all_colors_cda(text, &printed.name) {
                    raw_colors
                } else {
                    return Err(LoweringError::native(format!(
                        "transform secondary face {:?} carries colors {:?} without a color_indicator (CR 204.2)",
                        printed.face_id, raw_colors
                    )));
                }
            } else {
                Vec::new()
            }
        }
        _ => raw_colors,
    };

    if !colors.iter().all(|c| color_identity.contains(c)) {
        return Err(LoweringError::native(format!(
            "{} face {:?} colors {:?} exceed card color_identity {:?}",
            role.as_str(),
            printed.face_id,
            colors,
            color_identity
        )));
    }
    if layout == TwoFaceLayout::ModalDfc && is_land && !colors.is_empty() {
        return Err(LoweringError::native(format!(
            "modal_dfc land {} face {:?} cannot carry printed colors {:?}",
            role.as_str(),
            printed.face_id,
            colors
        )));
    }

    // Power / toughness header presence check (variable `*` validated later by `resolve_face_stats`).
    let has_pt = printed.power.is_some() || printed.toughness.is_some();
    if has_pt && !(is_creature || is_vehicle) {
        return Err(LoweringError::native(format!(
            "noncreature {} face {:?} cannot carry printed power or toughness",
            role.as_str(),
            printed.face_id
        )));
    }

    // Validate `produced_mana` tokens (if any) without silently dropping unknown symbols.
    let mut produced_mana = Vec::with_capacity(printed.produced_mana.len());
    for sym in &printed.produced_mana {
        let color = mana_color_from_symbol(sym).ok_or_else(|| {
            LoweringError::native(format!(
                "unsupported produced_mana symbol {sym:?} on {} face {:?}",
                role.as_str(),
                printed.face_id
            ))
        })?;
        if !produced_mana.contains(&color) {
            produced_mana.push(color);
        }
    }
    produced_mana.sort();

    // Normalize per-face printed keywords (sorted unique lowercase).
    let mut printed_keywords: Vec<String> = printed
        .keywords
        .iter()
        .map(|k| k.trim().to_ascii_lowercase())
        .filter(|k| !k.is_empty())
        .collect();
    printed_keywords.sort();
    printed_keywords.dedup();

    Ok(ParsedFaceHeader {
        role,
        face_id: printed.face_id.trim().to_string(),
        name: printed.name.trim().to_string(),
        oracle_text: effective_oracle_text(printed, program_face).to_string(),
        card_types,
        subtypes,
        legendary,
        basic,
        snow,
        world,
        is_land,
        is_spell_form,
        is_creature,
        is_planeswalker,
        is_battle,
        is_saga,
        is_adventure,
        is_aura,
        is_vehicle,
        is_siege,
        mana_cost,
        complex_symbols,
        colors,
        color_indicator: parsed_indicator,
        power: printed.power.clone(),
        toughness: printed.toughness.clone(),
        loyalty,
        defense,
        produced_mana,
        printed_keywords,
    })
}

/// Extract and validate both faces, partition abilities, and audit top-level keyword union.
pub fn extract_two_face_header<'a>(
    ctx: &LoweringContext<'a>,
) -> LoweringResult<(ParsedTwoFaceHeader, PartitionedAbilities<'a>)> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(format!(
            "two-face layout {:?} requires schema-v6 (got v{})",
            ctx.record.layout, ctx.schema_version
        )));
    }
    let pair = resolve_two_face_pair(ctx.record, ctx.program)?;
    let partitioned = partition_two_face_abilities(&pair, ctx.program)?;
    let color_identity = parse_unique_colors(&ctx.record.color_identity, "card color_identity")?;

    let primary = extract_face_header(
        ctx,
        pair.layout,
        FaceRole::Primary,
        pair.primary_printed,
        pair.primary_program,
        &color_identity,
    )?;
    let secondary = extract_face_header(
        ctx,
        pair.layout,
        FaceRole::Secondary,
        pair.secondary_printed,
        pair.secondary_program,
        &color_identity,
    )?;

    let declared_union: BTreeSet<String> = ctx
        .record
        .keywords
        .iter()
        .map(|k| k.trim().to_ascii_lowercase())
        .filter(|k| !k.is_empty())
        .collect();
    let primary_face_keywords: BTreeSet<String> = primary.printed_keywords.iter().cloned().collect();
    let secondary_face_keywords: BTreeSet<String> =
        secondary.printed_keywords.iter().cloned().collect();
    let layout_meta_tags: BTreeSet<String> = declared_union
        .iter()
        .filter(|tag| KNOWN_LAYOUT_META_TAGS.contains(&tag.as_str()))
        .cloned()
        .collect();

    let header = ParsedTwoFaceHeader {
        layout: pair.layout,
        color_identity,
        primary,
        secondary,
        keyword_audit: TwoFaceKeywordAudit {
            declared_union,
            primary_face_keywords,
            secondary_face_keywords,
            layout_meta_tags,
        },
    };
    Ok((header, partitioned))
}

fn parse_star_offset(value: &str) -> Option<i32> {
    if value == "*" {
        return Some(0);
    }
    if let Some(rest) = value.strip_prefix("*+") {
        if !rest.is_empty() && rest.bytes().all(|b| b.is_ascii_digit()) {
            return rest.parse::<i32>().ok();
        }
    }
    if let Some(rest) = value.strip_suffix("+*") {
        if !rest.is_empty() && rest.bytes().all(|b| b.is_ascii_digit()) {
            return rest.parse::<i32>().ok();
        }
    }
    None
}

fn resolve_single_stat(
    raw: Option<&str>,
    axis: &str,
    characteristic: EffectiveStat,
    face_abilities: &[AbilityDefinition],
) -> LoweringResult<Option<i32>> {
    let value = raw.ok_or_else(|| {
        LoweringError::native(format!(
            "creature requires printed {axis} or an admitted stat definition"
        ))
    })?;
    if let Some(expected_offset) = parse_star_offset(value) {
        let has_definition = face_abilities.iter().any(|ability| {
            matches!(
                &ability.kind,
                AbilityKind::StatDefinition { definition }
                    if definition.offset == expected_offset
                        && definition.characteristic == characteristic
            )
        });
        if has_definition {
            return Ok(None);
        }
        return Err(LoweringError::native(format!(
            "variable printed {axis} {value:?} lacks an admitted stat definition"
        )));
    }
    value
        .parse::<i32>()
        .map(Some)
        .map_err(|_| LoweringError::native(format!("invalid printed {axis} {value:?}")))
}

/// Resolve printed power/toughness for one face against that face's lowered abilities.
pub fn resolve_face_stats(
    face: &ParsedFaceHeader,
    face_abilities: &[AbilityDefinition],
) -> LoweringResult<(Option<i32>, Option<i32>)> {
    if face.is_creature
        || (face.is_vehicle && (face.power.is_some() || face.toughness.is_some()))
    {
        Ok((
            resolve_single_stat(
                face.power.as_deref(),
                "power",
                EffectiveStat::Power,
                face_abilities,
            )?,
            resolve_single_stat(
                face.toughness.as_deref(),
                "toughness",
                EffectiveStat::Toughness,
                face_abilities,
            )?,
        ))
    } else if face.power.is_some() || face.toughness.is_some() {
        Err(LoweringError::native(format!(
            "noncreature {} face {:?} cannot carry printed power or toughness",
            face.role.as_str(),
            face.face_id
        )))
    } else {
        Ok((None, None))
    }
}

/// Verify that top-level `record.keywords` equals the exact union of lowered
/// primary-face, secondary-face, and explicitly verified tags.
///
/// Never silently strips `"transform"` or any other layout tag.
pub fn check_two_face_keyword_closure(
    header: &ParsedTwoFaceHeader,
    primary_actual: &BTreeSet<String>,
    secondary_actual: &BTreeSet<String>,
    verified_extra_tags: &BTreeSet<String>,
) -> LoweringResult<()> {
    let mut actual_union: BTreeSet<String> = BTreeSet::new();
    actual_union.extend(primary_actual.iter().map(|k| k.trim().to_ascii_lowercase()));
    actual_union.extend(
        secondary_actual
            .iter()
            .map(|k| k.trim().to_ascii_lowercase()),
    );
    actual_union.extend(
        verified_extra_tags
            .iter()
            .map(|k| k.trim().to_ascii_lowercase()),
    );
    if actual_union != header.keyword_audit.declared_union {
        return Err(LoweringError::native(format!(
            "two-face keyword union {:?} does not match compiled closure {:?}",
            header.keyword_audit.declared_union, actual_union
        )));
    }
    Ok(())
}

fn scan_effect_value_gaps(effect: &Value, gaps: &mut BTreeSet<MissingArtifactGap>) {
    if let Some(op) = effect.get("op").and_then(Value::as_str) {
        match op {
            "linked_exile_return" => {
                if effect.get("phase").and_then(Value::as_str) == Some("exile") {
                    gaps.insert(MissingArtifactGap::LowerLinkedExileSetup);
                }
                if effect
                    .get("spec")
                    .and_then(|spec| spec.get("transformed"))
                    .and_then(Value::as_bool)
                    == Some(true)
                {
                    gaps.insert(MissingArtifactGap::ReturnLinkedExiledTransformed);
                }
            }
            "reanimate" => {
                if effect.get("transformed_entry").and_then(Value::as_bool) == Some(true) {
                    gaps.insert(MissingArtifactGap::ReanimateTransformedEntry);
                }
            }
            "return_transformed" => {
                gaps.insert(MissingArtifactGap::ReanimateTransformedEntry);
            }
            "transform" => {
                if let Some(expected) = effect.get("expected_transform_count") {
                    if expected.as_str() != Some("$source.transform_count") {
                        gaps.insert(MissingArtifactGap::TransformExpectedCountVariant);
                    }
                }
            }
            "flip" | "flip_source_permanent" => {
                gaps.insert(MissingArtifactGap::OperationFlip);
            }
            "grant_graveyard_adventure_permission" => {
                gaps.insert(MissingArtifactGap::GraveyardAdventurePermission);
            }
            "exile_for_linked_loyalty_emblem" => {
                gaps.insert(MissingArtifactGap::LinkedLoyaltyEmblem);
            }
            _ => {}
        }
    }
    for key in ["effects", "branches", "steps"] {
        if let Some(children) = effect.get(key).and_then(Value::as_array) {
            for child in children {
                scan_effect_value_gaps(child, gaps);
            }
        }
    }
    for key in ["then", "else"] {
        if let Some(child) = effect.get(key) {
            if let Some(arr) = child.as_array() {
                for item in arr {
                    scan_effect_value_gaps(item, gaps);
                }
            } else {
                scan_effect_value_gaps(child, gaps);
            }
        }
    }
}

/// Inspect lowered/raw abilities across both faces for known instruction or
/// handler gaps that still lack native `Operation` / `CardForm` support.
fn scan_ability_gaps(
    header: &ParsedTwoFaceHeader,
    program: &CardProgram,
    gaps: &mut BTreeSet<MissingArtifactGap>,
) {
    let meta = &header.keyword_audit.layout_meta_tags;
    if meta.contains("transform") {
        gaps.insert(MissingArtifactGap::KeywordTransform);
    }
    if meta.contains("daybound") || meta.contains("nightbound") {
        gaps.insert(MissingArtifactGap::KeywordDayboundNightbound);
    }
    if meta.contains("disturb") {
        gaps.insert(MissingArtifactGap::CastPermissionDisturb);
    }
    if meta.contains("convert") || meta.contains("more than meets the eye") {
        gaps.insert(MissingArtifactGap::KeywordConvert);
    }
    if meta.contains("craft") {
        gaps.insert(MissingArtifactGap::KeywordCraft);
    }

    for ability in &program.abilities {
        for handler in &ability.handlers {
            if let Some(hid) = handler.get("handler_id").and_then(Value::as_str) {
                match hid {
                    "casting.cost.disturb.fixed-mana.v1"
                    | "replacement.zone.self-graveyard-exile.v1" => {
                        gaps.insert(MissingArtifactGap::CastPermissionDisturb);
                    }
                    "casting.alternative-cost.fixed-battlefield-grant.v1" => {
                        gaps.insert(MissingArtifactGap::AdventureBattlefieldGrant);
                    }
                    "rule.transform.opponent-designation.v1" => {
                        gaps.insert(MissingArtifactGap::TransformOpponentDesignation);
                    }
                    "replacement.zone.entry.linked-loyalty-emblem.v1" => {
                        gaps.insert(MissingArtifactGap::LinkedLoyaltyEmblem);
                    }
                    _ => {}
                }
            }
        }
        for effect in &ability.effects {
            scan_effect_value_gaps(effect, gaps);
        }
    }
}

/// Enumerate every minimal missing `CardForm` / artifact / runtime addition
/// blocking full native admission of `header`.
pub fn audit_two_face_artifact_gaps(
    header: &ParsedTwoFaceHeader,
    program: &CardProgram,
) -> Vec<MissingArtifactGap> {
    let mut gaps = BTreeSet::new();

    // Shared envelope gaps across all four two-face layouts.
    gaps.insert(MissingArtifactGap::CardDefinitionSecondaryFace);
    gaps.insert(MissingArtifactGap::ValidationSecondaryFace);

    if header.primary.loyalty.is_some()
        || header.secondary.loyalty.is_some()
        || header.primary.defense.is_some()
        || header.secondary.defense.is_some()
    {
        gaps.insert(MissingArtifactGap::CardFaceLoyaltyDefense);
    }
    if header.primary.is_saga || header.secondary.is_saga {
        gaps.insert(MissingArtifactGap::SagaPerFaceChapters);
    }
    if header.primary.is_siege || header.secondary.is_siege {
        gaps.insert(MissingArtifactGap::BattleSiegeRuntime);
    }

    match header.layout {
        TwoFaceLayout::Transform => {}
        TwoFaceLayout::ModalDfc => {
            gaps.insert(MissingArtifactGap::ValidateFaceStateScope);
            gaps.insert(MissingArtifactGap::ModalDfcFaceChoice);
        }
        TwoFaceLayout::Adventure => {
            gaps.insert(MissingArtifactGap::ValidateFaceStateScope);
            if header.secondary.is_adventure {
                gaps.insert(MissingArtifactGap::AdventureExileCastLoop);
            } else if header.secondary.subtypes.iter().any(|s| s == "omen") {
                gaps.insert(MissingArtifactGap::OmenShuffleLoop);
            } else if header.secondary.subtypes.iter().any(|s| s == "vengeance") {
                gaps.insert(MissingArtifactGap::VengeanceGraveyardCast);
            }
        }
        TwoFaceLayout::Flip => {
            gaps.insert(MissingArtifactGap::CardFlippedStatus);
            gaps.insert(MissingArtifactGap::OperationFlip);
        }
    }

    scan_ability_gaps(header, program, &mut gaps);
    gaps.into_iter().collect()
}

/// Strict fail-closed gate rejecting admission of any two-face card while
/// required `CardForm` / artifact / runtime additions are absent.
///
/// Returns an error listing every exact missing addition in deterministic order.
pub fn require_two_face_card_form_support(
    header: &ParsedTwoFaceHeader,
    program: &CardProgram,
) -> LoweringResult<()> {
    let gaps = audit_two_face_artifact_gaps(header, program);
    if gaps.is_empty() {
        return Ok(());
    }
    let summary: Vec<String> = gaps.iter().map(ToString::to_string).collect();
    Err(LoweringError::native(format!(
        "two-face layout {:?} requires unimplemented CardForm/artifact additions: {}",
        header.layout.as_str(),
        summary.join("; ")
    )))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::quantity::{DefinedStat, QueryDomain, QueryQuantity, QueryReduction};
    use crate::game::artifacts::object_predicate::ObjectPredicate;
    use serde_json::json;

    const ORACLE_ID: &str = "11111111-2222-3333-4444-555555555555";

    fn empty_program_face(printed: &FaceIR) -> FaceIR {
        // Mirrors raw captures where program.faces carries only face_id/name/type_line.
        FaceIR {
            face_id: printed.face_id.clone(),
            name: printed.name.clone(),
            type_line: printed.type_line.clone(),
            ..FaceIR::default()
        }
    }

    fn ability(face_id: &str, id: &str, event: &str) -> AbilityIR {
        AbilityIR {
            key: format!("{ORACLE_ID}:{id}"),
            ability_id: id.to_string(),
            face_id: Some(face_id.to_string()),
            event: event.to_string(),
            active_zone: "battlefield".to_string(),
            ..AbilityIR::default()
        }
    }

    fn two_face_record(
        layout: &str,
        front: FaceIR,
        back: FaceIR,
        color_identity: Vec<&str>,
        keywords: Vec<&str>,
    ) -> CardRecord {
        CardRecord {
            oracle_id: ORACLE_ID.to_string(),
            name: format!("{} // {}", front.name, back.name),
            layout: layout.to_string(),
            type_line: format!("{} // {}", front.type_line, back.type_line),
            color_identity: color_identity.into_iter().map(str::to_string).collect(),
            keywords: keywords.into_iter().map(str::to_string).collect(),
            faces: vec![front, back],
            commander_legal: true,
            ..CardRecord::default()
        }
    }

    #[test]
    fn transform_handles_reversed_program_faces_and_empty_program_stats() {
        let front = FaceIR {
            face_id: "Day Wolf".to_string(),
            name: "Day Wolf".to_string(),
            type_line: "Creature — Wolf".to_string(),
            mana_cost: Some("{1}{G}".to_string()),
            colors: vec!["G".to_string()],
            power: Some("2".to_string()),
            toughness: Some("2".to_string()),
            keywords: vec!["Daybound".to_string()],
            oracle_text: "Daybound".to_string(),
            ..FaceIR::default()
        };
        let back = FaceIR {
            face_id: "Night Wolf".to_string(),
            name: "Night Wolf".to_string(),
            type_line: "Creature — Werewolf".to_string(),
            color_indicator: Some(vec!["G".to_string(), "R".to_string()]),
            power: Some("4".to_string()),
            toughness: Some("4".to_string()),
            keywords: vec!["Nightbound".to_string(), "Menace".to_string()],
            oracle_text: "Menace\nNightbound".to_string(),
            ..FaceIR::default()
        };
        let record = two_face_record(
            "transform",
            front.clone(),
            back.clone(),
            vec!["G", "R"],
            vec!["Transform", "Daybound", "Nightbound", "Menace"],
        );
        // Deliberately reversed order + stripped stats on program.faces.
        let program = CardProgram {
            oracle_id: ORACLE_ID.to_string(),
            faces: vec![empty_program_face(&back), empty_program_face(&front)],
            abilities: vec![
                ability("Day Wolf", "ab1", "continuous"),
                ability("Night Wolf", "ab2", "continuous"),
            ],
            ..CardProgram::default()
        };

        let ctx = LoweringContext::new(&record, &program, 6);
        let (header, parts) = extract_two_face_header(&ctx).unwrap();
        assert_eq!(header.layout, TwoFaceLayout::Transform);
        assert_eq!(header.primary.name, "Day Wolf");
        assert_eq!(header.primary.power.as_deref(), Some("2"));
        assert!(header.primary.mana_cost.is_some());
        assert_eq!(header.secondary.name, "Night Wolf");
        assert_eq!(header.secondary.mana_cost, None);
        // Derived from color_indicator when printed.colors is empty.
        assert_eq!(
            header.secondary.colors,
            vec![ManaColor::Red, ManaColor::Green]
        );
        assert_eq!(parts.primary.len(), 1);
        assert_eq!(parts.secondary.len(), 1);

        let err = require_two_face_card_form_support(&header, &program).unwrap_err();
        assert!(err.message.contains("card_definition.secondary_face"));
        assert!(err.message.contains("artifacts.validation.secondary_face"));
        assert!(err.message.contains("artifacts.keyword.transform"));
        assert!(err.message.contains("artifacts.keyword.daybound_nightbound"));
    }

    #[test]
    fn modal_dfc_supports_pathway_bolt_land_and_nonland_pairs() {
        // Pathway: land // land
        let land_a = FaceIR {
            face_id: "Path A".to_string(),
            name: "Path A".to_string(),
            type_line: "Land".to_string(),
            produced_mana: vec!["U".to_string()],
            oracle_text: "{T}: Add {U}.".to_string(),
            ..FaceIR::default()
        };
        let land_b = FaceIR {
            face_id: "Path B".to_string(),
            name: "Path B".to_string(),
            type_line: "Land".to_string(),
            produced_mana: vec!["B".to_string()],
            oracle_text: "{T}: Add {B}.".to_string(),
            ..FaceIR::default()
        };
        let record = two_face_record("modal_dfc", land_a.clone(), land_b.clone(), vec!["U", "B"], vec![]);
        let program = CardProgram {
            oracle_id: ORACLE_ID.to_string(),
            faces: vec![empty_program_face(&land_b), empty_program_face(&land_a)],
            abilities: vec![
                ability("Path A", "ab1", "activate"),
                ability("Path B", "ab2", "activate"),
            ],
            ..CardProgram::default()
        };
        let ctx = LoweringContext::new(&record, &program, 6);
        let (header, _) = extract_two_face_header(&ctx).unwrap();
        assert!(header.primary.is_land && header.primary.mana_cost.is_none());
        assert!(header.secondary.is_land && header.secondary.mana_cost.is_none());
        let gaps = audit_two_face_artifact_gaps(&header, &program);
        assert!(gaps.contains(&MissingArtifactGap::ValidateFaceStateScope));
        assert!(gaps.contains(&MissingArtifactGap::ModalDfcFaceChoice));

        // Nonland // nonland back face MUST have mana_cost.
        let spell_front = FaceIR {
            face_id: "Spell A".to_string(),
            name: "Spell A".to_string(),
            type_line: "Creature — God".to_string(),
            mana_cost: Some("{2}{R}".to_string()),
            colors: vec!["R".to_string()],
            power: Some("3".to_string()),
            toughness: Some("3".to_string()),
            ..FaceIR::default()
        };
        let art_back_missing_cost = FaceIR {
            face_id: "Horn B".to_string(),
            name: "Horn B".to_string(),
            type_line: "Legendary Artifact".to_string(),
            ..FaceIR::default()
        };
        let bad_record = two_face_record(
            "modal_dfc",
            spell_front.clone(),
            art_back_missing_cost.clone(),
            vec!["R"],
            vec![],
        );
        let bad_prog = CardProgram {
            oracle_id: ORACLE_ID.to_string(),
            faces: vec![empty_program_face(&spell_front), empty_program_face(&art_back_missing_cost)],
            ..CardProgram::default()
        };
        let err = extract_two_face_header(&LoweringContext::new(&bad_record, &bad_prog, 6))
            .unwrap_err();
        assert!(err.message.contains("nonland secondary face"));
    }

    #[test]
    fn adventure_validates_spell_subtype_and_supports_land_front() {
        let land_front = FaceIR {
            face_id: "Zanarkand".to_string(),
            name: "Zanarkand".to_string(),
            type_line: "Land".to_string(),
            produced_mana: vec!["G".to_string()],
            oracle_text: "{T}: Add {G}.".to_string(),
            ..FaceIR::default()
        };
        let adv_back = FaceIR {
            face_id: "Lasting Fayth".to_string(),
            name: "Lasting Fayth".to_string(),
            type_line: "Sorcery — Adventure".to_string(),
            mana_cost: Some("{4}{G}{G}".to_string()),
            colors: vec!["G".to_string()],
            oracle_text: "Create a token.".to_string(),
            ..FaceIR::default()
        };
        let record = two_face_record("adventure", land_front.clone(), adv_back.clone(), vec!["G"], vec![]);
        let program = CardProgram {
            oracle_id: ORACLE_ID.to_string(),
            faces: vec![empty_program_face(&adv_back), empty_program_face(&land_front)],
            abilities: vec![
                ability("Zanarkand", "ab1", "activate"),
                ability("Lasting Fayth", "ab2", "resolve"),
            ],
            ..CardProgram::default()
        };
        let (header, _) = extract_two_face_header(&LoweringContext::new(&record, &program, 6)).unwrap();
        assert!(header.primary.is_land);
        assert!(header.secondary.is_adventure && header.secondary.is_spell_form);
        assert!(header.secondary.mana_cost.is_some());
        assert!(header.layout.secondary_characteristics_stack_only());
        assert!(header.layout.allows_back_face_on_stack());

        let gaps = audit_two_face_artifact_gaps(&header, &program);
        assert!(gaps.contains(&MissingArtifactGap::AdventureExileCastLoop));

        // Adventure back without subtype "adventure" fails closed.
        let mut bad_back = adv_back.clone();
        bad_back.type_line = "Sorcery".to_string();
        let bad_record = two_face_record("adventure", land_front.clone(), bad_back.clone(), vec!["G"], vec![]);
        let bad_prog = CardProgram {
            oracle_id: ORACLE_ID.to_string(),
            faces: vec![empty_program_face(&land_front), empty_program_face(&bad_back)],
            abilities: vec![ability("Lasting Fayth", "ab2", "resolve")],
            ..CardProgram::default()
        };
        let err = extract_two_face_header(&LoweringContext::new(&bad_record, &bad_prog, 6))
            .unwrap_err();
        assert!(err.message.contains("subtype \"adventure\""));

        // Adventure back without mana cost fails closed.
        let mut no_cost_back = adv_back;
        no_cost_back.mana_cost = None;
        let bad_record2 =
            two_face_record("adventure", land_front.clone(), no_cost_back.clone(), vec!["G"], vec![]);
        let bad_prog2 = CardProgram {
            oracle_id: ORACLE_ID.to_string(),
            faces: vec![empty_program_face(&land_front), empty_program_face(&no_cost_back)],
            abilities: vec![ability("Lasting Fayth", "ab2", "resolve")],
            ..CardProgram::default()
        };
        let err2 = extract_two_face_header(&LoweringContext::new(&bad_record2, &bad_prog2, 6))
            .unwrap_err();
        assert!(err2.message.contains("nonempty printed mana cost"));
    }

    #[test]
    fn flip_rejects_mana_cost_and_color_indicator_and_flags_card_flipped_gap() {
        let front = FaceIR {
            face_id: "Nezumi".to_string(),
            name: "Nezumi".to_string(),
            type_line: "Creature — Rat Rogue".to_string(),
            mana_cost: Some("{1}{B}".to_string()),
            colors: vec!["B".to_string()],
            power: Some("2".to_string()),
            toughness: Some("1".to_string()),
            ..FaceIR::default()
        };
        let back = FaceIR {
            face_id: "Nighteyes".to_string(),
            name: "Nighteyes".to_string(),
            type_line: "Legendary Creature — Rat Wizard".to_string(),
            power: Some("4".to_string()),
            toughness: Some("2".to_string()),
            oracle_text: "{4}{B}: Reanimate.".to_string(),
            ..FaceIR::default()
        };
        let record = two_face_record("flip", front.clone(), back.clone(), vec!["B"], vec![]);
        let program = CardProgram {
            oracle_id: ORACLE_ID.to_string(),
            faces: vec![empty_program_face(&front), empty_program_face(&back)],
            abilities: vec![ability("Nighteyes", "ab1", "activate")],
            ..CardProgram::default()
        };
        let (header, _) = extract_two_face_header(&LoweringContext::new(&record, &program, 6)).unwrap();
        assert!(!header.layout.is_dfc());
        assert!(header.layout.uses_front_mana_value_on_back());
        let gaps = audit_two_face_artifact_gaps(&header, &program);
        assert!(gaps.contains(&MissingArtifactGap::CardFlippedStatus));
        assert!(gaps.contains(&MissingArtifactGap::OperationFlip));

        // Flip back with mana_cost rejected.
        let mut cost_back = back.clone();
        cost_back.mana_cost = Some("{1}{B}".to_string());
        let bad_rec = two_face_record("flip", front.clone(), cost_back.clone(), vec!["B"], vec![]);
        let bad_prog = CardProgram {
            oracle_id: ORACLE_ID.to_string(),
            faces: vec![empty_program_face(&front), empty_program_face(&cost_back)],
            abilities: vec![ability("Nighteyes", "ab1", "activate")],
            ..CardProgram::default()
        };
        assert!(
            extract_two_face_header(&LoweringContext::new(&bad_rec, &bad_prog, 6))
                .unwrap_err()
                .message
                .contains("must not carry a printed mana cost")
        );

        // Flip back with color_indicator rejected.
        let mut ind_back = back;
        ind_back.color_indicator = Some(vec!["B".to_string()]);
        let bad_rec2 = two_face_record("flip", front.clone(), ind_back.clone(), vec!["B"], vec![]);
        let bad_prog2 = CardProgram {
            oracle_id: ORACLE_ID.to_string(),
            faces: vec![empty_program_face(&front), empty_program_face(&ind_back)],
            abilities: vec![ability("Nighteyes", "ab1", "activate")],
            ..CardProgram::default()
        };
        assert!(
            extract_two_face_header(&LoweringContext::new(&bad_rec2, &bad_prog2, 6))
                .unwrap_err()
                .message
                .contains("color_indicator")
        );
    }

    #[test]
    fn unlowered_secondary_face_and_residuals_and_bad_identities_fail_closed() {
        let front = FaceIR {
            face_id: "Front".to_string(),
            name: "Front".to_string(),
            type_line: "Creature — Bear".to_string(),
            mana_cost: Some("{1}{G}".to_string()),
            colors: vec!["G".to_string()],
            power: Some("2".to_string()),
            toughness: Some("2".to_string()),
            ..FaceIR::default()
        };
        let back = FaceIR {
            face_id: "Back".to_string(),
            name: "Back".to_string(),
            type_line: "Creature — Bear".to_string(),
            oracle_text: "Flying".to_string(),
            ..FaceIR::default()
        };
        let record = two_face_record("transform", front.clone(), back.clone(), vec!["G"], vec![]);

        // Nonempty secondary oracle_text with 0 abilities -> BlockedNative.
        let prog_empty = CardProgram {
            oracle_id: ORACLE_ID.to_string(),
            faces: vec![empty_program_face(&front), empty_program_face(&back)],
            ..CardProgram::default()
        };
        let err = extract_two_face_header(&LoweringContext::new(&record, &prog_empty, 6))
            .unwrap_err();
        assert!(!err.upstream);
        assert!(err.message.contains("unlowered oracle text"));

        // Residual on secondary face -> BlockedUpstream.
        let prog_resid = CardProgram {
            oracle_id: ORACLE_ID.to_string(),
            faces: vec![empty_program_face(&front), empty_program_face(&back)],
            abilities: vec![ability("Back", "ab1", "continuous")],
            residuals: vec![json!({"face_id": "Back", "code": "uncompiled"})],
            ..CardProgram::default()
        };
        let err_resid = extract_two_face_header(&LoweringContext::new(&record, &prog_resid, 6))
            .unwrap_err();
        assert!(err_resid.upstream);
        assert!(err_resid.message.contains("uncompiled residual"));

        // Schema < 6 rejected.
        let err_v5 = extract_two_face_header(&LoweringContext::new(&record, &prog_empty, 5))
            .unwrap_err();
        assert!(err_v5.message.contains("schema-v6"));

        // Mismatched record name rejected.
        let mut bad_name = record.clone();
        bad_name.name = "Back // Front".to_string();
        assert!(
            resolve_two_face_pair(&bad_name, &prog_empty)
                .unwrap_err()
                .message
                .contains("disagrees with record name front")
        );

        // Missing ability face_id rejected.
        let mut prog_no_fid = prog_empty.clone();
        prog_no_fid.abilities.push(AbilityIR {
            key: format!("{ORACLE_ID}:ab1"),
            ..AbilityIR::default()
        });
        let pair = resolve_two_face_pair(&record, &prog_no_fid).unwrap();
        assert!(
            partition_two_face_abilities(&pair, &prog_no_fid)
                .unwrap_err()
                .message
                .contains("lacks an explicit verified face_id")
        );
    }

    #[test]
    fn scans_linked_exile_transform_saga_battle_pw_and_disturb_gaps() {
        let front = FaceIR {
            face_id: "Invasion".to_string(),
            name: "Invasion".to_string(),
            type_line: "Battle — Siege".to_string(),
            mana_cost: Some("{2}{G}".to_string()),
            colors: vec!["G".to_string()],
            defense: Some("4".to_string()),
            ..FaceIR::default()
        };
        let back = FaceIR {
            face_id: "Planeswalker Back".to_string(),
            name: "Planeswalker Back".to_string(),
            type_line: "Legendary Planeswalker — Hero".to_string(),
            color_indicator: Some(vec!["G".to_string()]),
            loyalty: Some("3".to_string()),
            oracle_text: "+1: Draw.".to_string(),
            ..FaceIR::default()
        };
        let record = two_face_record(
            "transform",
            front.clone(),
            back.clone(),
            vec!["G"],
            vec!["Transform", "Disturb", "Craft"],
        );
        let program = CardProgram {
            oracle_id: ORACLE_ID.to_string(),
            faces: vec![empty_program_face(&front), empty_program_face(&back)],
            abilities: vec![AbilityIR {
                key: format!("{ORACLE_ID}:ab1"),
                ability_id: "ab1".to_string(),
                face_id: Some("Planeswalker Back".to_string()),
                effects: vec![
                    json!({"op": "linked_exile_return", "phase": "exile", "binding_id": "b1", "spec": {}}),
                    json!({"op": "linked_exile_return", "phase": "return", "binding_id": "b1", "spec": {"transformed": true}}),
                    json!({"op": "return_transformed", "card": "$source"}),
                    json!({"effects": [{"op": "flip_source_permanent", "card": "$source.zone_object"}]}),
                    json!({"op": "transform", "expected_transform_count": "end_step_reward_counter_threshold"}),
                ],
                ..AbilityIR::default()
            }],
            ..CardProgram::default()
        };

        let (header, _) = extract_two_face_header(&LoweringContext::new(&record, &program, 6)).unwrap();
        let gaps = audit_two_face_artifact_gaps(&header, &program);
        for expected in [
            MissingArtifactGap::CardDefinitionSecondaryFace,
            MissingArtifactGap::CardFaceLoyaltyDefense,
            MissingArtifactGap::ValidationSecondaryFace,
            MissingArtifactGap::BattleSiegeRuntime,
            MissingArtifactGap::LowerLinkedExileSetup,
            MissingArtifactGap::ReturnLinkedExiledTransformed,
            MissingArtifactGap::ReanimateTransformedEntry,
            MissingArtifactGap::OperationFlip,
            MissingArtifactGap::TransformExpectedCountVariant,
            MissingArtifactGap::KeywordTransform,
            MissingArtifactGap::CastPermissionDisturb,
            MissingArtifactGap::KeywordCraft,
        ] {
            assert!(gaps.contains(&expected), "missing expected gap {expected:?}");
        }
    }

    #[test]
    fn color_indicator_conflicts_and_keyword_closure_fail_closed() {
        let front = FaceIR {
            face_id: "Front".to_string(),
            name: "Front".to_string(),
            type_line: "Creature — Human".to_string(),
            mana_cost: Some("{W}".to_string()),
            colors: vec!["W".to_string()],
            power: Some("1".to_string()),
            toughness: Some("1".to_string()),
            ..FaceIR::default()
        };
        let back = FaceIR {
            face_id: "Back".to_string(),
            name: "Back".to_string(),
            type_line: "Creature — Angel".to_string(),
            colors: vec!["B".to_string()],
            color_indicator: Some(vec!["W".to_string()]),
            power: Some("3".to_string()),
            toughness: Some("3".to_string()),
            ..FaceIR::default()
        };
        let record = two_face_record(
            "transform",
            front.clone(),
            back.clone(),
            vec!["W", "B"],
            vec!["Transform", "Flying"],
        );
        let program = CardProgram {
            oracle_id: ORACLE_ID.to_string(),
            faces: vec![empty_program_face(&front), empty_program_face(&back)],
            ..CardProgram::default()
        };
        assert!(
            extract_two_face_header(&LoweringContext::new(&record, &program, 6))
                .unwrap_err()
                .message
                .contains("disagree with color_indicator")
        );

        // With matching color_indicator, keyword closure strictly checks the union.
        let mut ok_back = back;
        ok_back.colors = vec!["W".to_string()];
        let ok_rec = two_face_record(
            "transform",
            front.clone(),
            ok_back.clone(),
            vec!["W"],
            vec!["Transform", "Flying"],
        );
        let ok_prog = CardProgram {
            oracle_id: ORACLE_ID.to_string(),
            faces: vec![empty_program_face(&front), empty_program_face(&ok_back)],
            ..CardProgram::default()
        };
        let (header, _) = extract_two_face_header(&LoweringContext::new(&ok_rec, &ok_prog, 6)).unwrap();

        let primary_kw: BTreeSet<String> = BTreeSet::new();
        let secondary_kw: BTreeSet<String> = ["flying".to_string()].into_iter().collect();
        let no_extra: BTreeSet<String> = BTreeSet::new();
        // Does NOT silently strip "transform".
        assert!(check_two_face_keyword_closure(&header, &primary_kw, &secondary_kw, &no_extra).is_err());

        let with_transform: BTreeSet<String> = ["transform".to_string()].into_iter().collect();
        assert!(check_two_face_keyword_closure(&header, &primary_kw, &secondary_kw, &with_transform).is_ok());
    }

    #[test]
    fn resolve_face_stats_handles_numeric_star_vehicle_and_noncreature() {
        let creature = ParsedFaceHeader {
            role: FaceRole::Primary,
            face_id: "c".to_string(),
            name: "c".to_string(),
            oracle_text: String::new(),
            card_types: vec![CardType::Creature],
            subtypes: vec!["lhurgoyf".to_string()],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            is_land: false,
            is_spell_form: false,
            is_creature: true,
            is_planeswalker: false,
            is_battle: false,
            is_saga: false,
            is_adventure: false,
            is_aura: false,
            is_vehicle: false,
            is_siege: false,
            mana_cost: Some(ManaCost { generic: 1, colored: [0; 6] }),
            complex_symbols: vec![],
            colors: vec![],
            color_indicator: None,
            power: Some("*".to_string()),
            toughness: Some("2".to_string()),
            loyalty: None,
            defense: None,
            produced_mana: vec![],
            printed_keywords: vec![],
        };
        assert!(resolve_face_stats(&creature, &[]).is_err());

        let stat_def = AbilityDefinition {
            id: format!("{ORACLE_ID}:stat"),
            kind: AbilityKind::StatDefinition {
                definition: DefinedStat {
                    characteristic: EffectiveStat::Power,
                    quantity: QueryQuantity {
                        domain: QueryDomain::Battlefield,
                        predicate: ObjectPredicate::default(),
                        reduction: QueryReduction::Count,
                    },
                    offset: 0,
                },
            },
            targets: vec![],
            instructions: vec![],
            costs: None,
            modes: vec![],
            mode_count: None,
            target_groups: vec![],
        };
        assert_eq!(resolve_face_stats(&creature, &[stat_def]).unwrap(), (None, Some(2)));
    }

    #[test]
    fn adventure_layout_handles_omen_and_vengeance_secondary_faces() {
        let dragon_front = FaceIR {
            face_id: "Feral Deathgorger".to_string(),
            name: "Feral Deathgorger".to_string(),
            type_line: "Creature — Dragon".to_string(),
            mana_cost: Some("{5}{B}".to_string()),
            colors: vec!["B".to_string()],
            power: Some("3".to_string()),
            toughness: Some("5".to_string()),
            ..FaceIR::default()
        };
        let omen_back = FaceIR {
            face_id: "Dusk Sight".to_string(),
            name: "Dusk Sight".to_string(),
            type_line: "Sorcery — Omen".to_string(),
            mana_cost: Some("{1}{B}".to_string()),
            colors: vec!["B".to_string()],
            oracle_text: "Draw a card. (Then shuffle this card into its owner's library.)".to_string(),
            ..FaceIR::default()
        };
        let record = two_face_record("adventure", dragon_front.clone(), omen_back.clone(), vec!["B"], vec![]);
        let program = CardProgram {
            oracle_id: ORACLE_ID.to_string(),
            faces: vec![empty_program_face(&omen_back), empty_program_face(&dragon_front)],
            abilities: vec![ability("Dusk Sight", "ab1", "resolve")],
            ..CardProgram::default()
        };
        let (header, _) = extract_two_face_header(&LoweringContext::new(&record, &program, 6)).unwrap();
        assert!(!header.secondary.is_adventure);
        assert!(header.secondary.subtypes.iter().any(|s| s == "omen"));
        let gaps = audit_two_face_artifact_gaps(&header, &program);
        assert!(gaps.contains(&MissingArtifactGap::OmenShuffleLoop));
        assert!(!gaps.contains(&MissingArtifactGap::AdventureExileCastLoop));

        let vengeance_back = FaceIR {
            face_id: "Dark Tutor".to_string(),
            name: "Dark Tutor".to_string(),
            type_line: "Sorcery — Vengeance".to_string(),
            mana_cost: Some("{1}{B}{B}".to_string()),
            colors: vec!["B".to_string()],
            oracle_text: "(Cast only from your graveyard. Then exile it.)".to_string(),
            ..FaceIR::default()
        };
        let v_record = two_face_record(
            "adventure",
            dragon_front.clone(),
            vengeance_back.clone(),
            vec!["B"],
            vec![],
        );
        let v_program = CardProgram {
            oracle_id: ORACLE_ID.to_string(),
            faces: vec![empty_program_face(&vengeance_back), empty_program_face(&dragon_front)],
            abilities: vec![ability("Dark Tutor", "ab1", "resolve")],
            ..CardProgram::default()
        };
        let (v_header, _) =
            extract_two_face_header(&LoweringContext::new(&v_record, &v_program, 6)).unwrap();
        let v_gaps = audit_two_face_artifact_gaps(&v_header, &v_program);
        assert!(v_gaps.contains(&MissingArtifactGap::VengeanceGraveyardCast));
        assert!(!v_gaps.contains(&MissingArtifactGap::AdventureExileCastLoop));
    }

    #[test]
    fn transform_allows_all_colors_cda_and_compound_land_and_flags_transformed_entry() {
        let saga_front = FaceIR {
            face_id: "The Kami War".to_string(),
            name: "The Kami War".to_string(),
            type_line: "Enchantment — Saga".to_string(),
            mana_cost: Some("{1}{W}{U}{B}{R}{G}".to_string()),
            colors: vec!["B".to_string(), "G".to_string(), "R".to_string(), "U".to_string(), "W".to_string()],
            ..FaceIR::default()
        };
        let all_colors_back = FaceIR {
            face_id: "O-Kagachi Made Manifest".to_string(),
            name: "O-Kagachi Made Manifest".to_string(),
            type_line: "Enchantment Creature — Dragon Spirit".to_string(),
            colors: vec!["B".to_string(), "G".to_string(), "R".to_string(), "U".to_string(), "W".to_string()],
            power: Some("6".to_string()),
            toughness: Some("6".to_string()),
            oracle_text: "O-Kagachi Made Manifest is all colors.\nFlying, trample".to_string(),
            ..FaceIR::default()
        };
        let record = two_face_record(
            "transform",
            saga_front.clone(),
            all_colors_back.clone(),
            vec!["B", "G", "R", "U", "W"],
            vec!["Transform"],
        );
        let program = CardProgram {
            oracle_id: ORACLE_ID.to_string(),
            faces: vec![empty_program_face(&all_colors_back), empty_program_face(&saga_front)],
            abilities: vec![AbilityIR {
                key: format!("{ORACLE_ID}:ab1"),
                ability_id: "ab1".to_string(),
                face_id: Some("O-Kagachi Made Manifest".to_string()),
                effects: vec![json!({
                    "op": "reanimate",
                    "card": "$context.card",
                    "controller": "$context.owner",
                    "tapped": true,
                    "transformed_entry": true
                })],
                ..AbilityIR::default()
            }],
            ..CardProgram::default()
        };
        let (header, _) = extract_two_face_header(&LoweringContext::new(&record, &program, 6)).unwrap();
        assert_eq!(header.secondary.colors.len(), 5);
        let gaps = audit_two_face_artifact_gaps(&header, &program);
        assert!(gaps.contains(&MissingArtifactGap::ReanimateTransformedEntry));
        assert!(gaps.contains(&MissingArtifactGap::SagaPerFaceChapters));

        // Without the CDA sentence, colors without color_indicator still fail closed.
        let mut bad_back = all_colors_back;
        bad_back.oracle_text = "Flying, trample".to_string();
        let bad_rec = two_face_record(
            "transform",
            saga_front.clone(),
            bad_back.clone(),
            vec!["B", "G", "R", "U", "W"],
            vec!["Transform"],
        );
        let bad_prog = CardProgram {
            oracle_id: ORACLE_ID.to_string(),
            faces: vec![empty_program_face(&bad_back), empty_program_face(&saga_front)],
            abilities: vec![ability("O-Kagachi Made Manifest", "ab1", "continuous")],
            ..CardProgram::default()
        };
        assert!(
            extract_two_face_header(&LoweringContext::new(&bad_rec, &bad_prog, 6))
                .unwrap_err()
                .message
                .contains("without a color_indicator")
        );

        // Compound Artifact Land on transform secondary face is admitted under schema-v6.
        let art_front = FaceIR {
            face_id: "Thousand Moons Smithy".to_string(),
            name: "Thousand Moons Smithy".to_string(),
            type_line: "Legendary Artifact".to_string(),
            mana_cost: Some("{2}{W}{W}".to_string()),
            colors: vec!["W".to_string()],
            ..FaceIR::default()
        };
        let land_back = FaceIR {
            face_id: "Barracks of the Thousand".to_string(),
            name: "Barracks of the Thousand".to_string(),
            type_line: "Legendary Artifact Land".to_string(),
            produced_mana: vec!["W".to_string()],
            oracle_text: "{T}: Add {W}.".to_string(),
            ..FaceIR::default()
        };
        let l_rec = two_face_record("transform", art_front.clone(), land_back.clone(), vec!["W"], vec!["Transform"]);
        let l_prog = CardProgram {
            oracle_id: ORACLE_ID.to_string(),
            faces: vec![empty_program_face(&land_back), empty_program_face(&art_front)],
            abilities: vec![ability("Barracks of the Thousand", "ab1", "activate")],
            ..CardProgram::default()
        };
        let (l_header, _) = extract_two_face_header(&LoweringContext::new(&l_rec, &l_prog, 6)).unwrap();
        assert!(l_header.secondary.is_land);
        assert!(l_header.secondary.card_types.contains(&CardType::Artifact));
    }

    #[test]
    fn scans_corpus_wave7_adventure_transform_and_mdfc_nested_gaps() {
        let front = FaceIR {
            face_id: "Front".to_string(),
            name: "Front".to_string(),
            type_line: "Creature — Human".to_string(),
            mana_cost: Some("{1}{B}".to_string()),
            colors: vec!["B".to_string()],
            power: Some("2".to_string()),
            toughness: Some("2".to_string()),
            ..FaceIR::default()
        };
        let back = FaceIR {
            face_id: "Back".to_string(),
            name: "Back".to_string(),
            type_line: "Sorcery — Adventure".to_string(),
            mana_cost: Some("{1}{B}".to_string()),
            colors: vec!["B".to_string()],
            oracle_text: "Draw a card.".to_string(),
            ..FaceIR::default()
        };
        let record = two_face_record("adventure", front.clone(), back.clone(), vec!["B"], vec![]);
        let program = CardProgram {
            oracle_id: ORACLE_ID.to_string(),
            faces: vec![empty_program_face(&front), empty_program_face(&back)],
            abilities: vec![AbilityIR {
                key: format!("{ORACLE_ID}:ab1"),
                ability_id: "ab1".to_string(),
                face_id: Some("Back".to_string()),
                handlers: vec![
                    json!({"handler_id": "casting.alternative-cost.fixed-battlefield-grant.v1"}),
                    json!({"handler_id": "rule.transform.opponent-designation.v1"}),
                    json!({"handler_id": "replacement.zone.entry.linked-loyalty-emblem.v1"}),
                ],
                effects: vec![
                    json!({"then": {"op": "grant_graveyard_adventure_permission"}}),
                    json!({"branches": [{"else": [{"op": "exile_for_linked_loyalty_emblem"}]}]}),
                    json!({"steps": [{"op": "transform", "expected_transform_count": "$source.transform_count"}]}),
                ],
                ..AbilityIR::default()
            }],
            ..CardProgram::default()
        };

        let (header, _) =
            extract_two_face_header(&LoweringContext::new(&record, &program, 6)).unwrap();
        let gaps = audit_two_face_artifact_gaps(&header, &program);
        for expected in [
            MissingArtifactGap::GraveyardAdventurePermission,
            MissingArtifactGap::AdventureBattlefieldGrant,
            MissingArtifactGap::TransformOpponentDesignation,
            MissingArtifactGap::LinkedLoyaltyEmblem,
        ] {
            assert!(gaps.contains(&expected), "missing expected gap {expected:?}");
        }
        // Adjacent reject: "$source.transform_count" must not trip TransformExpectedCountVariant.
        assert!(!gaps.contains(&MissingArtifactGap::TransformExpectedCountVariant));

        // Adjacent reject: unrelated ops/handlers must not trigger the new gaps.
        let clean_program = CardProgram {
            oracle_id: ORACLE_ID.to_string(),
            faces: vec![empty_program_face(&front), empty_program_face(&back)],
            abilities: vec![AbilityIR {
                key: format!("{ORACLE_ID}:ab1"),
                ability_id: "ab1".to_string(),
                face_id: Some("Back".to_string()),
                handlers: vec![json!({"handler_id": "unrelated.handler.v1"})],
                effects: vec![json!({"then": [{"op": "draw_cards", "count": 1}]})],
                ..AbilityIR::default()
            }],
            ..CardProgram::default()
        };
        let clean_gaps = audit_two_face_artifact_gaps(&header, &clean_program);
        for forbidden in [
            MissingArtifactGap::GraveyardAdventurePermission,
            MissingArtifactGap::AdventureBattlefieldGrant,
            MissingArtifactGap::TransformOpponentDesignation,
            MissingArtifactGap::LinkedLoyaltyEmblem,
            MissingArtifactGap::TransformExpectedCountVariant,
        ] {
            assert!(
                !clean_gaps.contains(&forbidden),
                "unexpected gap {forbidden:?}"
            );
        }
    }
}
