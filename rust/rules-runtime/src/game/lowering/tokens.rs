//! Lower closed fixed creature, artifact-creature (e.g. Germ), and predefined
//! ability token definitions (Treasure, Gold, Food, Clue, Map, Shard).
//!
//! Uses `crate::game::artifacts::token::PREDEFINED_TOKENS` as the single
//! declarative source of truth and aligns byte-for-byte with
//! `artifacts::token::is_exact_ability_token` and `validate_for_pack`.

use ring::digest::{SHA256, digest};
use serde_json::{Map, Value};
use std::collections::BTreeSet;
use std::fmt::Write as _;

use super::context::{
    LoweringContext, LoweringError, LoweringResult, allow_keys, exact_str, is_version_one,
    mana_color_from_symbol, require_keys,
};
use super::input::parse_type_line;
use crate::game::artifacts::activation::{
    ActivationAccess, ActivationCost, ActivationResult, ActivationSpec, ManaColorDomain, ManaOutput,
};
use crate::game::artifacts::library::LibraryInstruction;
use crate::game::artifacts::object_predicate::{ControllerRelation, ObjectPredicate};
use crate::game::artifacts::token::{
    PredefinedTokenKind, TokenDefinition, predefined_token_by_profile,
};
use crate::game::artifacts::instruction::TokenCleanup;
use crate::game::artifacts::{
    AbilityDefinition, AbilityKind, CardId, CardType, Keyword, ManaColor, ManaCost, Operation,
    TargetRequirement,
};
use crate::game::state::Zone;

const FIXED_TOKEN_KEYS: &[&str] = &["op", "controller", "name", "quantity", "characteristics"];
const OPTIONAL_DEFAULT_FALSE_FLAGS: &[&str] = &["tapped", "attacking"];
const BLOCKED_CREATION_FLAGS: &[(&str, &str)] = &[
    (
        "tapped",
        "create_token with `tapped: true` must be stripped into Operation::CreateToken* options before lowering TokenDefinition",
    ),
    (
        "attacking",
        "create_token with `attacking: true` must be stripped into Operation::CreateToken* options before lowering TokenDefinition",
    ),
    (
        "token_cleanup",
        "create_token with `token_cleanup` must be stripped into Operation::CreateToken* options before lowering TokenDefinition",
    ),
    (
        "sacrifice_at_end_of_turn",
        "create_token with temporary sacrifice must be stripped into Operation::CreateToken* cleanup before lowering TokenDefinition",
    ),
    (
        "sacrificed_at_end_step",
        "create_token with temporary sacrifice must be stripped into Operation::CreateToken* cleanup before lowering TokenDefinition",
    ),
    (
        "exile_at_end_of_turn",
        "create_token with temporary exile must be stripped into Operation::CreateToken* cleanup before lowering TokenDefinition",
    ),
    (
        "exiled_at_end_step",
        "create_token with temporary exile must be stripped into Operation::CreateToken* cleanup before lowering TokenDefinition",
    ),
    (
        "copy_of",
        "copy-token creation is lowered directly as Operation::CreateTokenCopy rather than a static TokenDefinition",
    ),
    (
        "copy_token",
        "copy-token creation is lowered directly as Operation::CreateTokenCopy rather than a static TokenDefinition",
    ),
];
const TOKEN_COPY_ALLOWED_KEYS: &[&str] = &["op", "controller", "quantity", "copy_of"];
const CREATURE_REQUIRED_KEYS: &[&str] = &[
    "type_line",
    "colors",
    "power",
    "toughness",
    "literal_token_name_version",
];
const CREATURE_ALLOWED_KEYS: &[&str] = &[
    "type_line",
    "colors",
    "power",
    "toughness",
    "literal_token_name_version",
    "keywords",
];
const PREDEFINED_KEYS: &[&str] = &[
    "type_line",
    "literal_token_name_version",
    "activated_ability_profile",
    "display_text",
];

fn canonical_write(value: &Value, bytes: &mut Vec<u8>) -> serde_json::Result<()> {
    match value {
        Value::Object(map) => {
            bytes.push(b'{');
            let mut fields: Vec<_> = map.iter().collect();
            fields.sort_unstable_by(|(left, _), (right, _)| left.cmp(right));
            for (index, (key, val)) in fields.into_iter().enumerate() {
                if index != 0 {
                    bytes.push(b',');
                }
                serde_json::to_writer(&mut *bytes, key)?;
                bytes.push(b':');
                canonical_write(val, bytes)?;
            }
            bytes.push(b'}');
            Ok(())
        }
        Value::Array(values) => {
            bytes.push(b'[');
            for (index, val) in values.iter().enumerate() {
                if index != 0 {
                    bytes.push(b',');
                }
                canonical_write(val, bytes)?;
            }
            bytes.push(b']');
            Ok(())
        }
        _ => serde_json::to_writer(bytes, value),
    }
}

