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

pub(crate) mod meld;
pub(crate) mod transform;
pub(crate) mod transform_copy_clone_phase;

use super::context::{LoweringContext, LoweringError, LoweringResult, mana_color_from_symbol};
use super::costs;
use super::input::{AbilityIR, CardProgram, CardRecord, FaceIR, parse_type_line};
use _np_rules_native::game::artifacts::entry::EntryRule;
use _np_rules_native::game::artifacts::instruction_path::visit_instruction_paths;
use _np_rules_native::game::artifacts::{
    AbilityDefinition, AbilityKind, CardType, EffectiveStat, ManaColor, ManaCost, Operation,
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
    /// Historical gap: `CardLayout`, `CardFaceDefinition`, and `CardDefinition::{layout, secondary_face}`
    /// now exist in `artifacts.rs`; two-face admission still remains gated until full lowering/runtime parity.
    CardDefinitionSecondaryFace,
    /// Partially closed: `CardFaceDefinition` now has `loyalty` / `defense`; `CardDefinition` primary face still lacks them.
    CardFaceLoyaltyDefense,
    /// `artifacts::validation` needs per-face validation with `transform`/`flip` `mana_cost: None`.
    ValidationSecondaryFace,
    /// Closed in `state::object_forms::validate_face_state` (allows non-transformed `Back` for `ModalDfc` and `Adventure`).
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
    /// Note: `w8_s01_keywords.rs` and `reconcile_ast_backed_layout_keywords` close `"transform"` only
    /// when `Operation::Transform { .. }` is lowered (corpus CL: 424 total, 213 clean; 185 `transform`, 26 `normal`, 2 `modal_dfc`).
    KeywordTransform,
    /// Partially closed: `AbilityKind::{Daybound, Nightbound}` exist in `artifacts/program.rs`, are validated in
    /// `artifacts/validation.rs`, and lowered in `continuous/static_effects.rs` (corpus CL: 35/35 total, 25/25 clean,
    /// identical set). `artifacts::Keyword` still lacks `Daybound`/`Nightbound` and runtime turn-based sync wiring.
    KeywordDayboundNightbound,
    /// Partially closed: `CastPermission::Disturb` exists in `artifacts/cast_permissions.rs`. Lowering of
    /// `casting.cost.disturb.fixed-mana.v1` + `replacement.zone.self-graveyard-exile.v1` (21 clean CL) remains open.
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
            Self::OperationFlip => {
                "add Operation::Flip (source self-flip) in artifacts/instruction.rs"
            }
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
            Self::KeywordCraft => {
                "wait on upstream Craft compilation and add Craft artifact support"
            }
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

fn validate_face_slice(
    layout: TwoFaceLayout,
    faces: &[FaceIR],
    source: &str,
) -> LoweringResult<()> {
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

fn parse_non_negative_counter(
    raw: Option<&str>,
    axis: &str,
    allowed: bool,
) -> LoweringResult<Option<u32>> {
    let Some(text) = raw.map(str::trim).filter(|s| !s.is_empty()) else {
        return Ok(None);
    };
    if !allowed {
        return Err(LoweringError::native(format!(
            "{axis} value requires a schema-v6 {} card form",
            if axis == "loyalty" {
                "planeswalker"
            } else {
                "battle"
            }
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
    if let Some(face_layout) = printed
        .layout
        .as_deref()
        .map(str::trim)
        .filter(|s| !s.is_empty())
    {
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

    is_allowed_face_type_combination(
        &card_types,
        is_land,
        is_spell_form,
        basic,
        ctx.schema_version,
    )
    .map_err(|msg| {
        LoweringError::native(format!(
            "{msg} on {} face {:?}",
            role.as_str(),
            printed.face_id
        ))
    })?;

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
    let is_aura =
        card_types.contains(&CardType::Enchantment) && subtypes.iter().any(|s| s == "aura");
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

    let loyalty =
        parse_non_negative_counter(printed.loyalty.as_deref(), "loyalty", is_planeswalker)?;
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
            &format!(
                "{} face {:?} color_indicator",
                role.as_str(),
                printed.face_id
            ),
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
    let primary_face_keywords: BTreeSet<String> =
        primary.printed_keywords.iter().cloned().collect();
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
        let mut definitions = face_abilities.iter().filter_map(|ability| {
            let AbilityKind::StatDefinition { definition } = &ability.kind else { return None };
            (definition.characteristic == characteristic).then_some(definition)
        });
        if definitions.next().is_some_and(|definition| definition.offset == expected_offset)
            && definitions.next().is_none()
        {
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
    if face.is_creature || (face.is_vehicle && (face.power.is_some() || face.toughness.is_some())) {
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

fn ability_has_operation<F>(ability: &AbilityDefinition, predicate: &F) -> bool
where
    F: Fn(&Operation) -> bool,
{
    let mut found = false;
    for body in ability.all_instruction_bodies() {
        let _ = visit_instruction_paths(body, |_, op| {
            if predicate(op) {
                found = true;
            }
        });
        if found {
            return true;
        }
    }
    false
}

/// Reconcile AST-backed `transform`, `daybound`, `nightbound`, and `prepared`
/// keyword-closure tags from lowered abilities on both faces (schema-v6 gated).
///
/// Audited against `corpus_enriched_jsonl` (77 blocks, Commander-legal):
/// - `"transform"`: 424 CL total / 213 clean CL (`transform`: 185, `normal`: 26, `modal_dfc`: 2).
///   Closed only when `Operation::Transform { .. }` is lowered on either face.
/// - `"daybound"` / `"nightbound"`: 35 CL total each / 25 clean CL each (identical card set,
///   all `layout: "transform"`, all carry `capability_dependencies: ["card_form.day_night"]`).
///   Closed only when `AbilityKind::Daybound` / `AbilityKind::Nightbound` is lowered.
/// - `"prepared"`: 72 CL total / 52 clean CL (`prepare`: 51 [34 `prepared-entry`, 17 other],
///   `normal`: 1). Closed only when `EntryRule::EntersPrepared` or `Operation::PrepareSource`
///   is lowered.
///
/// Fail-closed: no-ops when `schema_version < 6` and never strips or fabricates tags.
pub fn reconcile_ast_backed_layout_keywords(
    schema_version: u16,
    expected_keywords: &BTreeSet<String>,
    primary_abilities: &[AbilityDefinition],
    secondary_abilities: &[AbilityDefinition],
    actual_keywords: &mut BTreeSet<String>,
) {
    if schema_version < 6 {
        return;
    }
    let all_abilities = || primary_abilities.iter().chain(secondary_abilities.iter());

    if expected_keywords.contains("transform")
        && all_abilities().any(|ability| {
            ability_has_operation(ability, &|op| matches!(op, Operation::Transform { .. }))
        })
    {
        actual_keywords.insert("transform".to_string());
    }
    if expected_keywords.contains("daybound")
        && all_abilities().any(|ability| matches!(ability.kind, AbilityKind::Daybound))
    {
        actual_keywords.insert("daybound".to_string());
    }
    if expected_keywords.contains("nightbound")
        && all_abilities().any(|ability| matches!(ability.kind, AbilityKind::Nightbound))
    {
        actual_keywords.insert("nightbound".to_string());
    }
    if expected_keywords.contains("prepared")
        && all_abilities().any(|ability| {
            matches!(
                ability.kind,
                AbilityKind::Entry {
                    rule: EntryRule::EntersPrepared
                }
            ) || ability_has_operation(ability, &|op| matches!(op, Operation::PrepareSource))
        })
    {
        actual_keywords.insert("prepared".to_string());
    }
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

/// Sub-family classification for `transform`, `modal_dfc`, and `flip` cards.
///
/// Used to stage engine enablement cleanly from ordinary two-face cards up to
/// mechanic-specific sub-families (`daybound`, `disturb`, `craft`, `saga`, `siege`).
#[derive(Clone, Copy, Debug, Eq, Ord, PartialEq, PartialOrd)]
pub enum TwoFaceSubfamily {
    // `transform` (384 CL; 184 clean)
    PlainTransform,
    DayboundNightbound,
    Disturb,
    Craft,
    MoreThanMeetsTheEye,
    SagaFront,
    BattleSiegeFront,
    PlaneswalkerFront,
    // `modal_dfc` (98 CL; 70 clean)
    ModalSpellLand,
    ModalPermLand,
    ModalLandLand,
    ModalPermPerm,
    ModalPermSpell,
    ModalSpellSpell,
    // `flip` (19 CL; 5 clean)
    FlipCreatureToCreature,
    FlipCreatureToEnchantment,
    FlipOther,
    // `adventure` (151 CL; 129 clean)
    AdventureSpell,
    OmenSpell,
    VengeanceSpell,
}

impl TwoFaceSubfamily {
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::PlainTransform => "plain_transform",
            Self::DayboundNightbound => "daybound_nightbound",
            Self::Disturb => "disturb",
            Self::Craft => "craft",
            Self::MoreThanMeetsTheEye => "more_than_meets_the_eye",
            Self::SagaFront => "saga_front",
            Self::BattleSiegeFront => "battle_siege_front",
            Self::PlaneswalkerFront => "planeswalker_front",
            Self::ModalSpellLand => "modal_spell_land",
            Self::ModalPermLand => "modal_perm_land",
            Self::ModalLandLand => "modal_land_land",
            Self::ModalPermPerm => "modal_perm_perm",
            Self::ModalPermSpell => "modal_perm_spell",
            Self::ModalSpellSpell => "modal_spell_spell",
            Self::FlipCreatureToCreature => "flip_creature_to_creature",
            Self::FlipCreatureToEnchantment => "flip_creature_to_enchantment",
            Self::FlipOther => "flip_other",
            Self::AdventureSpell => "adventure_spell",
            Self::OmenSpell => "omen_spell",
            Self::VengeanceSpell => "vengeance_spell",
        }
    }
}

/// Strict secondary-face ability & characteristic readiness snapshot for one two-face card.
///
/// Does NOT lower or fake-admit any card: reports exact face residual counts,
/// secondary-face characteristic flags, and missing engine gaps.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct TwoFaceReadinessReport {
    pub layout: TwoFaceLayout,
    pub subfamily: TwoFaceSubfamily,
    pub primary_face_id: String,
    pub secondary_face_id: String,
    pub primary_ability_count: usize,
    pub secondary_ability_count: usize,
    pub primary_residual_count: usize,
    pub secondary_residual_count: usize,
    pub secondary_has_oracle_text: bool,
    pub secondary_mana_value_from_front: bool,
    pub secondary_has_color_indicator: bool,
    pub secondary_is_mdfc_entry_land: bool,
    pub secondary_has_pt: bool,
    pub secondary_has_loyalty: bool,
    pub secondary_has_defense: bool,
    pub both_faces_clean: bool,
    pub missing_gaps: Vec<MissingArtifactGap>,
}

/// Classify a validated two-face header into its Phase 6 implementation sub-family.
pub fn classify_two_face_subfamily(header: &ParsedTwoFaceHeader) -> TwoFaceSubfamily {
    let meta = &header.keyword_audit.layout_meta_tags;
    match header.layout {
        TwoFaceLayout::Transform => {
            if meta.contains("daybound") || meta.contains("nightbound") {
                TwoFaceSubfamily::DayboundNightbound
            } else if meta.contains("disturb") {
                TwoFaceSubfamily::Disturb
            } else if meta.contains("craft") {
                TwoFaceSubfamily::Craft
            } else if meta.contains("more than meets the eye") || meta.contains("convert") {
                TwoFaceSubfamily::MoreThanMeetsTheEye
            } else if header.primary.is_battle {
                TwoFaceSubfamily::BattleSiegeFront
            } else if header.primary.is_saga {
                TwoFaceSubfamily::SagaFront
            } else if header.primary.is_planeswalker {
                TwoFaceSubfamily::PlaneswalkerFront
            } else {
                TwoFaceSubfamily::PlainTransform
            }
        }
        TwoFaceLayout::ModalDfc => {
            match (
                header.primary.is_land,
                header.primary.is_spell_form,
                header.secondary.is_land,
                header.secondary.is_spell_form,
            ) {
                (true, _, true, _) => TwoFaceSubfamily::ModalLandLand,
                (_, true, true, _) => TwoFaceSubfamily::ModalSpellLand,
                (false, false, true, _) => TwoFaceSubfamily::ModalPermLand,
                (_, true, _, true) => TwoFaceSubfamily::ModalSpellSpell,
                (false, false, _, true) => TwoFaceSubfamily::ModalPermSpell,
                _ => TwoFaceSubfamily::ModalPermPerm,
            }
        }
        TwoFaceLayout::Flip => {
            if header.primary.is_creature && header.secondary.is_creature {
                TwoFaceSubfamily::FlipCreatureToCreature
            } else if header.primary.is_creature
                && header.secondary.card_types.contains(&CardType::Enchantment)
            {
                TwoFaceSubfamily::FlipCreatureToEnchantment
            } else {
                TwoFaceSubfamily::FlipOther
            }
        }
        TwoFaceLayout::Adventure => {
            if header.secondary.subtypes.iter().any(|s| s == "omen") {
                TwoFaceSubfamily::OmenSpell
            } else if header.secondary.subtypes.iter().any(|s| s == "vengeance") {
                TwoFaceSubfamily::VengeanceSpell
            } else {
                TwoFaceSubfamily::AdventureSpell
            }
        }
    }
}

/// True when a `modal_dfc` secondary face is a Land carrying the common
/// `replacement.zone.entry-state.v1` tapped / pay-3-life entry handler.
pub fn is_mdfc_entry_state_land(
    header: &ParsedTwoFaceHeader,
    secondary_abilities: &[&AbilityIR],
) -> bool {
    header.layout == TwoFaceLayout::ModalDfc
        && header.secondary.is_land
        && secondary_abilities.iter().any(|ability| {
            ability.handlers.iter().any(|handler| {
                handler.get("handler_id").and_then(Value::as_str)
                    == Some("replacement.zone.entry-state.v1")
            })
        })
}

/// Audit secondary-face ability/characteristic readiness for a validated two-face card
/// without attempting any speculative or fake lowering.
pub fn audit_two_face_readiness(
    header: &ParsedTwoFaceHeader,
    partitioned: &PartitionedAbilities<'_>,
    program: &CardProgram,
) -> TwoFaceReadinessReport {
    let primary_face_id = header.primary.face_id.clone();
    let secondary_face_id = header.secondary.face_id.clone();

    let mut primary_residual_count = 0usize;
    let mut secondary_residual_count = 0usize;
    for residual in &program.residuals {
        if let Some(fid) = residual.get("face_id").and_then(Value::as_str) {
            let trimmed = fid.trim();
            if trimmed == primary_face_id {
                primary_residual_count += 1;
            } else if trimmed == secondary_face_id {
                secondary_residual_count += 1;
            }
        }
    }

    let secondary_has_oracle_text = !header.secondary.oracle_text.trim().is_empty();
    let both_faces_clean = primary_residual_count == 0
        && secondary_residual_count == 0
        && (!secondary_has_oracle_text || !partitioned.secondary.is_empty());

    TwoFaceReadinessReport {
        layout: header.layout,
        subfamily: classify_two_face_subfamily(header),
        primary_face_id,
        secondary_face_id,
        primary_ability_count: partitioned.primary.len(),
        secondary_ability_count: partitioned.secondary.len(),
        primary_residual_count,
        secondary_residual_count,
        secondary_has_oracle_text,
        secondary_mana_value_from_front: header.layout.uses_front_mana_value_on_back(),
        secondary_has_color_indicator: header.secondary.color_indicator.is_some(),
        secondary_is_mdfc_entry_land: is_mdfc_entry_state_land(header, &partitioned.secondary),
        secondary_has_pt: header.secondary.power.is_some() || header.secondary.toughness.is_some(),
        secondary_has_loyalty: header.secondary.loyalty.is_some(),
        secondary_has_defense: header.secondary.defense.is_some(),
        both_faces_clean,
        missing_gaps: audit_two_face_artifact_gaps(header, program),
    }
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

/// Phase 6 additional layouts classified for read-only readiness tracking
/// (counts reflect Phase 2 Commander-legal cards with 0 residuals on all faces).
#[derive(Clone, Copy, Debug, Eq, Ord, PartialEq, PartialOrd)]
pub enum ExtraLayoutKind {
    /// `adventure`: 129 / 151 CL clean.
    Adventure,
    /// `split`: 87 / 123 CL clean.
    Split,
    /// `prepare`: 51 / 67 CL clean.
    Prepare,
    /// `mutate`: 24 / 34 CL clean.
    Mutate,
    /// `class`: 22 / 34 CL clean.
    Class,
    /// `prototype`: 17 / 19 CL clean.
    Prototype,
}

impl ExtraLayoutKind {
    pub fn parse(raw: &str) -> Option<Self> {
        match raw.trim() {
            "adventure" => Some(Self::Adventure),
            "split" => Some(Self::Split),
            "prepare" => Some(Self::Prepare),
            "mutate" => Some(Self::Mutate),
            "class" => Some(Self::Class),
            "prototype" => Some(Self::Prototype),
            _ => None,
        }
    }

    pub const fn as_str(self) -> &'static str {
        match self {
            Self::Adventure => "adventure",
            Self::Split => "split",
            Self::Prepare => "prepare",
            Self::Mutate => "mutate",
            Self::Class => "class",
            Self::Prototype => "prototype",
        }
    }

    pub const fn is_two_face(self) -> bool {
        matches!(self, Self::Adventure | Self::Split | Self::Prepare)
    }

    /// True for layouts whose corpus cards use name-based `face_id`s rather than `"front"` / `"left"`.
    pub const fn uses_named_primary_face(self) -> bool {
        matches!(self, Self::Split | Self::Prepare)
    }

    /// Phase 2 CL clean-card target (0 residuals across all faces).
    pub const fn clean_cl_target(self) -> usize {
        match self {
            Self::Adventure => 129,
            Self::Split => 87,
            Self::Prepare => 51,
            Self::Mutate => 24,
            Self::Class => 22,
            Self::Prototype => 17,
        }
    }
}

/// Sub-family classification across `adventure`, `split`, `prepare`, `mutate`, `class`, and `prototype`.
#[derive(Clone, Copy, Debug, Eq, Ord, PartialEq, PartialOrd)]
pub enum ExtraLayoutSubfamily {
    AdventureSpell,
    OmenSpell,
    VengeanceSpell,
    SplitPlain,
    SplitAftermath,
    SplitFuse,
    SplitRoom,
    PrepareCreatureSorcery,
    PrepareCreatureInstant,
    PrepareOther,
    MutateStandard,
    MutateHybridMana,
    ClassStandard,
    PrototypeStandard,
}

impl ExtraLayoutSubfamily {
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::AdventureSpell => "adventure_spell",
            Self::OmenSpell => "omen_spell",
            Self::VengeanceSpell => "vengeance_spell",
            Self::SplitPlain => "split_plain",
            Self::SplitAftermath => "split_aftermath",
            Self::SplitFuse => "split_fuse",
            Self::SplitRoom => "split_room",
            Self::PrepareCreatureSorcery => "prepare_creature_sorcery",
            Self::PrepareCreatureInstant => "prepare_creature_instant",
            Self::PrepareOther => "prepare_other",
            Self::MutateStandard => "mutate_standard",
            Self::MutateHybridMana => "mutate_hybrid_mana",
            Self::ClassStandard => "class_standard",
            Self::PrototypeStandard => "prototype_standard",
        }
    }
}

/// Pure read-only readiness snapshot for `adventure`, `split`, `prepare`, `mutate`, `class`, and `prototype`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct ExtraLayoutReadinessReport {
    pub layout: ExtraLayoutKind,
    pub subfamily: ExtraLayoutSubfamily,
    pub is_two_face: bool,
    pub uses_named_primary_face: bool,
    pub face_count: usize,
    pub primary_residual_count: usize,
    pub secondary_residual_count: usize,
    pub total_residual_count: usize,
    pub secondary_ability_count: usize,
    pub secondary_has_oracle_text: bool,
    pub has_hybrid_mana_cost: bool,
    pub both_faces_clean: bool,
}

fn has_two_color_hybrid_symbol(raw: Option<&str>) -> bool {
    const HYBRIDS: [&str; 10] = [
        "{W/U}", "{W/B}", "{U/B}", "{U/R}", "{B/R}", "{B/G}", "{R/G}", "{R/W}", "{G/W}", "{G/U}",
    ];
    let Some(cost) = raw else {
        return false;
    };
    HYBRIDS.iter().any(|sym| cost.contains(sym))
}

fn program_has_handler(program: &CardProgram, handler_id: &str) -> bool {
    program.abilities.iter().any(|ability| {
        ability
            .handlers
            .iter()
            .any(|handler| handler.get("handler_id").and_then(Value::as_str) == Some(handler_id))
    })
}

fn face_has_subtype_ci(face: &FaceIR, target: &str) -> bool {
    let (_, _, subtypes) = parse_type_line(&face.type_line);
    subtypes.iter().any(|s| s.eq_ignore_ascii_case(target))
}

fn face_has_type_ci(face: &FaceIR, target: &str) -> bool {
    let (_, types, _) = parse_type_line(&face.type_line);
    types.iter().any(|t| t.eq_ignore_ascii_case(target))
}

/// Classify a card record/program into an `ExtraLayoutSubfamily` without mutating or lowering.
pub fn classify_extra_layout_subfamily(
    record: &CardRecord,
    program: &CardProgram,
) -> Option<ExtraLayoutSubfamily> {
    let layout = ExtraLayoutKind::parse(&record.layout)?;
    let primary = record.faces.first();
    let secondary = record.faces.get(1);
    Some(match layout {
        ExtraLayoutKind::Adventure => {
            if secondary.is_some_and(|f| face_has_subtype_ci(f, "omen")) {
                ExtraLayoutSubfamily::OmenSpell
            } else if secondary.is_some_and(|f| face_has_subtype_ci(f, "vengeance")) {
                ExtraLayoutSubfamily::VengeanceSpell
            } else {
                ExtraLayoutSubfamily::AdventureSpell
            }
        }
        ExtraLayoutKind::Split => {
            if primary.is_some_and(|f| face_has_subtype_ci(f, "room"))
                || secondary.is_some_and(|f| face_has_subtype_ci(f, "room"))
            {
                ExtraLayoutSubfamily::SplitRoom
            } else if program_has_handler(program, "ability.static.fuse.v1") {
                ExtraLayoutSubfamily::SplitFuse
            } else if program_has_handler(program, "casting.lifecycle.fixed-public.v1") {
                ExtraLayoutSubfamily::SplitAftermath
            } else {
                ExtraLayoutSubfamily::SplitPlain
            }
        }
        ExtraLayoutKind::Prepare => {
            let prim_creature = primary.is_some_and(|f| face_has_type_ci(f, "creature"));
            if prim_creature && secondary.is_some_and(|f| face_has_type_ci(f, "sorcery")) {
                ExtraLayoutSubfamily::PrepareCreatureSorcery
            } else if prim_creature && secondary.is_some_and(|f| face_has_type_ci(f, "instant")) {
                ExtraLayoutSubfamily::PrepareCreatureInstant
            } else {
                ExtraLayoutSubfamily::PrepareOther
            }
        }
        ExtraLayoutKind::Mutate => {
            let hybrid = has_two_color_hybrid_symbol(record.mana_cost.as_deref())
                || program.abilities.iter().any(|ability| {
                    ability.handlers.iter().any(|handler| {
                        let raw = handler
                            .get("mana_cost")
                            .or_else(|| handler.get("cost"))
                            .and_then(Value::as_str);
                        has_two_color_hybrid_symbol(raw)
                    })
                });
            if hybrid {
                ExtraLayoutSubfamily::MutateHybridMana
            } else {
                ExtraLayoutSubfamily::MutateStandard
            }
        }
        ExtraLayoutKind::Class => ExtraLayoutSubfamily::ClassStandard,
        ExtraLayoutKind::Prototype => ExtraLayoutSubfamily::PrototypeStandard,
    })
}

/// Produce a pure read-only readiness snapshot for `adventure`, `split`, `prepare`,
/// `mutate`, `class`, or `prototype` cards. Returns `None` for other layouts.
pub fn audit_extra_layout_readiness(
    record: &CardRecord,
    program: &CardProgram,
) -> Option<ExtraLayoutReadinessReport> {
    let layout = ExtraLayoutKind::parse(&record.layout)?;
    let subfamily = classify_extra_layout_subfamily(record, program)?;
    let is_two_face = layout.is_two_face();
    let total_residual_count = program.residuals.len();

    let (
        primary_residual_count,
        secondary_residual_count,
        secondary_ability_count,
        secondary_has_oracle_text,
    ) = if is_two_face {
        let primary_id = record
            .faces
            .first()
            .map(|f| f.face_id.trim())
            .unwrap_or("");
        let secondary_id = record.faces.get(1).map(|f| f.face_id.trim()).unwrap_or("");
        let mut p_res = 0usize;
        let mut s_res = 0usize;
        for residual in &program.residuals {
            if let Some(fid) = residual.get("face_id").and_then(Value::as_str) {
                let trimmed = fid.trim();
                if !primary_id.is_empty() && trimmed == primary_id {
                    p_res += 1;
                } else if !secondary_id.is_empty() && trimmed == secondary_id {
                    s_res += 1;
                }
            }
        }
        let sec_ab = if secondary_id.is_empty() {
            0
        } else {
            program
                .abilities
                .iter()
                .filter(|ab| ab.resolved_face_id() == Some(secondary_id))
                .count()
        };
        let sec_text = record
            .faces
            .get(1)
            .map(|f| !f.oracle_text.trim().is_empty())
            .unwrap_or(false)
            || (!secondary_id.is_empty()
                && program
                    .faces
                    .iter()
                    .find(|f| f.face_id.trim() == secondary_id)
                    .is_some_and(|f| !f.oracle_text.trim().is_empty()));
        (p_res, s_res, sec_ab, sec_text)
    } else {
        (total_residual_count, 0, 0, false)
    };

    let has_hybrid_mana_cost = has_two_color_hybrid_symbol(record.mana_cost.as_deref())
        || record
            .faces
            .iter()
            .any(|f| has_two_color_hybrid_symbol(f.mana_cost.as_deref()))
        || subfamily == ExtraLayoutSubfamily::MutateHybridMana;

    let both_faces_clean = if is_two_face {
        record.faces.len() == 2
            && total_residual_count == 0
            && (!secondary_has_oracle_text || secondary_ability_count > 0)
    } else {
        total_residual_count == 0
    };

    Some(ExtraLayoutReadinessReport {
        layout,
        subfamily,
        is_two_face,
        uses_named_primary_face: layout.uses_named_primary_face(),
        face_count: record.faces.len(),
        primary_residual_count,
        secondary_residual_count,
        total_residual_count,
        secondary_ability_count,
        secondary_has_oracle_text,
        has_hybrid_mana_cost,
        both_faces_clean,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use _np_rules_native::game::artifacts::object_predicate::ObjectPredicate;
    use _np_rules_native::game::artifacts::quantity::{
        DefinedStat, QueryDomain, QueryQuantity, QueryReduction,
    };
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
        assert!(
            err.message
                .contains("artifacts.keyword.daybound_nightbound")
        );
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
        let record = two_face_record(
            "modal_dfc",
            land_a.clone(),
            land_b.clone(),
            vec!["U", "B"],
            vec![],
        );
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
            faces: vec![
                empty_program_face(&spell_front),
                empty_program_face(&art_back_missing_cost),
            ],
            ..CardProgram::default()
        };
        let err =
            extract_two_face_header(&LoweringContext::new(&bad_record, &bad_prog, 6)).unwrap_err();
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
        let record = two_face_record(
            "adventure",
            land_front.clone(),
            adv_back.clone(),
            vec!["G"],
            vec![],
        );
        let program = CardProgram {
            oracle_id: ORACLE_ID.to_string(),
            faces: vec![
                empty_program_face(&adv_back),
                empty_program_face(&land_front),
            ],
            abilities: vec![
                ability("Zanarkand", "ab1", "activate"),
                ability("Lasting Fayth", "ab2", "resolve"),
            ],
            ..CardProgram::default()
        };
        let (header, _) =
            extract_two_face_header(&LoweringContext::new(&record, &program, 6)).unwrap();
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
        let bad_record = two_face_record(
            "adventure",
            land_front.clone(),
            bad_back.clone(),
            vec!["G"],
            vec![],
        );
        let bad_prog = CardProgram {
            oracle_id: ORACLE_ID.to_string(),
            faces: vec![
                empty_program_face(&land_front),
                empty_program_face(&bad_back),
            ],
            abilities: vec![ability("Lasting Fayth", "ab2", "resolve")],
            ..CardProgram::default()
        };
        let err =
            extract_two_face_header(&LoweringContext::new(&bad_record, &bad_prog, 6)).unwrap_err();
        assert!(err.message.contains("subtype \"adventure\""));

        // Adventure back without mana cost fails closed.
        let mut no_cost_back = adv_back;
        no_cost_back.mana_cost = None;
        let bad_record2 = two_face_record(
            "adventure",
            land_front.clone(),
            no_cost_back.clone(),
            vec!["G"],
            vec![],
        );
        let bad_prog2 = CardProgram {
            oracle_id: ORACLE_ID.to_string(),
            faces: vec![
                empty_program_face(&land_front),
                empty_program_face(&no_cost_back),
            ],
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
        let (header, _) =
            extract_two_face_header(&LoweringContext::new(&record, &program, 6)).unwrap();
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
        let err =
            extract_two_face_header(&LoweringContext::new(&record, &prog_empty, 6)).unwrap_err();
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
        let err_resid =
            extract_two_face_header(&LoweringContext::new(&record, &prog_resid, 6)).unwrap_err();
        assert!(err_resid.upstream);
        assert!(err_resid.message.contains("uncompiled residual"));

        // Schema < 6 rejected.
        let err_v5 =
            extract_two_face_header(&LoweringContext::new(&record, &prog_empty, 5)).unwrap_err();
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

        let (header, _) =
            extract_two_face_header(&LoweringContext::new(&record, &program, 6)).unwrap();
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
            assert!(
                gaps.contains(&expected),
                "missing expected gap {expected:?}"
            );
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
        let (header, _) =
            extract_two_face_header(&LoweringContext::new(&ok_rec, &ok_prog, 6)).unwrap();

        let primary_kw: BTreeSet<String> = BTreeSet::new();
        let secondary_kw: BTreeSet<String> = ["flying".to_string()].into_iter().collect();
        let no_extra: BTreeSet<String> = BTreeSet::new();
        // Does NOT silently strip "transform".
        assert!(
            check_two_face_keyword_closure(&header, &primary_kw, &secondary_kw, &no_extra).is_err()
        );

        let with_transform: BTreeSet<String> = ["transform".to_string()].into_iter().collect();
        assert!(
            check_two_face_keyword_closure(&header, &primary_kw, &secondary_kw, &with_transform)
                .is_ok()
        );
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
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0; 6],
            }),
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
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: vec![],
        };
        assert_eq!(
            resolve_face_stats(&creature, std::slice::from_ref(&stat_def)).unwrap(),
            (None, Some(2))
        );
        let mut back = creature.clone();
        back.role = FaceRole::Secondary;
        back.face_id = "back".into();
        assert!(resolve_face_stats(&back, &[]).is_err());
        assert_eq!(resolve_face_stats(&back, std::slice::from_ref(&stat_def)).unwrap(), (None, Some(2)));
        assert!(resolve_face_stats(&back, &[stat_def.clone(), stat_def.clone()]).is_err());
        back.power = Some("1+*".into());
        assert!(resolve_face_stats(&back, &[stat_def]).is_err());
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
            oracle_text: "Draw a card. (Then shuffle this card into its owner's library.)"
                .to_string(),
            ..FaceIR::default()
        };
        let record = two_face_record(
            "adventure",
            dragon_front.clone(),
            omen_back.clone(),
            vec!["B"],
            vec![],
        );
        let program = CardProgram {
            oracle_id: ORACLE_ID.to_string(),
            faces: vec![
                empty_program_face(&omen_back),
                empty_program_face(&dragon_front),
            ],
            abilities: vec![ability("Dusk Sight", "ab1", "resolve")],
            ..CardProgram::default()
        };
        let (header, _) =
            extract_two_face_header(&LoweringContext::new(&record, &program, 6)).unwrap();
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
            faces: vec![
                empty_program_face(&vengeance_back),
                empty_program_face(&dragon_front),
            ],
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
            colors: vec![
                "B".to_string(),
                "G".to_string(),
                "R".to_string(),
                "U".to_string(),
                "W".to_string(),
            ],
            ..FaceIR::default()
        };
        let all_colors_back = FaceIR {
            face_id: "O-Kagachi Made Manifest".to_string(),
            name: "O-Kagachi Made Manifest".to_string(),
            type_line: "Enchantment Creature — Dragon Spirit".to_string(),
            colors: vec![
                "B".to_string(),
                "G".to_string(),
                "R".to_string(),
                "U".to_string(),
                "W".to_string(),
            ],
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
            faces: vec![
                empty_program_face(&all_colors_back),
                empty_program_face(&saga_front),
            ],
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
        let (header, _) =
            extract_two_face_header(&LoweringContext::new(&record, &program, 6)).unwrap();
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
            faces: vec![
                empty_program_face(&bad_back),
                empty_program_face(&saga_front),
            ],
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
        let l_rec = two_face_record(
            "transform",
            art_front.clone(),
            land_back.clone(),
            vec!["W"],
            vec!["Transform"],
        );
        let l_prog = CardProgram {
            oracle_id: ORACLE_ID.to_string(),
            faces: vec![
                empty_program_face(&land_back),
                empty_program_face(&art_front),
            ],
            abilities: vec![ability("Barracks of the Thousand", "ab1", "activate")],
            ..CardProgram::default()
        };
        let (l_header, _) =
            extract_two_face_header(&LoweringContext::new(&l_rec, &l_prog, 6)).unwrap();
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
            assert!(
                gaps.contains(&expected),
                "missing expected gap {expected:?}"
            );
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

    #[test]
    fn readiness_report_matches_priority_transform_targets() {
        // Bloodline Keeper // Lord of Lineage: plain_transform, both faces clean.
        let bk_front = FaceIR {
            face_id: "Bloodline Keeper".to_string(),
            name: "Bloodline Keeper".to_string(),
            type_line: "Creature — Vampire".to_string(),
            mana_cost: Some("{2}{B}{B}".to_string()),
            colors: vec!["B".to_string()],
            power: Some("3".to_string()),
            toughness: Some("3".to_string()),
            oracle_text: "Flying".to_string(),
            ..FaceIR::default()
        };
        let bk_back = FaceIR {
            face_id: "Lord of Lineage".to_string(),
            name: "Lord of Lineage".to_string(),
            type_line: "Creature — Vampire".to_string(),
            colors: vec!["B".to_string()],
            color_indicator: Some(vec!["B".to_string()]),
            power: Some("5".to_string()),
            toughness: Some("5".to_string()),
            oracle_text: "Flying\nOther Vampire creatures you control get +2/+2.".to_string(),
            ..FaceIR::default()
        };
        let bk_rec = two_face_record(
            "transform",
            bk_front.clone(),
            bk_back.clone(),
            vec!["B"],
            vec!["Flying", "Transform"],
        );
        let bk_prog = CardProgram {
            oracle_id: ORACLE_ID.to_string(),
            faces: vec![empty_program_face(&bk_back), empty_program_face(&bk_front)],
            abilities: vec![
                ability("Bloodline Keeper", "ab1", "activate"),
                ability("Lord of Lineage", "ab3", "activate"),
                ability("Lord of Lineage", "n1", "static"),
                ability("Lord of Lineage", "n2", "static"),
            ],
            ..CardProgram::default()
        };
        let (bk_header, bk_parts) =
            extract_two_face_header(&LoweringContext::new(&bk_rec, &bk_prog, 6)).unwrap();
        let bk_report = audit_two_face_readiness(&bk_header, &bk_parts, &bk_prog);
        assert_eq!(bk_report.subfamily, TwoFaceSubfamily::PlainTransform);
        assert_eq!(bk_report.secondary_ability_count, 3);
        assert!(bk_report.secondary_has_color_indicator);
        assert!(bk_report.secondary_mana_value_from_front);
        assert!(bk_report.secondary_has_pt);
        assert!(bk_report.both_faces_clean);

        // Tithing Blade // Consuming Sepulcher: craft, primary residual = 1, secondary clean.
        let tb_front = FaceIR {
            face_id: "Tithing Blade".to_string(),
            name: "Tithing Blade".to_string(),
            type_line: "Artifact".to_string(),
            mana_cost: Some("{1}{B}".to_string()),
            colors: vec!["B".to_string()],
            oracle_text: "Craft with creature {4}{B}".to_string(),
            ..FaceIR::default()
        };
        let tb_back = FaceIR {
            face_id: "Consuming Sepulcher".to_string(),
            name: "Consuming Sepulcher".to_string(),
            type_line: "Artifact".to_string(),
            colors: vec!["B".to_string()],
            color_indicator: Some(vec!["B".to_string()]),
            oracle_text: "At the beginning of your upkeep, each opponent loses 1 life and you gain 1 life.".to_string(),
            ..FaceIR::default()
        };
        let tb_rec = two_face_record(
            "transform",
            tb_front.clone(),
            tb_back.clone(),
            vec!["B"],
            vec!["Craft", "Transform"],
        );
        let tb_prog = CardProgram {
            oracle_id: ORACLE_ID.to_string(),
            faces: vec![empty_program_face(&tb_front), empty_program_face(&tb_back)],
            abilities: vec![
                ability("Tithing Blade", "ab1", "triggered"),
                ability("Consuming Sepulcher", "n1", "triggered"),
                ability("Consuming Sepulcher", "back-upkeep", "triggered"),
            ],
            residuals: vec![json!({"face_id": "Tithing Blade", "code": "craft_battlefield"})],
            ..CardProgram::default()
        };
        let (tb_header, tb_parts) =
            extract_two_face_header(&LoweringContext::new(&tb_rec, &tb_prog, 6)).unwrap();
        let tb_report = audit_two_face_readiness(&tb_header, &tb_parts, &tb_prog);
        assert_eq!(tb_report.subfamily, TwoFaceSubfamily::Craft);
        assert_eq!(tb_report.primary_residual_count, 1);
        assert_eq!(tb_report.secondary_residual_count, 0);
        assert_eq!(tb_report.secondary_ability_count, 2);
        assert!(!tb_report.both_faces_clean);
        assert!(
            tb_report
                .missing_gaps
                .contains(&MissingArtifactGap::KeywordCraft)
        );
    }

    #[test]
    fn readiness_report_classifies_modal_dfc_entry_land_and_flip_subfamilies() {
        // Modal DFC: creature // bolt-land with replacement.zone.entry-state.v1.
        let m_front = FaceIR {
            face_id: "Witch Enchanter".to_string(),
            name: "Witch Enchanter".to_string(),
            type_line: "Creature — Human Warlock".to_string(),
            mana_cost: Some("{3}{W}".to_string()),
            colors: vec!["W".to_string()],
            power: Some("2".to_string()),
            toughness: Some("2".to_string()),
            ..FaceIR::default()
        };
        let m_back = FaceIR {
            face_id: "Witch-Blessed Meadow".to_string(),
            name: "Witch-Blessed Meadow".to_string(),
            type_line: "Land".to_string(),
            oracle_text: "As this land enters, you may pay 3 life. If you don't, it enters tapped.\n{T}: Add {W}.".to_string(),
            ..FaceIR::default()
        };
        let m_rec = two_face_record("modal_dfc", m_front.clone(), m_back.clone(), vec!["W"], vec![]);
        let m_prog = CardProgram {
            oracle_id: ORACLE_ID.to_string(),
            faces: vec![empty_program_face(&m_back), empty_program_face(&m_front)],
            abilities: vec![
                ability("Witch-Blessed Meadow", "ab2", "activate"),
                AbilityIR {
                    key: format!("{ORACLE_ID}:n1"),
                    ability_id: "n1".to_string(),
                    face_id: Some("Witch-Blessed Meadow".to_string()),
                    event: "static".to_string(),
                    handlers: vec![json!({"handler_id": "replacement.zone.entry-state.v1"})],
                    ..AbilityIR::default()
                },
            ],
            ..CardProgram::default()
        };
        let (m_header, m_parts) =
            extract_two_face_header(&LoweringContext::new(&m_rec, &m_prog, 6)).unwrap();
        let m_report = audit_two_face_readiness(&m_header, &m_parts, &m_prog);
        assert_eq!(m_report.subfamily, TwoFaceSubfamily::ModalPermLand);
        assert!(m_report.secondary_is_mdfc_entry_land);
        assert!(!m_report.secondary_mana_value_from_front);
        assert!(m_report.both_faces_clean);

        // Flip: Faithful Squire // Kaiso, Memory of Loyalty (creature -> creature).
        let f_front = FaceIR {
            face_id: "Faithful Squire".to_string(),
            name: "Faithful Squire".to_string(),
            type_line: "Creature — Human Soldier".to_string(),
            mana_cost: Some("{1}{W}{W}".to_string()),
            colors: vec!["W".to_string()],
            power: Some("2".to_string()),
            toughness: Some("2".to_string()),
            ..FaceIR::default()
        };
        let f_back = FaceIR {
            face_id: "Kaiso, Memory of Loyalty".to_string(),
            name: "Kaiso, Memory of Loyalty".to_string(),
            type_line: "Legendary Creature — Spirit".to_string(),
            power: Some("3".to_string()),
            toughness: Some("4".to_string()),
            oracle_text: "Flying".to_string(),
            ..FaceIR::default()
        };
        let f_rec = two_face_record("flip", f_front.clone(), f_back.clone(), vec!["W"], vec![]);
        let f_prog = CardProgram {
            oracle_id: ORACLE_ID.to_string(),
            faces: vec![empty_program_face(&f_front), empty_program_face(&f_back)],
            abilities: vec![ability("Kaiso, Memory of Loyalty", "n1", "static")],
            ..CardProgram::default()
        };
        let (f_header, f_parts) =
            extract_two_face_header(&LoweringContext::new(&f_rec, &f_prog, 6)).unwrap();
        let f_report = audit_two_face_readiness(&f_header, &f_parts, &f_prog);
        assert_eq!(f_report.subfamily, TwoFaceSubfamily::FlipCreatureToCreature);
        assert!(f_report.secondary_mana_value_from_front);
        assert!(f_report.both_faces_clean);
    }

    #[test]
    fn extra_layout_readiness_classifies_six_layouts_and_rejects_normal() {
        let normal_rec = CardRecord {
            oracle_id: ORACLE_ID.to_string(),
            name: "Grizzly Bears".to_string(),
            layout: "normal".to_string(),
            ..CardRecord::default()
        };
        assert!(audit_extra_layout_readiness(&normal_rec, &CardProgram::default()).is_none());

        // adventure (Omen): clean both faces.
        let adv_front = FaceIR {
            face_id: "Feral Deathgorger".to_string(),
            name: "Feral Deathgorger".to_string(),
            type_line: "Creature — Dragon".to_string(),
            ..FaceIR::default()
        };
        let adv_back = FaceIR {
            face_id: "Dusk Sight".to_string(),
            name: "Dusk Sight".to_string(),
            type_line: "Sorcery — Omen".to_string(),
            oracle_text: "Draw a card.".to_string(),
            ..FaceIR::default()
        };
        let adv_rec = two_face_record("adventure", adv_front.clone(), adv_back.clone(), vec!["B"], vec![]);
        let adv_prog = CardProgram {
            oracle_id: ORACLE_ID.to_string(),
            faces: vec![empty_program_face(&adv_back), empty_program_face(&adv_front)],
            abilities: vec![ability("Dusk Sight", "ab1", "spell")],
            ..CardProgram::default()
        };
        let adv_report = audit_extra_layout_readiness(&adv_rec, &adv_prog).unwrap();
        assert_eq!(adv_report.layout, ExtraLayoutKind::Adventure);
        assert_eq!(adv_report.subfamily, ExtraLayoutSubfamily::OmenSpell);
        assert_eq!(adv_report.layout.clean_cl_target(), 129);
        assert!(adv_report.is_two_face && !adv_report.uses_named_primary_face);
        assert!(adv_report.both_faces_clean);

        // split (Room / Fuse / Aftermath / Plain).
        let room_a = FaceIR {
            face_id: "Mirror Room".to_string(),
            name: "Mirror Room".to_string(),
            type_line: "Enchantment — Room".to_string(),
            mana_cost: Some("{2}{U}".to_string()),
            oracle_text: "Copy a creature.".to_string(),
            ..FaceIR::default()
        };
        let room_b = FaceIR {
            face_id: "Fractured Realm".to_string(),
            name: "Fractured Realm".to_string(),
            type_line: "Enchantment — Room".to_string(),
            mana_cost: Some("{5}{U}{U}".to_string()),
            oracle_text: "Double triggers.".to_string(),
            ..FaceIR::default()
        };
        let room_rec = two_face_record("split", room_a.clone(), room_b.clone(), vec!["U"], vec![]);
        let room_prog = CardProgram {
            oracle_id: ORACLE_ID.to_string(),
            faces: vec![empty_program_face(&room_b), empty_program_face(&room_a)],
            abilities: vec![ability("Fractured Realm", "ab1", "static")],
            ..CardProgram::default()
        };
        let room_report = audit_extra_layout_readiness(&room_rec, &room_prog).unwrap();
        assert_eq!(room_report.subfamily, ExtraLayoutSubfamily::SplitRoom);
        assert_eq!(room_report.layout.clean_cl_target(), 87);
        assert!(room_report.uses_named_primary_face && room_report.both_faces_clean);

        let fuse_rec = two_face_record(
            "split",
            FaceIR {
                face_id: "Assure".to_string(),
                name: "Assure".to_string(),
                type_line: "Instant".to_string(),
                mana_cost: Some("{G/W}{G/W}".to_string()),
                ..FaceIR::default()
            },
            FaceIR {
                face_id: "Assemble".to_string(),
                name: "Assemble".to_string(),
                type_line: "Instant".to_string(),
                mana_cost: Some("{4}{G}{W}".to_string()),
                oracle_text: "Create tokens.".to_string(),
                ..FaceIR::default()
            },
            vec!["G", "W"],
            vec![],
        );
        let fuse_prog = CardProgram {
            oracle_id: ORACLE_ID.to_string(),
            abilities: vec![AbilityIR {
                key: format!("{ORACLE_ID}:ab1"),
                ability_id: "ab1".to_string(),
                face_id: Some("Assemble".to_string()),
                handlers: vec![json!({"handler_id": "ability.static.fuse.v1"})],
                ..AbilityIR::default()
            }],
            ..CardProgram::default()
        };
        let fuse_report = audit_extra_layout_readiness(&fuse_rec, &fuse_prog).unwrap();
        assert_eq!(fuse_report.subfamily, ExtraLayoutSubfamily::SplitFuse);
        assert!(fuse_report.has_hybrid_mana_cost);
        assert!(fuse_report.both_faces_clean);

        // prepare (creature / sorcery).
        let prep_rec = two_face_record(
            "prepare",
            FaceIR {
                face_id: "Hedge Mage".to_string(),
                name: "Hedge Mage".to_string(),
                type_line: "Creature — Human Wizard".to_string(),
                ..FaceIR::default()
            },
            FaceIR {
                face_id: "Spark Bolt".to_string(),
                name: "Spark Bolt".to_string(),
                type_line: "Sorcery".to_string(),
                oracle_text: "Deal 2 damage.".to_string(),
                ..FaceIR::default()
            },
            vec!["R"],
            vec![],
        );
        let prep_prog = CardProgram {
            oracle_id: ORACLE_ID.to_string(),
            abilities: vec![ability("Spark Bolt", "ab1", "spell")],
            ..CardProgram::default()
        };
        let prep_report = audit_extra_layout_readiness(&prep_rec, &prep_prog).unwrap();
        assert_eq!(prep_report.subfamily, ExtraLayoutSubfamily::PrepareCreatureSorcery);
        assert_eq!(prep_report.layout.clean_cl_target(), 51);
        assert!(prep_report.uses_named_primary_face && prep_report.both_faces_clean);

        // mutate (hybrid mana cost detected on handler).
        let mut_rec = CardRecord {
            oracle_id: ORACLE_ID.to_string(),
            name: "Snapdax".to_string(),
            layout: "mutate".to_string(),
            type_line: "Legendary Creature — Dinosaur Cat Nightmare".to_string(),
            mana_cost: Some("{1}{R}{W}{B}".to_string()),
            ..CardRecord::default()
        };
        let mut_prog = CardProgram {
            oracle_id: ORACLE_ID.to_string(),
            abilities: vec![AbilityIR {
                key: format!("{ORACLE_ID}:ab1"),
                ability_id: "ab1".to_string(),
                handlers: vec![json!({"handler_id": "ability.static.mutate.v1", "cost": "{2}{B/R}{W}{W}"})],
                ..AbilityIR::default()
            }],
            ..CardProgram::default()
        };
        let mut_report = audit_extra_layout_readiness(&mut_rec, &mut_prog).unwrap();
        assert_eq!(mut_report.subfamily, ExtraLayoutSubfamily::MutateHybridMana);
        assert_eq!(mut_report.layout.clean_cl_target(), 24);
        assert!(!mut_report.is_two_face && mut_report.has_hybrid_mana_cost && mut_report.both_faces_clean);

        // class (single-face with residual fails both_faces_clean).
        let class_rec = CardRecord {
            oracle_id: ORACLE_ID.to_string(),
            name: "Bard Class".to_string(),
            layout: "class".to_string(),
            type_line: "Enchantment — Class".to_string(),
            ..CardRecord::default()
        };
        let class_prog = CardProgram {
            oracle_id: ORACLE_ID.to_string(),
            residuals: vec![json!({"code": "level_effect"})],
            ..CardProgram::default()
        };
        let class_report = audit_extra_layout_readiness(&class_rec, &class_prog).unwrap();
        assert_eq!(class_report.subfamily, ExtraLayoutSubfamily::ClassStandard);
        assert_eq!(class_report.layout.clean_cl_target(), 22);
        assert!(!class_report.both_faces_clean && class_report.total_residual_count == 1);

        // prototype (clean single-face).
        let proto_rec = CardRecord {
            oracle_id: ORACLE_ID.to_string(),
            name: "Arcane Proxy".to_string(),
            layout: "prototype".to_string(),
            type_line: "Artifact Creature — Wizard".to_string(),
            ..CardRecord::default()
        };
        let proto_report =
            audit_extra_layout_readiness(&proto_rec, &CardProgram::default()).unwrap();
        assert_eq!(proto_report.subfamily, ExtraLayoutSubfamily::PrototypeStandard);
        assert_eq!(proto_report.layout.clean_cl_target(), 17);
        assert!(!proto_report.is_two_face && proto_report.both_faces_clean);
    }

    #[test]
    fn reconcile_ast_backed_layout_keywords_is_v6_gated_and_witness_backed() {
        let mk_ability = |id: &str, kind: AbilityKind, instructions: Vec<Operation>| {
            AbilityDefinition {
                id: format!("{ORACLE_ID}:{id}"),
                kind,
                targets: vec![],
                instructions,
                costs: None,
                modes: vec![],
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: vec![],
            }
        };

        let expected: BTreeSet<String> = ["transform", "daybound", "nightbound", "prepared"]
            .into_iter()
            .map(str::to_string)
            .collect();
        let primary = vec![
            mk_ability("db", AbilityKind::Daybound, vec![]),
            mk_ability(
                "prep",
                AbilityKind::Entry {
                    rule: EntryRule::EntersPrepared,
                },
                vec![],
            ),
        ];
        let secondary = vec![
            mk_ability("nb", AbilityKind::Nightbound, vec![]),
            mk_ability("tf", AbilityKind::Spell, vec![Operation::Transform { target: None }]),
        ];

        // Schema < 6 must not insert any layout keyword.
        let mut actual_v5 = BTreeSet::new();
        reconcile_ast_backed_layout_keywords(5, &expected, &primary, &secondary, &mut actual_v5);
        assert!(actual_v5.is_empty());

        // Schema v6 inserts only tags backed by both expected_keywords and lowered AST witnesses.
        let mut actual_v6 = BTreeSet::new();
        reconcile_ast_backed_layout_keywords(6, &expected, &primary, &secondary, &mut actual_v6);
        assert_eq!(actual_v6, expected);

        // Missing witnesses must stay absent (fail closed).
        let mut actual_empty = BTreeSet::new();
        reconcile_ast_backed_layout_keywords(6, &expected, &[], &[], &mut actual_empty);
        assert!(actual_empty.is_empty());

        // Operation::PrepareSource alone satisfies "prepared" without EntryRule::EntersPrepared.
        let prep_only_expected: BTreeSet<String> =
            ["prepared"].into_iter().map(str::to_string).collect();
        let prep_op = vec![mk_ability(
            "prep_op",
            AbilityKind::Spell,
            vec![Operation::PrepareSource],
        )];
        let mut actual_prep = BTreeSet::new();
        reconcile_ast_backed_layout_keywords(
            6,
            &prep_only_expected,
            &prep_op,
            &[],
            &mut actual_prep,
        );
        assert_eq!(actual_prep, prep_only_expected);
    }
}
