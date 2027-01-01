//! Extended V6 `copy_spec` lowering module covering *Mishra, Eminent One*,
//! *Feldon of the Third Path*, and *The Jolly Balloon Man* shapes.
//!
//! Wired into `game/lowering/mod.rs` and `game/lowering/instructions.rs`,
//! reusing `_np_rules_native::game::artifacts::instruction::{CopySpecOrigin, TokenCleanup,
//! TokenCopyException, TokenKeywordDuration}` and `_np_rules_native::game::artifacts::{CardType,
//! Keyword, ManaColor}` directly with zero mirror enums and zero card-name dispatch.
//! Runtime execution of `CopySpecOrigin::Source` and extended `copy_spec`
//! fields (`create_token_copy_extended`) is live in `game/effects.rs`.
//! Remaining unrepresented shapes (`add_ability_fragments`, `add_supertypes`,
//! `post_entry_grant`, `retain_source_stats`, non-null `card_types`, and
//! unmodeled origins) fail closed here until modeled on
//! `Operation::CreateTokenCopy` / `TokenCopyException`.

use std::collections::BTreeSet;

use serde::{Deserialize, Serialize};
use serde_json::Value;

use _np_rules_native::game::artifacts::instruction::TokenCleanup;
pub(crate) use _np_rules_native::game::artifacts::instruction::{
    CopySpecOrigin, TokenCopyException, TokenKeywordDuration,
};
use _np_rules_native::game::artifacts::{CardType, Keyword, ManaColor};

use crate::lowering::context::{
    LoweringResult, allow_keys, card_type_from_name, exact_bool, exact_i32,
    exact_nonempty_str, exact_str_list, exact_u16, has_exact_keys, keyword_from_name,
    mana_color_from_symbol,
    err,
};

/// Closed set of admitted top-level `copy_spec.schema_version` values across the corpus.
pub(crate) const SUPPORTED_COPY_SPEC_SCHEMA_VERSIONS: &[u16] = &[1, 6, 9];

/// Closed set of admitted `copy_spec.exception.schema_version` values across the corpus.
pub(crate) const SUPPORTED_COPY_EXCEPTION_SCHEMA_VERSIONS: &[u16] = &[1, 2, 3, 10, 11];

const COPY_SPEC_TOP_KEYS: &[&str] = &[
    "cleanup",
    "exception",
    "keyword_duration",
    "origin",
    "schema_version",
    "temporary_keywords",
];

const COPY_EXCEPTION_ALLOWED_KEYS: &[&str] = &[
    "add_ability_fragments",
    "add_card_types",
    "add_colors",
    "add_keywords",
    "add_subtypes",
    "add_supertypes",
    "card_types",
    "colors",
    "creature_subtypes",
    "name",
    "power",
    "remove_legendary",
    "remove_mana_cost",
    "retain_source_stats",
    "schema_version",
    "toughness",
];

/// Fully validated result of parsing an extended V6 `copy_spec` payload.
#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct ParsedCopySpec {
    pub(crate) origin: CopySpecOrigin,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) cleanup: Option<TokenCleanup>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) copy_exception: Option<TokenCopyException>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub(crate) temporary_keywords: Vec<Keyword>,
    #[serde(default)]
    pub(crate) keyword_duration: TokenKeywordDuration,
}

impl ParsedCopySpec {
    /// Returns the duration to attach to `Operation::CreateTokenCopy` when
    /// `temporary_keywords` is non-empty, or `None` otherwise.
    pub(crate) fn effective_keyword_duration(&self) -> Option<TokenKeywordDuration> {
        (!self.temporary_keywords.is_empty()).then_some(self.keyword_duration)
    }

    /// Validates internal invariants on a constructed `ParsedCopySpec`.
    pub(crate) fn validate(&self) -> LoweringResult<()> {
        validate_unique_keywords(&self.temporary_keywords, "temporary_keywords")?;
        if let Some(exception) = &self.copy_exception {
            exception.validate().map_err(|e| err(e.to_string()))?;
        }
        Ok(())
    }
}

