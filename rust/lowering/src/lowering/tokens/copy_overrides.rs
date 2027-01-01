//! Wave-9 `create_token_copy` and `copy_spec` lowering helpers and validators
//! (split verbatim from `w9_tokens_batch.rs`).

use std::collections::BTreeSet;

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{
    CopySpecOrigin,
    Operation,
    TokenCleanup,
    TokenCopyException,
    TokenKeywordDuration,
};
use _np_rules_native::game::artifacts::quantity::AmountExpr;
use _np_rules_native::game::artifacts::{CardType, Keyword, ManaColor, TokenDefinition};

use crate::lowering::context::{
    LoweringContext,
    LoweringResult,
    allow_keys,
    as_u16,
    card_type_from_name,
    err,
    exact_bool,
    exact_i32,
    exact_nonempty_str,
    exact_str,
    exact_str_list,
    exact_u16,
    keyword_from_name,
    mana_color_from_symbol,
    require_keys,
    str_field,
};
use crate::lowering::quantities::lower_amount;
use crate::lowering::tokens::{
    extract_token_creation_options,
    is_token_copy_effect,
    validate_token_copy_effect,
};

const SIMPLE_COPY_SPEC_KEYS: &[&str] = &[
    "cleanup",
    "exception",
    "keyword_duration",
    "origin",
    "schema_version",
    "temporary_keywords",
];

const SOURCE_ATTACHMENT_COPY_SPEC_KEYS: &[&str] = &[
    "attachment_kind",
    "attachment_reference",
    "cleanup",
    "exception",
    "keyword_duration",
    "origin",
    "schema_version",
    "temporary_keywords",
];

const SOURCE_ATTACHMENT_REF_KEYS: &[&str] = &[
    "kind",
    "relation",
    "required_card_type",
    "schema_version",
];

const COPY_SPEC_EMPTY_ARRAY_EXC_KEYS: &[&str] = &[
    "add_ability_fragments",
    "add_card_types",
    "add_colors",
    "add_keywords",
    "add_subtypes",
    "add_supertypes",
];

const COPY_SPEC_NULL_EXC_KEYS: &[&str] = &[
    "card_types",
    "colors",
    "creature_subtypes",
    "name",
    "power",
    "toughness",
];

const COPY_SPEC_FALSE_EXC_KEYS: &[&str] = &[
    "remove_legendary",
    "remove_mana_cost",
    "retain_source_stats",
];

const TOKEN_COPY_ALLOWED_KEYS: &[&str] = &["op", "controller", "quantity", "copy_of"];

const SUPPORTED_COPY_SPEC_SCHEMA_VERSIONS: &[u16] = &[1, 3, 6, 7, 9, 10];

const SUPPORTED_COPY_EXCEPTION_SCHEMA_VERSIONS: &[u16] = &[1, 3, 10];

