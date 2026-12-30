//! Lower closed fixed creature, artifact-creature (e.g. Germ), and predefined
//! artifact ability token definitions (Treasure, Gold, Food, Clue, Map).
//!
//! Faithfully mirrors `scripts/native_pack/tokens.py` and aligns byte-for-byte with
//! `crate::game::artifacts::token::is_exact_ability_token` and `validate_for_pack`.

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
    ActivationAccess, ActivationCost, ActivationResult, ActivationSpec, ActivationTiming,
    ManaColorDomain, ManaOutput,
};
use crate::game::artifacts::library::LibraryInstruction;
use crate::game::artifacts::object_predicate::{ControllerRelation, ObjectPredicate};
use crate::game::artifacts::token::TokenDefinition;
use crate::game::artifacts::{
    AbilityDefinition, AbilityKind, CardId, CardType, Keyword, ManaColor, ManaCost, Operation,
    TargetRequirement,
};
use crate::game::state::Zone;

const FIXED_TOKEN_KEYS: &[&str] = &["op", "controller", "name", "quantity", "characteristics"];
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
    allow_keys(raw, FIXED_TOKEN_KEYS, "fixed token effect")?;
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

struct PredefinedProfile {
    type_line: &'static str,
    subtype: &'static str,
    display_text: &'static str,
    capability: &'static str,
    ability_suffix: &'static str,
    timing: ActivationTiming,
    generic: u16,
    tap_source: bool,
    error: &'static str,
}

fn predefined_profile(name: &str) -> Option<PredefinedProfile> {
    match name {
        "tap_sac_any_color_mana_v1" => Some(PredefinedProfile {
            type_line: "Token Artifact \u{2014} Treasure",
            subtype: "treasure",
            display_text: "{T}, Sacrifice this token: Add one mana of any color.",
            capability: "mana.activated.fixed_output",
            ability_suffix: "mana:0",
            timing: ActivationTiming::Priority,
            generic: 0,
            tap_source: true,
            error: "Treasure result lacks its exact typed token mana activation",
        }),
        "sac_any_color_mana_v1" => Some(PredefinedProfile {
            type_line: "Token Artifact \u{2014} Gold",
            subtype: "gold",
            display_text: "Sacrifice this token: Add one mana of any color.",
            capability: "mana.activated.fixed_output",
            ability_suffix: "mana:0",
            timing: ActivationTiming::Priority,
            generic: 0,
            tap_source: false,
            error: "Gold result lacks its exact typed token mana activation",
        }),
        "two_tap_sac_gain_three_life_v1" => Some(PredefinedProfile {
            type_line: "Token Artifact \u{2014} Food",
            subtype: "food",
            display_text: "{2}, {T}, Sacrifice this token: You gain 3 life.",
            capability: "life.change.effect",
            ability_suffix: "activated:0",
            timing: ActivationTiming::Priority,
            generic: 2,
            tap_source: true,
            error: "Food result lacks its exact typed token life activation",
        }),
        "two_sac_draw_card_v1" => Some(PredefinedProfile {
            type_line: "Token Artifact \u{2014} Clue",
            subtype: "clue",
            display_text: "{2}, Sacrifice this token: Draw a card.",
            capability: "zone.draw.library_to_hand",
            ability_suffix: "activated:0",
            timing: ActivationTiming::Priority,
            generic: 2,
            tap_source: false,
            error: "Clue result lacks its exact typed token draw activation",
        }),
        "one_tap_sac_explore_controlled_creature_v1" => Some(PredefinedProfile {
            type_line: "Token Artifact \u{2014} Map",
            subtype: "map",
            display_text: "{1}, {T}, Sacrifice this token: Target creature you control explores. Activate only as a sorcery.",
            capability: "keyword_action.explore.single",
            ability_suffix: "activated:0",
            timing: ActivationTiming::Sorcery,
            generic: 1,
            tap_source: true,
            error: "Map result lacks its exact typed token explore activation",
        }),
        _ => None,
    }
}

fn lower_predefined_ability_token(
    ctx: &LoweringContext<'_>,
    chars: &Map<String, Value>,
    name: &str,
    raw_chars: &Value,
) -> LoweringResult<TokenDefinition> {
    ctx.require_version(5, "predefined artifact ability token")?;
    let profile_name = exact_str(&chars["activated_ability_profile"], "activated_ability_profile")?;
    let profile = predefined_profile(profile_name).ok_or_else(|| {
        LoweringError::native(format!(
            "unsupported predefined token activated ability profile {profile_name:?}"
        ))
    })?;
    require_keys(raw_chars, PREDEFINED_KEYS, "predefined token characteristics")?;
    allow_keys(raw_chars, PREDEFINED_KEYS, "predefined token characteristics")?;
    if chars["type_line"].as_str() != Some(profile.type_line)
        || !is_version_one(&chars["literal_token_name_version"])
        || chars["display_text"].as_str() != Some(profile.display_text)
        || !ctx.has_capability("token.creation.fixed_definition")
        || !ctx.has_capability(profile.capability)
    {
        return Err(LoweringError::native(profile.error));
    }

    let (token_id, parent_ability) = token_id_for_context(ctx)?;
    let (targets, instructions, result) = match profile.subtype {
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
        _ => unreachable!("closed predefined profile set"),
    };

    let ability = AbilityDefinition {
        id: format!("{token_id}:{}", profile.ability_suffix),
        kind: AbilityKind::Activated {
            activation: ActivationSpec {
                access: ActivationAccess::BattlefieldController,
                timing: profile.timing,
                cost: zero_or_generic_cost(profile.generic, profile.tap_source),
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
        vec![CardType::Artifact],
        vec![profile.subtype.to_string()],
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
        && raw_type_line.starts_with("Token Creature \u{fffd} ")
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

/// Lower any closed fixed token definition (creature, artifact creature such as Germ,
/// or predefined artifact ability token: Treasure, Gold, Food, Clue, Map).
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