/// Parse and strictly validate an extended V6 `copy_spec` JSON object.
///
/// Accepts:
/// - `schema_version` in `{1, 6, 9}`
/// - `exception.schema_version` in `{1, 2, 3, 10}`
/// - `origin` in `{"source", "target", "graveyard_target"}`
/// - `cleanup` in `{"none", "sacrifice_next_end_step", "exile_next_end_step"}`
/// - `keyword_duration` in `{"zone_object", "until_end_of_turn"}`
/// - `temporary_keywords`: array of known keyword names (e.g. `["Haste"]`)
/// - closed `exception` fields: `name`, `add_card_types`, `add_subtypes`,
///   `add_keywords`, `add_colors`, `colors`, `creature_subtypes`, `power`,
///   `toughness`, `remove_legendary`, `remove_mana_cost`
///
/// Fails closed on unknown keys, unsupported schema versions, invalid types,
/// duplicate entries, colorless mana symbols, non-null `card_types`,
/// `retain_source_stats == true`, and non-empty `add_ability_fragments`.
pub(crate) fn parse_extended_copy_spec(raw: &Value) -> LoweringResult<ParsedCopySpec> {
    let spec = has_exact_keys(raw, COPY_SPEC_TOP_KEYS, "copy_spec")?;

    let schema_version = exact_u16(&spec["schema_version"], "copy_spec.schema_version")?;
    if !SUPPORTED_COPY_SPEC_SCHEMA_VERSIONS.contains(&schema_version) {
        return Err(err(format!(
            "copy_spec schema_version {schema_version} is not supported (expected one of 1, 6, 9)"
        )));
    }

    let origin = match exact_nonempty_str(&spec["origin"], "copy_spec.origin")? {
        "source" => CopySpecOrigin::Source,
        "target" => CopySpecOrigin::Target,
        "graveyard_target" => CopySpecOrigin::GraveyardTarget,
        other => {
            return Err(err(format!("copy_spec has unsupported origin `{other}`")));
        }
    };

    let cleanup = match exact_nonempty_str(&spec["cleanup"], "copy_spec.cleanup")? {
        "none" => None,
        "sacrifice_next_end_step" => Some(TokenCleanup::SacrificeAtEndStep),
        "exile_next_end_step" => Some(TokenCleanup::ExileAtEndStep),
        other => {
            return Err(err(format!(
                "copy_spec has unsupported cleanup directive `{other}`"
            )));
        }
    };

    let keyword_duration =
        match exact_nonempty_str(&spec["keyword_duration"], "copy_spec.keyword_duration")? {
            "zone_object" => TokenKeywordDuration::ZoneObject,
            "until_end_of_turn" => TokenKeywordDuration::UntilEndOfTurn,
            other => {
                return Err(err(format!(
                    "copy_spec has unsupported keyword_duration `{other}`"
                )));
            }
        };

    let temporary_keywords =
        parse_keyword_list(&spec["temporary_keywords"], "copy_spec.temporary_keywords")?;

    let copy_exception = parse_copy_exception(&spec["exception"])?.into_option();

    let parsed = ParsedCopySpec {
        origin,
        cleanup,
        copy_exception,
        temporary_keywords,
        keyword_duration,
    };
    parsed.validate()?;
    Ok(parsed)
}

/// Merge optional cleanup directive from effect top-level options with `copy_spec.cleanup`,
/// failing closed on conflicting directives.
pub(crate) fn merge_copy_spec_cleanup(
    option_cleanup: Option<TokenCleanup>,
    spec_cleanup: Option<TokenCleanup>,
) -> LoweringResult<Option<TokenCleanup>> {
    match (option_cleanup, spec_cleanup) {
        (Some(a), Some(b)) if a != b => {
            Err(err("conflicting token cleanup directives on copy_spec"))
        }
        (Some(a), _) | (_, Some(a)) => Ok(Some(a)),
        (None, None) => Ok(None),
    }
}