/// Compute `TokenDefinition::definition_sha256` matching `artifacts::fingerprint(token, "definition_sha256")`
/// byte-for-byte.
fn compute_definition_sha256(token: &TokenDefinition) -> LoweringResult<String> {
    let mut payload = serde_json::to_value(token)
        .map_err(|err| LoweringError::native(format!("cannot serialize token definition: {err}")))?;
    if let Some(obj) = payload.as_object_mut() {
        obj.remove("definition_sha256");
    }
    let mut canonical = Vec::new();
    canonical_write(&payload, &mut canonical)
        .map_err(|err| LoweringError::native(format!("cannot canonicalize token definition: {err}")))?;
    let hash = digest(&SHA256, &canonical);
    let mut hex = String::with_capacity(64);
    for byte in hash.as_ref() {
        write!(hex, "{byte:02x}").expect("writing to String succeeds");
    }
    Ok(hex)
}

fn token_id_for_context(ctx: &LoweringContext<'_>) -> LoweringResult<(CardId, String)> {
    if ctx.schema_version < 2 {
        return Err(LoweringError::native(
            "derived token needs an admitted versioned instruction scope",
        ));
    }
    if ctx.current_mode.is_some() {
        return Err(LoweringError::native(
            "modal derivative identity requires an independently supported parent namespace",
        ));
    }
    let ability = ctx.current_ability.ok_or_else(|| {
        LoweringError::native("derived token requires an active parent ability")
    })?;
    let root = ctx.current_instruction_index.ok_or_else(|| {
        LoweringError::native("derived token requires an active parent instruction index")
    })?;
    let parent_ability = ability.key.clone();
    Ok((format!("token:{parent_ability}:{root}"), parent_ability))
}

fn check_closed_fixed_effect<'a>(raw: &'a Value) -> LoweringResult<(&'a Map<String, Value>, &'a str)> {
    let map = require_keys(raw, FIXED_TOKEN_KEYS, "fixed token effect")?;
    for (flag, reason) in BLOCKED_CREATION_FLAGS {
        if let Some(value) = map.get(*flag) {
            if OPTIONAL_DEFAULT_FALSE_FLAGS.contains(flag) && value.as_bool() == Some(false) {
                continue;
            }
            return Err(LoweringError::native(*reason));
        }
    }
    for key in map.keys() {
        if !FIXED_TOKEN_KEYS.contains(&key.as_str())
            && !OPTIONAL_DEFAULT_FALSE_FLAGS.contains(&key.as_str())
        {
            return Err(LoweringError::native(format!(
                "fixed token effect has unexpected key {key:?}"
            )));
        }
    }
    if map["op"].as_str() != Some("create_token")
        || map["controller"].as_str() != Some("$controller")
    {
        return Err(LoweringError::native(
            "fixed token effect must be an ordinary controller create_token",
        ));
    }
    let name = exact_str(&map["name"], "token name")?;
    if name.trim().is_empty() {
        return Err(LoweringError::native("token name must be non-empty"));
    }
    let quantity = map["quantity"].as_u64().ok_or_else(|| {
        LoweringError::native("fixed token quantity must be a positive integer")
    })?;
    if quantity == 0 || quantity > u32::MAX as u64 {
        return Err(LoweringError::native(
            "fixed token quantity is out of native u32 bounds",
        ));
    }
    let chars = map["characteristics"].as_object().ok_or_else(|| {
        LoweringError::native("fixed token characteristics must be an object")
    })?;
    Ok((chars, name))
}

fn parse_printed_i32(value: &Value, label: &str) -> LoweringResult<i32> {
    let raw = exact_str(value, label)?;
    let parsed: i32 = raw
        .parse()
        .map_err(|_| LoweringError::native(format!("invalid printed token {label} {raw:?}")))?;
    if parsed.to_string() != raw {
        return Err(LoweringError::native(format!(
            "non-canonical printed token {label} {raw:?}"
        )));
    }
    Ok(parsed)
}

