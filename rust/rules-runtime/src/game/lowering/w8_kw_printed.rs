//! W8_HOOKLIST:
//! // Wave 8E (`w8_kw_printed`) — additive zero-compile submodule covering the
//! // `unsupported compiled printed keyword "current_ability_fragment_required"`
//! // bucket mined from `np_project_v6_wave7_final/results.jsonl` and
//! // `corpus_enriched_jsonl`:
//! //   - 71 unique cards (68 commander-legal, 3 non-commander-legal)
//! //   - 79 findings, 100% `template_id = "printed-keyword-list-v1"`,
//! //     `event = "continuous"`, `active_zone = "battlefield"`
//! //   - Exact 2-family partition (59 + 20 = 79):
//! //       1. CR 721 Station keyword slices (59 findings, e.g. *Wedgelight Rammer*):
//! //            coverage: ["generated_oracle_ir", "activated_ability",
//! //                       "current_ability_fragment_required", <keywords...>,
//! //                       "cr-721-station-cards"]
//! //            capability_dependencies contains "continuous.characteristics.station_symbols"
//! //            parent sibling template: "station-symbol-scopes-v1"
//! //            parent handler: "continuous.characteristics.station-symbols.v1"
//! //       2. CR 711 Leveler band keyword slices (20 findings, e.g. *Student of Warfare*):
//! //            coverage: ["generated_oracle_ir", "activated_ability",
//! //                       "current_ability_fragment_required", <keywords...>,
//! //                       "cr-711-leveler-cards"]
//! //            capability_dependencies contains "continuous.characteristics.leveler_bands"
//! //            parent sibling template: "leveler-bands-v1"
//! //            parent handler: "continuous.characteristics.leveler-bands.v1"
//! //
//! // IMPORTANT SEMANTIC INVARIANT:
//! //   DO NOT simply skip `"current_ability_fragment_required"` in `lower_printed_keywords`!
//! //   That would (a) immediately fail on `"cr-721-station-cards"` / `"cr-711-leveler-cards"`,
//! //   and (b) illegally leak counter-gated Station/Leveler keywords onto the base permanent
//! //   as unconditional printed keywords (violating CR 721 and CR 711).
//! //
//! // 1. `lowering/mod.rs`:
//! //      `pub mod w8_kw_printed;` is already declared at `lowering/mod.rs:130`.
//! //    Hook at `lowering/mod.rs:1570` (right before calling `lower_printed_keywords`,
//! //    where `ctx.program.abilities` and `AbilityOutcome.qualified_tags` are in scope):
//! //      if let Some(spec) = w8_kw_printed::parse_scoped_printed_keyword_list(ability, ctx.schema_version)? {
//! //          let _link = w8_kw_printed::validate_parent_scope_binding(&spec, &ctx.program.abilities)?;
//! //          let mut outcome = AbilityOutcome::keyword_only(face_id, Vec::new(), Vec::new());
//! //          outcome.qualified_tags = spec.keyword_tags;
//! //          return Ok(outcome);
//! //      }
//! //
//! // 2. Adjacent unlocks outside this standalone submodule:
//! //      - CR 721 Station cards (59 findings):
//! //        `lowering/battles_vehicles.rs:701` already validates
//! //        `continuous.characteristics.station-symbols.v1` (`validate_station_symbols_handler`).
//! //        Card-level lowering also needs `"station"` activation cost admission and
//! //        continuous lowering for `station-symbol-scopes-v1`.
//! //      - CR 711 Leveler cards (20 findings):
//! //        `lowering/continuous.rs:5675` (`lower_leveler_bands`) already lowers
//! //        `leveler-bands-v1` under schema-v6. Wiring `w8_kw_printed` prevents its
//! //        child `printed-keyword-list-v1` slices from failing card lowering.

use std::collections::BTreeSet;

use serde_json::Value;

use crate::game::artifacts::Keyword;

use super::context::{LoweringError, LoweringResult, keyword_from_name};
use super::input::AbilityIR;

// ---------------------------------------------------------------------------
// Exact corpus constants
// ---------------------------------------------------------------------------

pub const TEMPLATE_PRINTED_KEYWORD_LIST: &str = "printed-keyword-list-v1";
pub const TEMPLATE_STATION_SYMBOL_SCOPES: &str = "station-symbol-scopes-v1";
pub const TEMPLATE_LEVELER_BANDS: &str = "leveler-bands-v1";