fn parse_copy_exception(raw: &Value) -> LoweringResult<TokenCopyException> {
    let exc = allow_keys(raw, COPY_EXCEPTION_ALLOWED_KEYS, "copy_spec.exception")?;

    let exc_sv_raw = exc
        .get("schema_version")
        .ok_or_else(|| err("copy_spec.exception is missing required key \"schema_version\""))?;
    let exc_sv = exact_u16(exc_sv_raw, "copy_spec.exception.schema_version")?;
    if !SUPPORTED_COPY_EXCEPTION_SCHEMA_VERSIONS.contains(&exc_sv) {
        return Err(err(format!(
            "copy_spec.exception schema_version {exc_sv} is not supported (expected one of 1, 2, 3, 10, 11)"
        )));
    }

    let add_legendary = match (exc_sv, exc.get("add_supertypes")) {
        (11, Some(supertypes)) if supertypes == &serde_json::json!(["legendary"]) => true,
        (11, _) | (_, Some(_)) => return Err(err("unsupported copy supertype exception")),
        (_, None) => false,
    };
    if add_legendary && raw != &serde_json::json!({
        "add_ability_fragments":[],"add_card_types":[],"add_keywords":[],"add_subtypes":[],
        "add_supertypes":["legendary"],"colors":null,"creature_subtypes":null,"power":null,
        "remove_legendary":false,"schema_version":11,"toughness":null
    }) {
        return Err(err("legendary copy requires its sole exact additive exception"));
    }

    // Fail closed on unrepresented ability fragments (Phase B follow-up).
    if let Some(fragments) = exc.get("add_ability_fragments") {
        let items = fragments
            .as_array()
            .ok_or_else(|| err("copy_spec.exception.add_ability_fragments must be a JSON array"))?;
        if !items.is_empty() {
            return Err(err(
                "copy_spec exception `add_ability_fragments` is not yet supported",
            ));
        }
    }

    // Fail closed on unrepresented full card_types replacement.
    if let Some(card_types) = exc.get("card_types") {
        if !card_types.is_null() {
            return Err(err("copy_spec exception `card_types` is not yet supported"));
        }
    }

    // Fail closed on unrepresented boolean exception flags.
    if let Some(flag_val) = exc.get("retain_source_stats") {
        if exact_bool(flag_val, "copy_spec.exception.retain_source_stats")? {
            return Err(err(
                "copy_spec exception `retain_source_stats` is not yet supported",
            ));
        }
    }

    let name = match exc.get("name") {
        None | Some(Value::Null) => None,
        Some(value) => Some(
            exact_nonempty_str(value, "copy_spec.exception.name")?
                .trim()
                .to_string(),
        ),
    };

    let add_card_types = match exc.get("add_card_types") {
        None => Vec::new(),
        Some(value) => parse_card_type_list(value, "copy_spec.exception.add_card_types")?,
    };

    let add_subtypes = match exc.get("add_subtypes") {
        None => Vec::new(),
        Some(value) => parse_subtype_list(value, "copy_spec.exception.add_subtypes")?,
    };

    let add_keywords = match exc.get("add_keywords") {
        None => Vec::new(),
        Some(value) => parse_keyword_list(value, "copy_spec.exception.add_keywords")?,
    };

    let add_colors = match exc.get("add_colors") {
        None => Vec::new(),
        Some(value) => parse_color_list(value, "copy_spec.exception.add_colors")?,
    };

    let set_colors = match exc.get("colors") {
        None | Some(Value::Null) => None,
        Some(value) => Some(parse_color_list(value, "copy_spec.exception.colors")?),
    };

    let set_creature_subtypes = match exc.get("creature_subtypes") {
        None | Some(Value::Null) => None,
        Some(value) => Some(parse_subtype_list(
            value,
            "copy_spec.exception.creature_subtypes",
        )?),
    };

    let power = match exc.get("power") {
        None | Some(Value::Null) => None,
        Some(value) => Some(exact_i32(value, "copy_spec.exception.power")?),
    };

    let toughness = match exc.get("toughness") {
        None | Some(Value::Null) => None,
        Some(value) => Some(exact_i32(value, "copy_spec.exception.toughness")?),
    };

    let remove_legendary = match exc.get("remove_legendary") {
        None => false,
        Some(value) => exact_bool(value, "copy_spec.exception.remove_legendary")?,
    };

    let remove_mana_cost = match exc.get("remove_mana_cost") {
        None => false,
        Some(value) => exact_bool(value, "copy_spec.exception.remove_mana_cost")?,
    };

    Ok(TokenCopyException {
        name,
        add_card_types,
        add_subtypes,
        add_keywords,
        add_colors,
        set_colors,
        set_creature_subtypes,
        power,
        toughness,
        remove_legendary,
        add_legendary,
        remove_mana_cost,
    })
}

fn is_permanent_card_type(kind: CardType) -> bool {
    matches!(
        kind,
        CardType::Land
            | CardType::Creature
            | CardType::Artifact
            | CardType::Enchantment
            | CardType::Planeswalker
            | CardType::Battle
    )
}

fn parse_card_type_list(raw: &Value, label: &str) -> LoweringResult<Vec<CardType>> {
    let items = exact_str_list(raw, label)?;
    let mut out = Vec::with_capacity(items.len());
    for (index, name) in items.iter().enumerate() {
        let card_type = card_type_from_name(name).ok_or_else(|| {
            err(format!(
                "{label}[{index}] has unsupported card type `{name}`"
            ))
        })?;
        if !is_permanent_card_type(card_type) {
            return Err(err(format!(
                "{label}[{index}] must be a permanent card type, got `{name}`"
            )));
        }
        out.push(card_type);
    }
    validate_unique_card_types(&out, label)?;
    Ok(out)
}

fn parse_keyword_list(raw: &Value, label: &str) -> LoweringResult<Vec<Keyword>> {
    let items = exact_str_list(raw, label)?;
    let mut out = Vec::with_capacity(items.len());
    for (index, name) in items.iter().enumerate() {
        let keyword = keyword_from_name(name)
            .ok_or_else(|| err(format!("{label}[{index}] has unsupported keyword `{name}`")))?;
        out.push(keyword);
    }
    validate_unique_keywords(&out, label)?;
    Ok(out)
}

fn parse_color_list(raw: &Value, label: &str) -> LoweringResult<Vec<ManaColor>> {
    let items = exact_str_list(raw, label)?;
    let mut out = Vec::with_capacity(items.len());
    for (index, symbol) in items.iter().enumerate() {
        let color = mana_color_from_symbol(symbol).ok_or_else(|| {
            err(format!(
                "{label}[{index}] has unsupported mana color `{symbol}`"
            ))
        })?;
        if color == ManaColor::Colorless {
            return Err(err(format!(
                "{label}[{index}] cannot contain colorless; use an empty list for colorless"
            )));
        }
        out.push(color);
    }
    validate_unique_colors(&out, label)?;
    Ok(out)
}