fn parse_unique_colors(value: &Value) -> LoweringResult<Vec<ManaColor>> {
    let items = value
        .as_array()
        .ok_or_else(|| LoweringError::native("token colors must be an array"))?;
    let mut colors = Vec::with_capacity(items.len());
    let mut seen = BTreeSet::new();
    for item in items {
        let sym = exact_str(item, "token color")?;
        let color = mana_color_from_symbol(sym).ok_or_else(|| {
            LoweringError::native(format!("unsupported token color {sym:?}"))
        })?;
        if color == ManaColor::Colorless {
            return Err(LoweringError::native(
                "token colors list cannot contain colorless",
            ));
        }
        if !seen.insert(color) {
            return Err(LoweringError::native(format!(
                "duplicate token color {sym:?}"
            )));
        }
        colors.push(color);
    }
    Ok(colors)
}

#[allow(clippy::too_many_arguments)]
fn finalize_token(
    ctx: &LoweringContext<'_>,
    id: CardId,
    parent_ability: String,
    name: &str,
    card_types: Vec<CardType>,
    subtypes: Vec<String>,
    colors: Vec<ManaColor>,
    power: Option<i32>,
    toughness: Option<i32>,
    keywords: Vec<Keyword>,
    abilities: Vec<AbilityDefinition>,
) -> LoweringResult<TokenDefinition> {
    let mut token = TokenDefinition {
        id,
        parent_card: ctx.record.oracle_id.clone(),
        parent_ability,
        instruction_path: None,
        definition_sha256: String::new(),
        name: name.to_string(),
        card_types,
        subtypes,
        colors,
        power,
        toughness,
        keywords,
        abilities,
    };
    if !token.validate_for_pack(ctx.schema_version) {
        return Err(LoweringError::native(
            "lowered token definition failed artifacts::token::validate_for_pack",
        ));
    }
    token.definition_sha256 = compute_definition_sha256(&token)?;
    Ok(token)
}

fn any_color_mana_result() -> ActivationResult {
    ActivationResult::Mana(ManaOutput::OneFrom(ManaColorDomain::FixedColors(vec![
        ManaColor::White,
        ManaColor::Blue,
        ManaColor::Black,
        ManaColor::Red,
        ManaColor::Green,
    ])))
}

fn zero_or_generic_cost(generic: u16, tap_source: bool) -> ActivationCost {
    ActivationCost {
        mana: ManaCost {
            generic,
            colored: [0; 6],
        },
        tap_source,
        sacrifice_source: true,
        life_payment: 0,
        loyalty_delta: None,
        crew_power: None,
    }
}

fn lower_predefined_ability_token(
    ctx: &LoweringContext<'_>,
    chars: &Map<String, Value>,
    name: &str,
    raw_chars: &Value,
) -> LoweringResult<TokenDefinition> {
    let profile_name = exact_str(&chars["activated_ability_profile"], "activated_ability_profile")?;
    let spec = predefined_token_by_profile(profile_name).ok_or_else(|| {
        LoweringError::native(format!(
            "unsupported predefined token activated ability profile {profile_name:?}"
        ))
    })?;
    if let PredefinedTokenKind::Blocked { reason } = spec.kind {
        return Err(LoweringError::native(reason));
    }
    if spec.kind == PredefinedTokenKind::FixedCreature {
        return Err(LoweringError::native(spec.error));
    }
    ctx.require_version(spec.min_version, spec.type_line)?;
    require_keys(raw_chars, PREDEFINED_KEYS, "predefined token characteristics")?;
    allow_keys(raw_chars, PREDEFINED_KEYS, "predefined token characteristics")?;
    if chars["type_line"].as_str() != Some(spec.type_line)
        || !is_version_one(&chars["literal_token_name_version"])
        || chars["display_text"].as_str() != Some(spec.display_text)
        || !ctx.has_capability("token.creation.fixed_definition")
        || !ctx.has_capability(spec.capability)
    {
        return Err(LoweringError::native(spec.error));
    }

    let (token_id, parent_ability) = token_id_for_context(ctx)?;
    let (targets, instructions, result) = match spec.subtype {
        "treasure" | "gold" => (Vec::new(), Vec::new(), any_color_mana_result()),
        "food" => (
            Vec::new(),
            vec![Operation::GainLife { amount: 3 }],
            ActivationResult::Stack,
        ),
        "clue" => (
            Vec::new(),
            vec![Operation::Draw { amount: 1 }],
            ActivationResult::Stack,
        ),
        "map" => (
            vec![TargetRequirement::Object {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: ControllerRelation::ContextController,
                    types_any: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                },
            }],
            vec![Operation::Library {
                instruction: LibraryInstruction::Explore { target: Some(0) },
            }],
            ActivationResult::Stack,
        ),
        "shard" => (
            Vec::new(),
            vec![
                Operation::Library {
                    instruction: LibraryInstruction::Scry { count: 1 },
                },
                Operation::Draw { amount: 1 },
            ],
            ActivationResult::Stack,
        ),
        _ => unreachable!("closed predefined ability token set"),
    };

    let ability = AbilityDefinition {
        id: format!("{token_id}:{}", spec.ability_suffix),
        kind: AbilityKind::Activated {
            activation: ActivationSpec {
                access: ActivationAccess::BattlefieldController,
                timing: spec.timing,
                cost: zero_or_generic_cost(spec.generic, spec.tap_source),
                result,
                spend_restriction: None,
                requirements: Default::default(),
            },
        },
        targets,
        instructions,
        costs: None,
        modes: Vec::new(),
        mode_count: None,
        target_groups: Vec::new(),
    };

    finalize_token(
        ctx,
        token_id,
        parent_ability,
        name,
        spec.card_types.to_vec(),
        vec![spec.subtype.to_string()],
        Vec::new(),
        None,
        None,
        Vec::new(),
        vec![ability],
    )
}