pub const HANDLER_STATION_SYMBOLS: &str = "continuous.characteristics.station-symbols.v1";
pub const HANDLER_LEVELER_BANDS: &str = "continuous.characteristics.leveler-bands.v1";

pub const COVERAGE_GENERATED_ORACLE_IR: &str = "generated_oracle_ir";
pub const COVERAGE_ACTIVATED_ABILITY: &str = "activated_ability";
pub const COVERAGE_CURRENT_FRAGMENT: &str = "current_ability_fragment_required";
pub const COVERAGE_STATION_CR: &str = "cr-721-station-cards";
pub const COVERAGE_LEVELER_CR: &str = "cr-711-leveler-cards";

pub const CAP_STATION_SYMBOLS: &str = "continuous.characteristics.station_symbols";
pub const CAP_LEVELER_BANDS: &str = "continuous.characteristics.leveler_bands";

const REQUIRED_METADATA_TAGS: &[&str] = &[
    COVERAGE_GENERATED_ORACLE_IR,
    COVERAGE_ACTIVATED_ABILITY,
    COVERAGE_CURRENT_FRAGMENT,
];

// ---------------------------------------------------------------------------
// Strict typed specs
// ---------------------------------------------------------------------------

/// Family of counter-gated `printed-keyword-list-v1` child ability.
#[derive(Clone, Copy, Debug, Eq, Hash, Ord, PartialEq, PartialOrd)]
pub enum ScopedKeywordKind {
    /// CR 721 Station symbol threshold keyword slice (`cr-721-station-cards`).
    StationCr721,
    /// CR 711 Leveler band keyword slice (`cr-711-leveler-cards`).
    LevelerCr711,
}

impl ScopedKeywordKind {
    pub const fn cr_coverage_tag(self) -> &'static str {
        match self {
            Self::StationCr721 => COVERAGE_STATION_CR,
            Self::LevelerCr711 => COVERAGE_LEVELER_CR,
        }
    }

    pub const fn capability(self) -> &'static str {
        match self {
            Self::StationCr721 => CAP_STATION_SYMBOLS,
            Self::LevelerCr711 => CAP_LEVELER_BANDS,
        }
    }

    pub const fn parent_template_id(self) -> &'static str {
        match self {
            Self::StationCr721 => TEMPLATE_STATION_SYMBOL_SCOPES,
            Self::LevelerCr711 => TEMPLATE_LEVELER_BANDS,
        }
    }

    pub const fn parent_handler_id(self) -> &'static str {
        match self {
            Self::StationCr721 => HANDLER_STATION_SYMBOLS,
            Self::LevelerCr711 => HANDLER_LEVELER_BANDS,
        }
    }

    const fn parent_entries_field(self) -> &'static str {
        match self {
            Self::StationCr721 => "symbols",
            Self::LevelerCr711 => "bands",
        }
    }

    pub const fn label(self) -> &'static str {
        match self {
            Self::StationCr721 => "CR 721 station scoped keyword list",
            Self::LevelerCr711 => "CR 711 leveler scoped keyword list",
        }
    }

    /// Both CR 721 Station and CR 711 Leveler band semantics are schema-v6 gated.
    pub const fn requires_v6(self) -> bool {
        true
    }
}

/// Strictly validated representation of a counter-gated `printed-keyword-list-v1`
/// child slice carrying `current_ability_fragment_required`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct ScopedPrintedKeywordList {
    pub kind: ScopedKeywordKind,
    pub semantic_key: String,
    pub face_id: Option<String>,
    pub keywords: Vec<Keyword>,
    pub keyword_tags: Vec<String>,
}

impl ScopedPrintedKeywordList {
    /// Counter-gated Station/Leveler keyword slices are never unconditional printed keywords.
    pub const fn is_unconditionally_printed(&self) -> bool {
        false
    }

    pub fn qualified_tags(&self) -> &[String] {
        &self.keyword_tags
    }
}