fn parse_subtype_list(raw: &Value, label: &str) -> LoweringResult<Vec<String>> {
    let items = exact_str_list(raw, label)?;
    let mut out = Vec::with_capacity(items.len());
    for (index, item) in items.iter().enumerate() {
        let trimmed = item.trim();
        if trimmed.is_empty() {
            return Err(err(format!("{label}[{index}] must be a non-empty subtype")));
        }
        out.push(trimmed.to_ascii_lowercase());
    }
    validate_unique_subtypes(&out, label)?;
    Ok(out)
}

fn validate_unique_card_types(types: &[CardType], label: &str) -> LoweringResult<()> {
    let mut seen = BTreeSet::new();
    for card_type in types {
        if !seen.insert(*card_type) {
            return Err(err(format!(
                "{label} contains duplicate card type `{card_type:?}`"
            )));
        }
    }
    Ok(())
}

fn validate_unique_keywords(keywords: &[Keyword], label: &str) -> LoweringResult<()> {
    let mut seen = BTreeSet::new();
    for keyword in keywords {
        if !seen.insert(*keyword) {
            return Err(err(format!(
                "{label} contains duplicate keyword `{keyword:?}`"
            )));
        }
    }
    Ok(())
}

fn validate_unique_colors(colors: &[ManaColor], label: &str) -> LoweringResult<()> {
    let mut seen = BTreeSet::new();
    for color in colors {
        if *color == ManaColor::Colorless {
            return Err(err(format!(
                "{label} cannot contain colorless; use an empty list for colorless"
            )));
        }
        if !seen.insert(*color) {
            return Err(err(format!("{label} contains duplicate color `{color:?}`")));
        }
    }
    Ok(())
}