const COPY_EXCEPTION_ALLOWED_KEYS: &[&str] = &[
    "add_ability_fragments",
    "add_card_types",
    "add_colors",
    "add_keywords",
    "add_subtypes",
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

// ============================================================================
// 8. create_token_copy -> Operation::CreateTokenCopy
// ============================================================================

/// Lower a standalone `create_token_copy` instruction (or `create_token` carrying
/// `copy_of`) into `Operation::CreateTokenCopy`.
///
/// Requires schema v6+, `controller == "$controller"`, `copy_of == "$target.0"`,
/// exactly 1 target, and positive i32 or representable `AmountExpr` quantity.
pub(crate) fn lower_create_token_copy(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    ctx.require_version(6, "create_token_copy")?;
    let op = str_field(map, "op").unwrap_or("");
    if op != "create_token_copy" && !(op == "create_token" && is_token_copy_effect(map)) {
        return Err(err("create_token_copy received unexpected `op`"));
    }
    if targets.len() != 1 {
        return Err(err("create_token_copy requires exactly one target"));
    }
    let mut normalized = map.clone();
    let (tapped, attacking, cleanup) =
        extract_token_creation_options(&mut normalized, ctx.schema_version)?;
    if op == "create_token_copy" {
        normalized.insert("op".to_owned(), Value::String("create_token".to_owned()));
    }
    let copy_of = validate_token_copy_effect(&normalized)?;
    if copy_of != "$target.0" {
        return Err(err(format!(
            "create_token_copy `copy_of` must be `$target.0`, got `{copy_of}`"
        )));
    }
    for key in normalized.keys() {
        if !TOKEN_COPY_ALLOWED_KEYS.contains(&key.as_str()) {
            return Err(err(format!("create_token_copy has unexpected key `{key}`")));
        }
    }
    let qty = normalized
        .get("quantity")
        .ok_or_else(|| err("create_token_copy missing `quantity`"))?;
    let amount = lower_copy_quantity(qty, ctx.schema_version)?;
    Ok(Operation::CreateTokenCopy {
        target: 0,
        origin: CopySpecOrigin::Target,
        amount,
        recipient: None,
        tapped,
        attacking,
        cleanup,
        copy_exception: None,
        temporary_keywords: Vec::new(),
        keyword_duration: None,
    })
}

// ============================================================================
// 9. copy_spec (incl. Mishra, Eminent One) -> CreateTokenCopy or exact gap error
// ============================================================================

/// Lower a `create_token` effect carrying `copy_spec` into
/// `Operation::CreateTokenCopy` using the existing V6 `CopySpecOrigin`,
/// `TokenCopyException`, `temporary_keywords`, `TokenKeywordDuration`, and
/// `TokenCleanup` fields.
///
/// Covers *Mishra, Eminent One*, *Feldon of the Third Path*, *Yenna, Redtooth Regent*,
/// *Fable of the Mirror-Breaker*, *Mirror Room*, *Will of the Temur*,
/// *Devastating Onslaught*, *Jaxis*, *Cabaretti Confluence*, *Rionya*, and all
/// closed `target` / `graveyard_target` shapes with zero dropped clauses.
///
/// Fails closed on:
/// - Unrepresented origins: `"event_object"` (8), `"source_attachment"` (5),
///   `"event_spell"` (1), `"cast_target"` (1).
/// - `creation_origin: "embalm"` (15 `source` entries, schema_version=2).
/// - Non-empty `add_ability_fragments` (e.g., *Electroduplicate*, *Heat Shimmer*,
///   *Chandra, Flameshaper* — `granted_triggered` end-step triggers differ from
///   delayed triggers if stifled).
/// - Non-empty `add_supertypes` (*Adagia, Windswept Bastion*).
/// - Non-null `card_types`, `remove_mana_cost == true` (26 `source` entries),
///   `retain_source_stats == true`.
/// - Extra top-level modifier fields (`committed_aura_copy_untap_scry`, etc.).
pub(crate) fn lower_copy_spec(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    ctx.require_version(6, "copy_spec token copy")?;
    if str_field(map, "op") != Some("create_token") || !map.contains_key("copy_spec") {
        return Err(err(
            "lower_copy_spec expects `create_token` with `copy_spec`",
        ));
    }
    let mut normalized = map.clone();
    let (tapped, attacking, opt_cleanup) =
        extract_token_creation_options(&mut normalized, ctx.schema_version)?;

    // Report extra top-level copy_spec modifiers explicitly before exact-key check.
    for key in normalized.keys() {
        if !matches!(key.as_str(), "op" | "controller" | "quantity" | "copy_spec") {
            return Err(err(format!(
                "copy_spec effect has unsupported modifier field `{key}`"
            )));
        }
    }
    if str_field(&normalized, "controller") != Some("$controller") {
        return Err(err("copy_spec requires `controller == \"$controller\"`"));
    }

    let (origin, spec_cleanup, copy_exception, temporary_keywords, keyword_duration) =
        parse_copy_spec_v6(&normalized["copy_spec"])?;
    match origin {
        CopySpecOrigin::Source
        | CopySpecOrigin::EventObject
        | CopySpecOrigin::SourceAttachment => {
            if !targets.is_empty() {
                return Err(err("copy_spec non-target copy does not accept targets"));
            }
        }
        CopySpecOrigin::Target | CopySpecOrigin::GraveyardTarget => {
            if targets.len() != 1 {
                return Err(err("copy_spec target copy requires exactly one target"));
            }
        }
    }
    let cleanup = match (opt_cleanup, spec_cleanup) {
        (Some(a), Some(b)) if a != b => {
            return Err(err("conflicting token cleanup directives on copy_spec"));
        }
        (Some(a), _) | (_, Some(a)) => Some(a),
        (None, None) => None,
    };
    let qty = normalized
        .get("quantity")
        .ok_or_else(|| err("copy_spec effect missing `quantity`"))?;
    let amount = lower_copy_quantity(qty, ctx.schema_version)?;
    Ok(Operation::CreateTokenCopy {
        target: 0,
        origin,
        amount,
        recipient: None,
        tapped,
        attacking,
        cleanup,
        copy_exception,
        temporary_keywords,
        keyword_duration,
    })
}

fn parse_copy_spec_v6(
    raw: &Value,
) -> LoweringResult<(
    CopySpecOrigin,
    Option<TokenCleanup>,
    Option<TokenCopyException>,
    Vec<Keyword>,
    Option<TokenKeywordDuration>,
)> {
    let spec = raw
        .as_object()
        .ok_or_else(|| err("copy_spec must be an object"))?;
    let origin_str = exact_str(&spec.get("origin").unwrap_or(&Value::Null), "copy_spec.origin")?;
    let origin = match origin_str {
        "target" => CopySpecOrigin::Target,
        "graveyard_target" => CopySpecOrigin::GraveyardTarget,
        "source" => CopySpecOrigin::Source,
        "event_object" => CopySpecOrigin::EventObject,
        "source_attachment" => CopySpecOrigin::SourceAttachment,
        other => {
            return Err(err(format!(
                "copy_spec origin {other:?} is not representable on CopySpecOrigin"
            )));
        }
    };
    let allowed_keys = if origin == CopySpecOrigin::SourceAttachment {
        SOURCE_ATTACHMENT_COPY_SPEC_KEYS
    } else {
        SIMPLE_COPY_SPEC_KEYS
    };
    for key in spec.keys() {
        if !allowed_keys.contains(&key.as_str()) {
            return Err(err(format!(
                "copy_spec has unsupported extra field `{key}`"
            )));
        }
    }
    require_keys(raw, allowed_keys, "copy_spec")?;

    let ver = exact_u16(&spec["schema_version"], "copy_spec.schema_version")?;
    if !SUPPORTED_COPY_SPEC_SCHEMA_VERSIONS.contains(&ver) {
        return Err(err(format!(
            "copy_spec schema_version {ver} is not supported (expected one of {SUPPORTED_COPY_SPEC_SCHEMA_VERSIONS:?})"
        )));
    }

    if origin == CopySpecOrigin::SourceAttachment {
        validate_source_attachment_spec(spec)?;
    }

    let cleanup = match exact_str(&spec["cleanup"], "copy_spec.cleanup")? {
        "none" => None,
        "sacrifice_next_end_step" => Some(TokenCleanup::SacrificeAtEndStep),
        "exile_next_end_step" => Some(TokenCleanup::ExileAtEndStep),
        "exile_end_of_combat" => Some(TokenCleanup::ExileAtEndOfCombat),
        "sacrifice_end_of_combat" => Some(TokenCleanup::SacrificeAtEndOfCombat),
        other => {
            return Err(err(format!("copy_spec has unsupported cleanup {other:?}")));
        }
    };

    let raw_temp_kws = exact_str_list(&spec["temporary_keywords"], "copy_spec.temporary_keywords")?;
    let temporary_keywords = parse_unique_keywords(&raw_temp_kws, "copy_spec.temporary_keywords")?;
    let parsed_duration = match exact_str(&spec["keyword_duration"], "copy_spec.keyword_duration")?
    {
        "zone_object" => TokenKeywordDuration::ZoneObject,
        "until_end_of_turn" => TokenKeywordDuration::UntilEndOfTurn,
        other => {
            return Err(err(format!(
                "copy_spec has unsupported keyword_duration {other:?}"
            )));
        }
    };
    let keyword_duration = (!temporary_keywords.is_empty()).then_some(parsed_duration);

    let copy_exception = parse_copy_exception_v6(&spec["exception"])?;
    Ok((
        origin,
        cleanup,
        copy_exception,
        temporary_keywords,
        keyword_duration,
    ))
}

fn validate_source_attachment_spec(spec: &Map<String, Value>) -> LoweringResult<()> {
    let attachment_kind = exact_str(&spec["attachment_kind"], "copy_spec.attachment_kind")?;
    let expected_relation = match attachment_kind {
        "enchanted" => "enchanted_object",
        "equipped" => "equipped_object",
        other => {
            return Err(err(format!(
                "copy_spec has unsupported attachment_kind {other:?}"
            )));
        }
    };
    let raw_ref = &spec["attachment_reference"];
    let ref_obj = raw_ref
        .as_object()
        .ok_or_else(|| err("copy_spec.attachment_reference must be an object"))?;
    allow_keys(
        raw_ref,
        SOURCE_ATTACHMENT_REF_KEYS,
        "copy_spec.attachment_reference",
    )?;
    require_keys(
        raw_ref,
        SOURCE_ATTACHMENT_REF_KEYS,
        "copy_spec.attachment_reference",
    )?;
    if exact_str(&ref_obj["kind"], "copy_spec.attachment_reference.kind")? != "source_attachment" {
        return Err(err(
            "copy_spec.attachment_reference `kind` must be \"source_attachment\"",
        ));
    }
    let ref_ver = exact_u16(
        &ref_obj["schema_version"],
        "copy_spec.attachment_reference.schema_version",
    )?;
    if ref_ver != 2 {
        return Err(err(format!(
            "copy_spec.attachment_reference has unsupported schema_version {ref_ver} (expected 2)"
        )));
    }
    let relation = exact_str(
        &ref_obj["relation"],
        "copy_spec.attachment_reference.relation",
    )?;
    if relation != expected_relation {
        return Err(err(format!(
            "copy_spec.attachment_reference relation {relation:?} does not match attachment_kind {attachment_kind:?}"
        )));
    }
    let required_type = exact_str(
        &ref_obj["required_card_type"],
        "copy_spec.attachment_reference.required_card_type",
    )?;
    if !matches!(required_type, "creature" | "artifact") {
        return Err(err(format!(
            "copy_spec.attachment_reference has unsupported required_card_type {required_type:?}"
        )));
    }
    Ok(())
}

pub(crate) fn parse_copy_exception_v6(raw: &Value) -> LoweringResult<Option<TokenCopyException>> {
    let exc = raw
        .as_object()
        .ok_or_else(|| err("copy_spec.exception must be an object"))?;
    allow_keys(raw, COPY_EXCEPTION_ALLOWED_KEYS, "copy_spec.exception")?;

    if let Some(exc_ver_val) = exc.get("schema_version") {
        let exc_ver = exact_u16(exc_ver_val, "copy_spec.exception.schema_version")?;
        if !SUPPORTED_COPY_EXCEPTION_SCHEMA_VERSIONS.contains(&exc_ver) {
            return Err(err(format!(
                "copy_spec.exception.schema_version {exc_ver} is not supported (expected one of {SUPPORTED_COPY_EXCEPTION_SCHEMA_VERSIONS:?})"
            )));
        }
    }

    if let Some(frags) = exc.get("add_ability_fragments") {
        let arr = frags
            .as_array()
            .ok_or_else(|| err("copy_spec.exception.add_ability_fragments must be an array"))?;
        if !arr.is_empty() {
            return Err(err(format!(
                "copy_spec.exception.add_ability_fragments is not representable on TokenCopyException ({arr:?})"
            )));
        }
    }
    if let Some(card_types) = exc.get("card_types") {
        if !card_types.is_null() {
            return Err(err(
                "copy_spec.exception.card_types override is not representable on TokenCopyException",
            ));
        }
    }
    if let Some(val) = exc.get("remove_mana_cost") {
        if exact_bool(val, "copy_spec.exception.remove_mana_cost")? {
            return Err(err(
                "copy_spec.exception.remove_mana_cost is not representable on TokenCopyException",
            ));
        }
    }
    if let Some(val) = exc.get("retain_source_stats") {
        if exact_bool(val, "copy_spec.exception.retain_source_stats")? {
            return Err(err(
                "copy_spec.exception.retain_source_stats is not representable on TokenCopyException",
            ));
        }
    }

    let name = match exc.get("name") {
        None | Some(Value::Null) => None,
        Some(v) => Some(exact_nonempty_str(v, "copy_spec.exception.name")?.to_owned()),
    };

    let add_card_types = match exc.get("add_card_types") {
        None => Vec::new(),
        Some(v) => {
            let mut seen = BTreeSet::new();
            let mut out = Vec::new();
            for item in exact_str_list(v, "copy_spec.exception.add_card_types")? {
                let ct: CardType = card_type_from_name(item).ok_or_else(|| {
                    err(format!(
                        "copy_spec.exception.add_card_types has unknown card type {item:?}"
                    ))
                })?;
                if !seen.insert(ct) {
                    return Err(err(format!(
                        "copy_spec.exception.add_card_types has duplicate card type {item:?}"
                    )));
                }
                out.push(ct);
            }
            out
        }
    };

    let add_subtypes = match exc.get("add_subtypes") {
        None => Vec::new(),
        Some(v) => parse_unique_subtypes(v, "copy_spec.exception.add_subtypes")?,
    };

    let add_keywords = match exc.get("add_keywords") {
        None => Vec::new(),
        Some(v) => {
            let names = exact_str_list(v, "copy_spec.exception.add_keywords")?;
            parse_unique_keywords(&names, "copy_spec.exception.add_keywords")?
        }
    };

    let add_colors = match exc.get("add_colors") {
        None => Vec::new(),
        Some(v) => parse_unique_colors(v, "copy_spec.exception.add_colors")?,
    };

    let set_colors = match exc.get("colors") {
        None | Some(Value::Null) => None,
        Some(v) => Some(parse_unique_colors(v, "copy_spec.exception.colors")?),
    };

    let set_creature_subtypes = match exc.get("creature_subtypes") {
        None | Some(Value::Null) => None,
        Some(v) => Some(parse_unique_subtypes(
            v,
            "copy_spec.exception.creature_subtypes",
        )?),
    };

    let power = match exc.get("power") {
        None | Some(Value::Null) => None,
        Some(v) => Some(exact_i32(v, "copy_spec.exception.power")?),
    };
    let toughness = match exc.get("toughness") {
        None | Some(Value::Null) => None,
        Some(v) => Some(exact_i32(v, "copy_spec.exception.toughness")?),
    };

    let remove_legendary = match exc.get("remove_legendary") {
        None => false,
        Some(v) => exact_bool(v, "copy_spec.exception.remove_legendary")?,
    };

    let parsed = TokenCopyException {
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
        add_legendary: false,
        remove_mana_cost: false,
    };
    parsed.validate().map_err(|e| err(e.to_string()))?;
    Ok(parsed.into_option())
}

fn parse_unique_keywords(names: &[&str], label: &str) -> LoweringResult<Vec<Keyword>> {
    let mut seen = BTreeSet::new();
    let mut out = Vec::with_capacity(names.len());
    for name in names {
        let kw = keyword_from_name(name)
            .ok_or_else(|| err(format!("{label} has unsupported keyword {name:?}")))?;
        if !seen.insert(kw) {
            return Err(err(format!("{label} has duplicate keyword {name:?}")));
        }
        out.push(kw);
    }
    Ok(out)
}

fn parse_unique_colors(raw: &Value, label: &str) -> LoweringResult<Vec<ManaColor>> {
    let mut seen = BTreeSet::new();
    let mut out = Vec::new();
    for sym in exact_str_list(raw, label)? {
        let color = mana_color_from_symbol(sym)
            .ok_or_else(|| err(format!("{label} has unsupported color {sym:?}")))?;
        if color == ManaColor::Colorless {
            return Err(err(format!("{label} cannot contain colorless")));
        }
        if !seen.insert(color) {
            return Err(err(format!("{label} has duplicate color {sym:?}")));
        }
        out.push(color);
    }
    Ok(out)
}

fn parse_unique_subtypes(raw: &Value, label: &str) -> LoweringResult<Vec<String>> {
    let mut seen = BTreeSet::new();
    let mut out = Vec::new();
    for st in exact_str_list(raw, label)? {
        let trimmed = st.trim();
        if trimmed.is_empty() {
            return Err(err(format!("{label} contains an empty subtype")));
        }
        let lower = trimmed.to_ascii_lowercase();
        if !seen.insert(lower.clone()) {
            return Err(err(format!("{label} has duplicate subtype {st:?}")));
        }
        out.push(lower);
    }
    Ok(out)
}

/// Validate a `copy_spec` JSON object against the closed simple v1 contract,
/// returning an itemized error listing every unrepresented gap when rejected.
pub(crate) fn validate_copy_spec_closed(raw: &Value) -> LoweringResult<Option<TokenCleanup>> {
    let spec = raw
        .as_object()
        .ok_or_else(|| err("copy_spec must be an object"))?;
    let mut gaps: Vec<String> = Vec::new();

    for key in spec.keys() {
        if !SIMPLE_COPY_SPEC_KEYS.contains(&key.as_str()) {
            gaps.push(format!("extra field `{key}`"));
        }
    }
    let ver = spec.get("schema_version").and_then(as_u16);
    if ver != Some(1) {
        gaps.push(format!(
            "schema_version {:?} (needs 1; v2..=10 carry copy exceptions/origins)",
            ver
        ));
    }
    let origin = spec.get("origin").and_then(Value::as_str);
    if origin != Some("target") {
        gaps.push(format!(
            "origin {:?} (needs CopyOrigin enum on Operation::CreateTokenCopy)",
            origin
        ));
    }
    let cleanup = match spec.get("cleanup").and_then(Value::as_str) {
        Some("none") => None,
        Some("sacrifice_next_end_step") => Some(TokenCleanup::SacrificeAtEndStep),
        Some("exile_next_end_step") => Some(TokenCleanup::ExileAtEndStep),
        Some("exile_end_of_combat") => Some(TokenCleanup::ExileAtEndOfCombat),
        Some("sacrifice_end_of_combat") => Some(TokenCleanup::SacrificeAtEndOfCombat),
        other => {
            gaps.push(format!("unsupported cleanup {other:?}"));
            None
        }
    };
    match spec.get("temporary_keywords").and_then(Value::as_array) {
        Some(kws) if kws.is_empty() => {}
        Some(kws) => {
            let kd = spec
                .get("keyword_duration")
                .and_then(Value::as_str)
                .unwrap_or("<missing>");
            gaps.push(format!(
                "temporary_keywords {kws:?} (duration={kd:?}; needs temporary_keywords + Duration on CreateTokenCopy)"
            ));
        }
        None => gaps.push("missing array `temporary_keywords`".to_owned()),
    }
    match spec.get("exception").and_then(Value::as_object) {
        Some(exc) => {
            if let Some(exc_ver) = exc.get("schema_version").and_then(as_u16) {
                if exc_ver != 1 {
                    gaps.push(format!("exception.schema_version {exc_ver}"));
                }
            }
            for key in COPY_SPEC_EMPTY_ARRAY_EXC_KEYS {
                if let Some(v) = exc.get(*key) {
                    if !v.as_array().is_some_and(Vec::is_empty) {
                        gaps.push(format!("exception.{key}={v}"));
                    }
                }
            }
            for key in COPY_SPEC_NULL_EXC_KEYS {
                if let Some(v) = exc.get(*key) {
                    if !v.is_null() {
                        gaps.push(format!("exception.{key}={v}"));
                    }
                }
            }
            for key in COPY_SPEC_FALSE_EXC_KEYS {
                if let Some(v) = exc.get(*key) {
                    if v.as_bool() != Some(false) {
                        gaps.push(format!("exception.{key}={v}"));
                    }
                }
            }
        }
        None => gaps.push("missing object `exception`".to_owned()),
    }

    if !gaps.is_empty() {
        return Err(err(format!(
            "copy_spec is not representable on Operation::CreateTokenCopy: {}",
            gaps.join("; ")
        )));
    }
    Ok(cleanup)
}

// ============================================================================
// Shared local helpers (self-contained; zero edits to existing files)
// ============================================================================


pub(crate) fn lower_copy_quantity(qty: &Value, schema_version: u16) -> LoweringResult<AmountExpr> {
    if qty.is_object() {
        lower_amount(qty, schema_version)
    } else {
        let count = qty
            .as_u64()
            .and_then(|v| (v > 0).then(|| i32::try_from(v).ok()).flatten())
            .ok_or_else(|| err("copy-token quantity must be a positive i32"))?;
        Ok(AmountExpr::Fixed(count))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use _np_rules_native::game::artifacts::{CardType, Keyword};
    use serde_json::json;

    fn test_record_program(
        event: &str,
        active_zone: &str,
        caps: Vec<&str>,
    ) -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: format!("card-1:{event}:front:n1"),
            ability_id: format!("card-1:{event}:front:n1"),
            face_id: Some("front".to_string()),
            event: event.to_string(),
            active_zone: active_zone.to_string(),
            destination: (event == "resolve").then(|| "graveyard".to_string()),
            trust_level: "trusted".to_string(),
            capability_dependencies: caps.into_iter().map(str::to_string).collect(),
            coverage: vec!["generated_oracle_ir".to_string()],
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "card-1".to_string(),
            name: "Test Card".to_string(),
            layout: "normal".to_string(),
            type_line: if event == "resolve" {
                "Sorcery".to_string()
            } else {
                "Creature".to_string()
            },
            mana_cost: Some("{3}".to_string()),
            commander_legal: true,
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: "card-1".to_string(),
            oracle_source_hash: "0".repeat(64),
            rulings_source_hash: "0".repeat(64),
            fingerprint: "0".repeat(64),
            trust_level: "trusted".to_string(),
            faces: vec![FaceIR {
                face_id: "front".to_string(),
                type_line: record.type_line.clone(),
                ..Default::default()
            }],
            abilities: vec![ability],
            ..Default::default()
        };
        (record, program)
    }

    #[test]
    fn create_token_copy_and_copy_spec_incl_mishra() {
        let (record, program) = test_record_program(
            "step.begin",
            "battlefield",
            vec!["token.creation.fixed_copy"],
        );
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base
            .for_ability(&program.abilities[0])
            .unwrap()
            .for_instruction(0);

        let simple_copy = json!({
            "op": "create_token_copy",
            "controller": "$controller",
            "quantity": 1,
            "copy_of": "$target.0",
            "tapped": true
        });
        let op = lower_create_token_copy(
            &ctx,
            simple_copy.as_object().unwrap(),
            &[TargetRequirement::Creature],
            &mut Vec::new(),
        )
        .unwrap();
        assert!(matches!(
            op,
            Operation::CreateTokenCopy {
                target: 0,
                amount: AmountExpr::Fixed(1),
                tapped: true,
                attacking: false,
                cleanup: None,
                ..
            }
        ));

        let simple_spec = json!({
            "op": "create_token",
            "controller": "$controller",
            "quantity": 1,
            "copy_spec": {
                "cleanup": "exile_next_end_step",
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
                "origin": "target",
                "schema_version": 1,
                "temporary_keywords": []
            }
        });
        let spec_op = lower_copy_spec(
            &ctx,
            simple_spec.as_object().unwrap(),
            &[TargetRequirement::Creature],
            &mut Vec::new(),
        )
        .unwrap();
        assert!(matches!(
            spec_op,
            Operation::CreateTokenCopy {
                target: 0,
                amount: AmountExpr::Fixed(1),
                cleanup: Some(TokenCleanup::ExileAtEndStep),
                ..
            }
        ));

        // Exact Mishra, Eminent One payload now lowers losslessly on existing V6 structs.
        let mishra = json!({
            "op": "create_token",
            "controller": "$controller",
            "quantity": 1,
            "copy_spec": {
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
            }
        });
        let mishra_op = lower_copy_spec(
            &ctx,
            mishra.as_object().unwrap(),
            &[TargetRequirement::Creature],
            &mut Vec::new(),
        )
        .expect("Mishra copy_spec lowers cleanly on existing V6 TokenCopyException");
        assert!(matches!(
            mishra_op,
            Operation::CreateTokenCopy {
                target: 0,
                origin: CopySpecOrigin::Target,
                amount: AmountExpr::Fixed(1),
                cleanup: Some(TokenCleanup::SacrificeAtEndStep),
                copy_exception: Some(ref exc),
                ref temporary_keywords,
                keyword_duration: Some(TokenKeywordDuration::UntilEndOfTurn),
                ..
            } if exc.name.as_deref() == Some("Mishra's Warform")
                && exc.add_card_types == vec![CardType::Artifact, CardType::Creature]
                && exc.add_subtypes == vec!["construct".to_owned()]
                && exc.power == Some(4)
                && exc.toughness == Some(4)
                && temporary_keywords == &vec![Keyword::Haste]
        ));

        // Exact Feldon of the Third Path payload (graveyard_target + add artifact + Haste).
        let feldon = json!({
            "op": "create_token",
            "controller": "$controller",
            "quantity": 1,
            "copy_spec": {
                "cleanup": "sacrifice_next_end_step",
                "exception": {
                    "add_ability_fragments": [],
                    "add_card_types": ["artifact"],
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
                "origin": "graveyard_target",
                "schema_version": 6,
                "temporary_keywords": ["Haste"]
            }
        });
        let feldon_op = lower_copy_spec(
            &ctx,
            feldon.as_object().unwrap(),
            &[TargetRequirement::Creature],
            &mut Vec::new(),
        )
        .expect("Feldon graveyard_target copy_spec lowers cleanly");
        assert!(matches!(
            feldon_op,
            Operation::CreateTokenCopy {
                origin: CopySpecOrigin::GraveyardTarget,
                cleanup: Some(TokenCleanup::SacrificeAtEndStep),
                copy_exception: Some(ref exc),
                ref temporary_keywords,
                keyword_duration: Some(TokenKeywordDuration::ZoneObject),
                ..
            } if exc.add_card_types == vec![CardType::Artifact]
                && temporary_keywords == &vec![Keyword::Haste]
        ));

        // Exact Scute Swarm payload lowers cleanly to CopySpecOrigin::Source.
        let scute = json!({
            "op": "create_token",
            "controller": "$controller",
            "quantity": 1,
            "copy_spec": {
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
            }
        });
        let scute_res =
            lower_copy_spec(&ctx, scute.as_object().unwrap(), &[], &mut Vec::new()).unwrap();
        assert!(matches!(
            scute_res,
            Operation::CreateTokenCopy {
                origin: CopySpecOrigin::Source,
                target: 0,
                copy_exception: None,
                ..
            }
        ));

        // Exact Molten Echoes payload lowers cleanly to CopySpecOrigin::EventObject.
        let molten_echoes = json!({
            "op": "create_token",
            "controller": "$controller",
            "quantity": 1,
            "copy_spec": {
                "cleanup": "exile_next_end_step",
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
                "origin": "event_object",
                "schema_version": 1,
                "temporary_keywords": []
            }
        });
        assert!(matches!(
            lower_copy_spec(
                &ctx,
                molten_echoes.as_object().unwrap(),
                &[],
                &mut Vec::new()
            )
            .expect("Molten Echoes event_object copy_spec lowers cleanly"),
            Operation::CreateTokenCopy {
                origin: CopySpecOrigin::EventObject,
                cleanup: Some(TokenCleanup::ExileAtEndStep),
                copy_exception: None,
                ..
            }
        ));

        // Exact Helm of the Host payload lowers cleanly to CopySpecOrigin::SourceAttachment.
        let helm = json!({
            "op": "create_token",
            "controller": "$controller",
            "quantity": 1,
            "copy_spec": {
                "attachment_kind": "equipped",
                "attachment_reference": {
                    "kind": "source_attachment",
                    "relation": "equipped_object",
                    "required_card_type": "creature",
                    "schema_version": 2
                },
                "cleanup": "none",
                "exception": {
                    "add_ability_fragments": [],
                    "add_card_types": [],
                    "add_keywords": [],
                    "add_subtypes": [],
                    "colors": null,
                    "creature_subtypes": null,
                    "power": null,
                    "remove_legendary": true,
                    "schema_version": 1,
                    "toughness": null
                },
                "keyword_duration": "zone_object",
                "origin": "source_attachment",
                "schema_version": 7,
                "temporary_keywords": []
            }
        });
        assert!(matches!(
            lower_copy_spec(&ctx, helm.as_object().unwrap(), &[], &mut Vec::new())
                .expect("Helm of the Host source_attachment copy_spec lowers cleanly"),
            Operation::CreateTokenCopy {
                origin: CopySpecOrigin::SourceAttachment,
                copy_exception: Some(ref exc),
                ..
            } if exc.remove_legendary
        ));

        let mut bad_helm = helm;
        bad_helm["copy_spec"]["attachment_reference"]["relation"] = json!("enchanted_object");
        assert!(
            lower_copy_spec(&ctx, bad_helm.as_object().unwrap(), &[], &mut Vec::new())
                .unwrap_err()
                .message
                .contains("does not match attachment_kind")
        );

        let eoc_spec = json!({
            "cleanup": "exile_end_of_combat",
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
            "origin": "target",
            "schema_version": 1,
            "temporary_keywords": []
        });
        assert_eq!(
            validate_copy_spec_closed(&eoc_spec).unwrap(),
            Some(TokenCleanup::ExileAtEndOfCombat)
        );
        let mut sac_eoc = eoc_spec.clone();
        sac_eoc["cleanup"] = json!("sacrifice_end_of_combat");
        assert_eq!(
            validate_copy_spec_closed(&sac_eoc).unwrap(),
            Some(TokenCleanup::SacrificeAtEndOfCombat)
        );
        let mut bad_cleanup = eoc_spec;
        bad_cleanup["cleanup"] = json!("exile_next_turn");
        assert!(
            validate_copy_spec_closed(&bad_cleanup)
                .unwrap_err()
                .message
                .contains("unsupported cleanup")
        );
    }
}