/// Output contract returned to `lowering/mod.rs::lower_printed_keywords`.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct LoweredScopedKeywordOutcome {
    /// Always empty for scoped slices so gated keywords never leak onto the base permanent.
    pub printed_keywords: Vec<Keyword>,
    /// Always empty for scoped slices.
    pub pseudo_keywords: Vec<String>,
    /// Normalized keyword tags owned by the sibling Station/Leveler parent scope.
    pub qualified_tags: Vec<String>,
    /// Parent template ID that must bind this slice's `semantic_key`.
    pub deferred_to_parent_template: &'static str,
}

/// Verified link between a child `printed-keyword-list-v1` slice and its owning
/// parent continuous scope (`station-symbol-scopes-v1` or `leveler-bands-v1`).
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct ScopedKeywordParentLink {
    pub kind: ScopedKeywordKind,
    pub parent_key: String,
    pub child_key: String,
}

// ---------------------------------------------------------------------------
// Detection & strict validation
// ---------------------------------------------------------------------------

/// Return `true` when `ability` is a `printed-keyword-list-v1` candidate carrying
/// either CR 721 Station or CR 711 Leveler scoping markers.
pub fn is_scoped_printed_keyword_candidate(ability: &AbilityIR) -> bool {
    if ability.template_id() != Some(TEMPLATE_PRINTED_KEYWORD_LIST) {
        return false;
    }
    ability.has_coverage(COVERAGE_STATION_CR)
        || ability.has_coverage(COVERAGE_LEVELER_CR)
        || ability.has_capability(CAP_STATION_SYMBOLS)
        || ability.has_capability(CAP_LEVELER_BANDS)
}

/// Validate the closed empty-shell envelope required for every scoped
/// `printed-keyword-list-v1` ability.
pub fn validate_scoped_printed_keyword_shell(ability: &AbilityIR) -> LoweringResult<()> {
    if ability.template_id() != Some(TEMPLATE_PRINTED_KEYWORD_LIST) {
        return Err(LoweringError::native(format!(
            "scoped printed keyword list requires template_id {TEMPLATE_PRINTED_KEYWORD_LIST:?}"
        )));
    }
    if ability.key.trim().is_empty() {
        return Err(LoweringError::native(
            "scoped printed keyword list requires a non-empty semantic key",
        ));
    }
    if ability.event != "continuous" {
        return Err(LoweringError::native(format!(
            "scoped printed keyword list requires event \"continuous\" (got {:?})",
            ability.event
        )));
    }
    if ability.active_zone != "battlefield" {
        return Err(LoweringError::native(format!(
            "scoped printed keyword list requires active_zone \"battlefield\" (got {:?})",
            ability.active_zone
        )));
    }
    if ability.destination.is_some()
        || !ability.effects.is_empty()
        || !ability.modes.is_empty()
        || !ability.handlers.is_empty()
        || ability.target_schema.is_some()
        || ability.cost_schema.is_some()
        || ability.event_condition.is_some()
        || ability.trigger_limit.is_some()
        || ability.capability_dependencies.is_empty()
    {
        return Err(LoweringError::native(
            "unsupported non-empty scoped printed keyword list shell",
        ));
    }
    Ok(())
}