fn lower_fixed_creature_token(
    ctx: &LoweringContext<'_>,
    chars: &Map<String, Value>,
    name: &str,
    raw_chars: &Value,
) -> LoweringResult<TokenDefinition> {
    if !ctx.has_capability("token.creation.fixed_definition") {
        return Err(LoweringError::native(
            "fixed creature token lacks token.creation.fixed_definition capability",
        ));
    }
    require_keys(raw_chars, CREATURE_REQUIRED_KEYS, "creature token characteristics")?;
    allow_keys(raw_chars, CREATURE_ALLOWED_KEYS, "creature token characteristics")?;
    if !is_version_one(&chars["literal_token_name_version"]) {
        return Err(LoweringError::native(
            "unsupported literal_token_name_version on fixed token",
        ));
    }

    let raw_type_line = exact_str(&chars["type_line"], "token type_line")?;
    let normalized_type_line = if ctx.schema_version >= 4
        && raw_type_line.starts_with("Token ")
        && raw_type_line.contains(" \u{fffd} ")
        && raw_type_line.matches('\u{fffd}').count() == 1
    {
        raw_type_line.replacen(" \u{fffd} ", " \u{2014} ", 1)
    } else {
        raw_type_line.to_string()
    };

    // Enforce closed leading `Token` header and exact known types before calling `parse_type_line`.
    let head = normalized_type_line
        .replace('\u{2013}', "\u{2014}")
        .split('\u{2014}')
        .next()
        .unwrap_or("")
        .to_ascii_lowercase();
    let head_tokens: Vec<&str> = head.split_whitespace().collect();
    if head_tokens.first().copied() != Some("token") {
        return Err(LoweringError::native(format!(
            "fixed token type_line must begin with 'Token': {raw_type_line:?}"
        )));
    }

    let (supertypes, raw_types, raw_subtypes) = parse_type_line(&normalized_type_line);
    if supertypes.iter().any(|s| s != "token") {
        return Err(LoweringError::native(format!(
            "unsupported supertype on fixed token type_line {raw_type_line:?}"
        )));
    }
    // `parse_type_line` leaves "token" in `raw_types` since it's not a card supertype.
    let type_tokens: Vec<String> = raw_types
        .into_iter()
        .filter(|token| token != "token")
        .collect();
    if head_tokens.len() != 1 + type_tokens.len() {
        return Err(LoweringError::native(format!(
            "unexpected token type header in {raw_type_line:?}"
        )));
    }

    let card_types = ctx.parse_card_types(&type_tokens)?;
    let valid_types = card_types == [CardType::Creature]
        || (ctx.schema_version >= 5
            && (card_types == [CardType::Creature, CardType::Artifact]
                || card_types == [CardType::Artifact, CardType::Creature]));
    if !valid_types {
        return Err(LoweringError::native(format!(
            "unsupported fixed token card types in {raw_type_line:?}"
        )));
    }
    let mut card_types = card_types;
    // Match `artifacts::token::validate_for_pack`: `[Artifact, Creature]` order for artifact creatures.
    if card_types.contains(&CardType::Artifact) && card_types.contains(&CardType::Creature) {
        card_types = vec![CardType::Artifact, CardType::Creature];
    }

    if raw_subtypes.is_empty() || raw_subtypes.iter().any(|s| s.trim().is_empty()) {
        return Err(LoweringError::native(
            "fixed creature token requires at least one non-empty subtype",
        ));
    }
    let mut subtypes = raw_subtypes;
    subtypes.sort();
    subtypes.dedup();
    if subtypes.len()
        != normalized_type_line
            .split_once(['\u{2014}', '\u{2013}', '-'])
            .map(|(_, tail)| tail.split_whitespace().count())
            .unwrap_or(0)
    {
        return Err(LoweringError::native(
            "fixed creature token subtypes must be unique",
        ));
    }

    let power = parse_printed_i32(&chars["power"], "power")?;
    let toughness = parse_printed_i32(&chars["toughness"], "toughness")?;
    let colors = parse_unique_colors(&chars["colors"])?;

    let keywords = match chars.get("keywords") {
        None => Vec::new(),
        Some(value) => {
            let items = value
                .as_array()
                .ok_or_else(|| LoweringError::native("token keywords must be an array"))?;
            let mut names = Vec::with_capacity(items.len());
            for item in items {
                names.push(exact_str(item, "token keyword")?);
            }
            let parsed = LoweringContext::parse_keywords(names.iter().copied())?;
            if parsed.len() != names.len() {
                return Err(LoweringError::native("duplicate token keyword"));
            }
            if parsed.iter().any(|kw| kw.requires_v6()) && ctx.schema_version < 6 {
                return Err(LoweringError::native("token keyword requires schema-v6"));
            }
            parsed
        }
    };

    let (token_id, parent_ability) = token_id_for_context(ctx)?;
    finalize_token(
        ctx,
        token_id,
        parent_ability,
        name,
        card_types,
        subtypes,
        colors,
        Some(power),
        Some(toughness),
        keywords,
        Vec::new(),
    )
}