fn validate_unique_subtypes(subtypes: &[String], label: &str) -> LoweringResult<()> {
    let mut seen = BTreeSet::new();
    for subtype in subtypes {
        if subtype.trim().is_empty() {
            return Err(err(format!("{label} contains an empty subtype")));
        }
        let normalized = subtype.trim().to_ascii_lowercase();
        if !seen.insert(normalized) {
            return Err(err(format!(
                "{label} contains duplicate subtype `{subtype}`"
            )));
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn parses_mishra_eminent_one_copy_spec() {
        let payload = json!({
            "cleanup": "sacrifice_next_end_step",
            "exception": {
                "add_ability_fragments": [],
                "add_card_types": ["artifact", "creature"],
                "add_keywords": [],
                "add_subtypes": ["construct"],
                "card_types": null,
                "colors": null,
                "creature_subtypes": null,
                "name": "Mishra's Warform",
                "power": 4,
                "remove_legendary": false,
                "remove_mana_cost": false,
                "retain_source_stats": false,
                "schema_version": 3,
                "toughness": 4
            },
            "keyword_duration": "until_end_of_turn",
            "origin": "target",
            "schema_version": 9,
            "temporary_keywords": ["Haste"]
        });

        let parsed = parse_extended_copy_spec(&payload).unwrap();
        assert_eq!(parsed.origin, CopySpecOrigin::Target);
        assert_eq!(parsed.cleanup, Some(TokenCleanup::SacrificeAtEndStep));
        assert_eq!(parsed.temporary_keywords, vec![Keyword::Haste]);
        assert_eq!(
            parsed.keyword_duration,
            TokenKeywordDuration::UntilEndOfTurn
        );
        assert_eq!(
            parsed.effective_keyword_duration(),
            Some(TokenKeywordDuration::UntilEndOfTurn)
        );
        assert_eq!(
            parsed.copy_exception,
            Some(TokenCopyException {
                name: Some("Mishra's Warform".to_string()),
                add_card_types: vec![CardType::Artifact, CardType::Creature],
                add_subtypes: vec!["construct".to_string()],
                power: Some(4),
                toughness: Some(4),
                ..TokenCopyException::default()
            })
        );
    }

    #[test]
    fn parses_feldon_of_the_third_path_copy_spec() {
        let payload = json!({
            "cleanup": "sacrifice_next_end_step",
            "exception": {
                "add_ability_fragments": [],
                "add_card_types": ["artifact"],
                "add_keywords": [],
                "add_subtypes": [],
                "card_types": null,
                "colors": null,
                "creature_subtypes": null,
                "name": null,
                "power": null,
                "remove_legendary": false,
                "remove_mana_cost": false,
                "retain_source_stats": false,
                "schema_version": 1,
                "toughness": null
            },
            "keyword_duration": "zone_object",
            "origin": "graveyard_target",
            "schema_version": 6,
            "temporary_keywords": ["Haste"]
        });

        let parsed = parse_extended_copy_spec(&payload).unwrap();
        assert_eq!(parsed.origin, CopySpecOrigin::GraveyardTarget);
        assert_eq!(parsed.cleanup, Some(TokenCleanup::SacrificeAtEndStep));
        assert_eq!(parsed.temporary_keywords, vec![Keyword::Haste]);
        assert_eq!(parsed.keyword_duration, TokenKeywordDuration::ZoneObject);
        assert_eq!(
            parsed.effective_keyword_duration(),
            Some(TokenKeywordDuration::ZoneObject)
        );
        assert_eq!(
            parsed.copy_exception,
            Some(TokenCopyException {
                add_card_types: vec![CardType::Artifact],
                ..TokenCopyException::default()
            })
        );
    }

    #[test]
    fn parses_jolly_balloon_man_exc_sv10_and_add_colors() {
        let payload = json!({
            "cleanup": "sacrifice_next_end_step",
            "exception": {
                "add_ability_fragments": [],
                "add_card_types": ["creature"],
                "add_colors": ["R"],
                "add_keywords": ["Flying", "Haste"],
                "add_subtypes": ["balloon"],
                "card_types": null,
                "colors": null,
                "creature_subtypes": null,
                "name": null,
                "power": 1,
                "remove_legendary": false,
                "remove_mana_cost": false,
                "retain_source_stats": false,
                "schema_version": 10,
                "toughness": 1
            },
            "keyword_duration": "zone_object",
            "origin": "target",
            "schema_version": 1,
            "temporary_keywords": []
        });

        let parsed = parse_extended_copy_spec(&payload).unwrap();
        assert_eq!(parsed.effective_keyword_duration(), None);
        assert_eq!(
            parsed.copy_exception,
            Some(TokenCopyException {
                add_card_types: vec![CardType::Creature],
                add_subtypes: vec!["balloon".to_string()],
                add_keywords: vec![Keyword::Flying, Keyword::Haste],
                add_colors: vec![ManaColor::Red],
                power: Some(1),
                toughness: Some(1),
                ..TokenCopyException::default()
            })
        );
    }

    #[test]
    fn parses_croaking_counterpart_ember_island_and_reg_barclay_shapes() {
        let croaking = json!({
            "cleanup": "none",
            "exception": {
                "schema_version": 1,
                "colors": ["G"],
                "creature_subtypes": ["frog"],
                "power": 1,
                "toughness": 1
            },
            "keyword_duration": "zone_object",
            "origin": "target",
            "schema_version": 1,
            "temporary_keywords": []
        });
        let parsed_croaking = parse_extended_copy_spec(&croaking).unwrap();
        assert_eq!(parsed_croaking.cleanup, None);
        assert_eq!(
            parsed_croaking.copy_exception,
            Some(TokenCopyException {
                set_colors: Some(vec![ManaColor::Green]),
                set_creature_subtypes: Some(vec!["frog".to_string()]),
                power: Some(1),
                toughness: Some(1),
                ..TokenCopyException::default()
            })
        );

        let reg = json!({
            "cleanup": "exile_next_end_step",
            "exception": {
                "schema_version": 1,
                "add_card_types": ["artifact"],
                "add_keywords": ["Haste"],
                "add_subtypes": ["illusion"],
                "remove_legendary": true
            },
            "keyword_duration": "zone_object",
            "origin": "target",
            "schema_version": 1,
            "temporary_keywords": []
        });
        let parsed_reg = parse_extended_copy_spec(&reg).unwrap();
        assert_eq!(parsed_reg.cleanup, Some(TokenCleanup::ExileAtEndStep));
        assert_eq!(
            parsed_reg.copy_exception,
            Some(TokenCopyException {
                add_card_types: vec![CardType::Artifact],
                add_subtypes: vec!["illusion".to_string()],
                add_keywords: vec![Keyword::Haste],
                remove_legendary: true,
                ..TokenCopyException::default()
            })
        );

        let plain = json!({
            "cleanup": "none",
            "exception": {
                "schema_version": 1,
                "add_ability_fragments": [],
                "add_card_types": [],
                "add_keywords": [],
                "add_subtypes": [],
                "card_types": null,
                "colors": null,
                "creature_subtypes": null,
                "name": null,
                "power": null,
                "remove_legendary": false,
                "remove_mana_cost": false,
                "retain_source_stats": false,
                "toughness": null
            },
            "keyword_duration": "zone_object",
            "origin": "target",
            "schema_version": 1,
            "temporary_keywords": []
        });
        let parsed_plain = parse_extended_copy_spec(&plain).unwrap();
        assert!(parsed_plain.copy_exception.is_none());
    }

    #[test]
    fn fails_closed_on_ability_fragments_and_invalid_inputs() {
        let with_fragment = json!({
            "cleanup": "none",
            "exception": {
                "schema_version": 1,
                "add_keywords": ["Haste"],
                "add_ability_fragments": [{
                    "kind": "granted_triggered",
                    "value": {
                        "ability_id": "trigger:front:n1:granted:token:1",
                        "event": "step.begin",
                        "label": "At the beginning of the end step, sacrifice this token.",
                        "schema_version": 1,
                        "semantic_key": "112f2b3f-32e7-40b1-b80e-0b99184a840c:trigger:front:n1:granted:token:1"
                    }
                }]
            },
            "keyword_duration": "zone_object",
            "origin": "target",
            "schema_version": 1,
            "temporary_keywords": []
        });
        assert!(
            parse_extended_copy_spec(&with_fragment)
                .unwrap_err()
                .message
                .contains("add_ability_fragments")
        );

        let bad_sv = json!({
            "cleanup": "none",
            "exception": { "schema_version": 1 },
            "keyword_duration": "zone_object",
            "origin": "target",
            "schema_version": 2,
            "temporary_keywords": []
        });
        assert!(parse_extended_copy_spec(&bad_sv).is_err());

        let bad_exc_sv = json!({
            "cleanup": "none",
            "exception": { "schema_version": 4 },
            "keyword_duration": "zone_object",
            "origin": "target",
            "schema_version": 1,
            "temporary_keywords": []
        });
        assert!(parse_extended_copy_spec(&bad_exc_sv).is_err());

        let bad_origin = json!({
            "cleanup": "none",
            "exception": { "schema_version": 1 },
            "keyword_duration": "zone_object",
            "origin": "exile_target",
            "schema_version": 1,
            "temporary_keywords": []
        });
        assert!(parse_extended_copy_spec(&bad_origin).is_err());

        let bad_cleanup = json!({
            "cleanup": "destroy_next_end_step",
            "exception": { "schema_version": 1 },
            "keyword_duration": "zone_object",
            "origin": "target",
            "schema_version": 1,
            "temporary_keywords": []
        });
        assert!(parse_extended_copy_spec(&bad_cleanup).is_err());

        let bad_kw_dur = json!({
            "cleanup": "none",
            "exception": { "schema_version": 1 },
            "keyword_duration": "permanent",
            "origin": "target",
            "schema_version": 1,
            "temporary_keywords": []
        });
        assert!(parse_extended_copy_spec(&bad_kw_dur).is_err());

        let unknown_exc_key = json!({
            "cleanup": "none",
            "exception": { "schema_version": 1, "surprise": true },
            "keyword_duration": "zone_object",
            "origin": "target",
            "schema_version": 1,
            "temporary_keywords": []
        });
        assert!(parse_extended_copy_spec(&unknown_exc_key).is_err());

        let non_null_card_types = json!({
            "cleanup": "none",
            "exception": { "schema_version": 1, "card_types": ["creature"] },
            "keyword_duration": "zone_object",
            "origin": "target",
            "schema_version": 1,
            "temporary_keywords": []
        });
        assert!(parse_extended_copy_spec(&non_null_card_types).is_err());

        let remove_mana = json!({
            "cleanup": "none",
            "exception": { "schema_version": 1, "remove_mana_cost": true },
            "keyword_duration": "zone_object",
            "origin": "target",
            "schema_version": 1,
            "temporary_keywords": []
        });
        assert_eq!(
            parse_extended_copy_spec(&remove_mana).unwrap().copy_exception,
            Some(TokenCopyException {
                remove_mana_cost: true,
                ..TokenCopyException::default()
            })
        );

        let retain_stats = json!({
            "cleanup": "none",
            "exception": { "schema_version": 1, "retain_source_stats": true },
            "keyword_duration": "zone_object",
            "origin": "target",
            "schema_version": 1,
            "temporary_keywords": []
        });
        assert!(parse_extended_copy_spec(&retain_stats).is_err());

        let colorless = json!({
            "cleanup": "none",
            "exception": { "schema_version": 1, "colors": ["C"] },
            "keyword_duration": "zone_object",
            "origin": "target",
            "schema_version": 1,
            "temporary_keywords": []
        });
        assert!(parse_extended_copy_spec(&colorless).is_err());

        let dup_kw = json!({
            "cleanup": "none",
            "exception": { "schema_version": 1 },
            "keyword_duration": "zone_object",
            "origin": "target",
            "schema_version": 1,
            "temporary_keywords": ["Haste", "haste"]
        });
        assert!(parse_extended_copy_spec(&dup_kw).is_err());

        let blank_name = json!({
            "cleanup": "none",
            "exception": { "schema_version": 1, "name": "   " },
            "keyword_duration": "zone_object",
            "origin": "target",
            "schema_version": 1,
            "temporary_keywords": []
        });
        assert!(parse_extended_copy_spec(&blank_name).is_err());

        let float_power = json!({
            "cleanup": "none",
            "exception": { "schema_version": 1, "power": 4.0 },
            "keyword_duration": "zone_object",
            "origin": "target",
            "schema_version": 1,
            "temporary_keywords": []
        });
        assert!(parse_extended_copy_spec(&float_power).is_err());
    }

    #[test]
    fn merges_cleanup_and_round_trips_serde() {
        assert_eq!(
            merge_copy_spec_cleanup(None, Some(TokenCleanup::ExileAtEndStep)).unwrap(),
            Some(TokenCleanup::ExileAtEndStep)
        );
        assert_eq!(
            merge_copy_spec_cleanup(
                Some(TokenCleanup::SacrificeAtEndStep),
                Some(TokenCleanup::SacrificeAtEndStep)
            )
            .unwrap(),
            Some(TokenCleanup::SacrificeAtEndStep)
        );
        assert!(
            merge_copy_spec_cleanup(
                Some(TokenCleanup::SacrificeAtEndStep),
                Some(TokenCleanup::ExileAtEndStep)
            )
            .is_err()
        );

        let sample = ParsedCopySpec {
            origin: CopySpecOrigin::GraveyardTarget,
            cleanup: Some(TokenCleanup::SacrificeAtEndStep),
            copy_exception: Some(TokenCopyException {
                name: Some("Mishra's Warform".to_string()),
                add_card_types: vec![CardType::Artifact, CardType::Creature],
                add_subtypes: vec!["construct".to_string()],
                add_keywords: vec![Keyword::Flying],
                add_colors: vec![ManaColor::Red],
                set_colors: Some(vec![ManaColor::Green]),
                set_creature_subtypes: Some(vec!["frog".to_string()]),
                power: Some(4),
                toughness: Some(4),
                remove_legendary: true,
                add_legendary: false,
                remove_mana_cost: false,
            }),
            temporary_keywords: vec![Keyword::Haste],
            keyword_duration: TokenKeywordDuration::UntilEndOfTurn,
        };
        let encoded = serde_json::to_string(&sample).unwrap();
        let decoded: ParsedCopySpec = serde_json::from_str(&encoded).unwrap();
        assert_eq!(decoded, sample);
    }

    #[test]
    fn merges_cleanup_option_only_and_none_and_accepts_colorless_empty_set_colors() {
        assert_eq!(
            merge_copy_spec_cleanup(Some(TokenCleanup::SacrificeAtEndStep), None).unwrap(),
            Some(TokenCleanup::SacrificeAtEndStep)
        );
        assert_eq!(merge_copy_spec_cleanup(None, None).unwrap(), None);

        let colorless_override = json!({
            "cleanup": "none",
            "exception": {
                "schema_version": 1,
                "colors": [],
                "creature_subtypes": []
            },
            "keyword_duration": "zone_object",
            "origin": "target",
            "schema_version": 1,
            "temporary_keywords": []
        });
        let parsed = parse_extended_copy_spec(&colorless_override).unwrap();
        assert_eq!(
            parsed.copy_exception,
            Some(TokenCopyException {
                set_colors: Some(Vec::new()),
                set_creature_subtypes: Some(Vec::new()),
                ..TokenCopyException::default()
            })
        );
    }

    #[test]
    fn rejects_duplicate_exception_types_subtypes_and_colors_case_insensitively() {
        let dup_types = json!({
            "cleanup": "none",
            "exception": {
                "schema_version": 3,
                "add_card_types": ["artifact", "Artifact"]
            },
            "keyword_duration": "zone_object",
            "origin": "target",
            "schema_version": 9,
            "temporary_keywords": []
        });
        assert!(parse_extended_copy_spec(&dup_types).is_err());

        let dup_subtypes = json!({
            "cleanup": "none",
            "exception": {
                "schema_version": 10,
                "add_subtypes": ["Balloon", " balloon "]
            },
            "keyword_duration": "zone_object",
            "origin": "target",
            "schema_version": 1,
            "temporary_keywords": []
        });
        assert!(parse_extended_copy_spec(&dup_subtypes).is_err());

        let dup_colors = json!({
            "cleanup": "none",
            "exception": {
                "schema_version": 10,
                "add_colors": ["R", "R"]
            },
            "keyword_duration": "zone_object",
            "origin": "target",
            "schema_version": 1,
            "temporary_keywords": []
        });
        assert!(parse_extended_copy_spec(&dup_colors).is_err());

        let bad_subtype = json!({
            "cleanup": "none",
            "exception": {
                "schema_version": 1,
                "creature_subtypes": ["   "]
            },
            "keyword_duration": "zone_object",
            "origin": "target",
            "schema_version": 1,
            "temporary_keywords": []
        });
        assert!(parse_extended_copy_spec(&bad_subtype).is_err());
    }

    #[test]
    fn parses_scute_swarm_source_origin_copy_spec() {
        let payload = json!({
            "cleanup": "none",
            "exception": {
                "add_ability_fragments": [],
                "add_card_types": [],
                "add_keywords": [],
                "add_subtypes": [],
                "colors": null,
                "creature_subtypes": null,
                "power": null,
                "remove_legendary": false,
                "schema_version": 1,
                "toughness": null
            },
            "keyword_duration": "zone_object",
            "origin": "source",
            "schema_version": 1,
            "temporary_keywords": []
        });

        let parsed = parse_extended_copy_spec(&payload).unwrap();
        assert_eq!(parsed.origin, CopySpecOrigin::Source);
        assert_eq!(parsed.cleanup, None);
        assert_eq!(parsed.copy_exception, None);
        assert!(parsed.temporary_keywords.is_empty());
        assert_eq!(parsed.keyword_duration, TokenKeywordDuration::ZoneObject);
        assert_eq!(parsed.effective_keyword_duration(), None);
    }

    #[test]
    fn forwards_all_ten_token_copy_exception_fields_without_drops() {
        let payload = json!({
            "cleanup": "exile_next_end_step",
            "exception": {
                "schema_version": 10,
                "name": "  Mishra's Warform  ",
                "add_card_types": ["artifact", "creature"],
                "add_subtypes": ["Construct", "Balloon"],
                "add_keywords": ["Flying", "Haste"],
                "add_colors": ["R", "U"],
                "colors": ["G"],
                "creature_subtypes": ["Frog"],
                "power": 4,
                "toughness": 4,
                "remove_legendary": true,
                "add_ability_fragments": [],
                "card_types": null,
                "remove_mana_cost": false,
                "retain_source_stats": false
            },
            "keyword_duration": "zone_object",
            "origin": "graveyard_target",
            "schema_version": 9,
            "temporary_keywords": ["Haste"]
        });

        let parsed = parse_extended_copy_spec(&payload).unwrap();
        assert_eq!(parsed.origin, CopySpecOrigin::GraveyardTarget);
        assert_eq!(parsed.cleanup, Some(TokenCleanup::ExileAtEndStep));
        assert_eq!(parsed.temporary_keywords, vec![Keyword::Haste]);
        assert_eq!(
            parsed.effective_keyword_duration(),
            Some(TokenKeywordDuration::ZoneObject)
        );
        assert_eq!(
            parsed.copy_exception,
            Some(TokenCopyException {
                name: Some("Mishra's Warform".to_string()),
                add_card_types: vec![CardType::Artifact, CardType::Creature],
                add_subtypes: vec!["construct".to_string(), "balloon".to_string()],
                add_keywords: vec![Keyword::Flying, Keyword::Haste],
                add_colors: vec![ManaColor::Red, ManaColor::Blue],
                set_colors: Some(vec![ManaColor::Green]),
                set_creature_subtypes: Some(vec!["frog".to_string()]),
                power: Some(4),
                toughness: Some(4),
                remove_legendary: true,
                add_legendary: false,
                remove_mana_cost: false,
            })
        );
    }

    #[test]
    fn rejects_non_permanent_add_card_types_and_unmodeled_corpus_shapes() {
        for bad_type in ["instant", "sorcery", "kindred"] {
            let payload = json!({
                "cleanup": "none",
                "exception": {
                    "schema_version": 1,
                    "add_card_types": [bad_type]
                },
                "keyword_duration": "zone_object",
                "origin": "target",
                "schema_version": 1,
                "temporary_keywords": []
            });
            assert!(
                parse_extended_copy_spec(&payload)
                    .unwrap_err()
                    .message
                    .contains("permanent card type"),
                "expected permanent card type error for `{bad_type}`"
            );
        }

        let add_supertypes = json!({
            "cleanup": "none",
            "exception": {
                "schema_version": 11,
                "add_supertypes": ["legendary"]
            },
            "keyword_duration": "zone_object",
            "origin": "target",
            "schema_version": 1,
            "temporary_keywords": []
        });
        assert!(parse_extended_copy_spec(&add_supertypes).is_err());

        for bad_origin in [
            "event_object",
            "source_attachment",
            "event_spell",
            "cast_target",
        ] {
            let payload = json!({
                "cleanup": "none",
                "exception": { "schema_version": 1 },
                "keyword_duration": "zone_object",
                "origin": bad_origin,
                "schema_version": 1,
                "temporary_keywords": []
            });
            assert!(parse_extended_copy_spec(&payload).is_err());
        }

        let exc_sv2 = json!({
            "cleanup": "none",
            "exception": { "schema_version": 2, "remove_mana_cost": true },
            "keyword_duration": "zone_object",
            "origin": "target",
            "schema_version": 1,
            "temporary_keywords": []
        });
        assert_eq!(
            parse_extended_copy_spec(&exc_sv2).unwrap().copy_exception,
            Some(TokenCopyException {
                remove_mana_cost: true,
                ..TokenCopyException::default()
            })
        );
    }
}