/// Strictly parse and schema-v6-gate a counter-gated `printed-keyword-list-v1` ability.
///
/// Returns:
/// - `Ok(None)` when the ability carries no CR 721 / CR 711 markers (ordinary
///   unconditional printed keyword list — caller continues existing lowering path).
/// - `Ok(Some(spec))` when the ability is a valid schema-v6 scoped Station or Leveler
///   keyword slice.
/// - `Err(_)` on schema < 6, mixed Station/Leveler markers, missing metadata coverage,
///   missing CR-tag/capability parity, unknown coverage tags, duplicate keywords, or
///   empty keyword lists.
pub fn parse_scoped_printed_keyword_list(
    ability: &AbilityIR,
    schema_version: u16,
) -> LoweringResult<Option<ScopedPrintedKeywordList>> {
    if !is_scoped_printed_keyword_candidate(ability) {
        return Ok(None);
    }

    validate_scoped_printed_keyword_shell(ability)?;

    let has_station_tag = ability.has_coverage(COVERAGE_STATION_CR);
    let has_leveler_tag = ability.has_coverage(COVERAGE_LEVELER_CR);
    let has_station_cap = ability.has_capability(CAP_STATION_SYMBOLS);
    let has_leveler_cap = ability.has_capability(CAP_LEVELER_BANDS);

    let has_any_station = has_station_tag || has_station_cap;
    let has_any_leveler = has_leveler_tag || has_leveler_cap;

    if has_any_station && has_any_leveler {
        return Err(LoweringError::native(
            "scoped printed keyword list cannot mix CR 721 station and CR 711 leveler markers",
        ));
    }

    let kind = if has_any_station {
        if !(has_station_tag && has_station_cap) {
            return Err(LoweringError::native(
                "CR 721 station scoped keyword list requires both cr-721-station-cards coverage and continuous.characteristics.station_symbols capability",
            ));
        }
        ScopedKeywordKind::StationCr721
    } else {
        if !(has_leveler_tag && has_leveler_cap) {
            return Err(LoweringError::native(
                "CR 711 leveler scoped keyword list requires both cr-711-leveler-cards coverage and continuous.characteristics.leveler_bands capability",
            ));
        }
        ScopedKeywordKind::LevelerCr711
    };

    if kind.requires_v6() && schema_version < 6 {
        return Err(LoweringError::native(format!(
            "{} requires schema-v6 (got v{schema_version})",
            kind.label()
        )));
    }

    for required_tag in REQUIRED_METADATA_TAGS {
        if !ability.has_coverage(required_tag) {
            return Err(LoweringError::native(format!(
                "{} is missing required coverage tag {required_tag:?}",
                kind.label()
            )));
        }
    }

    let mut seen_metadata = BTreeSet::new();
    let mut seen_cr_tag = false;
    let mut keywords = Vec::new();
    let mut keyword_tags = Vec::new();

    for raw_tag in &ability.coverage {
        if REQUIRED_METADATA_TAGS.contains(&raw_tag.as_str()) {
            if !seen_metadata.insert(raw_tag.as_str()) {
                return Err(LoweringError::native(format!(
                    "{} contains duplicate metadata coverage tag {raw_tag:?}",
                    kind.label()
                )));
            }
            continue;
        }
        if raw_tag == kind.cr_coverage_tag() {
            if seen_cr_tag {
                return Err(LoweringError::native(format!(
                    "{} contains duplicate CR coverage tag {raw_tag:?}",
                    kind.label()
                )));
            }
            seen_cr_tag = true;
            continue;
        }

        let keyword = keyword_from_name(raw_tag).ok_or_else(|| {
            LoweringError::native(format!(
                "unsupported keyword {raw_tag:?} in {}",
                kind.label()
            ))
        })?;
        if keywords.contains(&keyword) {
            return Err(LoweringError::native(format!(
                "duplicate keyword {:?} in {}",
                keyword.label(),
                kind.label()
            )));
        }
        keywords.push(keyword);
        keyword_tags.push(normalize_keyword_tag(raw_tag));
    }

    if keywords.is_empty() {
        return Err(LoweringError::native(format!(
            "{} declared no scoped keywords",
            kind.label()
        )));
    }

    keywords.sort();
    keyword_tags.sort();

    Ok(Some(ScopedPrintedKeywordList {
        kind,
        semantic_key: ability.key.clone(),
        face_id: ability.resolved_face_id().map(str::to_string),
        keywords,
        keyword_tags,
    }))
}

/// Integration helper matching `lowering/mod.rs::lower_printed_keywords(ability, v4, v6)`.
///
/// Emits empty `printed_keywords` and `pseudo_keywords` so counter-gated Station/Leveler
/// keywords never leak onto the base permanent as unconditional printed keywords.
pub fn lower_scoped_printed_keyword_list(
    ability: &AbilityIR,
    v6: bool,
) -> LoweringResult<Option<LoweredScopedKeywordOutcome>> {
    let schema_version = if v6 { 6 } else { 5 };
    let Some(spec) = parse_scoped_printed_keyword_list(ability, schema_version)? else {
        return Ok(None);
    };
    Ok(Some(LoweredScopedKeywordOutcome {
        printed_keywords: Vec::new(),
        pseudo_keywords: Vec::new(),
        qualified_tags: spec.keyword_tags,
        deferred_to_parent_template: spec.kind.parent_template_id(),
    }))
}