/// Return `true` if the `create_token` JSON object carries a copy-token selector.
pub(super) fn is_token_copy_effect(map: &Map<String, Value>) -> bool {
    map.contains_key("copy_of") || map.contains_key("copy_token")
}

/// Validate a copy-token effect after creation options (`tapped`, `attacking`,
/// cleanup) have been extracted, returning the `copy_of` reference string.
pub(super) fn validate_token_copy_effect(map: &Map<String, Value>) -> LoweringResult<&str> {
    if map.contains_key("copy_token") {
        return Err(LoweringError::native(
            "unsupported `copy_token` field; expected closed `copy_of` reference",
        ));
    }
    for key in map.keys() {
        if !TOKEN_COPY_ALLOWED_KEYS.contains(&key.as_str()) {
            return Err(LoweringError::native(format!(
                "copy-token effect has unexpected key {key:?}"
            )));
        }
    }
    if map.get("op").and_then(Value::as_str) != Some("create_token")
        || map.get("controller").and_then(Value::as_str) != Some("$controller")
    {
        return Err(LoweringError::native(
            "copy-token effect must be a controller `create_token`",
        ));
    }
    let target = map
        .get("copy_of")
        .ok_or_else(|| LoweringError::native("copy-token effect requires `copy_of`"))?;
    let binding = exact_str(target, "copy_of")?;
    if binding.trim().is_empty() {
        return Err(LoweringError::native("copy_of reference must be non-empty"));
    }
    Ok(binding)
}

/// Parse a closed `CreatedTokenCleanupSpec` JSON object into `TokenCleanup`.
pub(super) fn parse_token_cleanup(value: &Value) -> LoweringResult<TokenCleanup> {
    let map = require_keys(
        value,
        &["kind", "schema_version", "action", "timing"],
        "token_cleanup",
    )?;
    allow_keys(
        value,
        &["kind", "schema_version", "action", "timing"],
        "token_cleanup",
    )?;
    if map["kind"].as_str() != Some("created_token_cleanup")
        || !is_version_one(&map["schema_version"])
    {
        return Err(LoweringError::native(
            "token_cleanup requires kind `created_token_cleanup` and schema_version 1",
        ));
    }
    let action = exact_str(&map["action"], "token_cleanup.action")?;
    let timing = exact_str(&map["timing"], "token_cleanup.timing")?;
    match (action, timing) {
        ("sacrifice", "next_end_step" | "controller_next_end_step") => {
            Ok(TokenCleanup::SacrificeAtEndStep)
        }
        ("exile", "next_end_step" | "controller_next_end_step") => {
            Ok(TokenCleanup::ExileAtEndStep)
        }
        ("sacrifice", "end_of_combat") => Ok(TokenCleanup::SacrificeAtEndOfCombat),
        ("exile", "end_of_combat") => Ok(TokenCleanup::ExileAtEndOfCombat),
        _ => Err(LoweringError::native(format!(
            "unsupported token_cleanup action/timing ({action:?}, {timing:?})"
        ))),
    }
}