/// Verify that `spec` is strictly owned by a sibling parent continuous scope on the
/// same card (`station-symbol-scopes-v1` or `leveler-bands-v1`) and that every keyword
/// declared on the child slice appears in that owning parent entry.
pub fn validate_parent_scope_binding(
    spec: &ScopedPrintedKeywordList,
    abilities: &[AbilityIR],
) -> LoweringResult<ScopedKeywordParentLink> {
    let expected_template = spec.kind.parent_template_id();
    let expected_handler = spec.kind.parent_handler_id();
    let entries_field = spec.kind.parent_entries_field();
    let child_tags: BTreeSet<&str> = spec.keyword_tags.iter().map(String::as_str).collect();

    for parent in abilities {
        if parent.template_id() != Some(expected_template) {
            continue;
        }
        if let (Some(child_face), Some(parent_face)) =
            (spec.face_id.as_deref(), parent.resolved_face_id())
        {
            if child_face != parent_face {
                continue;
            }
        }
        if !parent.has_capability(spec.kind.capability()) {
            continue;
        }
        for handler in &parent.handlers {
            if handler.get("handler_id").and_then(Value::as_str) != Some(expected_handler) {
                continue;
            }
            let Some(entries) = handler.get(entries_field).and_then(Value::as_array) else {
                continue;
            };
            for entry in entries {
                let owns_child = entry
                    .get("semantic_keys")
                    .and_then(Value::as_array)
                    .is_some_and(|keys| {
                        keys.iter()
                            .filter_map(Value::as_str)
                            .any(|key| key == spec.semantic_key)
                    });
                if !owns_child {
                    continue;
                }

                let parent_tags: BTreeSet<String> = entry
                    .get("keywords")
                    .and_then(Value::as_array)
                    .ok_or_else(|| {
                        LoweringError::native(format!(
                            "parent {} entry for {:?} is missing keywords array",
                            expected_handler, spec.semantic_key
                        ))
                    })?
                    .iter()
                    .filter_map(Value::as_str)
                    .map(normalize_keyword_tag)
                    .collect();

                let missing: Vec<&str> = child_tags
                    .iter()
                    .copied()
                    .filter(|tag| !parent_tags.contains(*tag))
                    .collect();
                if !missing.is_empty() {
                    return Err(LoweringError::native(format!(
                        "parent {} entry for {:?} is missing scoped keywords {:?}",
                        expected_handler, spec.semantic_key, missing
                    )));
                }

                return Ok(ScopedKeywordParentLink {
                    kind: spec.kind,
                    parent_key: parent.key.clone(),
                    child_key: spec.semantic_key.clone(),
                });
            }
        }
    }

    Err(LoweringError::native(format!(
        "{} {:?} has no owning {} handler referencing its semantic key",
        spec.kind.label(),
        spec.semantic_key,
        expected_handler
    )))
}

fn normalize_keyword_tag(raw: &str) -> String {
    raw.trim().to_ascii_lowercase().replace(['-', '_'], " ")
}

// ---------------------------------------------------------------------------
// Focused unit tests (5 tests)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn wedgelight_rammer_child() -> AbilityIR {
        AbilityIR {
            key: "03259ab0-caa8-4620-b070-127e2c712252:static:front:n3".into(),
            ability_id: "static:front:n3".into(),
            face_id: Some("front".into()),
            event: "continuous".into(),
            active_zone: "battlefield".into(),
            coverage: vec![
                "generated_oracle_ir".into(),
                "activated_ability".into(),
                "current_ability_fragment_required".into(),
                "flying".into(),
                "first strike".into(),
                "cr-721-station-cards".into(),
            ],
            capability_dependencies: vec![
                "combat.block.flying".into(),
                "combat.damage.participation.strike_steps".into(),
                "continuous.characteristics.station_symbols".into(),
            ],
            provenance: json!({
                "template_id": "printed-keyword-list-v1",
                "face_id": "front",
                "source_span": { "line": 3, "start": 246, "end": 271 }
            }),
            ..AbilityIR::default()
        }
    }

    fn wedgelight_rammer_parent() -> AbilityIR {
        AbilityIR {
            key: "03259ab0-caa8-4620-b070-127e2c712252:static:front:n3:station-symbol-scope".into(),
            ability_id: "static:front:n3:station-symbol-scope".into(),
            face_id: Some("front".into()),
            event: "characteristics.evaluate".into(),
            active_zone: "battlefield".into(),
            coverage: vec![
                "generated_oracle_ir".into(),
                "runtime_static_handler".into(),
                "cr-721-station-cards".into(),
            ],
            capability_dependencies: vec!["continuous.characteristics.station_symbols".into()],
            handlers: vec![json!({
                "event": "characteristics.evaluate",
                "handler_id": "continuous.characteristics.station-symbols.v1",
                "schema_version": 1,
                "symbols": [{
                    "keywords": ["first strike", "flying"],
                    "minimum": 9,
                    "power": 3,
                    "toughness": 4,
                    "semantic_keys": ["03259ab0-caa8-4620-b070-127e2c712252:static:front:n3"]
                }]
            })],
            provenance: json!({
                "template_id": "station-symbol-scopes-v1",
                "face_id": "front"
            }),
            ..AbilityIR::default()
        }
    }

    fn student_of_warfare_child() -> AbilityIR {
        AbilityIR {
            key: "0bc2875b-3a5a-4885-86b9-16ab7330ac10:static:front:n4".into(),
            ability_id: "static:front:n4".into(),
            face_id: Some("front".into()),
            event: "continuous".into(),
            active_zone: "battlefield".into(),
            coverage: vec![
                "generated_oracle_ir".into(),
                "activated_ability".into(),
                "current_ability_fragment_required".into(),
                "first strike".into(),
                "cr-711-leveler-cards".into(),
            ],
            capability_dependencies: vec![
                "combat.damage.participation.strike_steps".into(),
                "continuous.characteristics.leveler_bands".into(),
            ],
            provenance: json!({
                "template_id": "printed-keyword-list-v1",
                "face_id": "front",
                "source_span": { "line": 4, "start": 91, "end": 103 }
            }),
            ..AbilityIR::default()
        }
    }

    fn student_of_warfare_parent() -> AbilityIR {
        AbilityIR {
            key: "0bc2875b-3a5a-4885-86b9-16ab7330ac10:static:front:n2".into(),
            ability_id: "static:front:n2".into(),
            face_id: Some("front".into()),
            event: "characteristics.evaluate".into(),
            active_zone: "battlefield".into(),
            coverage: vec![
                "generated_oracle_ir".into(),
                "runtime_static_handler".into(),
                "cr-711-leveler-cards".into(),
            ],
            capability_dependencies: vec!["continuous.characteristics.leveler_bands".into()],
            handlers: vec![json!({
                "event": "characteristics.evaluate",
                "handler_id": "continuous.characteristics.leveler-bands.v1",
                "schema_version": 1,
                "bands": [
                    {
                        "keywords": ["First strike"],
                        "minimum_level": 2,
                        "maximum_level": 6,
                        "power": 3,
                        "toughness": 3,
                        "semantic_keys": ["0bc2875b-3a5a-4885-86b9-16ab7330ac10:static:front:n4"]
                    },
                    {
                        "keywords": ["Double strike"],
                        "minimum_level": 7,
                        "maximum_level": null,
                        "power": 4,
                        "toughness": 4,
                        "semantic_keys": ["0bc2875b-3a5a-4885-86b9-16ab7330ac10:static:front:n7"]
                    }
                ]
            })],
            provenance: json!({
                "template_id": "leveler-bands-v1",
                "face_id": "front"
            }),
            ..AbilityIR::default()
        }
    }

    #[test]
    fn wedgelight_rammer_station_slice_parses_and_binds_without_leaking_keywords() {
        let child = wedgelight_rammer_child();
        let parent = wedgelight_rammer_parent();

        let spec = parse_scoped_printed_keyword_list(&child, 6)
            .expect("parse should succeed")
            .expect("must classify as scoped station slice");
        assert_eq!(spec.kind, ScopedKeywordKind::StationCr721);
        assert!(!spec.is_unconditionally_printed());
        assert_eq!(spec.keyword_tags, vec!["first strike", "flying"]);
        assert!(spec.keywords.contains(&Keyword::Flying));
        assert!(spec.keywords.contains(&Keyword::FirstStrike));

        let link = validate_parent_scope_binding(&spec, &[child.clone(), parent.clone()])
            .expect("parent binding should succeed");
        assert_eq!(link.parent_key, parent.key);
        assert_eq!(link.child_key, child.key);

        let lowered = lower_scoped_printed_keyword_list(&child, true)
            .expect("lowering should succeed")
            .expect("must return scoped outcome");
        assert!(lowered.printed_keywords.is_empty());
        assert!(lowered.pseudo_keywords.is_empty());
        assert_eq!(lowered.qualified_tags, vec!["first strike", "flying"]);
        assert_eq!(lowered.deferred_to_parent_template, TEMPLATE_STATION_SYMBOL_SCOPES);
    }

    #[test]
    fn student_of_warfare_leveler_slice_parses_and_binds_without_leaking_keywords() {
        let child = student_of_warfare_child();
        let parent = student_of_warfare_parent();

        let spec = parse_scoped_printed_keyword_list(&child, 6)
            .expect("parse should succeed")
            .expect("must classify as scoped leveler slice");
        assert_eq!(spec.kind, ScopedKeywordKind::LevelerCr711);
        assert_eq!(spec.keywords, vec![Keyword::FirstStrike]);
        assert_eq!(spec.qualified_tags(), &["first strike".to_string()]);

        let link = validate_parent_scope_binding(&spec, &[child.clone(), parent.clone()])
            .expect("parent binding should succeed");
        assert_eq!(link.parent_key, parent.key);

        let lowered = lower_scoped_printed_keyword_list(&child, true)
            .expect("lowering should succeed")
            .expect("must return scoped outcome");
        assert!(lowered.printed_keywords.is_empty());
        assert_eq!(lowered.deferred_to_parent_template, TEMPLATE_LEVELER_BANDS);
    }

    #[test]
    fn ordinary_printed_keyword_list_passes_through_as_none() {
        let ordinary = AbilityIR {
            key: "ordinary:static:front:n1".into(),
            event: "continuous".into(),
            active_zone: "battlefield".into(),
            coverage: vec!["generated_oracle_ir".into(), "flying".into()],
            capability_dependencies: vec!["combat.block.flying".into()],
            provenance: json!({ "template_id": "printed-keyword-list-v1" }),
            ..AbilityIR::default()
        };
        assert!(!is_scoped_printed_keyword_candidate(&ordinary));
        assert_eq!(parse_scoped_printed_keyword_list(&ordinary, 5).unwrap(), None);
        assert_eq!(lower_scoped_printed_keyword_list(&ordinary, false).unwrap(), None);
    }

    #[test]
    fn rejects_pre_v6_schema_and_mismatched_tag_capability_pairs() {
        let base = wedgelight_rammer_child();
        // Schema v5 rejected.
        assert!(parse_scoped_printed_keyword_list(&base, 5).is_err());

        // Missing `current_ability_fragment_required` rejected.
        let mut missing_frag = base.clone();
        missing_frag
            .coverage
            .retain(|tag| tag != COVERAGE_CURRENT_FRAGMENT);
        assert!(parse_scoped_printed_keyword_list(&missing_frag, 6).is_err());

        // Mixed CR 721 + CR 711 rejected.
        let mut mixed = base.clone();
        mixed.coverage.push(COVERAGE_LEVELER_CR.into());
        assert!(parse_scoped_printed_keyword_list(&mixed, 6).is_err());

        // Missing capability parity rejected.
        let mut no_cap = base.clone();
        no_cap
            .capability_dependencies
            .retain(|cap| cap != CAP_STATION_SYMBOLS);
        assert!(parse_scoped_printed_keyword_list(&no_cap, 6).is_err());

        // Unknown coverage tag rejected.
        let mut unknown = base;
        unknown.coverage.push("bogus_unported_keyword".into());
        assert!(parse_scoped_printed_keyword_list(&unknown, 6).is_err());
    }

    #[test]
    fn rejects_unbound_parent_or_keyword_mismatch() {
        let child = wedgelight_rammer_child();
        let spec = parse_scoped_printed_keyword_list(&child, 6)
            .unwrap()
            .unwrap();

        // Missing parent ability entirely.
        assert!(validate_parent_scope_binding(&spec, std::slice::from_ref(&child)).is_err());

        // Parent references child key, but omits "first strike".
        let mut bad_parent = wedgelight_rammer_parent();
        bad_parent.handlers[0]["symbols"][0]["keywords"] = json!(["flying"]);
        assert!(validate_parent_scope_binding(&spec, &[child, bad_parent]).is_err());
    }
}