/// Extract and strip operation-level token creation options (`tapped`, `attacking`,
/// `cleanup`) from a normalized `create_token` JSON object before calling
/// [`lower_fixed_token`] or [`validate_token_copy_effect`].
///
/// Any non-default option (`tapped: true`, `attacking: true`, or `Some(cleanup)`)
/// requires `schema_version >= 6`.
pub(super) fn extract_token_creation_options(
    map: &mut Map<String, Value>,
    schema_version: u16,
) -> LoweringResult<(bool, bool, Option<TokenCleanup>)> {
    let take_bool = |m: &mut Map<String, Value>, key: &str| -> LoweringResult<Option<bool>> {
        match m.remove(key) {
            None => Ok(None),
            Some(v) => v.as_bool().map(Some).ok_or_else(|| {
                LoweringError::native(format!("token option `{key}` must be a boolean"))
            }),
        }
    };

    let tapped = take_bool(map, "tapped")?.unwrap_or(false);
    let attacking = take_bool(map, "attacking")?.unwrap_or(false);

    let mut cleanup: Option<TokenCleanup> = None;
    let mut set_cleanup = |next: TokenCleanup| -> LoweringResult<()> {
        if let Some(prev) = cleanup {
            if prev != next {
                return Err(LoweringError::native(
                    "conflicting token cleanup directives on create_token",
                ));
            }
        }
        cleanup = Some(next);
        Ok(())
    };

    if let Some(raw_cleanup) = map.remove("token_cleanup") {
        set_cleanup(parse_token_cleanup(&raw_cleanup)?)?;
    }
    for (flag, action) in [
        ("sacrifice_at_end_of_turn", TokenCleanup::SacrificeAtEndStep),
        ("sacrificed_at_end_step", TokenCleanup::SacrificeAtEndStep),
        ("exile_at_end_of_turn", TokenCleanup::ExileAtEndStep),
        ("exiled_at_end_step", TokenCleanup::ExileAtEndStep),
    ] {
        if take_bool(map, flag)? == Some(true) {
            set_cleanup(action)?;
        }
    }

    if (tapped || attacking || cleanup.is_some()) && schema_version < 6 {
        return Err(LoweringError::native(
            "token creation options (tapped, attacking, cleanup) require schema version 6+",
        ));
    }
    Ok((tapped, attacking, cleanup))
}

/// Lower any closed fixed token definition (creature, artifact creature such as Germ,
/// or predefined ability token: Treasure, Gold, Food, Clue, Map, Shard).
pub fn lower_fixed_token(
    ctx: &LoweringContext<'_>,
    raw: &Value,
) -> LoweringResult<TokenDefinition> {
    let (chars, name) = check_closed_fixed_effect(raw)?;
    let raw_chars = &raw["characteristics"];
    if ctx.schema_version >= 5 && chars.contains_key("activated_ability_profile") {
        lower_predefined_ability_token(ctx, chars, name, raw_chars)
    } else {
        lower_fixed_creature_token(ctx, chars, name, raw_chars)
    }
}

#[derive(Eq, PartialEq)]
struct NormalizedTokenCharacteristics<'a> {
    name: &'a str,
    card_types: &'a [CardType],
    subtypes: &'a [String],
    colors: &'a [ManaColor],
    power: Option<i32>,
    toughness: Option<i32>,
    keywords: &'a [Keyword],
    abilities: Vec<NormalizedAbility<'a>>,
}

#[derive(Eq, PartialEq)]
struct NormalizedAbility<'a> {
    id_suffix: &'a str,
    kind: &'a AbilityKind,
    targets: &'a [TargetRequirement],
    instructions: &'a [Operation],
    costs: Option<&'a crate::game::artifacts::CostSpec>,
    modes: &'a [crate::game::artifacts::ModeDefinition],
    mode_count: Option<u16>,
    target_groups: &'a [crate::game::artifacts::TargetGroup],
}

fn token_characteristics<'a>(token: &'a TokenDefinition) -> NormalizedTokenCharacteristics<'a> {
    let abilities = token
        .abilities
        .iter()
        .map(|ability| {
            let id_suffix = ability
                .id
                .strip_prefix(&token.id)
                .unwrap_or(ability.id.as_str());
            NormalizedAbility {
                id_suffix,
                kind: &ability.kind,
                targets: &ability.targets,
                instructions: &ability.instructions,
                costs: ability.costs.as_ref(),
                modes: &ability.modes,
                mode_count: ability.mode_count,
                target_groups: &ability.target_groups,
            }
        })
        .collect();
    NormalizedTokenCharacteristics {
        name: &token.name,
        card_types: &token.card_types,
        subtypes: &token.subtypes,
        colors: &token.colors,
        power: token.power,
        toughness: token.toughness,
        keywords: &token.keywords,
        abilities,
    }
}

/// Deterministically deduplicate `token` against `derivatives` by exact characteristics.
///
/// Returns the existing `CardId` if an identical token definition is already registered;
/// otherwise appends `token` and returns its `CardId`.
pub fn register_token(derivatives: &mut Vec<TokenDefinition>, token: TokenDefinition) -> CardId {
    let target = token_characteristics(&token);
    if let Some(existing) = derivatives
        .iter()
        .find(|candidate| token_characteristics(candidate) == target)
    {
        return existing.id.clone();
    }
    let id = token.id.clone();
    derivatives.push(token);
    id
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    fn test_record_program(caps: Vec<&str>) -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: "card-1:resolve:front:n1".to_string(),
            ability_id: "card-1:resolve:front:n1".to_string(),
            face_id: Some("front".to_string()),
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            destination: Some("graveyard".to_string()),
            trust_level: "trusted".to_string(),
            capability_dependencies: caps.into_iter().map(str::to_string).collect(),
            coverage: vec!["generated_oracle_ir".to_string()],
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "card-1".to_string(),
            name: "Test Spell".to_string(),
            layout: "normal".to_string(),
            type_line: "Sorcery".to_string(),
            mana_cost: Some("{1}".to_string()),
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
                type_line: "Sorcery".to_string(),
                ..Default::default()
            }],
            abilities: vec![ability],
            ..Default::default()
        };
        (record, program)
    }

    #[test]
    fn predefined_ability_tokens_lower_from_shared_table() {
        let (record, program) = test_record_program(vec![
            "token.creation.fixed_definition",
            "mana.activated.fixed_output",
            "life.change.effect",
            "zone.draw.library_to_hand",
            "keyword_action.explore.single",
        ]);
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base.for_ability(&program.abilities[0]).unwrap().for_instruction(0);

        for (name, profile, type_line, display_text, expected_type) in [
            (
                "Treasure",
                "tap_sac_any_color_mana_v1",
                "Token Artifact \u{2014} Treasure",
                "{T}, Sacrifice this token: Add one mana of any color.",
                CardType::Artifact,
            ),
            (
                "Gold",
                "sac_any_color_mana_v1",
                "Token Artifact \u{2014} Gold",
                "Sacrifice this token: Add one mana of any color.",
                CardType::Artifact,
            ),
            (
                "Food",
                "two_tap_sac_gain_three_life_v1",
                "Token Artifact \u{2014} Food",
                "{2}, {T}, Sacrifice this token: You gain 3 life.",
                CardType::Artifact,
            ),
            (
                "Clue",
                "two_sac_draw_card_v1",
                "Token Artifact \u{2014} Clue",
                "{2}, Sacrifice this token: Draw a card.",
                CardType::Artifact,
            ),
            (
                "Map",
                "one_tap_sac_explore_controlled_creature_v1",
                "Token Artifact \u{2014} Map",
                "{1}, {T}, Sacrifice this token: Target creature you control explores. Activate only as a sorcery.",
                CardType::Artifact,
            ),
            (
                "Shard",
                "two_sac_scry_one_draw_one_v1",
                "Token Enchantment \u{2014} Shard",
                "{2}, Sacrifice this token: Scry 1, then draw a card.",
                CardType::Enchantment,
            ),
        ] {
            let raw = json!({
                "op": "create_token",
                "controller": "$controller",
                "name": name,
                "quantity": 1,
                "characteristics": {
                    "type_line": type_line,
                    "literal_token_name_version": 1,
                    "activated_ability_profile": profile,
                    "display_text": display_text,
                }
            });
            let lowered = lower_fixed_token(&ctx, &raw).expect(name);
            assert_eq!(lowered.card_types, vec![expected_type]);
            assert_eq!(lowered.definition_sha256.len(), 64);
            assert!(lowered.validate_for_pack(6));
        }

        // Shard rejects schema V5.
        let base_v5 = LoweringContext::new(&record, &program, 5);
        let ctx_v5 = base_v5
            .for_ability(&program.abilities[0])
            .unwrap()
            .for_instruction(0);
        let shard_raw = json!({
            "op": "create_token",
            "controller": "$controller",
            "name": "Shard",
            "quantity": 1,
            "characteristics": {
                "type_line": "Token Enchantment \u{2014} Shard",
                "literal_token_name_version": 1,
                "activated_ability_profile": "two_sac_scry_one_draw_one_v1",
                "display_text": "{2}, Sacrifice this token: Scry 1, then draw a card.",
            }
        });
        assert!(lower_fixed_token(&ctx_v5, &shard_raw).is_err());
    }

    #[test]
    fn germ_and_blocked_tokens_and_flags_fail_closed() {
        let (record, program) = test_record_program(vec!["token.creation.fixed_definition"]);
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base.for_ability(&program.abilities[0]).unwrap().for_instruction(0);

        let germ = json!({
            "op": "create_token",
            "controller": "$controller",
            "name": "Phyrexian Germ",
            "quantity": 1,
            "characteristics": {
                "type_line": "Token Artifact Creature \u{fffd} Phyrexian Germ",
                "colors": ["B"],
                "power": "0",
                "toughness": "0",
                "literal_token_name_version": 1,
            }
        });
        let lowered = lower_fixed_token(&ctx, &germ).unwrap();
        assert_eq!(lowered.card_types, vec![CardType::Artifact, CardType::Creature]);
        assert_eq!(lowered.subtypes, vec!["germ", "phyrexian"]);
        assert_eq!(lowered.colors, vec![ManaColor::Black]);

        let mut derivatives = Vec::new();
        let first = register_token(&mut derivatives, lowered.clone());
        let second = register_token(&mut derivatives, lowered);
        assert_eq!(first, second);
        assert_eq!(derivatives.len(), 1);

        let tapped = json!({
            "op": "create_token",
            "controller": "$controller",
            "name": "Zombie",
            "quantity": 1,
            "tapped": true,
            "characteristics": {
                "type_line": "Token Creature \u{2014} Zombie",
                "colors": ["B"],
                "power": "2",
                "toughness": "2",
                "literal_token_name_version": 1,
            }
        });
        assert!(lower_fixed_token(&ctx, &tapped).unwrap_err().message.contains("tapped"));

        let blood = json!({
            "op": "create_token",
            "controller": "$controller",
            "name": "Blood",
            "quantity": 1,
            "characteristics": {
                "type_line": "Token Artifact \u{2014} Blood",
                "literal_token_name_version": 1,
                "activated_ability_profile": "one_tap_sac_discard_draw_card_v1",
                "display_text": "{1}, {T}, Discard a card, Sacrifice this token: Draw a card.",
            }
        });
        assert!(lower_fixed_token(&ctx, &blood).unwrap_err().message.contains("discard-card"));
    }

    #[test]
    fn token_creation_options_and_copy_effect_validation() {
        let mut raw = json!({
            "op": "create_token",
            "controller": "$controller",
            "quantity": 1,
            "copy_of": "$target.0",
            "tapped": true,
            "attacking": true,
            "token_cleanup": {
                "kind": "created_token_cleanup",
                "schema_version": 1,
                "action": "exile",
                "timing": "end_of_combat",
            }
        });
        let map = raw.as_object_mut().unwrap();
        assert!(is_token_copy_effect(map));
        assert!(extract_token_creation_options(&mut map.clone(), 5).is_err());
        let (tapped, attacking, cleanup) = extract_token_creation_options(map, 6).unwrap();
        assert!(tapped);
        assert!(attacking);
        assert_eq!(cleanup, Some(TokenCleanup::ExileAtEndOfCombat));
        assert_eq!(validate_token_copy_effect(map).unwrap(), "$target.0");

        let mut conflict = json!({
            "op": "create_token",
            "sacrifice_at_end_of_turn": true,
            "exile_at_end_of_turn": true,
        });
        assert!(extract_token_creation_options(conflict.as_object_mut().unwrap(), 6).is_err());
    }
}
