//! Lower closed fixed creature, artifact-creature (e.g. Germ), and predefined
//! ability token definitions (Treasure, Gold, Food, Clue, Map, Shard).
//!
//! Uses `_np_rules_native::game::artifacts::token::PREDEFINED_TOKENS` as the single
//! declarative source of truth and aligns byte-for-byte with
//! `artifacts::token::is_exact_ability_token` and `validate_for_pack`.

pub(crate) mod copy_event;
pub(crate) mod copy_overrides_copy_spec_mishra;
pub(crate) mod copy_overrides_exact_copy_phase_ops;
pub(crate) mod copy_source;
pub(crate) mod copy_source_copy_clone_phase;
pub(crate) mod creation;
pub(crate) mod encore;
pub(crate) mod myriad_s01_keywords;

pub(crate) mod copy_overrides;
pub(crate) mod earthbend;
pub(crate) mod incubate;
pub(crate) mod myriad;
pub(crate) mod populate;
pub(crate) mod roles;

pub(crate) mod ability_fragments;
mod equipment_attack;
use ring::digest::{SHA256, digest};
use serde_json::{Map, Value};
use std::collections::BTreeSet;
use std::fmt::Write as _;

use super::context::{
    LoweringContext, LoweringError, LoweringResult, allow_keys, exact_str, is_version_one,
    mana_color_from_symbol, require_keys,
};
use super::input::parse_type_line;
use _np_rules_native::game::artifacts::activation::{
    ActivationAccess, ActivationCost, ActivationResult, ActivationSpec, ActivationTiming,
    ManaColorDomain, ManaOutput, ManaSpendRestriction,
};
use _np_rules_native::game::artifacts::instruction::TokenCleanup;
use _np_rules_native::game::artifacts::object_predicate::{ControllerRelation, ObjectPredicate};
use _np_rules_native::game::artifacts::quantity::AmountExpr;
use _np_rules_native::game::artifacts::token::{
    PredefinedTokenKind, TokenDefinition, blood_discard_cost, predefined_token_by_profile,
};
use _np_rules_native::game::artifacts::{
    AbilityDefinition, AbilityKind, BasicLandDestination, CardId, CardType, CounterKind,
    ImpulseDuration, InstructionPath, Keyword, LibraryInstruction, ManaColor, ManaCost, Operation,
    TargetRequirement, TriggerEvent,
};
use _np_rules_native::game::layers::Modifier;
use _np_rules_native::game::state::Zone;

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
    "ability_fragments",
];
const PREDEFINED_REQUIRED_KEYS: &[&str] = &[
    "type_line",
    "literal_token_name_version",
    "activated_ability_profile",
    "display_text",
];
const PREDEFINED_KEYS: &[&str] = &[
    "type_line",
    "literal_token_name_version",
    "activated_ability_profile",
    "display_text",
    "keywords",
];
const PREDEFINED_COLORED_KEYS: &[&str] = &[
    "type_line",
    "literal_token_name_version",
    "activated_ability_profile",
    "display_text",
    "colors",
    "keywords",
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

const GRANTED_MANA_V1_KEYS: &[&str] = &[
    "ability_id",
    "cost_text",
    "effect_text",
    "fixed_mana_outputs",
    "mana",
    "mana_ability",
    "schema_version",
    "semantic_key",
    "sorcery_speed",
    "tap_source",
];
const GRANTED_MANA_V2_KEYS: &[&str] = &[
    "ability_id",
    "choices",
    "cost_text",
    "effect_text",
    "fixed_mana_outputs",
    "life_payment",
    "mana",
    "mana_ability",
    "mana_spend_restriction",
    "sacrifice_source",
    "schema_version",
    "semantic_key",
    "sorcery_speed",
    "tap_source",
    "untap_source",
];

fn compute_sha256_canonical(payload: &Value) -> LoweringResult<String> {
    let mut canonical = Vec::new();
    canonical_write(payload, &mut canonical).map_err(|err| {
        LoweringError::native(format!("cannot canonicalize token payload: {err}"))
    })?;
    let hash = digest(&SHA256, &canonical);
    let mut hex = String::with_capacity(64);
    for byte in hash.as_ref() {
        write!(hex, "{byte:02x}").expect("writing to String succeeds");
    }
    Ok(hex)
}

/// Compute `TokenDefinition::definition_sha256` matching `artifacts::fingerprint(token, "definition_sha256")`
/// byte-for-byte.
fn compute_definition_sha256(token: &TokenDefinition) -> LoweringResult<String> {
    let mut payload = serde_json::to_value(token).map_err(|err| {
        LoweringError::native(format!("cannot serialize token definition: {err}"))
    })?;
    if let Some(obj) = payload.as_object_mut() {
        obj.remove("definition_sha256");
    }
    compute_sha256_canonical(&payload)
}

fn token_id_for_context(
    ctx: &LoweringContext<'_>,
) -> LoweringResult<(CardId, String, Option<InstructionPath>)> {
    if ctx.schema_version < 2 {
        return Err(LoweringError::native(
            "derived token needs an admitted versioned instruction scope",
        ));
    }
    if ctx.current_mode.is_some() && ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "modal derivative identity requires schema version 6+",
        ));
    }
    let ability = ctx
        .current_ability
        .ok_or_else(|| LoweringError::native("derived token requires an active parent ability"))?;
    let root = ctx.current_instruction_index.ok_or_else(|| {
        LoweringError::native("derived token requires an active parent instruction index")
    })?;
    let parent_ability = ability.key.clone();
    if let Some(mode) = ctx.current_mode {
        let path = ctx.instruction_path().ok_or_else(|| {
            LoweringError::native("derived token instruction path exceeds supported bounds")
        })?;
        // Matches `artifacts::derivative_address::derivative_id_for_mode` byte-for-byte.
        // `mode` is 0-based from `ModeBranch::mode_id` (`ordinal - 1`), matching `ability.modes[i]`.
        let address = serde_json::json!({
            "kind": "native-modal-token-v6",
            "ability": parent_ability.as_str(),
            "mode_index": usize::from(mode),
            "path": &path,
        });
        let digest = compute_sha256_canonical(&address)?;
        return Ok((format!("token:v6m:{digest}"), parent_ability, Some(path)));
    }
    if ctx.has_instruction_children() {
        if ctx.schema_version < 4 {
            return Err(LoweringError::native(
                "nested derived token address requires schema version 4+",
            ));
        }
        let path = ctx.instruction_path().ok_or_else(|| {
            LoweringError::native("derived token instruction path exceeds supported bounds")
        })?;
        // Matches `artifacts::derivative_address::derivative_id` byte-for-byte.
        let address = serde_json::json!({
            "kind": "native-nested-token-v4",
            "ability": parent_ability.as_str(),
            "path": &path,
        });
        let digest = compute_sha256_canonical(&address)?;
        return Ok((format!("token:v4:{digest}"), parent_ability, Some(path)));
    }
    Ok((
        format!("token:{parent_ability}:{root}"),
        parent_ability,
        None,
    ))
}

fn check_closed_fixed_effect<'a>(
    raw: &'a Value,
) -> LoweringResult<(&'a Map<String, Value>, &'a str)> {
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
    let quantity = map["quantity"]
        .as_u64()
        .ok_or_else(|| LoweringError::native("fixed token quantity must be a positive integer"))?;
    if quantity == 0 || quantity > u32::MAX as u64 {
        return Err(LoweringError::native(
            "fixed token quantity is out of native u32 bounds",
        ));
    }
    let chars = map["characteristics"]
        .as_object()
        .ok_or_else(|| LoweringError::native("fixed token characteristics must be an object"))?;
    Ok((chars, name))
}

fn parse_printed_i32(value: &Value, label: &str) -> LoweringResult<i32> {
    match value {
        Value::String(raw) => {
            let parsed: i32 = raw.parse().map_err(|_| {
                LoweringError::native(format!("invalid printed token {label} {raw:?}"))
            })?;
            if parsed.to_string() != *raw {
                return Err(LoweringError::native(format!(
                    "non-canonical printed token {label} {raw:?}"
                )));
            }
            Ok(parsed)
        }
        Value::Number(num) => {
            let raw = num.as_i64().ok_or_else(|| {
                LoweringError::native(format!(
                    "printed token {label} must be an exact integer, got {num}"
                ))
            })?;
            i32::try_from(raw).map_err(|_| {
                LoweringError::native(format!(
                    "printed token {label} exceeds i32 range ({raw})"
                ))
            })
        }
        Value::Object(map) => {
            let kind = map
                .get("kind")
                .and_then(Value::as_str)
                .unwrap_or("<missing>");
            let origin = map.get("origin").and_then(Value::as_str);
            let detail = match origin {
                Some(origin) => format!("{kind}/{origin}"),
                None => kind.to_owned(),
            };
            Err(LoweringError::native(format!(
                "dynamic token {label} ({detail}) must be lowered via Operation::CreateTokenDynamicPT"
            )))
        }
        _ => Err(LoweringError::native(format!(
            "{label} must be a canonical integer string or exact i32"
        ))),
    }
}

fn parse_unique_colors(value: &Value) -> LoweringResult<Vec<ManaColor>> {
    let items = value
        .as_array()
        .ok_or_else(|| LoweringError::native("token colors must be an array"))?;
    let mut colors = Vec::with_capacity(items.len());
    let mut seen = BTreeSet::new();
    for item in items {
        let sym = exact_str(item, "token color")?;
        let color = mana_color_from_symbol(sym)
            .ok_or_else(|| LoweringError::native(format!("unsupported token color {sym:?}")))?;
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
    instruction_path: Option<InstructionPath>,
    name: &str,
    card_types: Vec<CardType>,
    legendary: bool,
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
        instruction_path,
        definition_sha256: String::new(),
        name: name.to_string(),
        card_types,
        legendary,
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

/// Derive the fixed token represented by the checked reanimation subtype rider.
pub(super) fn reanimation_elf_warriors(
    ctx: &LoweringContext<'_>,
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<CardId> {
    let (id, parent, path) = token_id_for_context(ctx)?;
    let token = finalize_token(
        ctx, id, parent, path, "Elf Warrior Token", vec![CardType::Creature], false,
        vec!["elf".into(), "warrior".into()], vec![ManaColor::Green],
        Some(1), Some(1), vec![], vec![],
    )?;
    Ok(register_token(derivatives, token))
}

/// Recruit has its own fixed token authority. It cannot supply arbitrary characteristics.
pub(super) fn recruit_soldier(ctx: &LoweringContext<'_>) -> LoweringResult<TokenDefinition> {
    if ctx.schema_version < 6 || !ctx.has_capability("hand.recruit.fixed_controller")
        || !ctx.has_instruction_children()
    {
        return Err(LoweringError::native("recruit token requires a nested v6 discard"));
    }
    let (id, parent, path) = token_id_for_context(ctx)?;
    finalize_token(ctx,id,parent,path,"Human Soldier Token",vec![CardType::Creature],false,
        vec!["human".into(),"soldier".into()],vec![ManaColor::White],Some(1),Some(1),vec![],vec![])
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
        untap_source: false,
        sacrifice_source: true,
        exile_source: false,
        discard_source: false,
        life_payment: 0,
        loyalty_delta: None,
        crew_power: None,
        energy_payment: 0,
        selected_cost: None,
        station: None,
    }
}

pub(super) fn lower_upkeep_soldier(
    ctx: &LoweringContext<'_>,
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<CardId> {
    if ctx.schema_version < 6 || !ctx.has_capability("trigger.upkeep.if_lost_life_last_turn_soldier_token")
        || ctx.current_instruction_index != Some(0) || ctx.has_instruction_children()
    {
        return Err(LoweringError::native("missing fixed upkeep token authority"));
    }
    let (id, parent, path) = token_id_for_context(ctx)?;
    let token = finalize_token(ctx, id, parent, path, "Soldier", vec![CardType::Creature],
        false, vec!["soldier".into()], vec![ManaColor::White], Some(1), Some(1), vec![], vec![])?;
    Ok(register_token(derivatives, token))
}

/// Emit the canonical predefined Treasure ability token for `ctx` and return its id.
pub(crate) fn lower_predefined_treasure_token(
    ctx: &LoweringContext<'_>,
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<CardId> {
    let raw_chars = serde_json::json!({
        "type_line": "Token Artifact \u{2014} Treasure",
        "literal_token_name_version": 1,
        "activated_ability_profile": "tap_sac_any_color_mana_v1",
        "display_text": "{T}, Sacrifice this token: Add one mana of any color.",
    });
    let chars = raw_chars
        .as_object()
        .expect("canonical Treasure characteristics must be an object");
    let token = lower_predefined_ability_token(ctx, chars, "Treasure Token", &raw_chars)?;
    let id = token.id.clone();
    derivatives.push(token);
    Ok(id)
}

pub(crate) fn paid_toughness_food_nodes() -> (Value, Value) {
    use serde_json::json;
    let fixed = json!({
        "op":"create_token","controller":"$controller","name":"Food Token","quantity":1,
        "characteristics":{"activated_ability_profile":"two_tap_sac_gain_three_life_v1",
            "display_text":"{2}, {T}, Sacrifice this token: You gain 3 life.",
            "literal_token_name_version":1,"type_line":"Token Artifact — Food"}
    });
    let mut paid = fixed.clone();
    paid["quantity"] = json!({"kind":"paid_creature_toughness_food_quantity","schema_version":1,
        "toughness":{"binding_id":null,"characteristic":"toughness","coefficient":1,"history_fact":null,
            "kind":"scalar_effect_amount","origin":"paid_activation_creature_stat","schema_version":13}
    });
    (fixed, paid)
}

fn lower_predefined_ability_token(
    ctx: &LoweringContext<'_>,
    chars: &Map<String, Value>,
    name: &str,
    raw_chars: &Value,
) -> LoweringResult<TokenDefinition> {
    let raw_profile_name = exact_str(
        &chars["activated_ability_profile"],
        "activated_ability_profile",
    )?;
    let profile_name = match raw_profile_name {
        "two_sac_scry_one_draw_card_v1" => "two_sac_scry_one_draw_one_v1",
        "tap_colorless_restricted_v1"
            if chars.get("type_line").and_then(Value::as_str) == Some("Token Artifact \u{2014} Vibranium") =>
        {
            "tap_add_colorless_nonartifact_restriction_indestructible_v1"
        }
        "tap_colorless_restricted_v1" => "tap_add_colorless_nonartifact_restriction_v1",
        "one_tap_discard_sac_draw_card_v1" => "one_tap_sac_discard_draw_card_v1",
        "tap_sac_impulse_one_v1" => "tap_sac_exile_top_play_this_turn_v1",
        other => other,
    };
    let spec = predefined_token_by_profile(profile_name).ok_or_else(|| {
        LoweringError::native(format!(
            "unsupported predefined token activated ability profile {raw_profile_name:?}"
        ))
    })?;
    if let PredefinedTokenKind::Blocked { reason } = spec.kind {
        return Err(LoweringError::native(reason));
    }
    if spec.kind == PredefinedTokenKind::FixedCreature {
        return Err(LoweringError::native(spec.error));
    }
    ctx.require_version(spec.min_version, spec.type_line)?;
    let is_heartwood = spec.profile == "tap_red_or_green_mana_v1";
    let sacrifice_mana_life = spec.kind == PredefinedTokenKind::SacrificeChoiceManaLife;
    let fixed_single_color = spec.kind == PredefinedTokenKind::FixedSingleColorMana;
    require_keys(
        raw_chars,
        PREDEFINED_REQUIRED_KEYS,
        "predefined token characteristics",
    )?;
    allow_keys(
        raw_chars,
        if is_heartwood || sacrifice_mana_life || fixed_single_color {
            PREDEFINED_COLORED_KEYS
        } else {
            PREDEFINED_KEYS
        },
        "predefined token characteristics",
    )?;
    let token_colors = if is_heartwood {
        let Some(raw_colors) = chars.get("colors") else {
            return Err(LoweringError::native(spec.error));
        };
        let parsed = parse_unique_colors(raw_colors)?;
        if parsed != vec![ManaColor::Red, ManaColor::Green] {
            return Err(LoweringError::native(spec.error));
        }
        parsed
    } else {
        Vec::new()
    };
    let token_keywords = match chars.get("keywords") {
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
    let has_investigate_clue = spec.profile == "two_sac_draw_card_v1"
        && ctx.has_capability("keyword_action.investigate.fixed");
    let has_restricted_powerstone = spec.profile == "tap_add_colorless_nonartifact_restriction_v1"
        && ctx.has_capability("token.creation.fixed_definition")
        && ctx.has_capability("mana.activated.restricted_fixed_output");
    let counter_treasure = spec.profile == "tap_sac_any_color_mana_v1"
        && ctx.schema_version >= 6
        && ctx.has_capability("token.creation.fixed_definition")
        && ctx.has_capability("stack.counter.mana_value_followup")
        && ctx.has_capability("stack.counter.effect")
        && ctx.has_capability("stack.counter.controller_followup")
        && ctx.instruction_path().is_some_and(|path| {
            matches!(path.children(), [child] if child.slot == 0
                && child.branch == _np_rules_native::game::artifacts::instruction_path::InstructionBranch::Then)
                && ctx.current_ability.is_some_and(|ab| ab.event == "resolve" && ab.active_zone == "stack"
                    && ab.effects.get(path.root()) == Some(&serde_json::json!({
                        "op":"resolve_stack_counter_followup","stack":"$target.0","schema_version":3,"result":"treasure"
                    })))
        });
    let has_saga_treasure = spec.profile == "tap_sac_any_color_mana_v1"
        && ctx.has_capability("token.creation.fixed_definition")
        && ctx.has_capability("saga.result.treasure_threshold_sacrifice_dragon");
    let has_generated_result_authority = ctx.schema_version == 6
        && ctx.current_instruction_index == Some(0)
        && ctx.current_mode.is_none() && !ctx.has_instruction_children()
        && ctx.current_ability.is_some_and(|ability| {
            if ability.target_schema.is_some() || !ability.modes.is_empty() {
                return false;
            }
            let [effect] = ability.effects.as_slice() else { return false };
            match (spec.subtype, ability.event.as_str(), ability.active_zone.as_str()) {
                ("treasure", "resolve", "stack") => {
                    ctx.has_capability("library.discover.controller")
                        && ctx.has_capability("library.discover.tapped_treasure_difference")
                        && crate::lowering::cast_permissions::impulse::is_tapped_treasure_discover(effect, ctx.schema_version)
                }
                ("food", "activate", "battlefield") => {
                    ctx.has_capability("token.creation.fixed_definition")
                        && ctx.has_capability("resolution.effect.paid_creature_toughness_food")
                        && ctx.has_capability("activation.selected_zone_change.fixed")
                        && ctx.has_capability("quantity_expression.paid_activation_creature_stat")
                        && ctx.has_capability("quantity_expression.scalar_effect_amount")
                        && *effect == paid_toughness_food_nodes().1
                }
                _ => false,
            }
        });
    let has_heartwood_caps = is_heartwood
        && ctx.has_capability("token.creation.fixed_definition")
        && ctx.has_capability("mana.activated.fixed_output")
        && ctx.has_capability(spec.capability);
    if spec.subtype == "vibranium"
        && (token_keywords != [Keyword::Indestructible]
            || !ctx.has_capability("permanent.indestructible.ordinary"))
    {
        return Err(LoweringError::native(spec.error));
    }
    if (sacrifice_mana_life || fixed_single_color) && !chars.get("colors").is_none_or(|value|
        value.as_array().is_some_and(Vec::is_empty))
    {
        return Err(LoweringError::native(spec.error));
    }
    if chars["type_line"].as_str() != Some(spec.type_line)
        || !is_version_one(&chars["literal_token_name_version"])
        || chars["display_text"].as_str() != Some(spec.display_text)
        || !(has_investigate_clue
            || has_restricted_powerstone
            || has_saga_treasure
            || has_generated_result_authority
            || counter_treasure
            || has_heartwood_caps
            || (!is_heartwood
                && ctx.has_capability("token.creation.fixed_definition")
                && ctx.has_capability(spec.capability)))
    {
        return Err(LoweringError::native(spec.error));
    }
    if fixed_single_color && (!token_keywords.is_empty() || !ctx.has_capability("mana.activated.fixed_output")) {
        return Err(LoweringError::native(spec.error));
    }

    let (token_id, parent_ability, instruction_path) = token_id_for_context(ctx)?;
    let (targets, instructions, result, costs) = match spec.subtype {
        "" if fixed_single_color => (Vec::new(), Vec::new(),
            _np_rules_native::game::artifacts::token::exact_three_of_one_color(), None),
        "treasure" | "gold" => (Vec::new(), Vec::new(), any_color_mana_result(), None),
        subtype if subtype == "heartwood" || sacrifice_mana_life => (
            Vec::new(),
            Vec::new(),
            ActivationResult::Mana(ManaOutput::OneFrom(ManaColorDomain::FixedColors(vec![
                ManaColor::Red,
                ManaColor::Green,
            ]))),
            None,
        ),
        "food" => (
            Vec::new(),
            vec![Operation::GainLife { amount: 3 }],
            ActivationResult::Stack,
            None,
        ),
        "clue" => (
            Vec::new(),
            vec![Operation::Draw { amount: 1 }],
            ActivationResult::Stack,
            None,
        ),
        "blood" => (
            Vec::new(),
            vec![Operation::Draw { amount: 1 }],
            ActivationResult::Stack,
            Some(blood_discard_cost()),
        ),
        "mutagen" => (
            vec![TargetRequirement::Creature],
            vec![Operation::AddCounters {
                target: 0,
                kind: CounterKind::PlusOnePlusOne,
                count: 1,
            }],
            ActivationResult::Stack,
            None,
        ),
        "lander" => (
            Vec::new(),
            vec![Operation::Library {
                instruction: LibraryInstruction::SearchBasicLand {
                    destination: BasicLandDestination::BattlefieldTapped,
                },
            }],
            ActivationResult::Stack,
            None,
        ),
        "junk" => (
            Vec::new(),
            vec![Operation::Library {
                instruction: LibraryInstruction::ExileTopAndPermit {
                    count: 1,
                    graveyard_free: false,
                    duration: ImpulseDuration::ThisTurn,
                },
            }],
            ActivationResult::Stack,
            None,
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
            None,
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
            None,
        ),
        "powerstone" | "vibranium" => (
            Vec::new(),
            Vec::new(),
            ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 0, 0, 0, 1])),
            None,
        ),
        _ => unreachable!("closed predefined ability token set"),
    };

    let is_restricted_mana = spec.kind == PredefinedTokenKind::RestrictedMana;
    let is_choice_mana = spec.kind == PredefinedTokenKind::ChoiceMana;
    let mut cost = zero_or_generic_cost(spec.generic, spec.tap_source);
    cost.sacrifice_source = !is_restricted_mana && !is_choice_mana;
    let spend_restriction =
        is_restricted_mana.then_some(ManaSpendRestriction::NonartifactSpellProhibited);

    let ability = AbilityDefinition {
        id: format!("{token_id}:{}", spec.ability_suffix),
        kind: AbilityKind::Activated {
            activation: ActivationSpec {
                access: ActivationAccess::BattlefieldController,
                timing: spec.timing,
                cost,
                result,
                spend_restriction,
                requirements: _np_rules_native::game::artifacts::activation_requirements::ActivationRequirements {
                    mana_life_gain: sacrifice_mana_life.then_some(
                        _np_rules_native::game::artifacts::activation_requirements::ManaLifeGain::TwoAfterSourceSacrifice),
                    ..Default::default()
                },
            },
        },
        targets,
        instructions,
        costs,
        modes: Vec::new(),
        mode_count: None,
        min_modes: None,
        max_modes: None,
        allow_repeat_modes: false,
        target_groups: Vec::new(),
    };

    finalize_token(
        ctx,
        token_id,
        parent_ability,
        instruction_path,
        name,
        spec.card_types.to_vec(),
        false,
        (!spec.subtype.is_empty()).then(||spec.subtype.to_string()).into_iter().collect(),
        token_colors,
        None,
        None,
        token_keywords,
        vec![ability],
    )
}

fn mana_color_symbol(color: ManaColor) -> &'static str {
    match color {
        ManaColor::White => "W",
        ManaColor::Blue => "U",
        ManaColor::Black => "B",
        ManaColor::Red => "R",
        ManaColor::Green => "G",
        ManaColor::Colorless => "C",
    }
}

/// CR 305.6: basic land subtypes grant an intrinsic `{T}: Add {color}` mana ability.
fn basic_land_subtype_color(subtype: &str) -> Option<ManaColor> {
    match subtype {
        "plains" => Some(ManaColor::White),
        "island" => Some(ManaColor::Blue),
        "swamp" => Some(ManaColor::Black),
        "mountain" => Some(ManaColor::Red),
        "forest" => Some(ManaColor::Green),
        _ => None,
    }
}

fn lower_token_granted_mana_ability(
    ctx: &LoweringContext<'_>,
    value: &Value,
    token_id: &str,
    index: usize,
) -> LoweringResult<AbilityDefinition> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "token `granted_activated` mana ability requires schema version 6+",
        ));
    }
    if !ctx.has_capability("token.creation.typed_ability_definition") {
        return Err(LoweringError::native(
            "token `granted_activated` mana ability lacks token.creation.typed_ability_definition capability",
        ));
    }
    let obj = value.as_object().ok_or_else(|| {
        LoweringError::native("token `granted_activated` value must be an object")
    })?;
    let schema_ver = obj
        .get("schema_version")
        .and_then(Value::as_u64)
        .ok_or_else(|| {
            LoweringError::native("token `granted_activated` requires integer schema_version")
        })?;
    let sacrifice_source = match schema_ver {
        1 => {
            require_keys(value, GRANTED_MANA_V1_KEYS, "token granted_activated v1")?;
            allow_keys(value, GRANTED_MANA_V1_KEYS, "token granted_activated v1")?;
            false
        }
        2 => {
            require_keys(value, GRANTED_MANA_V2_KEYS, "token granted_activated v2")?;
            allow_keys(value, GRANTED_MANA_V2_KEYS, "token granted_activated v2")?;
            if obj["choices"].as_array().is_none_or(|c| !c.is_empty())
                || obj["life_payment"].as_u64() != Some(0)
                || !obj["mana_spend_restriction"].is_null()
                || obj["untap_source"].as_bool() != Some(false)
            {
                return Err(LoweringError::native(
                    "token `granted_activated` v2 carries unsupported extra cost or restriction",
                ));
            }
            obj["sacrifice_source"].as_bool().ok_or_else(|| {
                LoweringError::native("token `granted_activated` sacrifice_source must be boolean")
            })?
        }
        _ => {
            return Err(LoweringError::native(format!(
                "unsupported token `granted_activated` schema_version {schema_ver}"
            )));
        }
    };

    if obj["mana_ability"].as_bool() != Some(true)
        || obj["sorcery_speed"].as_bool() != Some(false)
        || obj["mana"].as_object().is_none_or(|m| !m.is_empty())
    {
        return Err(LoweringError::native(
            "token `granted_activated` must be an unpriced priority mana ability",
        ));
    }
    let ability_id = exact_str(&obj["ability_id"], "granted_activated.ability_id")?;
    let semantic_key = exact_str(&obj["semantic_key"], "granted_activated.semantic_key")?;
    if ability_id.trim().is_empty() || semantic_key.trim().is_empty() {
        return Err(LoweringError::native(
            "token `granted_activated` identity fields must be non-empty",
        ));
    }
    let tap_source = obj["tap_source"].as_bool().ok_or_else(|| {
        LoweringError::native("token `granted_activated` tap_source must be boolean")
    })?;
    if !tap_source && !sacrifice_source {
        return Err(LoweringError::native(
            "token `granted_activated` mana ability must tap or sacrifice its source",
        ));
    }

    let cost_text = exact_str(&obj["cost_text"], "granted_activated.cost_text")?;
    let cost_ok = match (tap_source, sacrifice_source) {
        (true, false) => cost_text == "{T}",
        (false, true) => matches!(
            cost_text,
            "Sacrifice this creature" | "Sacrifice this token" | "Sacrifice this permanent"
        ),
        (true, true) => matches!(
            cost_text,
            "{T}, Sacrifice this creature"
                | "{T}, Sacrifice this token"
                | "{T}, Sacrifice this permanent"
        ),
        (false, false) => false,
    };
    if !cost_ok {
        return Err(LoweringError::native(format!(
            "unsupported token `granted_activated` cost_text {cost_text:?}"
        )));
    }

    let outputs = obj["fixed_mana_outputs"].as_array().ok_or_else(|| {
        LoweringError::native("token `granted_activated` fixed_mana_outputs must be an array")
    })?;
    let mut colors_seen = BTreeSet::new();
    for entry in outputs {
        let map = entry.as_object().ok_or_else(|| {
            LoweringError::native("token `granted_activated` mana output entry must be an object")
        })?;
        if map.len() != 1 {
            return Err(LoweringError::native(
                "token `granted_activated` mana output entry must specify exactly one color",
            ));
        }
        let (sym, amount) = map.iter().next().expect("len checked to be 1");
        if amount.as_u64() != Some(1) {
            return Err(LoweringError::native(
                "token `granted_activated` mana output must add exactly 1 mana",
            ));
        }
        let color = mana_color_from_symbol(sym).ok_or_else(|| {
            LoweringError::native(format!("unsupported token mana output color {sym:?}"))
        })?;
        if !colors_seen.insert(color) {
            return Err(LoweringError::native(format!(
                "duplicate token mana output color {sym:?}"
            )));
        }
    }

    let effect_text = exact_str(&obj["effect_text"], "granted_activated.effect_text")?;
    let five_colors: BTreeSet<ManaColor> = [
        ManaColor::White,
        ManaColor::Blue,
        ManaColor::Black,
        ManaColor::Red,
        ManaColor::Green,
    ]
    .into_iter()
    .collect();
    let mana_output = if colors_seen.len() == 1 {
        let color = *colors_seen.iter().next().expect("len checked to be 1");
        let expected_text = format!("Add {{{}}}.", mana_color_symbol(color));
        if effect_text != expected_text {
            return Err(LoweringError::native(format!(
                "token `granted_activated` effect_text {effect_text:?} does not match {expected_text:?}"
            )));
        }
        let mut bundle = [0u32; 6];
        bundle[color.index()] = 1;
        ManaOutput::FixedBundle(bundle)
    } else if colors_seen == five_colors {
        if effect_text != "Add one mana of any color." {
            return Err(LoweringError::native(format!(
                "token `granted_activated` effect_text {effect_text:?} does not match five-color mana output"
            )));
        }
        ManaOutput::OneFrom(ManaColorDomain::FixedColors(vec![
            ManaColor::White,
            ManaColor::Blue,
            ManaColor::Black,
            ManaColor::Red,
            ManaColor::Green,
        ]))
    } else {
        return Err(LoweringError::native(
            "unsupported token `granted_activated` fixed_mana_outputs domain",
        ));
    };

    let activation = ActivationSpec {
        access: ActivationAccess::BattlefieldController,
        timing: ActivationTiming::Priority,
        cost: ActivationCost {
            mana: ManaCost {
                generic: 0,
                colored: [0; 6],
            },
            tap_source,
            untap_source: false,
            sacrifice_source,
            exile_source: false,
            discard_source: false,
            life_payment: 0,
            loyalty_delta: None,
            crew_power: None,
            energy_payment: 0,
            selected_cost: None,
            station: None,
        },
        result: ActivationResult::Mana(mana_output),
        spend_restriction: None,
        requirements: Default::default(),
    };
    activation.validate(None).map_err(LoweringError::native)?;

    Ok(AbilityDefinition {
        id: format!("{token_id}:mana:{index}"),
        kind: AbilityKind::Activated { activation },
        targets: Vec::new(),
        instructions: Vec::new(),
        costs: None,
        modes: Vec::new(),
        mode_count: None,
        min_modes: None,
        max_modes: None,
        allow_repeat_modes: false,
        target_groups: Vec::new(),
    })
}

/// A star is legal only when both axes are defined by the same live query.
/// Never substitute an integer at token creation, since the controller or
/// counted objects can change after the token enters.
fn token_stat_definitions(
    ctx: &LoweringContext<'_>,
    token_id: &str,
    fragment: &Value,
) -> LoweringResult<Vec<AbilityDefinition>> {
    use _np_rules_native::game::artifacts::quantity::{
        DefinedStat, EffectiveStat, QueryDomain, QueryQuantity, QueryReduction,
    };
    use serde_json::json;

    let value = &fragment["value"];
    let raw = &value["quantity"];
    let adjusted = value["schema_version"] == 2;
    let mut expected = json!({
        "schema_version": if adjusted { 2 } else { 1 },
        "define_power": true, "define_toughness": true, "quantity": raw
    });
    if adjusted {
        expected["power_adjustment"] = json!(0);
        expected["toughness_adjustment"] = json!(1);
    }
    if ctx.schema_version < 6
        || fragment != &json!({"kind":"query_power_toughness_definition", "value":expected})
    {
        return Err(LoweringError::native("invalid token characteristic definition"));
    }
    let quantity = if !adjusted && raw == &json!({
        "schema_version":15, "scope":"defining_experience_count", "query":null,
        "counter_name":null, "exclude_source":false, "exclude_attached_object":false
    }) {
        QueryQuantity {
            domain: QueryDomain::ControllerExperienceCounters,
            predicate: ObjectPredicate::default(),
            reduction: QueryReduction::Count,
        }
    } else {
        let mut expected_quantity = json!({
            "schema_version": if adjusted { 2 } else { 1 },
            "scope":"controller_zone", "query":raw["query"], "counter_name":null,
            "exclude_source":false, "exclude_attached_object":false
        });
        if adjusted {
            expected_quantity["mana_colors"] = json!([]);
            expected_quantity["multiplier"] = json!(1);
            expected_quantity["offset"] = json!(0);
            expected_quantity["reduction"] = json!("distinct_card_types");
        }
        let zones = if adjusted { json!(["graveyard"]) } else { json!(["battlefield"]) };
        if raw != &expected_quantity || raw["query"]["zones"] != zones {
            return Err(LoweringError::native("unsupported token stat query"));
        }
        super::quantities::lower_public_query(raw, ctx.schema_version)?
    };
    let mut abilities = Vec::with_capacity(2);
    for (axis, characteristic, offset) in [
        ("power", EffectiveStat::Power, 0),
        ("toughness", EffectiveStat::Toughness, i32::from(adjusted)),
    ] {
        let definition = DefinedStat { characteristic, quantity: quantity.clone(), offset };
        definition.validate().map_err(|err| LoweringError::native(err.to_string()))?;
        abilities.push(AbilityDefinition {
            id: format!("{token_id}:definition:{axis}"),
            kind: AbilityKind::StatDefinition { definition },
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        });
    }
    Ok(abilities)
}

/// Resolve a typed sibling by its full identity, never by the displayed label.
/// The main ability loop independently lowers the sibling and registers any
/// token it creates. Only closed single-result companions can be embedded.
fn token_trigger_companion(
    ctx: &LoweringContext<'_>,
    token_id: &str,
    fragment: &Value,
) -> LoweringResult<Option<AbilityDefinition>> {
    if ctx.schema_version < 6 || !ctx.has_capability("token.creation.typed_ability_definition") {
        return Ok(None);
    }
    let value = fragment.get("value").ok_or_else(|| LoweringError::native("missing token trigger"))?;
    super::bestow_granted::lower_granted_triggered_fragment(value)?;
    let id = exact_str(&value["ability_id"], "token trigger id")?;
    let mut matches = ctx.program.abilities.iter().filter(|child| {
        ctx.is_current_face(child) && child.ability_id == id
    });
    let Some(child) = matches.next() else { return Ok(None) };
    let [effect] = child.effects.as_slice() else { return Ok(None) };
    let op = effect.get("op").and_then(Value::as_str);
    if !matches!((child.event.as_str(), op),
        ("creature.dies.self", Some("create_token" | "modify_stats_until_end_of_turn"))
        | ("creature.attacks", Some("offer_optional_effect" | "surveil"
            | "grant_keyword_until_end_of_turn" | "destroy"))
        | ("life.gained" | "land.enter", Some("place_counters"))
        | ("spell.cast", Some("damage"))
        | ("creature.blocks", Some("prohibit_next_untap"))
        | ("damage.dealt.self", Some("place_player_counters" | "gain_control")))
    {
        return Ok(None);
    }
    if matches.next().is_some() || fragment.as_object().is_none_or(|m| m.len() != 2)
        || !is_version_one(&value["schema_version"])
        || child.key != format!("{}:{id}", ctx.program.oracle_id)
        || value["semantic_key"].as_str() != Some(child.key.as_str())
        || value["event"].as_str() != Some(child.event.as_str())
        || child.trust_level != "trusted" || child.requires_arbiter
        || child.provenance.get("granted_only").and_then(Value::as_bool) != Some(true)
        || !child.has_coverage("granted_triggered_ability")
        || child.active_zone != "battlefield" || child.cost_schema.is_some()
        || !child.handlers.is_empty() || child.trigger_limit.is_some()
        || child.destination.is_some() || !child.modes.is_empty()
        || child.target_schema.as_ref().is_some_and(|s| s.get("count").and_then(Value::as_u64) != Some(1))
        || effect.pointer("/characteristics/ability_fragments").is_some()
        || (op == Some("offer_optional_effect") && effect.get("effects") != Some(&serde_json::json!([
            {"op": "mill", "player": "$controller", "count": 1}
        ])))
    {
        return Err(LoweringError::native("invalid token trigger companion or unsupported recursive grant"));
    }
    let child_ctx = ctx.for_ability(child)?;
    let kind = super::triggers::lower_trigger(&child_ctx, child)?
        .filter(|kind| matches!(kind, AbilityKind::Triggered { .. }))
        .ok_or_else(|| LoweringError::native("unsupported token trigger timing"))?;
    let targets = if let Some(schema) = &child.target_schema {
        super::targets::lower_targets(&child_ctx, schema)?
    } else { Vec::new() };
    let mut created = Vec::new();
    let instruction = super::instructions::lower_instruction_with_derivatives(
        &child_ctx.for_instruction(0), effect, &targets, &mut created,
    )?;
    if !created.is_empty() && (created.len() != 1 || op != Some("create_token")
        || created[0].parent_ability != child.key
        || instruction.token_definition() != Some(&created[0].id))
    {
        return Err(LoweringError::native("unbound child token derivative"));
    }
    Ok(Some(AbilityDefinition {
        id: format!("{token_id}:granted:{}", child.key), kind, targets,
        instructions: vec![instruction], costs: None, modes: Vec::new(), mode_count: None,
        min_modes: None, max_modes: None, allow_repeat_modes: false, target_groups: Vec::new(),
    }))
}

fn lower_fixed_creature_token(
    ctx: &LoweringContext<'_>,
    chars: &Map<String, Value>,
    name: &str,
    raw_chars: &Value,
) -> LoweringResult<TokenDefinition> {
    if !ctx.has_capability("token.creation.fixed_definition")
        && !ctx.has_capability("trigger.keyword.afterlife.fixed")
        && !ctx.has_capability("token.creation.fixed_attacking_definition")
    {
        return Err(LoweringError::native(
            "fixed creature token lacks token.creation.fixed_definition capability",
        ));
    }
    lower_fixed_creature_token_definition(ctx, chars, name, raw_chars)
}

fn lower_fixed_creature_token_definition(
    ctx: &LoweringContext<'_>, chars: &Map<String, Value>, name: &str, raw_chars: &Value,
) -> LoweringResult<TokenDefinition> {
    require_keys(
        raw_chars,
        CREATURE_REQUIRED_KEYS,
        "creature token characteristics",
    )?;
    allow_keys(
        raw_chars,
        CREATURE_ALLOWED_KEYS,
        "creature token characteristics",
    )?;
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
    let mut legendary = false;
    for supertype in &supertypes {
        match supertype.as_str() {
            "token" => {}
            "legendary" => {
                if ctx.schema_version < 6 {
                    return Err(LoweringError::native(format!(
                        "legendary token requires schema version 6+: {raw_type_line:?}"
                    )));
                }
                if legendary {
                    return Err(LoweringError::native(format!(
                        "duplicate legendary supertype on fixed token type_line {raw_type_line:?}"
                    )));
                }
                legendary = true;
            }
            _ => {
                return Err(LoweringError::native(format!(
                    "unsupported supertype on fixed token type_line {raw_type_line:?}"
                )));
            }
        }
    }
    if legendary && head_tokens.get(1).copied() != Some("legendary") {
        return Err(LoweringError::native(format!(
            "legendary token type_line must begin with 'Token Legendary': {raw_type_line:?}"
        )));
    }
    // `parse_type_line` leaves "token" in `raw_types` since it's not a card supertype.
    let type_tokens: Vec<String> = raw_types
        .into_iter()
        .filter(|token| token != "token")
        .collect();
    if head_tokens.len() != 1 + usize::from(legendary) + type_tokens.len() {
        return Err(LoweringError::native(format!(
            "unexpected token type header in {raw_type_line:?}"
        )));
    }

    let card_types = ctx.parse_card_types(&type_tokens)?;
    let has_artifact = card_types.contains(&CardType::Artifact);
    let has_creature = card_types.contains(&CardType::Creature);
    let has_enchantment = card_types.contains(&CardType::Enchantment);
    let has_land = card_types.contains(&CardType::Land);
    let all_unique = card_types.len() == type_tokens.len() && {
        let mut seen = BTreeSet::new();
        card_types.iter().all(|card_type| seen.insert(*card_type))
    };
    let canonical_types = if !has_creature || !all_unique {
        None
    } else if card_types.len() == 1 {
        Some(vec![CardType::Creature])
    } else if ctx.schema_version >= 5 && card_types.len() == 2 && has_artifact {
        // Match `artifacts::token::validate_for_pack`: `[Artifact, Creature]` order for artifact creatures.
        Some(vec![CardType::Artifact, CardType::Creature])
    } else if ctx.schema_version >= 6 {
        match (card_types.len(), has_artifact, has_enchantment, has_land) {
            (2, false, true, false) => Some(vec![CardType::Enchantment, CardType::Creature]),
            (2, false, false, true) => Some(vec![CardType::Land, CardType::Creature]),
            (3, true, true, false) => Some(vec![
                CardType::Artifact,
                CardType::Enchantment,
                CardType::Creature,
            ]),
            _ => None,
        }
    } else {
        None
    };
    let Some(card_types) = canonical_types else {
        return Err(LoweringError::native(format!(
            "unsupported fixed token card types in {raw_type_line:?}"
        )));
    };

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

    let defined = chars["power"] == "*" && chars["toughness"] == "*";
    let (power, toughness) = if defined {
        (None, None)
    } else {
        (
            Some(parse_printed_i32(&chars["power"], "power")?),
            Some(parse_printed_i32(&chars["toughness"], "toughness")?),
        )
    };
    let colors = parse_unique_colors(&chars["colors"])?;

    let keywords = match chars.get("keywords") {
        None => Vec::new(),
        Some(value) => {
            let items = value
                .as_array()
                .ok_or_else(|| LoweringError::native("token keywords must be an array"))?;
            let mut names = Vec::with_capacity(items.len());
            let mut seen_toxic: Vec<u32> = Vec::new();
            for item in items {
                let raw = exact_str(item, "token keyword")?;
                if let Some(rest) = raw.strip_prefix("Toxic ") {
                    let n = rest.parse::<u32>().ok().filter(|&v| v > 0).ok_or_else(|| {
                        LoweringError::native(format!("invalid token Toxic keyword {raw:?}"))
                    })?;
                    let subsumed = chars
                        .get("ability_fragments")
                        .and_then(Value::as_array)
                        .is_some_and(|frags| {
                            frags.iter().any(|f| {
                                f.get("kind").and_then(Value::as_str) == Some("toxic")
                                    && f.get("value")
                                        .and_then(|v| v.get("schema_version"))
                                        .is_some_and(is_version_one)
                                    && f.get("value")
                                        .and_then(|v| v.get("value"))
                                        .and_then(Value::as_u64)
                                        == Some(u64::from(n))
                            })
                        });
                    if subsumed {
                        if seen_toxic.contains(&n) {
                            return Err(LoweringError::native("duplicate token keyword"));
                        }
                        seen_toxic.push(n);
                        continue;
                    }
                }
                names.push(raw);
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

    let (token_id, parent_ability, instruction_path) = token_id_for_context(ctx)?;
    let mut abilities = Vec::new();
    if defined {
        let Some([fragment]) = chars.get("ability_fragments").and_then(Value::as_array).map(Vec::as_slice) else {
            return Err(LoweringError::native("star token requires one characteristic definition"));
        };
        abilities = token_stat_definitions(ctx, &token_id, fragment)?;
    } else if let Some(value) = chars.get("ability_fragments") {
        let items = value
            .as_array()
            .ok_or_else(|| LoweringError::native("token ability_fragments must be an array"))?;
        for (frag_index, item) in items.iter().enumerate() {
            let frag = item.as_object().ok_or_else(|| {
                LoweringError::native("token ability_fragment entry must be an object")
            })?;
            let kind = frag.get("kind").and_then(Value::as_str).ok_or_else(|| {
                LoweringError::native("token ability_fragment entry requires a string `kind`")
            })?;
            if kind == "granted_triggered"
                && let Some(trigger) = token_trigger_companion(ctx, &token_id, item)?
            {
                abilities.push(trigger);
                continue;
            }
            match kind {
                "all_creature_types_characteristic_definition" => {
                    // Lossless only when `Keyword::Changeling` is present: `layers::forms`
                    // and `layers::predicates` already derive all creature types from it.
                    let version_ok =
                        frag.get("value")
                            .and_then(Value::as_object)
                            .is_some_and(|v| {
                                v.len() == 1 && v.get("schema_version").is_some_and(is_version_one)
                            });
                    if frag.len() != 2 || !version_ok || !keywords.contains(&Keyword::Changeling) {
                        return Err(LoweringError::native(
                            "token ability_fragment `all_creature_types_characteristic_definition` requires exact schema_version 1 and Keyword::Changeling",
                        ));
                    }
                }
                "spell_cast_keyword_trigger" => {
                    let frag_value = frag.get("value").and_then(Value::as_object);
                    let is_prowess = frag.len() == 2
                        && frag_value.is_some_and(|v| {
                            v.len() == 3
                                && v.get("kind").and_then(Value::as_str) == Some("prowess")
                                && v.get("amount").and_then(Value::as_u64) == Some(1)
                                && v.get("schema_version").is_some_and(is_version_one)
                        });
                    if !is_prowess
                        || ctx.schema_version < 6
                        || !keywords.contains(&Keyword::Prowess)
                        || !ctx.has_capability("trigger.keyword.prowess")
                    {
                        return Err(LoweringError::native(
                            "token ability_fragment `spell_cast_keyword_trigger` requires schema V6, Keyword::Prowess, trigger.keyword.prowess capability, and exact prowess amount 1",
                        ));
                    }
                    abilities.push(AbilityDefinition {
                        id: format!("{token_id}:prowess:{frag_index}"),
                        kind: AbilityKind::Triggered {
                            event: TriggerEvent::Prowess,
                        },
                        targets: Vec::new(),
                        instructions: vec![Operation::ModifySource {
                            modifier: Modifier {
                                granted_abilities: Vec::new(),
                                power: 1,
                                toughness: 1,
                                keywords: Vec::new(),
                                remove_keywords: Vec::new(),
                                protection: Vec::new(),
                            },
                        }],
                        costs: None,
                        modes: Vec::new(),
                        mode_count: None,
                        min_modes: None,
                        max_modes: None,
                        allow_repeat_modes: false,
                        target_groups: Vec::new(),
                    });
                }
                "granted_activated" => {
                    if frag.len() != 2 {
                        return Err(LoweringError::native(
                            "token ability_fragment `granted_activated` requires exact `kind` and `value` keys",
                        ));
                    }
                    let frag_value = frag.get("value").ok_or_else(|| {
                        LoweringError::native(
                            "token ability_fragment `granted_activated` requires a `value` field",
                        )
                    })?;
                    let ability = match lower_token_granted_mana_ability(
                        ctx, frag_value, &token_id, frag_index,
                    ) {
                        Ok(ability) => ability,
                        Err(orig_err) => crate::lowering::tokens::ability_fragments::lower_token_granted_activated(
                            ctx.schema_version,
                            &token_id,
                            frag_index,
                            frag_value,
                        )
                        .map_err(|w9_err| {
                            if frag_value.get("mana_ability").and_then(Value::as_bool)
                                == Some(false)
                            {
                                w9_err
                            } else {
                                orig_err
                            }
                        })?,
                    };
                    abilities.push(ability);
                }
                _ => {
                    match crate::lowering::tokens::ability_fragments::lower_token_ability_fragment(
                        ctx.schema_version,
                        &token_id,
                        frag_index,
                        &keywords,
                        item,
                    )? {
                        crate::lowering::tokens::ability_fragments::TokenFragmentOutcome::Subsumed => {}
                        crate::lowering::tokens::ability_fragments::TokenFragmentOutcome::Ability(ability) => {
                            abilities.push(ability);
                        }
                    }
                }
            }
        }
    }

    if ctx.schema_version >= 6 && card_types.contains(&CardType::Land) {
        for subtype in &subtypes {
            let Some(color) = basic_land_subtype_color(subtype) else {
                continue;
            };
            let id = format!("{token_id}:static:front:intrinsic-mana-{subtype}");
            if abilities.iter().any(|existing| existing.id == id) {
                continue;
            }
            let mut bundle = [0u32; 6];
            bundle[color.index()] = 1;
            abilities.push(AbilityDefinition {
                id,
                kind: AbilityKind::Activated {
                    activation: ActivationSpec {
                        access: ActivationAccess::BattlefieldController,
                        timing: ActivationTiming::Priority,
                        cost: ActivationCost {
                            mana: ManaCost {
                                generic: 0,
                                colored: [0; 6],
                            },
                            tap_source: true,
                            untap_source: false,
                            sacrifice_source: false,
                            exile_source: false,
                            discard_source: false,
                            life_payment: 0,
                            loyalty_delta: None,
                            crew_power: None,
                            energy_payment: 0,
                            selected_cost: None,
                            station: None,
                        },
                        result: ActivationResult::Mana(ManaOutput::FixedBundle(bundle)),
                        spend_restriction: None,
                        requirements: Default::default(),
                    },
                },
                targets: Vec::new(),
                instructions: Vec::new(),
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            });
        }
    }

    finalize_token(
        ctx,
        token_id,
        parent_ability,
        instruction_path,
        name,
        card_types,
        legendary,
        subtypes,
        colors,
        power,
        toughness,
        keywords,
        abilities,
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
        ("exile", "next_end_step" | "controller_next_end_step") => Ok(TokenCleanup::ExileAtEndStep),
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

/// Only paired, face-local synthetic siblings may move to the derivative.
/// The parent is checked again when the emitted token is finalized.
pub(super) fn equipment_child_parent<'a>(
    program: &'a super::input::CardProgram,
    child: &super::input::AbilityIR,
) -> Option<&'a super::input::AbilityIR> {
    let stem = child.ability_id.strip_prefix("static:")
        .and_then(|s| s.strip_suffix(":token:1"))
        .or_else(|| child.ability_id.strip_prefix("ability:granted:")
            .and_then(|s| s.strip_suffix(":token:2").or_else(|| s.strip_suffix(":token:3"))))
        .or_else(|| child.ability_id.strip_prefix("trigger:")
            .and_then(|s| s.strip_suffix(":granted:token:2")))?;
    let is_attachment_attack = child.event == "creature.attacks"
        && child.ability_id == format!("trigger:{stem}:granted:token:2")
        && child.event_condition.as_ref() == Some(&serde_json::json!({
            "field":"source_attachment_target_ref","op":"eq","value":"$context.card"
        }));
    if child.provenance.get("granted_only")?.as_bool() != Some(true)
        || child.active_zone != "battlefield"
        || (child.event_condition.is_some() && !is_attachment_attack)
        || child.destination.is_some()
        || child.trigger_limit.is_some()
        || !child.modes.is_empty()
        || child.key != format!("{}:{}", program.oracle_id, child.ability_id)
    {
        return None;
    }
    let mut parents = program.abilities.iter().filter(|p| {
        p.resolved_face_id() == child.resolved_face_id()
            && p.ability_id == format!("trigger:{stem}")
            && p.effects.len() == 1
            && p.effects[0]["op"] == "create_token"
            && matches!(p.effects[0]["characteristics"]["type_line"].as_str(),
                Some("Token Artifact — Equipment" | "Token Legendary Artifact — Equipment"))
            && (!child.ability_id.ends_with(":token:3") && !child.ability_id.contains(":granted:token:")
                || equipment_attack::references_child(&p.effects[0], child))
    });
    let parent = parents.next()?;
    parents.next().is_none().then_some(parent)
}

fn lower_equipment_token(
    ctx: &LoweringContext<'_>,
    raw: &Value,
    name: &str,
    legendary: bool,
) -> LoweringResult<TokenDefinition> {
    use serde_json::json;
    use ability_fragments::{TokenFragmentOutcome, lower_token_ability_fragment};
    let invalid = || LoweringError::native("unsupported Equipment derivative or child binding");
    let parent = ctx.current_ability.ok_or_else(invalid)?;
    let stem = parent.ability_id.strip_prefix("trigger:").ok_or_else(invalid)?;
    if ctx.schema_version < 6
        || ctx.current_instruction_index != Some(0)
        || ctx.current_mode.is_some()
        || ctx.has_instruction_children()
        || parent.effects.as_slice() != std::slice::from_ref(raw)
        || raw["quantity"] != 1
        || !["attachment.equip.fixed_mana", "token.creation.fixed_definition",
             "token.creation.typed_ability_definition"].iter().all(|cap| parent.has_capability(cap))
    {
        return Err(invalid());
    }
    let chars = &raw["characteristics"];
    allow_keys(chars, &["type_line", "colors", "literal_token_name_version", "ability_fragments"],
        "Equipment token characteristics")?;
    if chars["literal_token_name_version"] != 1 { return Err(invalid()); }
    let fragments = chars["ability_fragments"].as_array().ok_or_else(invalid)?;
    let (component, fragment, attack) = match fragments.as_slice() {
        [component, fragment] if chars["colors"] == json!([]) => (component, fragment, None),
        [component, trigger, duplicate, fragment] if legendary && chars["colors"] == json!(["W"]) =>
            (component, fragment, Some((trigger, duplicate))),
        _ => return Err(invalid()),
    };
    let lookup = |id: String| {
        let mut children = ctx.program.abilities.iter().filter(|a| a.ability_id == id);
        let child = children.next().ok_or_else(invalid)?;
        if children.next().is_some() || child.requires_arbiter || child.trust_level != "trusted"
            || !ctx.is_current_face(child)
            || equipment_child_parent(ctx.program, child).map(|p| &p.key) != Some(&parent.key)
        {
            return Err(invalid());
        }
        Ok(child)
    };
    let attached = lookup(format!("static:{stem}:token:1"))?;
    let equip_index = if attack.is_some() { 3 } else { 2 };
    let equip = lookup(format!("ability:granted:{stem}:token:{equip_index}"))?;
    if component != &json!({"kind":"static_component","value":{
        "schema_version":1,"semantic_key":attached.key
    }})
        || attached.template_id() != Some("continuous-attached-fixed-characteristics-v1")
        || attached.event != "characteristics.evaluate"
        || attached.handlers.len() != 1
        || attached.handlers[0]["handler_id"] != "continuous.attached.fixed-characteristics.v1"
    {
        return Err(invalid());
    }
    super::activations::validate_token_equip_child(ctx, equip, fragment)?;
    let token_face = super::input::FaceIR {
        type_line: "Artifact — Equipment".into(),
        ..ctx.face.ok_or_else(invalid)?.clone()
    };
    let child_ctx = ctx.for_ability(attached)?;
    let modifier = super::continuous::lower_continuous(&child_ctx.with_face(&token_face), attached)?
        .ok_or_else(invalid)?;
    let (id, parent_key, path) = token_id_for_context(ctx)?;
    let static_body = super::make_ability(
        format!("{id}:static:0"), modifier, vec![], vec![], None, vec![], None,
    );
    let TokenFragmentOutcome::Ability(activation) =
        lower_token_ability_fragment(ctx.schema_version, &id, 1, &[], fragment)?
    else {
        return Err(invalid());
    };
    let mut bodies = vec![static_body, activation];
    let mut colors = Vec::new();
    if let Some((trigger, duplicate)) = attack {
        if parent.event != "creature.dies.self" || parent.active_zone != "battlefield" {
            return Err(invalid());
        }
        let child = lookup(format!("trigger:{stem}:granted:token:2"))?;
        bodies.push(equipment_attack::lower(&id, child, trigger, duplicate)?);
        colors.push(ManaColor::White);
    }
    finalize_token(ctx, id, parent_key, path, name, vec![CardType::Artifact], legendary,
        vec!["equipment".into()], colors, None, None, vec![], bodies)
}

pub(super) fn lower_attached_armor(
    ctx: &LoweringContext<'_>, raw: &Value, targets: &[TargetRequirement],
) -> LoweringResult<TokenDefinition> {
    use serde_json::json;
    let invalid = || LoweringError::native("attached armor token requires the exact enchant-permanent grant");
    let parent = ctx.current_ability.ok_or_else(invalid)?;
    let name = raw.get("name").and_then(Value::as_str).filter(|s| !s.trim().is_empty()).ok_or_else(invalid)?;
    if ctx.schema_version < 6 || parent.event != "activate" || parent.active_zone != "battlefield"
        || !matches!(targets,[TargetRequirement::Object { predicate }] if predicate == &ObjectPredicate {
            zones:vec![Zone::Battlefield],exclude_source:true,..Default::default()
        })
        || !["ability.umbra_armor.fragment","attachment.aura.simple_object","permanent.destroy.umbra_armor",
            "target.revalidate_resolution","token.creation.attached_mask_aura","token.creation.fixed_definition"]
            .iter().all(|cap| parent.has_capability(cap))
        || raw != &json!({"op":"create_token","quantity":1,"name":name,"controller":"$controller",
            "aura_target_ref":"$target.0","characteristics":{
                "type_line":"Token Enchantment \u{2014} Aura","literal_token_name_version":1,"colors":["W"],
                "ability_fragments":[{"kind":"enchant","value":{"controller_relation":"any",
                    "object_kind":"permanent","schema_version":1}},
                    {"kind":"umbra_armor","value":{"schema_version":1}}]
            }})
    {
        return Err(invalid());
    }
    let (id,key,path) = token_id_for_context(ctx)?;
    let armor = super::make_ability(format!("{id}:armor"),AbilityKind::UmbraArmor,
        vec![],vec![],None,vec![],None);
    finalize_token(ctx,id,key,path,name,vec![CardType::Enchantment],false,vec!["aura".into()],
        vec![ManaColor::White],None,None,vec![],vec![armor])
}

fn lower_departure_artifact(
    ctx: &LoweringContext<'_>, raw: &Value, name: &str,
) -> LoweringResult<TokenDefinition> {
    use serde_json::json;
    let invalid = || LoweringError::native("artifact token lacks its exact source departure trigger");
    let parent = ctx.current_ability.ok_or_else(invalid)?;
    let chars = &raw["characteristics"];
    let [fragment] = chars["ability_fragments"].as_array().ok_or_else(invalid)?.as_slice()
        else { return Err(invalid()) };
    if ctx.schema_version < 6 || ctx.current_instruction_index != Some(0)
        || ctx.current_mode.is_some() || ctx.has_instruction_children()
        || parent.effects.as_slice() != std::slice::from_ref(raw) || raw["quantity"] != 1
        || parent.event != "permanent.enter" || parent.active_zone != "battlefield"
        || !parent.has_capability("token.creation.fixed_definition")
        || !parent.has_capability("token.creation.typed_ability_definition")
        || chars != &json!({"type_line":"Token Artifact","colors":[],"keywords":[],
            "literal_token_name_version":1,"ability_fragments":[fragment]})
    {
        return Err(invalid());
    }
    let value = &fragment["value"];
    let semantic_key = value["semantic_key"].as_str().ok_or_else(invalid)?;
    let label = value["label"].as_str().filter(|s| !s.is_empty()).ok_or_else(invalid)?;
    let mut candidates = ctx.program.abilities.iter().filter(|ab| ab.key == semantic_key);
    let child = candidates.next().ok_or_else(invalid)?;
    if candidates.next().is_some() || child.requires_arbiter || child.trust_level != "trusted"
        || !ctx.is_current_face(child) || child.event != "permanent.leave.self"
        || child.active_zone != "battlefield" || child.event_condition.is_some() || child.trigger_limit.is_some()
        || child.provenance.get("granted_only").and_then(Value::as_bool) != Some(true)
        || child.ability_id != format!("{}:granted:token:1",parent.ability_id)
        || child.key != format!("{}:{}",ctx.program.oracle_id,child.ability_id)
        || child.effects != [json!({"op":"damage","amount":2,"source":"$source","target":"$target.0"})]
        || fragment != &json!({"kind":"granted_triggered","value":{"event":"permanent.leave.self",
            "schema_version":1,"ability_id":child.ability_id,"semantic_key":semantic_key,"label":label}})
    {
        return Err(invalid());
    }
    let child_ctx = ctx.for_ability(child)?;
    let targets = super::targets::lower_targets(&child_ctx,child.target_schema.as_ref().ok_or_else(invalid)?)?;
    if targets != [TargetRequirement::AnyTarget] { return Err(invalid()); }
    let event = super::triggers::lower_trigger(&child_ctx,child)?.ok_or_else(invalid)?;
    let damage = super::instructions::lower_instruction(&child_ctx.for_instruction(0),&child.effects[0],&targets)?;
    let (id,key,path) = token_id_for_context(ctx)?;
    let triggered = super::make_ability(format!("{id}:departure"),event,targets,vec![damage],None,vec![],None);
    finalize_token(ctx,id,key,path,name,vec![CardType::Artifact],false,vec![],vec![],
        None,None,vec![],vec![triggered])
}

/// Lower any closed fixed token definition (creature, artifact creature such as Germ,
/// or predefined ability token: Treasure, Gold, Food, Clue, Map, Shard, Powerstone,
/// Blood, Mutagen, Lander, Junk, Heartwood).
pub fn lower_fixed_token(
    ctx: &LoweringContext<'_>,
    raw: &Value,
) -> LoweringResult<TokenDefinition> {
    let (chars, name) = check_closed_fixed_effect(raw)?;
    let raw_chars = &raw["characteristics"];
    if raw_chars["type_line"] == "Token Artifact" && raw_chars.get("ability_fragments").is_some() {
        return lower_departure_artifact(ctx,raw,name);
    }
    if let Some(line @ ("Token Artifact — Equipment" | "Token Legendary Artifact — Equipment")) =
        raw_chars["type_line"].as_str()
    {
        return lower_equipment_token(ctx, raw, name, line == "Token Legendary Artifact — Equipment");
    }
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
    legendary: bool,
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
    costs: Option<&'a _np_rules_native::game::artifacts::CostSpec>,
    modes: &'a [_np_rules_native::game::artifacts::ModeDefinition],
    mode_count: Option<u16>,
    target_groups: &'a [_np_rules_native::game::artifacts::TargetGroup],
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
        legendary: token.legendary,
        subtypes: &token.subtypes,
        colors: &token.colors,
        power: token.power,
        toughness: token.toughness,
        keywords: &token.keywords,
        abilities,
    }
}

/// Deterministically deduplicate `token` against `derivatives` by exact address
/// and characteristics.
///
/// Cross-ability tokens keep distinct entries so `artifacts::validation` can
/// verify exact derivative closure for each `(parent_ability, instruction_path)`.
pub fn register_token(derivatives: &mut Vec<TokenDefinition>, token: TokenDefinition) -> CardId {
    let target = token_characteristics(&token);
    if let Some(existing) = derivatives.iter().find(|candidate| {
        candidate.id == token.id
            && candidate.parent_ability == token.parent_ability
            && candidate.instruction_path == token.instruction_path
            && token_characteristics(candidate) == target
    }) {
        return existing.id.clone();
    }
    let id = token.id.clone();
    derivatives.push(token);
    id
}

const INCUBATE_KEYS: &[&str] = &[
    "op",
    "controller",
    "source",
    "amount",
    "repetitions",
    "schema_version",
];
const CREATE_TOKEN_THEN_COUNTERS_KEYS: &[&str] = &[
    "op",
    "controller",
    "source",
    "amount",
    "schema_version",
    "token",
    "token_mechanics",
];
const CREATE_ROLE_TOKEN_KEYS: &[&str] = &[
    "op",
    "controller",
    "name",
    "quantity",
    "aura_target_ref",
    "characteristics",
];
const ROLE_CHARACTERISTICS_KEYS: &[&str] = &["type_line", "colors", "ability_fragments"];
const ROLE_ENCHANT_VALUE_KEYS: &[&str] = &["controller_relation", "object_kind", "schema_version"];
const ROLE_STATIC_VALUE_KEYS: &[&str] = &["schema_version", "semantic_key"];
const ROLE_WICKED_TRIGGER_VALUE_KEYS: &[&str] = &[
    "ability_id",
    "event",
    "label",
    "schema_version",
    "semantic_key",
];
const ROLE_TOKEN_TYPE_LINE: &str = "Token Enchantment \u{2014} Aura Role";
const WICKED_ROLE_TRIGGER_EVENT: &str = "permanent.graveyard.self";
const WICKED_ROLE_TRIGGER_LABEL: &str =
    "When this enchantment is put into a graveyard from the battlefield, each opponent loses 1 life.";

/// Strictly parsed `incubate` instruction spec matching the exact corpus JSON shape
/// (`22/22` occurrences), ready for Wave 4B wiring into `Operation::Incubate`.
#[derive(Clone, Debug, PartialEq, Eq)]
pub(super) struct IncubateSpec {
    pub amount: AmountExpr,
    pub repetitions: u32,
}

/// Parse a closed `incubate` instruction JSON object into [`IncubateSpec`].
///
/// Requires `schema_version >= 6`, exact keys, `controller == "$controller"`,
/// `source == "$source"`, descriptor `schema_version == 1`, positive `repetitions`,
/// and a representable non-negative `amount` via [`super::quantities::lower_amount`].
pub(super) fn parse_incubate_spec(
    raw: &Value,
    schema_version: u16,
) -> LoweringResult<IncubateSpec> {
    if schema_version < 6 {
        return Err(LoweringError::native(
            "incubate instruction requires schema version 6+",
        ));
    }
    let map = require_keys(raw, INCUBATE_KEYS, "incubate")?;
    allow_keys(raw, INCUBATE_KEYS, "incubate")?;
    if map["op"].as_str() != Some("incubate")
        || map["controller"].as_str() != Some("$controller")
        || map["source"].as_str() != Some("$source")
        || !is_version_one(&map["schema_version"])
    {
        return Err(LoweringError::native(
            "incubate requires op `incubate`, controller `$controller`, source `$source`, and schema_version 1",
        ));
    }
    let repetitions = map["repetitions"]
        .as_u64()
        .ok_or_else(|| LoweringError::native("incubate.repetitions must be a positive integer"))?;
    if repetitions == 0 || repetitions > u32::MAX as u64 {
        return Err(LoweringError::native(
            "incubate.repetitions is out of native u32 bounds",
        ));
    }
    let amount = super::quantities::lower_amount(&map["amount"], schema_version)?;
    if matches!(amount, AmountExpr::Fixed(n) if n < 0) {
        return Err(LoweringError::native(
            "incubate.amount must be non-negative",
        ));
    }
    Ok(IncubateSpec {
        amount,
        repetitions: repetitions as u32,
    })
}

/// Strictly parsed `create_token_then_counters` instruction spec matching the
/// exact corpus JSON shape (`schema_version == 1`: 16/18 occurrences; `sv=2`/`sv=3`
/// with `amount: 0` remain fail-closed), ready for Wave 4B wiring into
/// `Operation::CreateTokenThenCounters`.
#[derive(Clone, Debug, PartialEq, Eq)]
pub(super) struct CreateTokenThenCountersSpec {
    pub token: TokenDefinition,
    pub amount: AmountExpr,
    pub counter_kind: CounterKind,
}

/// Parse a closed `create_token_then_counters` instruction JSON object into
/// [`CreateTokenThenCountersSpec`].
///
/// Requires `ctx.schema_version >= 6`, exact keys, `controller == "$controller"`,
/// `source == "$source"`, descriptor `schema_version == 1`,
/// `token_mechanics == ["cr-111-tokens"]`, a valid nested fixed token definition
/// lowered via [`lower_fixed_token`], and a representable non-negative `amount`
/// via [`super::quantities::lower_amount`].
pub(super) fn parse_create_token_then_counters_spec(
    ctx: &LoweringContext<'_>,
    raw: &Value,
) -> LoweringResult<CreateTokenThenCountersSpec> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "create_token_then_counters instruction requires schema version 6+",
        ));
    }
    let map = require_keys(
        raw,
        CREATE_TOKEN_THEN_COUNTERS_KEYS,
        "create_token_then_counters",
    )?;
    allow_keys(
        raw,
        CREATE_TOKEN_THEN_COUNTERS_KEYS,
        "create_token_then_counters",
    )?;
    if map["op"].as_str() != Some("create_token_then_counters")
        || map["controller"].as_str() != Some("$controller")
        || map["source"].as_str() != Some("$source")
    {
        return Err(LoweringError::native(
            "create_token_then_counters requires op `create_token_then_counters`, controller `$controller`, and source `$source`",
        ));
    }
    if !is_version_one(&map["schema_version"]) {
        return Err(LoweringError::native(
            "create_token_then_counters currently supports only schema_version 1",
        ));
    }
    let mechanics = map["token_mechanics"].as_array().ok_or_else(|| {
        LoweringError::native("create_token_then_counters.token_mechanics must be an array")
    })?;
    if mechanics.len() != 1 || mechanics[0].as_str() != Some("cr-111-tokens") {
        return Err(LoweringError::native(
            "create_token_then_counters.token_mechanics must be [\"cr-111-tokens\"]",
        ));
    }
    let amount = super::quantities::lower_amount(&map["amount"], ctx.schema_version)?;
    if matches!(amount, AmountExpr::Fixed(n) if n < 0) {
        return Err(LoweringError::native(
            "create_token_then_counters.amount must be non-negative",
        ));
    }
    let token = lower_fixed_token(ctx, &map["token"])?;
    Ok(CreateTokenThenCountersSpec {
        token,
        amount,
        counter_kind: CounterKind::PlusOnePlusOne,
    })
}

/// Closed set of predefined CR 303.7 Role token names observed in the corpus
/// (`27/27` occurrences).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum RoleTokenKind {
    Cursed,
    Monster,
    Royal,
    Sorcerer,
    Virtuous,
    Wicked,
    YoungHero,
}

impl RoleTokenKind {
    fn from_name(name: &str) -> Option<Self> {
        match name {
            "Cursed" => Some(Self::Cursed),
            "Monster" => Some(Self::Monster),
            "Royal" => Some(Self::Royal),
            "Sorcerer" => Some(Self::Sorcerer),
            "Virtuous" => Some(Self::Virtuous),
            "Wicked" => Some(Self::Wicked),
            "Young Hero" => Some(Self::YoungHero),
            _ => None,
        }
    }
}

/// Strictly parsed `create_role_token` instruction spec matching the exact
/// corpus JSON shape (`27/27` occurrences), ready for Wave 4B wiring into
/// `Operation::CreateAttachedRoleToken`.
#[derive(Clone, Debug, PartialEq, Eq)]
pub(crate) struct CreateRoleTokenSpec {
    pub role: RoleTokenKind,
    pub aura_target_ref: String,
    pub static_semantic_key: String,
    pub wicked_trigger_ability_id: Option<String>,
    pub wicked_trigger_semantic_key: Option<String>,
}

/// Parse a closed `create_role_token` instruction JSON object into
/// [`CreateRoleTokenSpec`].
///
/// Requires `schema_version >= 6`, exact keys, `controller == "$controller"`,
/// `quantity == 1`, non-empty `aura_target_ref`, a known CR 303.7 Role name,
/// `type_line == "Token Enchantment â€” Aura Role"`, `colors == []`, and exact
/// `ability_fragments` (`enchant` + `static_component`, plus the exact
/// graveyard-to-life-loss `granted_triggered` fragment for `Wicked`).
pub(crate) fn parse_create_role_token_spec(
    raw: &Value,
    schema_version: u16,
) -> LoweringResult<CreateRoleTokenSpec> {
    if schema_version < 6 {
        return Err(LoweringError::native(
            "create_role_token instruction requires schema version 6+",
        ));
    }
    let map = require_keys(raw, CREATE_ROLE_TOKEN_KEYS, "create_role_token")?;
    allow_keys(raw, CREATE_ROLE_TOKEN_KEYS, "create_role_token")?;
    if map["op"].as_str() != Some("create_role_token")
        || map["controller"].as_str() != Some("$controller")
    {
        return Err(LoweringError::native(
            "create_role_token requires op `create_role_token` and controller `$controller`",
        ));
    }
    if map["quantity"].as_u64() != Some(1) {
        return Err(LoweringError::native(
            "create_role_token.quantity must be exactly 1",
        ));
    }
    let name = exact_str(&map["name"], "create_role_token.name")?;
    let role = RoleTokenKind::from_name(name).ok_or_else(|| {
        LoweringError::native(format!("unsupported create_role_token role name {name:?}"))
    })?;
    let aura_target_ref = exact_str(&map["aura_target_ref"], "create_role_token.aura_target_ref")?;
    if aura_target_ref.trim().is_empty() {
        return Err(LoweringError::native(
            "create_role_token.aura_target_ref must be non-empty",
        ));
    }

    let chars = require_keys(
        &map["characteristics"],
        ROLE_CHARACTERISTICS_KEYS,
        "create_role_token.characteristics",
    )?;
    allow_keys(
        &map["characteristics"],
        ROLE_CHARACTERISTICS_KEYS,
        "create_role_token.characteristics",
    )?;
    if chars["type_line"].as_str() != Some(ROLE_TOKEN_TYPE_LINE) {
        return Err(LoweringError::native(format!(
            "create_role_token.characteristics.type_line must be {ROLE_TOKEN_TYPE_LINE:?}"
        )));
    }
    if chars["colors"].as_array().is_none_or(|c| !c.is_empty()) {
        return Err(LoweringError::native(
            "create_role_token.characteristics.colors must be empty",
        ));
    }
    let frags = chars["ability_fragments"].as_array().ok_or_else(|| {
        LoweringError::native(
            "create_role_token.characteristics.ability_fragments must be an array",
        )
    })?;
    let expected_frags = if role == RoleTokenKind::Wicked { 3 } else { 2 };
    if frags.len() != expected_frags {
        return Err(LoweringError::native(format!(
            "create_role_token {name:?} expects exactly {expected_frags} ability_fragments, got {}",
            frags.len()
        )));
    }

    let mut has_enchant = false;
    let mut static_semantic_key: Option<String> = None;
    let mut wicked_trigger_ability_id: Option<String> = None;
    let mut wicked_trigger_semantic_key: Option<String> = None;

    for frag in frags {
        let frag_map = require_keys(frag, &["kind", "value"], "create_role_token fragment")?;
        allow_keys(frag, &["kind", "value"], "create_role_token fragment")?;
        let kind = exact_str(&frag_map["kind"], "create_role_token fragment.kind")?;
        let value = &frag_map["value"];
        match kind {
            "enchant" => {
                if has_enchant {
                    return Err(LoweringError::native(
                        "duplicate `enchant` fragment on create_role_token",
                    ));
                }
                let val_map = require_keys(
                    value,
                    ROLE_ENCHANT_VALUE_KEYS,
                    "create_role_token enchant fragment",
                )?;
                allow_keys(
                    value,
                    ROLE_ENCHANT_VALUE_KEYS,
                    "create_role_token enchant fragment",
                )?;
                if val_map["controller_relation"].as_str() != Some("any")
                    || val_map["object_kind"].as_str() != Some("creature")
                    || !is_version_one(&val_map["schema_version"])
                {
                    return Err(LoweringError::native(
                        "create_role_token `enchant` fragment must enchant any creature (schema_version 1)",
                    ));
                }
                has_enchant = true;
            }
            "static_component" => {
                if static_semantic_key.is_some() {
                    return Err(LoweringError::native(
                        "duplicate `static_component` fragment on create_role_token",
                    ));
                }
                let val_map = require_keys(
                    value,
                    ROLE_STATIC_VALUE_KEYS,
                    "create_role_token static_component fragment",
                )?;
                allow_keys(
                    value,
                    ROLE_STATIC_VALUE_KEYS,
                    "create_role_token static_component fragment",
                )?;
                if !is_version_one(&val_map["schema_version"]) {
                    return Err(LoweringError::native(
                        "create_role_token `static_component` fragment requires schema_version 1",
                    ));
                }
                let semantic_key = exact_str(
                    &val_map["semantic_key"],
                    "create_role_token static_component.semantic_key",
                )?;
                if semantic_key.trim().is_empty() {
                    return Err(LoweringError::native(
                        "create_role_token static_component.semantic_key must be non-empty",
                    ));
                }
                static_semantic_key = Some(semantic_key.to_string());
            }
            "granted_triggered" if role == RoleTokenKind::Wicked => {
                if wicked_trigger_ability_id.is_some() {
                    return Err(LoweringError::native(
                        "duplicate `granted_triggered` fragment on Wicked Role token",
                    ));
                }
                let val_map = require_keys(
                    value,
                    ROLE_WICKED_TRIGGER_VALUE_KEYS,
                    "create_role_token Wicked granted_triggered fragment",
                )?;
                allow_keys(
                    value,
                    ROLE_WICKED_TRIGGER_VALUE_KEYS,
                    "create_role_token Wicked granted_triggered fragment",
                )?;
                if val_map["event"].as_str() != Some(WICKED_ROLE_TRIGGER_EVENT)
                    || val_map["label"].as_str() != Some(WICKED_ROLE_TRIGGER_LABEL)
                    || !is_version_one(&val_map["schema_version"])
                {
                    return Err(LoweringError::native(
                        "Wicked Role `granted_triggered` fragment must match canonical graveyard life-loss trigger",
                    ));
                }
                let ability_id = exact_str(
                    &val_map["ability_id"],
                    "create_role_token granted_triggered.ability_id",
                )?;
                let semantic_key = exact_str(
                    &val_map["semantic_key"],
                    "create_role_token granted_triggered.semantic_key",
                )?;
                if ability_id.trim().is_empty() || semantic_key.trim().is_empty() {
                    return Err(LoweringError::native(
                        "Wicked Role `granted_triggered` identity fields must be non-empty",
                    ));
                }
                wicked_trigger_ability_id = Some(ability_id.to_string());
                wicked_trigger_semantic_key = Some(semantic_key.to_string());
            }
            other => {
                return Err(LoweringError::native(format!(
                    "unsupported create_role_token fragment kind {other:?} for role {name:?}"
                )));
            }
        }
    }

    if !has_enchant {
        return Err(LoweringError::native(
            "create_role_token requires an `enchant` fragment",
        ));
    }
    let static_semantic_key = static_semantic_key.ok_or_else(|| {
        LoweringError::native("create_role_token requires a `static_component` fragment")
    })?;
    if role == RoleTokenKind::Wicked && wicked_trigger_ability_id.is_none() {
        return Err(LoweringError::native(
            "Wicked Role token requires its canonical `granted_triggered` fragment",
        ));
    }

    Ok(CreateRoleTokenSpec {
        role,
        aura_target_ref: aura_target_ref.to_string(),
        static_semantic_key,
        wicked_trigger_ability_id,
        wicked_trigger_semantic_key,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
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
    fn subtype_less_sacrifice_mana_derivative_preserves_the_exact_life_rider() {
        use _np_rules_native::game::artifacts::activation_requirements::ManaLifeGain;
        use _np_rules_native::game::artifacts::instruction::RecipientRef;
        let (record, program) = test_record_program(vec![
            "token.creation.fixed_definition", "mana.activated.fixed_life_gain",
        ]);
        let ctx = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0]).unwrap().for_instruction(0);
        let node = json!({
            "op":"create_token","quantity":1,"controller":"$controller","name":"Banana",
            "characteristics":{"type_line":"Token Artifact","colors":[],"literal_token_name_version":1,
                "activated_ability_profile":"tap_sac_red_or_green_gain_two_life_v1",
                "display_text":"{T}, Sacrifice this token: Add {R} or {G}. You gain 2 life."}
        });
        let mut token = lower_fixed_token(&ctx, &node).expect("closed subtype-less mana token");
        let distributed = json!({"op":"create_distributed_tokens","controller":"$controller",
            "scope":"each_player","token":node});
        let mut derivatives = Vec::new();
        let operation = crate::lowering::instructions::counters_tokens::token_batch::lower_create_distributed_tokens(
            &ctx, distributed.as_object().unwrap(), &[], &mut derivatives,
        ).unwrap();
        assert!(matches!(operation, Operation::CreateToken {
            count: 1, token: ref id, recipient: Some(RecipientRef::AllPlayers), ..
        } if id == &token.id));
        assert_eq!(derivatives.as_slice(), std::slice::from_ref(&token));
        assert!(token.subtypes.is_empty() && token.validate_for_pack(6));
        assert!(!token.validate_for_pack(5));
        let AbilityKind::Activated { activation } = &mut token.abilities[0].kind
        else { panic!("expected derivative mana activation") };
        assert_eq!(activation.requirements.mana_life_gain, Some(ManaLifeGain::TwoAfterSourceSacrifice));
        assert!(activation.cost.tap_source && activation.cost.sacrifice_source);
        activation.requirements.mana_life_gain = None;
        assert!(!token.validate_for_pack(6));
    }

    #[test]
    fn token_trigger_requires_matching_typed_sibling() {
        let (rec, mut prog) = test_record_program(vec!["token.creation.typed_ability_definition"]);
        let fragment = json!({"kind":"granted_triggered", "value":{
            "schema_version":1, "event":"creature.attacks", "ability_id":"trigger:front:n1:granted:token:1",
            "semantic_key":"card-1:trigger:front:n1:granted:token:1", "label":"Whenever this token attacks, surveil 1."
        }});
        prog.abilities.push(AbilityIR {
            key: "card-1:trigger:front:n1:granted:token:1".into(),
            ability_id: "trigger:front:n1:granted:token:1".into(),
            event: "creature.attacks".into(), active_zone: "battlefield".into(),
            face_id: Some("front".into()), trust_level: "trusted".into(),
            provenance: json!({"granted_only":true, "template_id":"fixed-typed-effect-source-attacks-trigger-v1"}),
            coverage: vec!["generated_oracle_ir".into(), "granted_triggered_ability".into(),
                "fixed-typed-event-effect-trigger".into(), "trigger-event-normalized-self-attack".into(), "surveil".into()],
            capability_dependencies: vec!["trigger.effect.fixed_event".into(), "trigger.event.normalized_self_attack".into(),
                "trigger.placement.apnap".into(), "library.surveil.fixed_controller".into()],
            event_condition: Some(json!({"field":"card","op":"eq","value":"$source.ref"})),
            effects: vec![json!({"op":"surveil","player":"$controller","count":1})],
            ..Default::default()
        });
        let ctx = LoweringContext::new(&rec, &prog, 6).for_ability(&prog.abilities[0]).unwrap();
        let child = token_trigger_companion(&ctx, "token:parent:0", &fragment).unwrap().unwrap();
        assert_eq!(child.instructions.len(), 1);
        assert_eq!(serde_json::from_value::<AbilityDefinition>(serde_json::to_value(&child).unwrap()).unwrap(), child);
        let mut bad = fragment;
        bad["value"]["semantic_key"] = json!("different-card:trigger:front:n1:granted:token:1");
        assert!(token_trigger_companion(&ctx, "token:parent:0", &bad).is_err());
    }

    #[test]
    fn token_counter_companion_uses_its_exact_controlled_occurrence() {
        for (event, template, event_cap, condition) in [
            ("life.gained", "fixed-counter-controller-life-gain-trigger-v1",
                "trigger.event.normalized_life_gain",
                json!({"field":"player","op":"eq","value":"$source.controller"})),
            ("land.enter", "fixed-counter-controlled-land-entry-trigger-v1",
                "trigger.event.normalized_zone_change",
                json!({"field":"controller","op":"eq","value":"$source.controller"})),
        ] {
            let (record, mut program) = test_record_program(vec!["token.creation.typed_ability_definition"]);
            let fragment = json!({"kind":"granted_triggered","value":{
                "schema_version":1, "event":event, "ability_id":"trigger:front:n1:granted:token:1",
                "semantic_key":"card-1:trigger:front:n1:granted:token:1",
                "label":"Put a +1/+1 counter on this token."
            }});
            program.abilities.push(AbilityIR {
                key: "card-1:trigger:front:n1:granted:token:1".into(),
                ability_id: "trigger:front:n1:granted:token:1".into(),
                event: event.into(), active_zone: "battlefield".into(),
                face_id: Some("front".into()), trust_level: "trusted".into(),
                provenance: json!({"granted_only":true, "template_id":template}),
                coverage: ["generated_oracle_ir","granted_triggered_ability","fixed-counter-event-trigger",
                    "trigger-event-normalized-life-gain","trigger-event-normalized-zone-change"]
                    .into_iter().map(str::to_owned).collect(),
                capability_dependencies: ["counter.producer.fixed_effect","counter.producer.fixed_event_trigger",
                    "trigger.placement.apnap",event_cap].into_iter().map(str::to_owned).collect(),
                event_condition: Some(condition),
                effects: vec![json!({"op":"place_counters","amount":1,"counter":"+1/+1",
                    "card":"$source.zone_object","source":"$source"})],
                ..Default::default()
            });
            let check = |program: &CardProgram, fragment: &Value| {
                let ctx = LoweringContext::new(&record, program, 6).for_ability(&program.abilities[0]).unwrap();
                token_trigger_companion(&ctx, "token:parent:0", fragment)
            };
            let rule = check(&program, &fragment).unwrap().unwrap();
            assert!(matches!(rule.kind, AbilityKind::Triggered { .. }));
            assert_eq!(rule.instructions, [Operation::AddSourceCounters {
                kind: _np_rules_native::game::artifacts::CounterKind::PlusOnePlusOne, count: 1,
            }]);
            assert!(rule.targets.is_empty());
            let mut bad = fragment.clone();
            bad["value"]["event"] = json!("creature.attacks");
            assert!(check(&program, &bad).is_err());
            program.abilities[1].provenance["granted_only"] = json!(false);
            assert!(check(&program, &fragment).is_err());
        }
    }

    #[test]
    fn equipment_derivative_binds_grants_and_rejects_cross_wiring() {
        let (record, mut program) = test_record_program(vec![]);
        program.abilities = serde_json::from_value(json!([
          {
            "key": "card-1:ability:granted:front:n2:token:2",
            "ability_id": "ability:granted:front:n2:token:2",
            "face_id": "front",
            "active_zone": "battlefield",
            "event": "activate",
            "trust_level": "trusted",
            "capability_dependencies": [
              "attachment.action.fixed_source",
              "attachment.equip.fixed_mana",
              "target.revalidate_resolution"
            ],
            "effects": [
              {
                "attachment_kind": "equipment",
                "op": "attach",
                "source": "$source.zone_object",
                "target": "$target.0"
              }
            ],
            "handlers": [
              {
                "ability": {
                  "ability_id": "ab1",
                  "activation_conditions": [],
                  "activation_limit": null,
                  "builtin_semantic_key": "builtin:equip",
                  "choices": [],
                  "color_set_mana_output": null,
                  "complex_symbols": [],
                  "cost_text": "{2}",
                  "crew_threshold": null,
                  "discard_source": false,
                  "dynamic_mana_output": null,
                  "effect_text": "Attach this Equipment to target creature you control. Activate only as a sorcery.",
                  "energy_payment": 0,
                  "exile_source": false,
                  "fixed_mana_outputs": [],
                  "generic_reduction_per_legendary_creature": 0,
                  "library_search_types": [],
                  "life_payment": 0,
                  "line_index": 0,
                  "loyalty_delta": null,
                  "mana": {
                    "B": 0,
                    "C": 0,
                    "G": 0,
                    "GENERIC": 2,
                    "R": 0,
                    "U": 0,
                    "W": 0
                  },
                  "mana_ability": false,
                  "mana_spend_restriction": null,
                  "oracle_line": "Equip {2}",
                  "sacrifice_source": false,
                  "schema_version": 1,
                  "sorcery_speed": true,
                  "tap_source": false,
                  "target_schema": {
                    "categories": [
                      "permanent"
                    ],
                    "controller": "you",
                    "count": 1,
                    "creature": true,
                    "zones": [
                      "battlefield"
                    ]
                  },
                  "uncompiled_costs": [],
                  "untap_source": false,
                  "zones": [
                    "battlefield"
                  ]
                },
                "event": "activate",
                "handler_id": "activation.catalog.pinned.v1",
                "requires_complete_card_program": true,
                "schema_version": 1
              }
            ],
            "target_schema": {
              "categories": [
                "permanent"
              ],
              "controller": "you",
              "count": 1,
              "creature": true,
              "zones": [
                "battlefield"
              ]
            },
            "cost_schema": {
              "choices": [],
              "complex_symbols": [],
              "discard_source": false,
              "energy_payment": 0,
              "exile_source": false,
              "life_payment": 0,
              "loyalty_delta": null,
              "mana": {
                "B": 0,
                "C": 0,
                "G": 0,
                "GENERIC": 2,
                "R": 0,
                "U": 0,
                "W": 0
              },
              "sacrifice_source": false,
              "source_counter_removal_cost": null,
              "tap_source": false,
              "text": "{2}",
              "uncompiled_costs": [],
              "untap_source": false
            },
            "provenance": {
              "granted_only": true,
              "template_id": "fixed-source-equipment-attach-trigger-v1"
            }
          },
          {
            "key": "card-1:static:front:n2:token:1",
            "ability_id": "static:front:n2:token:1",
            "face_id": "front",
            "active_zone": "battlefield",
            "event": "characteristics.evaluate",
            "trust_level": "trusted",
            "capability_dependencies": [
              "continuous.attached.fixed_characteristics"
            ],
            "effects": [],
            "handlers": [
              {
                "condition": {
                  "relation": "source_attached_object",
                  "types_all": [
                    "creature"
                  ]
                },
                "event": "characteristics.evaluate",
                "handler_id": "continuous.attached.fixed-characteristics.v1",
                "modifier": {
                  "add_abilities": [],
                  "add_ability_fragments": [],
                  "add_rules_text": [],
                  "base_power": null,
                  "base_toughness": null,
                  "color_operations": [],
                  "power": 1,
                  "quantity": null,
                  "quantity_power": 0,
                  "quantity_toughness": 0,
                  "remove_abilities": [],
                  "remove_all_abilities": false,
                  "toughness": 0,
                  "type_operations": []
                },
                "schema_version": 1
              }
            ],
            "target_schema": null,
            "cost_schema": null,
            "provenance": {
              "granted_only": true,
              "template_id": "continuous-attached-fixed-characteristics-v1"
            }
          },
          {
            "key": "card-1:trigger:front:n2",
            "ability_id": "trigger:front:n2",
            "face_id": "front",
            "active_zone": "battlefield",
            "event": "zone.change",
            "trust_level": "trusted",
            "capability_dependencies": [
              "attachment.equip.fixed_mana",
              "token.creation.fixed_definition",
              "token.creation.typed_ability_definition",
              "trigger.event.normalized_zone_change",
              "trigger.placement.apnap"
            ],
            "effects": [
              {
                "characteristics": {
                  "ability_fragments": [
                    {
                      "kind": "static_component",
                      "value": {
                        "schema_version": 1,
                        "semantic_key": "card-1:static:front:n2:token:1"
                      }
                    },
                    {
                      "kind": "granted_activated",
                      "value": {
                        "ability_id": "ability:granted:front:n2:token:2",
                        "cost_text": "{2}",
                        "effect_text": "Attach this Equipment to target creature you control. Activate only as a sorcery.",
                        "fixed_mana_outputs": [],
                        "mana": {
                          "GENERIC": 2
                        },
                        "mana_ability": false,
                        "schema_version": 1,
                        "semantic_key": "card-1:ability:granted:front:n2:token:2",
                        "sorcery_speed": true,
                        "tap_source": false
                      }
                    }
                  ],
                  "colors": [],
                  "literal_token_name_version": 1,
                  "type_line": "Token Artifact — Equipment"
                },
                "controller": "$controller",
                "name": "Test Equipment",
                "op": "create_token",
                "quantity": 1
              }
            ],
            "handlers": [],
            "target_schema": null,
            "cost_schema": null,
            "provenance": {
              "template_id": "create-fixed-named-equipment-token-v1"
            }
          }
        ])).unwrap();
        let lower = |program: &CardProgram| {
            let parent = &program.abilities[2];
            let ctx = LoweringContext::new(&record, program, 6)
                .for_ability(parent).unwrap().for_instruction(0);
            lower_fixed_token(&ctx, &parent.effects[0])
        };
        let token = lower(&program).unwrap();
        assert!(token.validate_for_pack(6));
        assert!(!token.validate_for_pack(5));
        assert_eq!(token.abilities.len(), 2);
        assert!(matches!(token.abilities[0].kind, AbilityKind::Continuous { .. }));
        assert_eq!(token.abilities[1].instructions, [Operation::AttachSource { target: 0 }]);
        let mut forged = token.clone();
        forged.abilities[1].targets.clear();
        assert!(!forged.validate_for_pack(6));
        let mut bad = program.clone();
        bad.abilities[1].requires_arbiter = true;
        assert!(lower(&bad).is_err());
        let mut bad = program.clone();
        bad.abilities[0].handlers[0]["ability"]["tap_source"] = json!(true);
        assert!(lower(&bad).is_err());
        let mut bad = program.clone();
        bad.abilities[2].effects[0]["characteristics"]["ability_fragments"][0]["value"]
            ["semantic_key"] = json!("other:static:front:n2:token:1");
        assert!(lower(&bad).is_err());
        let mut bad = program.clone();
        bad.abilities[2].effects[0]["characteristics"]["extra"] = json!(true);
        assert!(lower(&bad).is_err());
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
        let ctx = base
            .for_ability(&program.abilities[0])
            .unwrap()
            .for_instruction(0);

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
        let ctx = base
            .for_ability(&program.abilities[0])
            .unwrap()
            .for_instruction(0);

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
        assert_eq!(
            lowered.card_types,
            vec![CardType::Artifact, CardType::Creature]
        );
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
        assert!(
            lower_fixed_token(&ctx, &tapped)
                .unwrap_err()
                .message
                .contains("tapped")
        );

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
        assert!(
            lower_fixed_token(&ctx, &blood)
                .unwrap_err()
                .message
                .contains("discard-and-draw")
        );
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

    #[test]
    fn star_tokens_preserve_live_stat_queries_and_reject_incomplete_axes() {
        let (record, program) = test_record_program(vec!["token.creation.fixed_definition"]);
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base.for_ability(&program.abilities[0]).unwrap().for_instruction(0);
        let mut raw = json!({
            "op":"create_token", "controller":"$controller", "quantity":1, "name":"Spirit",
            "characteristics":{
                "type_line":"Token Creature Enchantment \u{2014} Spirit",
                "colors":["W","B"], "power":"*", "toughness":"*", "keywords":[],
                "literal_token_name_version":1,
                "ability_fragments":[{"kind":"query_power_toughness_definition","value":{
                    "define_power":true, "define_toughness":true, "schema_version":1,
                    "quantity":{"schema_version":15,"scope":"defining_experience_count",
                        "query":null,"counter_name":null,"exclude_source":false,
                        "exclude_attached_object":false}
                }}]
            }
        });
        let token = lower_fixed_token(&ctx, &raw).unwrap();
        assert_eq!((token.power, token.toughness), (None, None));
        assert_eq!(token.abilities.len(), 2);
        assert!(token.validate_for_pack(6));
        assert!(!token.validate_for_pack(5));
        let mut doubled = token.clone();
        doubled.power = Some(0);
        assert!(!doubled.validate_for_pack(6));
        doubled.power = None;
        doubled.abilities.pop();
        assert!(!doubled.validate_for_pack(6));

        let mut zone = raw.clone();
        let query = json!({
            "colors_all":[],"colors_any":[],"controller":null,"exclude_ref":null,
            "excluded_types":[],"include_phased_out":false,"keywords_all":[],
            "known_to_actor":null,"owner":null,"subtypes_all":["spirit"],
            "supertypes_all":[],"tapped":null,"token":null,"types_all":[],
            "types_any":[],"zones":["battlefield"]
        });
        let value = &mut zone["characteristics"]["ability_fragments"][0]["value"];
        value["quantity"] = json!({
            "scope":"controller_zone","schema_version":1,"query":query,
            "counter_name":null,"exclude_attached_object":false,"exclude_source":false
        });
        let creature = lower_fixed_token(&ctx, &zone).unwrap();
        assert!(creature.validate_for_pack(6));
        let value = &mut zone["characteristics"]["ability_fragments"][0]["value"];
        value["schema_version"] = json!(2);
        value["power_adjustment"] = json!(0);
        value["toughness_adjustment"] = json!(1);
        let quantity = &mut value["quantity"];
        quantity["schema_version"] = json!(2);
        quantity["reduction"] = json!("distinct_card_types");
        quantity["mana_colors"] = json!([]);
        quantity["offset"] = json!(0);
        quantity["multiplier"] = json!(1);
        quantity["query"]["zones"] = json!(["graveyard"]);
        quantity["query"]["subtypes_all"] = json!([]);
        quantity["query"]["token"] = json!(false);
        let adjusted = lower_fixed_token(&ctx, &zone).unwrap();
        let AbilityKind::StatDefinition { definition } = &adjusted.abilities[1].kind else {
            panic!("expected a live toughness definition");
        };
        assert_eq!(definition.offset, 1);
        zone["characteristics"]["ability_fragments"][0]["value"]["power_adjustment"] = json!(1);
        assert!(lower_fixed_token(&ctx, &zone).is_err());
        raw["characteristics"]["toughness"] = json!("1");
        assert!(lower_fixed_token(&ctx, &raw).is_err());
        raw["characteristics"]["toughness"] = json!("*");
        raw["characteristics"]["ability_fragments"][0]["value"]["define_power"] = json!(false);
        assert!(lower_fixed_token(&ctx, &raw).is_err());
        raw["characteristics"]["ability_fragments"] = json!([]);
        assert!(lower_fixed_token(&ctx, &raw).is_err());
    }

    #[test]
    fn creature_token_ability_fragments_allow_only_lossless_entries() {
        let (record, program) = test_record_program(vec!["token.creation.fixed_definition"]);
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base
            .for_ability(&program.abilities[0])
            .unwrap()
            .for_instruction(0);

        let empty_frags = json!({
            "op": "create_token",
            "controller": "$controller",
            "name": "Soldier",
            "quantity": 1,
            "characteristics": {
                "type_line": "Token Creature \u{2014} Soldier",
                "colors": ["W"],
                "power": "1",
                "toughness": "1",
                "literal_token_name_version": 1,
                "ability_fragments": [],
            }
        });
        assert!(lower_fixed_token(&ctx, &empty_frags).is_ok());

        let changeling = json!({
            "op": "create_token",
            "controller": "$controller",
            "name": "Shapeshifter",
            "quantity": 1,
            "characteristics": {
                "type_line": "Token Creature \u{2014} Shapeshifter",
                "colors": [],
                "power": "2",
                "toughness": "2",
                "literal_token_name_version": 1,
                "keywords": ["Changeling"],
                "ability_fragments": [
                    {
                        "kind": "all_creature_types_characteristic_definition",
                        "value": { "schema_version": 1 }
                    }
                ],
            }
        });
        let lowered = lower_fixed_token(&ctx, &changeling).unwrap();
        assert_eq!(lowered.keywords, vec![Keyword::Changeling]);
        assert!(lowered.abilities.is_empty());

        let missing_keyword = json!({
            "op": "create_token",
            "controller": "$controller",
            "name": "Shapeshifter",
            "quantity": 1,
            "characteristics": {
                "type_line": "Token Creature \u{2014} Shapeshifter",
                "colors": [],
                "power": "2",
                "toughness": "2",
                "literal_token_name_version": 1,
                "ability_fragments": [
                    {
                        "kind": "all_creature_types_characteristic_definition",
                        "value": { "schema_version": 1 }
                    }
                ],
            }
        });
        assert!(lower_fixed_token(&ctx, &missing_keyword).is_err());

        let prowess = json!({
            "op": "create_token",
            "controller": "$controller",
            "name": "Monk",
            "quantity": 1,
            "characteristics": {
                "type_line": "Token Creature \u{2014} Monk",
                "colors": ["R"],
                "power": "1",
                "toughness": "1",
                "literal_token_name_version": 1,
                "keywords": ["Prowess"],
                "ability_fragments": [
                    {
                        "kind": "spell_cast_keyword_trigger",
                        "value": { "amount": 1, "kind": "prowess", "schema_version": 1 }
                    }
                ],
            }
        });
        assert!(
            lower_fixed_token(&ctx, &prowess)
                .unwrap_err()
                .message
                .contains("trigger.keyword.prowess")
        );

        let decayed_subsumed = json!({
            "op": "create_token",
            "controller": "$controller",
            "name": "Zombie",
            "quantity": 1,
            "characteristics": {
                "type_line": "Token Creature \u{2014} Zombie",
                "colors": ["B"],
                "power": "2",
                "toughness": "2",
                "literal_token_name_version": 1,
                "keywords": ["Decayed"],
                "ability_fragments": [
                    {
                        "kind": "combat_keyword_trigger",
                        "value": { "amount": 1, "kind": "decayed", "schema_version": 1 }
                    }
                ],
            }
        });
        let lowered_decayed = lower_fixed_token(&ctx, &decayed_subsumed).unwrap();
        assert_eq!(lowered_decayed.keywords, vec![Keyword::Decayed]);
        assert!(lowered_decayed.abilities.is_empty());

        let unknown_frag = json!({
            "op": "create_token",
            "controller": "$controller",
            "name": "Zombie",
            "quantity": 1,
            "characteristics": {
                "type_line": "Token Creature \u{2014} Zombie",
                "colors": ["B"],
                "power": "2",
                "toughness": "2",
                "literal_token_name_version": 1,
                "ability_fragments": [
                    {
                        "kind": "unsupported_custom_fragment",
                        "value": { "schema_version": 1 }
                    }
                ],
            }
        });
        assert!(
            lower_fixed_token(&ctx, &unknown_frag)
                .unwrap_err()
                .message
                .contains("unsupported token ability_fragment kind")
        );
    }

    #[test]
    fn clue_token_accepts_investigate_fixed_capability() {
        let (record, program) = test_record_program(vec!["keyword_action.investigate.fixed"]);
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base
            .for_ability(&program.abilities[0])
            .unwrap()
            .for_instruction(0);

        let clue = json!({
            "op": "create_token",
            "controller": "$controller",
            "name": "Clue",
            "quantity": 1,
            "characteristics": {
                "type_line": "Token Artifact \u{2014} Clue",
                "literal_token_name_version": 1,
                "activated_ability_profile": "two_sac_draw_card_v1",
                "display_text": "{2}, Sacrifice this token: Draw a card."
            }
        });
        let lowered = lower_fixed_token(&ctx, &clue).unwrap();
        assert_eq!(lowered.subtypes, vec!["clue".to_string()]);
        assert_eq!(lowered.abilities.len(), 1);
    }

    #[test]
    fn shard_profile_alias_and_afterlife_capability_lower() {
        let (record, program) = test_record_program(vec![
            "token.creation.fixed_definition",
            "zone.draw.library_to_hand",
        ]);
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base
            .for_ability(&program.abilities[0])
            .unwrap()
            .for_instruction(0);

        let shard_alias = json!({
            "op": "create_token",
            "controller": "$controller",
            "name": "Shard",
            "quantity": 1,
            "characteristics": {
                "type_line": "Token Enchantment \u{2014} Shard",
                "literal_token_name_version": 1,
                "activated_ability_profile": "two_sac_scry_one_draw_card_v1",
                "display_text": "{2}, Sacrifice this token: Scry 1, then draw a card."
            }
        });
        let lowered_shard = lower_fixed_token(&ctx, &shard_alias).unwrap();
        assert_eq!(lowered_shard.card_types, vec![CardType::Enchantment]);
        assert_eq!(lowered_shard.subtypes, vec!["shard".to_string()]);
        assert!(lowered_shard.validate_for_pack(6));

        let base_v5 = LoweringContext::new(&record, &program, 5);
        let ctx_v5 = base_v5
            .for_ability(&program.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(lower_fixed_token(&ctx_v5, &shard_alias).is_err());

        let (afterlife_record, afterlife_program) =
            test_record_program(vec!["trigger.keyword.afterlife.fixed"]);
        let afterlife_base = LoweringContext::new(&afterlife_record, &afterlife_program, 6);
        let afterlife_ctx = afterlife_base
            .for_ability(&afterlife_program.abilities[0])
            .unwrap()
            .for_instruction(0);
        let spirit = json!({
            "op": "create_token",
            "controller": "$controller",
            "name": "Spirit",
            "quantity": 1,
            "characteristics": {
                "type_line": "Token Creature \u{2014} Spirit",
                "colors": ["W", "B"],
                "power": "1",
                "toughness": "1",
                "literal_token_name_version": 1,
                "keywords": ["Flying"]
            }
        });
        let lowered_spirit = lower_fixed_token(&afterlife_ctx, &spirit).unwrap();
        assert_eq!(lowered_spirit.card_types, vec![CardType::Creature]);
        assert_eq!(lowered_spirit.subtypes, vec!["spirit".to_string()]);
        assert_eq!(lowered_spirit.keywords, vec![Keyword::Flying]);
        assert!(lowered_spirit.validate_for_pack(6));
    }

    #[test]
    fn powerstone_token_lowers_in_v6_and_fails_in_v5() {
        let (record, program) = test_record_program(vec![
            "token.creation.fixed_definition",
            "mana.activated.fixed_output",
        ]);
        let powerstone = json!({
            "op": "create_token",
            "controller": "$controller",
            "name": "Powerstone",
            "quantity": 1,
            "characteristics": {
                "type_line": "Token Artifact \u{2014} Powerstone",
                "literal_token_name_version": 1,
                "activated_ability_profile": "tap_add_colorless_nonartifact_restriction_v1",
                "display_text": "{T}: Add {C}. This mana can't be spent to cast a nonartifact spell.",
            }
        });

        let base_v6 = LoweringContext::new(&record, &program, 6);
        let ctx_v6 = base_v6
            .for_ability(&program.abilities[0])
            .unwrap()
            .for_instruction(0);
        let lowered = lower_fixed_token(&ctx_v6, &powerstone).unwrap();
        assert_eq!(lowered.card_types, vec![CardType::Artifact]);
        assert_eq!(lowered.subtypes, vec!["powerstone".to_string()]);
        assert_eq!(lowered.abilities.len(), 1);
        let AbilityKind::Activated { activation } = &lowered.abilities[0].kind else {
            panic!("expected activated ability on Powerstone token");
        };
        assert!(!activation.cost.sacrifice_source);
        assert!(activation.cost.tap_source);
        assert_eq!(
            activation.spend_restriction,
            Some(ManaSpendRestriction::NonartifactSpellProhibited)
        );
        assert_eq!(
            activation.result,
            ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 0, 0, 0, 1]))
        );
        assert!(lowered.validate_for_pack(6));

        let base_v5 = LoweringContext::new(&record, &program, 5);
        let ctx_v5 = base_v5
            .for_ability(&program.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(lower_fixed_token(&ctx_v5, &powerstone).is_err());

        // Powerstone profile alias (`tap_colorless_restricted_v1`) lowers identically,
        // while the distinct indestructible artifact needs its own capabilities.
        let powerstone_alias = json!({
            "op": "create_token",
            "controller": "$controller",
            "name": "Powerstone Token",
            "quantity": 1,
            "characteristics": {
                "type_line": "Token Artifact \u{2014} Powerstone",
                "literal_token_name_version": 1,
                "activated_ability_profile": "tap_colorless_restricted_v1",
                "display_text": "{T}: Add {C}. This mana can't be spent to cast a nonartifact spell.",
            }
        });
        let lowered_alias = lower_fixed_token(&ctx_v6, &powerstone_alias).unwrap();
        assert_eq!(lowered_alias.subtypes, vec!["powerstone".to_string()]);
        assert_eq!(lowered_alias.abilities, lowered.abilities);

        let vibranium = json!({
            "op": "create_token",
            "controller": "$controller",
            "name": "Vibranium Token",
            "quantity": 1,
            "characteristics": {
                "type_line": "Token Artifact \u{2014} Vibranium",
                "keywords": ["Indestructible"],
                "literal_token_name_version": 1,
                "activated_ability_profile": "tap_colorless_restricted_v1",
                "display_text": "{T}: Add {C}. This mana can't be spent to cast a nonartifact spell.",
            }
        });
        assert!(lower_fixed_token(&ctx_v6, &vibranium).is_err());
    }

    #[test]
    fn indestructible_restricted_mana_token_retains_its_subtype_and_cost() {
        use _np_rules_native::game::artifacts::Operation;

        let (record, program) = test_record_program(vec![
            "token.creation.fixed_definition",
            "mana.activated.restricted_fixed_output",
            "permanent.indestructible.ordinary",
        ]);
        let token = json!({
            "op":"create_token","controller":"$controller","name":"Vibranium Token","quantity":1,"tapped":true,
            "characteristics":{
                "type_line":"Token Artifact \u{2014} Vibranium","literal_token_name_version":1,
                "keywords":["Indestructible"],
                "activated_ability_profile":"tap_colorless_restricted_v1",
                "display_text":"{T}: Add {C}. This mana can't be spent to cast a nonartifact spell."
            }
        });
        let ctx = LoweringContext::new(&record,&program,6)
            .for_ability(&program.abilities[0]).unwrap().for_instruction(0);
        assert!(lower_fixed_token(&ctx, &token).is_err());
        let lower = |effect: &Value| {
            let mut authored = program.clone();
            authored.abilities[0].effects = vec![effect.clone()];
            let ctx = LoweringContext::new(&record, &authored, 6)
                .for_ability(&authored.abilities[0]).unwrap().for_instruction(0);
            let mut derivatives = Vec::new();
            let operation = crate::lowering::instructions::lower_instruction_with_derivatives(
                &ctx, effect, &[], &mut derivatives,
            )?;
            Ok::<_, crate::lowering::context::LoweringError>((operation, derivatives))
        };
        let (operation, derivatives) = lower(&token).unwrap();
        let [result] = derivatives.as_slice() else { panic!("one restricted-mana token derivative") };
        assert_eq!(result.parent_ability, program.abilities[0].key);
        assert!(matches!(operation, Operation::CreateToken {
            token: id, count: 1, recipient: None, tapped: true, attacking: false, cleanup: None,
        } if id == result.id));
        assert_eq!(result.subtypes, ["vibranium"]);
        assert_eq!(result.keywords, [Keyword::Indestructible]);
        assert!(result.validate_for_pack(6));
        assert!(!result.validate_for_pack(5));
        let [ability]=result.abilities.as_slice() else {panic!("one mana ability");};
        assert!(matches!(&ability.kind, AbilityKind::Activated { activation }
            if activation.cost.tap_source && !activation.cost.sacrifice_source
                && activation.spend_restriction == Some(ManaSpendRestriction::NonartifactSpellProhibited)
                && activation.result == ActivationResult::Mana(ManaOutput::FixedBundle([0,0,0,0,0,1]))));
        let mut wrong=token.clone();
        wrong["characteristics"]["keywords"]=json!([]);
        assert!(lower(&wrong).is_err());
        wrong=token.clone();
        wrong["characteristics"]["display_text"]=json!("{T}: Add {C}.");
        assert!(lower(&wrong).is_err());
        wrong=token;
        wrong["characteristics"]["type_line"]=json!("Token Artifact");
        assert!(lower(&wrong).is_err());
    }

    #[test]
    fn powerstone_and_treasure_alternate_capabilities_lower_and_reject_adjacent() {
        let powerstone = json!({
            "op": "create_token",
            "controller": "$controller",
            "name": "Powerstone Token",
            "quantity": 1,
            "characteristics": {
                "type_line": "Token Artifact \u{2014} Powerstone",
                "literal_token_name_version": 1,
                "activated_ability_profile": "tap_colorless_restricted_v1",
                "display_text": "{T}: Add {C}. This mana can't be spent to cast a nonartifact spell.",
            }
        });
        let treasure = json!({
            "op": "create_token",
            "controller": "$controller",
            "name": "Treasure Token",
            "quantity": 1,
            "characteristics": {
                "type_line": "Token Artifact \u{2014} Treasure",
                "literal_token_name_version": 1,
                "activated_ability_profile": "tap_sac_any_color_mana_v1",
                "display_text": "{T}, Sacrifice this token: Add one mana of any color.",
            }
        });
        let food = json!({
            "op": "create_token",
            "controller": "$controller",
            "name": "Food",
            "quantity": 1,
            "characteristics": {
                "type_line": "Token Artifact \u{2014} Food",
                "literal_token_name_version": 1,
                "activated_ability_profile": "two_tap_sac_gain_three_life_v1",
                "display_text": "{2}, {T}, Sacrifice this token: You gain 3 life.",
            }
        });

        // Accept: Powerstone with `mana.activated.restricted_fixed_output` + `token.creation.fixed_definition`.
        let (ps_rec, ps_prog) = test_record_program(vec![
            "token.creation.fixed_definition",
            "mana.activated.restricted_fixed_output",
        ]);
        let ps_base = LoweringContext::new(&ps_rec, &ps_prog, 6);
        let ps_ctx = ps_base
            .for_ability(&ps_prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let lowered_ps = lower_fixed_token(&ps_ctx, &powerstone).unwrap();
        assert_eq!(lowered_ps.card_types, vec![CardType::Artifact]);
        assert_eq!(lowered_ps.subtypes, vec!["powerstone".to_string()]);
        assert!(lowered_ps.validate_for_pack(6));

        // Adjacent rejects: restricted mana cap must NOT admit Treasure or Food.
        assert!(lower_fixed_token(&ps_ctx, &treasure).is_err());
        assert!(lower_fixed_token(&ps_ctx, &food).is_err());

        // Adjacent reject: Powerstone still requires schema V6+.
        let ps_v5_base = LoweringContext::new(&ps_rec, &ps_prog, 5);
        let ps_v5_ctx = ps_v5_base
            .for_ability(&ps_prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(lower_fixed_token(&ps_v5_ctx, &powerstone).is_err());

        // Adjacent reject: Powerstone missing `token.creation.fixed_definition`.
        let (ps_only_rec, ps_only_prog) =
            test_record_program(vec!["mana.activated.restricted_fixed_output"]);
        let ps_only_base = LoweringContext::new(&ps_only_rec, &ps_only_prog, 6);
        let ps_only_ctx = ps_only_base
            .for_ability(&ps_only_prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(lower_fixed_token(&ps_only_ctx, &powerstone).is_err());

        // Accept: Treasure with `saga.result.treasure_threshold_sacrifice_dragon` + `token.creation.fixed_definition`.
        let (tr_rec, tr_prog) = test_record_program(vec![
            "token.creation.fixed_definition",
            "saga.result.treasure_threshold_sacrifice_dragon",
        ]);
        let tr_base = LoweringContext::new(&tr_rec, &tr_prog, 6);
        let tr_ctx = tr_base
            .for_ability(&tr_prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let lowered_tr = lower_fixed_token(&tr_ctx, &treasure).unwrap();
        assert_eq!(lowered_tr.card_types, vec![CardType::Artifact]);
        assert_eq!(lowered_tr.subtypes, vec!["treasure".to_string()]);
        assert!(lowered_tr.validate_for_pack(6));

        // Adjacent reject: saga treasure cap must NOT admit Powerstone or Food.
        assert!(lower_fixed_token(&tr_ctx, &powerstone).is_err());
        assert!(lower_fixed_token(&tr_ctx, &food).is_err());
    }

    #[test]
    fn legendary_tokens_lower_in_v6_and_dedup_respects_legendary_and_address() {
        let (record, mut program) = test_record_program(vec!["token.creation.fixed_definition"]);
        let mut second_ability = program.abilities[0].clone();
        second_ability.key = "card-1:ability:ab2".to_string();
        second_ability.ability_id = "card-1:ability:ab2".to_string();
        program.abilities.push(second_ability);

        let base_v6 = LoweringContext::new(&record, &program, 6);
        let ctx_0 = base_v6
            .for_ability(&program.abilities[0])
            .unwrap()
            .for_instruction(0);
        let ctx_1 = base_v6
            .for_ability(&program.abilities[1])
            .unwrap()
            .for_instruction(0);

        let voja = json!({
            "op": "create_token",
            "controller": "$controller",
            "name": "Voja Fenstalker",
            "quantity": 1,
            "characteristics": {
                "type_line": "Token Legendary Creature \u{2014} Wolf",
                "colors": ["W", "G"],
                "power": "5",
                "toughness": "5",
                "keywords": ["Trample"],
                "literal_token_name_version": 1,
            }
        });
        let lowered_voja = lower_fixed_token(&ctx_0, &voja).unwrap();
        assert!(lowered_voja.legendary);
        assert_eq!(lowered_voja.card_types, vec![CardType::Creature]);
        assert_eq!(lowered_voja.subtypes, vec!["wolf".to_string()]);
        assert!(lowered_voja.validate_for_pack(6));

        let tuktuk = json!({
            "op": "create_token",
            "controller": "$controller",
            "name": "Tuktuk the Returned",
            "quantity": 1,
            "characteristics": {
                "type_line": "Token Legendary Artifact Creature \u{2014} Goblin Golem",
                "colors": [],
                "power": "5",
                "toughness": "5",
                "literal_token_name_version": 1,
            }
        });
        let lowered_tuktuk = lower_fixed_token(&ctx_0, &tuktuk).unwrap();
        assert!(lowered_tuktuk.legendary);
        assert_eq!(
            lowered_tuktuk.card_types,
            vec![CardType::Artifact, CardType::Creature]
        );
        assert!(lowered_tuktuk.validate_for_pack(6));

        // Schema V5 rejects legendary tokens.
        let base_v5 = LoweringContext::new(&record, &program, 5);
        let ctx_v5 = base_v5
            .for_ability(&program.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(lower_fixed_token(&ctx_v5, &voja).is_err());

        // Out-of-order and duplicate Legendary supertypes fail closed.
        let bad_order = json!({
            "op": "create_token",
            "controller": "$controller",
            "name": "Bad",
            "quantity": 1,
            "characteristics": {
                "type_line": "Token Creature Legendary \u{2014} Wolf",
                "colors": ["G"],
                "power": "2",
                "toughness": "2",
                "literal_token_name_version": 1,
            }
        });
        assert!(lower_fixed_token(&ctx_0, &bad_order).is_err());

        // Cross-ability identical tokens must NOT collapse into one derivative entry.
        let voja_second = lower_fixed_token(&ctx_1, &voja).unwrap();
        assert_ne!(lowered_voja.id, voja_second.id);
        let mut derivatives = Vec::new();
        let id_0 = register_token(&mut derivatives, lowered_voja.clone());
        let id_1 = register_token(&mut derivatives, voja_second);
        assert_ne!(id_0, id_1);
        assert_eq!(derivatives.len(), 2);

        // Non-legendary twin at same slot must not collide with legendary token.
        let mut non_leg = lowered_voja;
        non_leg.legendary = false;
        assert!(token_characteristics(&derivatives[0]) != token_characteristics(&non_leg));

        // Nested instruction path produces `token:v4:...` and retains `instruction_path`.
        let nested_ctx = ctx_0.with_instruction_child(
            _np_rules_native::game::artifacts::instruction_path::InstructionBranch::Optional,
            0,
        );
        let nested_voja = lower_fixed_token(&nested_ctx, &voja).unwrap();
        assert!(nested_voja.id.starts_with("token:v4:"));
        assert!(nested_voja.instruction_path.is_some());
        assert!(nested_voja.validate_for_pack(6));
    }

    #[test]
    fn prowess_and_granted_mana_ability_fragments_lower_in_v6() {
        let (record, program) = test_record_program(vec![
            "token.creation.fixed_definition",
            "token.creation.typed_ability_definition",
            "trigger.keyword.prowess",
        ]);
        let base_v6 = LoweringContext::new(&record, &program, 6);
        let ctx_v6 = base_v6
            .for_ability(&program.abilities[0])
            .unwrap()
            .for_instruction(0);

        // Prowess Monk token emits both Keyword::Prowess and TriggerEvent::Prowess (+1/+1).
        let monk = json!({
            "op": "create_token",
            "controller": "$controller",
            "name": "Monk Token",
            "quantity": 1,
            "characteristics": {
                "type_line": "Token Creature \u{2014} Monk",
                "colors": ["R"],
                "power": "1",
                "toughness": "1",
                "keywords": ["Prowess"],
                "literal_token_name_version": 1,
                "ability_fragments": [
                    {
                        "kind": "spell_cast_keyword_trigger",
                        "value": { "amount": 1, "kind": "prowess", "schema_version": 1 }
                    }
                ]
            }
        });
        let lowered_monk = lower_fixed_token(&ctx_v6, &monk).unwrap();
        assert_eq!(lowered_monk.keywords, vec![Keyword::Prowess]);
        assert_eq!(lowered_monk.abilities.len(), 1);
        assert_eq!(
            lowered_monk.abilities[0].kind,
            AbilityKind::Triggered {
                event: TriggerEvent::Prowess,
            }
        );
        assert_eq!(
            lowered_monk.abilities[0].instructions,
            vec![Operation::ModifySource {
                modifier: Modifier {
                    granted_abilities: Vec::new(),
                    power: 1,
                    toughness: 1,
                    keywords: Vec::new(),
                    remove_keywords: Vec::new(),
                    protection: Vec::new(),
                },
            }]
        );
        assert!(lowered_monk.validate_for_pack(6));

        // Eldrazi Scion sacrifice-for-{C} token (schema_version 2).
        let scion = json!({
            "op": "create_token",
            "controller": "$controller",
            "name": "Eldrazi Scion",
            "quantity": 1,
            "characteristics": {
                "type_line": "Token Creature \u{2014} Eldrazi Scion",
                "colors": [],
                "power": "1",
                "toughness": "1",
                "literal_token_name_version": 1,
                "ability_fragments": [
                    {
                        "kind": "granted_activated",
                        "value": {
                            "ability_id": "ability:granted:front:n2:token:1",
                            "choices": [],
                            "cost_text": "Sacrifice this creature",
                            "effect_text": "Add {C}.",
                            "fixed_mana_outputs": [{ "C": 1 }],
                            "life_payment": 0,
                            "mana": {},
                            "mana_ability": true,
                            "mana_spend_restriction": null,
                            "sacrifice_source": true,
                            "schema_version": 2,
                            "semantic_key": "card-1:ability:granted:front:n2:token:1",
                            "sorcery_speed": false,
                            "tap_source": false,
                            "untap_source": false
                        }
                    }
                ]
            }
        });
        let lowered_scion = lower_fixed_token(&ctx_v6, &scion).unwrap();
        assert_eq!(lowered_scion.abilities.len(), 1);
        let AbilityKind::Activated { activation } = &lowered_scion.abilities[0].kind else {
            panic!("expected activated mana ability on Eldrazi Scion token");
        };
        assert!(!activation.cost.tap_source);
        assert!(activation.cost.sacrifice_source);
        assert_eq!(
            activation.result,
            ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 0, 0, 0, 1]))
        );
        assert!(lowered_scion.validate_for_pack(6));

        // Elf Druid {T}: Add {G} token (schema_version 1).
        let druid = json!({
            "op": "create_token",
            "controller": "$controller",
            "name": "Llanowar Elves",
            "quantity": 1,
            "characteristics": {
                "type_line": "Token Creature \u{2014} Elf Druid",
                "colors": ["G"],
                "power": "1",
                "toughness": "1",
                "literal_token_name_version": 1,
                "ability_fragments": [
                    {
                        "kind": "granted_activated",
                        "value": {
                            "ability_id": "ability:granted:front:n1:token:1",
                            "cost_text": "{T}",
                            "effect_text": "Add {G}.",
                            "fixed_mana_outputs": [{ "G": 1 }],
                            "mana": {},
                            "mana_ability": true,
                            "schema_version": 1,
                            "semantic_key": "card-1:ability:granted:front:n1:token:1",
                            "sorcery_speed": false,
                            "tap_source": true
                        }
                    }
                ]
            }
        });
        let lowered_druid = lower_fixed_token(&ctx_v6, &druid).unwrap();
        let AbilityKind::Activated { activation } = &lowered_druid.abilities[0].kind else {
            panic!("expected activated mana ability on Elf Druid token");
        };
        assert!(activation.cost.tap_source);
        assert!(!activation.cost.sacrifice_source);
        assert_eq!(
            activation.result,
            ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 0, 0, 1, 0]))
        );
        assert!(lowered_druid.validate_for_pack(6));

        // Sculpture Treasure {T}, Sacrifice: Add one mana of any color (schema_version 2).
        let sculpture = json!({
            "op": "create_token",
            "controller": "$controller",
            "name": "Sculpture Treasure",
            "quantity": 1,
            "characteristics": {
                "type_line": "Token Artifact Creature \u{2014} Sculpture Treasure",
                "colors": [],
                "power": "1",
                "toughness": "1",
                "literal_token_name_version": 1,
                "ability_fragments": [
                    {
                        "kind": "granted_activated",
                        "value": {
                            "ability_id": "ability:granted:front:n2:token:1",
                            "choices": [],
                            "cost_text": "{T}, Sacrifice this creature",
                            "effect_text": "Add one mana of any color.",
                            "fixed_mana_outputs": [
                                { "W": 1 },
                                { "U": 1 },
                                { "B": 1 },
                                { "R": 1 },
                                { "G": 1 }
                            ],
                            "life_payment": 0,
                            "mana": {},
                            "mana_ability": true,
                            "mana_spend_restriction": null,
                            "sacrifice_source": true,
                            "schema_version": 2,
                            "semantic_key": "card-1:ability:granted:front:n2:token:1",
                            "sorcery_speed": false,
                            "tap_source": true,
                            "untap_source": false
                        }
                    }
                ]
            }
        });
        let lowered_sculpture = lower_fixed_token(&ctx_v6, &sculpture).unwrap();
        let AbilityKind::Activated { activation } = &lowered_sculpture.abilities[0].kind else {
            panic!("expected activated mana ability on Sculpture Treasure token");
        };
        assert!(activation.cost.tap_source);
        assert!(activation.cost.sacrifice_source);
        assert_eq!(activation.result, any_color_mana_result());
        assert!(lowered_sculpture.validate_for_pack(6));

        // Schema V5 rejects token ability fragments emitting AbilityDefinition entries.
        let base_v5 = LoweringContext::new(&record, &program, 5);
        let ctx_v5 = base_v5
            .for_ability(&program.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(lower_fixed_token(&ctx_v5, &monk).is_err());
        assert!(lower_fixed_token(&ctx_v5, &scion).is_err());
    }

    #[test]
    fn compound_creature_token_types_lower_in_v6_and_fail_closed() {
        let (record, program) = test_record_program(vec!["token.creation.fixed_definition"]);
        let base_v6 = LoweringContext::new(&record, &program, 6);
        let ctx_v6 = base_v6
            .for_ability(&program.abilities[0])
            .unwrap()
            .for_instruction(0);
        let base_v5 = LoweringContext::new(&record, &program, 5);
        let ctx_v5 = base_v5
            .for_ability(&program.abilities[0])
            .unwrap()
            .for_instruction(0);

        for (name, type_line, expected) in [
            (
                "Glimmer",
                "Token Creature Enchantment \u{2014} Glimmer",
                vec![CardType::Enchantment, CardType::Creature],
            ),
            (
                "Forest Dryad",
                "Token Land Creature \u{2014} Forest Dryad",
                vec![CardType::Land, CardType::Creature],
            ),
            (
                "Golem",
                "Token Artifact Creature Enchantment \u{2014} Golem",
                vec![
                    CardType::Artifact,
                    CardType::Enchantment,
                    CardType::Creature,
                ],
            ),
        ] {
            let raw = json!({
                "op": "create_token",
                "controller": "$controller",
                "name": name,
                "quantity": 1,
                "characteristics": {
                    "type_line": type_line,
                    "colors": ["G"],
                    "power": "1",
                    "toughness": "1",
                    "literal_token_name_version": 1,
                }
            });
            let lowered = lower_fixed_token(&ctx_v6, &raw).expect(type_line);
            assert_eq!(lowered.card_types, expected);
            assert!(lowered.validate_for_pack(6));
            assert!(lower_fixed_token(&ctx_v5, &raw).is_err());
        }

        for invalid_type_line in [
            "Token Planeswalker Creature \u{2014} Gideon",
            "Token Battle Creature \u{2014} Siege",
            "Token Instant Creature \u{2014} Wizard",
            "Token Sorcery Creature \u{2014} Wizard",
            "Token Artifact Land Creature \u{2014} Dryad",
            "Token Creature Creature \u{2014} Bear",
        ] {
            let raw = json!({
                "op": "create_token",
                "controller": "$controller",
                "name": "Invalid",
                "quantity": 1,
                "characteristics": {
                    "type_line": invalid_type_line,
                    "colors": [],
                    "power": "1",
                    "toughness": "1",
                    "literal_token_name_version": 1,
                }
            });
            assert!(
                lower_fixed_token(&ctx_v6, &raw).is_err(),
                "expected rejection for {invalid_type_line}"
            );
        }
    }

    #[test]
    fn mercenary_token_lowers_via_w9_granted_activated_fallback() {
        let (record, program) = test_record_program(vec!["token.creation.fixed_definition"]);
        let base_v6 = LoweringContext::new(&record, &program, 6);
        let ctx_v6 = base_v6
            .for_ability(&program.abilities[0])
            .unwrap()
            .for_instruction(0);

        let mercenary = json!({
            "op": "create_token",
            "controller": "$controller",
            "name": "Mercenary",
            "quantity": 1,
            "characteristics": {
                "type_line": "Token Creature \u{2014} Mercenary",
                "colors": ["R"],
                "power": "1",
                "toughness": "1",
                "literal_token_name_version": 1,
                "ability_fragments": [
                    {
                        "kind": "granted_activated",
                        "value": {
                            "ability_id": "ability:granted:front:n1:token:1",
                            "cost_text": "{T}",
                            "effect_text": "Target creature you control gets +1/+0 until end of turn. Activate only as a sorcery.",
                            "fixed_mana_outputs": [],
                            "mana": {},
                            "mana_ability": false,
                            "schema_version": 1,
                            "semantic_key": "card-1:ability:granted:front:n1:token:1",
                            "sorcery_speed": true,
                            "tap_source": true
                        }
                    }
                ]
            }
        });
        let lowered = lower_fixed_token(&ctx_v6, &mercenary).unwrap();
        assert_eq!(lowered.card_types, vec![CardType::Creature]);
        assert_eq!(lowered.subtypes, vec!["mercenary".to_string()]);
        assert_eq!(lowered.abilities.len(), 1);
        assert!(lowered.validate_for_pack(6));

        let unsupported_non_mana = json!({
            "op": "create_token",
            "controller": "$controller",
            "name": "Custom",
            "quantity": 1,
            "characteristics": {
                "type_line": "Token Creature \u{2014} Warrior",
                "colors": ["W"],
                "power": "1",
                "toughness": "1",
                "literal_token_name_version": 1,
                "ability_fragments": [
                    {
                        "kind": "granted_activated",
                        "value": {
                            "ability_id": "ability:granted:front:n1:token:1",
                            "cost_text": "{T}",
                            "effect_text": "Unsupported custom non-mana effect.",
                            "fixed_mana_outputs": [],
                            "mana": {},
                            "mana_ability": false,
                            "schema_version": 1,
                            "semantic_key": "card-1:ability:granted:front:n1:token:1",
                            "sorcery_speed": false,
                            "tap_source": true
                        }
                    }
                ]
            }
        });
        let err = lower_fixed_token(&ctx_v6, &unsupported_non_mana).unwrap_err();
        assert!(
            err.message
                .contains("unsupported token non-mana granted_activated")
        );
    }

    #[test]
    fn wave_7ab_predefined_tokens_lower_in_v6_and_reject_adjacent() {
        let cases = [
            (
                "Blood Token",
                vec![
                    "token.creation.fixed_definition",
                    "token.ability.fixed_blood",
                ],
                json!({
                    "op": "create_token",
                    "controller": "$controller",
                    "name": "Blood Token",
                    "quantity": 1,
                    "characteristics": {
                        "type_line": "Token Artifact \u{2014} Blood",
                        "literal_token_name_version": 1,
                        "activated_ability_profile": "one_tap_discard_sac_draw_card_v1",
                        "display_text": "{1}, {T}, Discard a card, Sacrifice this token: Draw a card."
                    }
                }),
                "blood",
            ),
            (
                "Mutagen",
                vec![
                    "token.creation.fixed_definition",
                    "token.ability.fixed_mutagen",
                ],
                json!({
                    "op": "create_token",
                    "controller": "$controller",
                    "name": "Mutagen",
                    "quantity": 1,
                    "characteristics": {
                        "type_line": "Token Artifact \u{2014} Mutagen",
                        "literal_token_name_version": 1,
                        "activated_ability_profile": "one_tap_sac_target_counter_v1",
                        "display_text": "{1}, {T}, Sacrifice this token: Put a +1/+1 counter on target creature. Activate only as a sorcery."
                    }
                }),
                "mutagen",
            ),
            (
                "Lander",
                vec![
                    "token.creation.fixed_definition",
                    "token.ability.fixed_lander",
                ],
                json!({
                    "op": "create_token",
                    "controller": "$controller",
                    "name": "Lander",
                    "quantity": 1,
                    "characteristics": {
                        "type_line": "Token Artifact \u{2014} Lander",
                        "literal_token_name_version": 1,
                        "activated_ability_profile": "two_tap_sac_basic_land_search_v1",
                        "display_text": "{2}, {T}, Sacrifice this token: Search your library for a basic land card, put it onto the battlefield tapped, then shuffle."
                    }
                }),
                "lander",
            ),
            (
                "Junk",
                vec![
                    "token.creation.fixed_definition",
                    "zone.impulse_access.fixed",
                ],
                json!({
                    "op": "create_token",
                    "controller": "$controller",
                    "name": "Junk",
                    "quantity": 1,
                    "characteristics": {
                        "type_line": "Token Artifact \u{2014} Junk",
                        "literal_token_name_version": 1,
                        "activated_ability_profile": "tap_sac_impulse_one_v1",
                        "display_text": "{T}, Sacrifice this token: Exile the top card of your library. You may play that card this turn. Activate only as a sorcery."
                    }
                }),
                "junk",
            ),
            (
                "Heartwood",
                vec![
                    "token.creation.fixed_definition",
                    "mana.activated.fixed_output",
                    "token.creation.red_green_mana_artifact",
                ],
                json!({
                    "op": "create_token",
                    "controller": "$controller",
                    "name": "Heartwood",
                    "quantity": 1,
                    "characteristics": {
                        "type_line": "Token Artifact \u{2014} Heartwood",
                        "colors": ["R", "G"],
                        "literal_token_name_version": 1,
                        "activated_ability_profile": "tap_red_or_green_mana_v1",
                        "display_text": "{T}: Add {R} or {G}."
                    }
                }),
                "heartwood",
            ),
        ];

        let (no_cap_record, no_cap_program) =
            test_record_program(vec!["token.creation.fixed_definition"]);
        let no_cap_base = LoweringContext::new(&no_cap_record, &no_cap_program, 6);
        let no_cap_ctx = no_cap_base
            .for_ability(&no_cap_program.abilities[0])
            .unwrap()
            .for_instruction(0);

        for (label, caps, raw, expected_subtype) in cases {
            let (record, program) = test_record_program(caps);
            let base_v6 = LoweringContext::new(&record, &program, 6);
            let ctx_v6 = base_v6
                .for_ability(&program.abilities[0])
                .unwrap()
                .for_instruction(0);
            let lowered = lower_fixed_token(&ctx_v6, &raw).expect(label);
            assert_eq!(lowered.subtypes, vec![expected_subtype.to_string()]);
            assert!(lowered.validate_for_pack(6), "{label} must validate for v6");
            if expected_subtype == "blood" {
                assert_eq!(lowered.abilities[0].costs, Some(blood_discard_cost()));
            }
            if expected_subtype == "heartwood" {
                assert_eq!(lowered.colors, vec![ManaColor::Red, ManaColor::Green]);
            }

            // Schema V5 rejects all Wave 7AB tokens.
            let base_v5 = LoweringContext::new(&record, &program, 5);
            let ctx_v5 = base_v5
                .for_ability(&program.abilities[0])
                .unwrap()
                .for_instruction(0);
            assert!(
                lower_fixed_token(&ctx_v5, &raw).is_err(),
                "{label} must reject v5"
            );

            // Missing capability rejects.
            assert!(
                lower_fixed_token(&no_cap_ctx, &raw).is_err(),
                "{label} must reject without capability"
            );
        }

        // Adjacent reject: extra `colors` field on non-Heartwood predefined token.
        let (blood_rec, blood_prog) = test_record_program(vec![
            "token.creation.fixed_definition",
            "token.ability.fixed_blood",
        ]);
        let blood_base = LoweringContext::new(&blood_rec, &blood_prog, 6);
        let blood_ctx = blood_base
            .for_ability(&blood_prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let blood_colored = json!({
            "op": "create_token",
            "controller": "$controller",
            "name": "Blood",
            "quantity": 1,
            "characteristics": {
                "type_line": "Token Artifact \u{2014} Blood",
                "colors": ["B"],
                "literal_token_name_version": 1,
                "activated_ability_profile": "one_tap_discard_sac_draw_card_v1",
                "display_text": "{1}, {T}, Discard a card, Sacrifice this token: Draw a card."
            }
        });
        assert!(lower_fixed_token(&blood_ctx, &blood_colored).is_err());

        // Adjacent reject: wrong colors on Heartwood.
        let (hw_rec, hw_prog) = test_record_program(vec![
            "token.creation.fixed_definition",
            "mana.activated.fixed_output",
            "token.creation.red_green_mana_artifact",
        ]);
        let hw_base = LoweringContext::new(&hw_rec, &hw_prog, 6);
        let hw_ctx = hw_base
            .for_ability(&hw_prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let hw_bad_colors = json!({
            "op": "create_token",
            "controller": "$controller",
            "name": "Heartwood",
            "quantity": 1,
            "characteristics": {
                "type_line": "Token Artifact \u{2014} Heartwood",
                "colors": ["R", "U"],
                "literal_token_name_version": 1,
                "activated_ability_profile": "tap_red_or_green_mana_v1",
                "display_text": "{T}: Add {R} or {G}."
            }
        });
        assert!(lower_fixed_token(&hw_ctx, &hw_bad_colors).is_err());

        // The subtype-less sacrifice token still requires its fixed life authority.
        let banana = json!({
            "op": "create_token",
            "controller": "$controller",
            "name": "Banana",
            "quantity": 1,
            "characteristics": {
                "type_line": "Token Artifact",
                "colors": [],
                "literal_token_name_version": 1,
                "activated_ability_profile": "tap_sac_red_or_green_gain_two_life_v1",
                "display_text": "{T}, Sacrifice this token: Add {R} or {G}. You gain 2 life."
            }
        });
        assert!(lower_fixed_token(&no_cap_ctx, &banana).is_err());

        let lotus = json!({
            "op": "create_token",
            "controller": "$controller",
            "name": "Lotus",
            "quantity": 1,
            "characteristics": {
                "type_line": "Token Artifact",
                "colors": [],
                "literal_token_name_version": 1,
                "activated_ability_profile": "tap_sac_three_of_one_color_v1",
                "display_text": "{T}, Sacrifice this token: Add three mana of any one color."
            }
        });
        assert!(
            lower_fixed_token(&no_cap_ctx, &lotus)
                .unwrap_err()
                .message
                .contains("Lotus")
        );
    }

    #[test]
    fn modal_derivative_tokens_emit_v6m_ids_and_gate_on_v6() {
        use _np_rules_native::game::artifacts::instruction_path::InstructionBranch;
        use _np_rules_native::game::artifacts::projection::modal_derivative_id;

        let (record, program) = test_record_program(vec![
            "token.creation.fixed_definition",
            "mana.activated.fixed_output",
        ]);
        let ability_key = &program.abilities[0].key;
        let soldier = json!({
            "op": "create_token",
            "controller": "$controller",
            "name": "Soldier",
            "quantity": 1,
            "characteristics": {
                "type_line": "Token Creature \u{2014} Soldier",
                "colors": ["W"],
                "power": "1",
                "toughness": "1",
                "literal_token_name_version": 1,
            }
        });

        let base_v6 = LoweringContext::new(&record, &program, 6);
        let ability_v6 = base_v6.for_ability(&program.abilities[0]).unwrap();
        let flat_path = InstructionPath::flat(0).unwrap();

        let non_modal = lower_fixed_token(&ability_v6.for_instruction(0), &soldier).unwrap();
        let mode_0_ctx = ability_v6.for_mode(0).unwrap().for_instruction(0);
        let mode_1_ctx = ability_v6.for_mode(1).unwrap().for_instruction(0);

        let mode_0 = lower_fixed_token(&mode_0_ctx, &soldier).unwrap();
        let mode_1 = lower_fixed_token(&mode_1_ctx, &soldier).unwrap();

        let expected_m0 = modal_derivative_id(ability_key, 0, &flat_path).unwrap();
        let expected_m1 = modal_derivative_id(ability_key, 1, &flat_path).unwrap();

        assert_eq!(mode_0.id, expected_m0);
        assert_eq!(mode_1.id, expected_m1);
        assert!(mode_0.id.starts_with("token:v6m:"));
        assert_eq!(mode_0.id.len(), "token:v6m:".len() + 64);
        assert_ne!(mode_0.id, mode_1.id);
        assert_ne!(mode_0.id, non_modal.id);
        assert_eq!(mode_0.instruction_path, Some(flat_path.clone()));
        assert_eq!(mode_1.instruction_path, Some(flat_path.clone()));
        assert_eq!(mode_0.definition_sha256.len(), 64);
        assert!(mode_0.validate_for_pack(6));
        assert!(mode_1.validate_for_pack(6));

        let mut derivatives = Vec::new();
        let reg_0 = register_token(&mut derivatives, mode_0);
        let reg_1 = register_token(&mut derivatives, mode_1);
        assert_ne!(reg_0, reg_1);
        assert_eq!(derivatives.len(), 2);

        // Nested modal path emits distinct `token:v6m:<sha256>` matching `modal_derivative_id`.
        let nested_modal_ctx = mode_1_ctx.with_instruction_child(InstructionBranch::Optional, 0);
        let nested_non_modal_ctx = ability_v6
            .for_instruction(0)
            .with_instruction_child(InstructionBranch::Optional, 0);
        let nested_path = flat_path.child(InstructionBranch::Optional, 0).unwrap();
        let nested_modal = lower_fixed_token(&nested_modal_ctx, &soldier).unwrap();
        let nested_non_modal = lower_fixed_token(&nested_non_modal_ctx, &soldier).unwrap();
        assert_eq!(
            nested_modal.id,
            modal_derivative_id(ability_key, 1, &nested_path).unwrap()
        );
        assert_ne!(nested_modal.id, expected_m1);
        assert_ne!(nested_modal.id, nested_non_modal.id);
        assert!(nested_non_modal.id.starts_with("token:v4:"));
        assert_eq!(nested_modal.instruction_path, Some(nested_path));
        assert!(nested_modal.validate_for_pack(6));

        // Predefined modal Powerstone token preserves FixedBundle([0,0,0,0,0,1]) with v6m ID.
        let powerstone = json!({
            "op": "create_token",
            "controller": "$controller",
            "name": "Powerstone",
            "quantity": 1,
            "characteristics": {
                "type_line": "Token Artifact \u{2014} Powerstone",
                "literal_token_name_version": 1,
                "activated_ability_profile": "tap_add_colorless_nonartifact_restriction_v1",
                "display_text": "{T}: Add {C}. This mana can't be spent to cast a nonartifact spell.",
            }
        });
        let modal_powerstone = lower_fixed_token(&mode_0_ctx, &powerstone).unwrap();
        assert_eq!(modal_powerstone.id, expected_m0);
        assert_eq!(
            modal_powerstone.abilities[0].id,
            format!("{expected_m0}:mana:0")
        );
        let AbilityKind::Activated { activation } = &modal_powerstone.abilities[0].kind else {
            panic!("expected activated ability on modal Powerstone token");
        };
        assert_eq!(
            activation.result,
            ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 0, 0, 0, 1]))
        );
        assert!(modal_powerstone.validate_for_pack(6));

        // Schema v4 and v5 reject modal derivative identity.
        for version in [4, 5] {
            let base = LoweringContext::new(&record, &program, version);
            let ctx = base
                .for_ability(&program.abilities[0])
                .unwrap()
                .for_mode(0)
                .unwrap()
                .for_instruction(0);
            let err = lower_fixed_token(&ctx, &soldier).unwrap_err();
            assert!(
                err.message.contains("schema version 6+"),
                "expected v6 gate error on schema v{version}, got: {}",
                err.message
            );
        }
    }

    #[test]
    fn basic_land_subtypes_grant_intrinsic_mana_abilities_on_land_tokens() {
        let (record, program) = test_record_program(vec!["token.creation.fixed_definition"]);
        let base_v6 = LoweringContext::new(&record, &program, 6);
        let ctx_v6 = base_v6
            .for_ability(&program.abilities[0])
            .unwrap()
            .for_instruction(0);

        let forest_dryad = json!({
            "op": "create_token",
            "controller": "$controller",
            "name": "Forest Dryad Token",
            "quantity": 1,
            "characteristics": {
                "type_line": "Token Land Creature \u{2014} Forest Dryad",
                "colors": ["G"],
                "power": "1",
                "toughness": "1",
                "literal_token_name_version": 1,
            }
        });
        let lowered = lower_fixed_token(&ctx_v6, &forest_dryad).unwrap();
        assert_eq!(lowered.card_types, vec![CardType::Land, CardType::Creature]);
        assert_eq!(
            lowered.subtypes,
            vec!["dryad".to_string(), "forest".to_string()]
        );
        assert_eq!(lowered.abilities.len(), 1);
        let ability = &lowered.abilities[0];
        assert_eq!(
            ability.id,
            format!("{}:static:front:intrinsic-mana-forest", lowered.id)
        );
        let AbilityKind::Activated { activation } = &ability.kind else {
            panic!("expected activated intrinsic mana ability on Forest Dryad token");
        };
        assert_eq!(activation.access, ActivationAccess::BattlefieldController);
        assert_eq!(activation.timing, ActivationTiming::Priority);
        assert!(activation.cost.tap_source);
        assert!(!activation.cost.sacrifice_source);
        assert!(!activation.cost.costs_mana());
        assert_eq!(
            activation.result,
            ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 0, 0, 1, 0]))
        );
        assert!(lowered.validate_for_pack(6));

        // Multiple basic land subtypes emit distinct intrinsic mana abilities matching CR 305.6.
        let dual_land_creature = json!({
            "op": "create_token",
            "controller": "$controller",
            "name": "Dual Land Creature",
            "quantity": 1,
            "characteristics": {
                "type_line": "Token Land Creature \u{2014} Island Forest",
                "colors": ["U", "G"],
                "power": "1",
                "toughness": "1",
                "literal_token_name_version": 1,
            }
        });
        let lowered_dual = lower_fixed_token(&ctx_v6, &dual_land_creature).unwrap();
        assert_eq!(lowered_dual.abilities.len(), 2);
        assert_eq!(
            lowered_dual.abilities[0].id,
            format!("{}:static:front:intrinsic-mana-forest", lowered_dual.id)
        );
        assert_eq!(
            lowered_dual.abilities[1].id,
            format!("{}:static:front:intrinsic-mana-island", lowered_dual.id)
        );
        assert!(lowered_dual.validate_for_pack(6));

        // Non-land creature tokens with a non-basic subtype emit no intrinsic mana ability.
        let dryad = json!({
            "op": "create_token",
            "controller": "$controller",
            "name": "Dryad",
            "quantity": 1,
            "characteristics": {
                "type_line": "Token Creature \u{2014} Dryad",
                "colors": ["G"],
                "power": "1",
                "toughness": "1",
                "literal_token_name_version": 1,
            }
        });
        let lowered_dryad = lower_fixed_token(&ctx_v6, &dryad).unwrap();
        assert!(lowered_dryad.abilities.is_empty());
    }

    #[test]
    fn incubate_spec_parses_corpus_shapes_and_fails_closed() {
        let fixed = json!({
            "op": "incubate",
            "controller": "$controller",
            "source": "$source",
            "amount": 4,
            "repetitions": 1,
            "schema_version": 1
        });
        let spec = parse_incubate_spec(&fixed, 6).unwrap();
        assert_eq!(spec.amount, AmountExpr::Fixed(4));
        assert_eq!(spec.repetitions, 1);

        // Schema v5 rejects.
        assert!(parse_incubate_spec(&fixed, 5).is_err());

        // Glistening Dawn: public_query_effect_amount + repetitions 2.
        let glistening_dawn = json!({
            "op": "incubate",
            "controller": "$controller",
            "source": "$source",
            "repetitions": 2,
            "schema_version": 1,
            "amount": {
                "binding_id": "front:front:n1:x:f5046cfdbae14f4cb44ebd09",
                "coefficient": 1,
                "kind": "public_query_effect_amount",
                "schema_version": 2,
                "quantity": {
                    "counter_name": null,
                    "exclude_attached_object": false,
                    "exclude_source": false,
                    "schema_version": 1,
                    "scope": "controller_zone",
                    "query": {
                        "colors_all": [],
                        "colors_any": [],
                        "controller": null,
                        "exclude_ref": null,
                        "excluded_types": [],
                        "include_phased_out": false,
                        "keywords_all": [],
                        "known_to_actor": null,
                        "owner": null,
                        "subtypes_all": [],
                        "supertypes_all": [],
                        "tapped": null,
                        "token": null,
                        "types_all": ["land"],
                        "types_any": [],
                        "zones": ["battlefield"]
                    }
                }
            }
        });
        let gd_spec = parse_incubate_spec(&glistening_dawn, 6).unwrap();
        assert_eq!(gd_spec.repetitions, 2);
        assert!(matches!(gd_spec.amount, AmountExpr::PublicQuery { .. }));

        // Invalid repetitions / negative amount / extra key / wrong controller fail closed.
        let bad_rep = json!({
            "op": "incubate",
            "controller": "$controller",
            "source": "$source",
            "amount": 2,
            "repetitions": 0,
            "schema_version": 1
        });
        assert!(parse_incubate_spec(&bad_rep, 6).is_err());

        let neg_amt = json!({
            "op": "incubate",
            "controller": "$controller",
            "source": "$source",
            "amount": -1,
            "repetitions": 1,
            "schema_version": 1
        });
        assert!(parse_incubate_spec(&neg_amt, 6).is_err());

        let extra_key = json!({
            "op": "incubate",
            "controller": "$controller",
            "source": "$source",
            "amount": 2,
            "repetitions": 1,
            "schema_version": 1,
            "extra": true
        });
        assert!(parse_incubate_spec(&extra_key, 6).is_err());
    }

    #[test]
    fn create_token_then_counters_spec_parses_corpus_shapes_and_fails_closed() {
        let (record, program) = test_record_program(vec!["token.creation.fixed_definition"]);
        let base_v6 = LoweringContext::new(&record, &program, 6);
        let ctx_v6 = base_v6
            .for_ability(&program.abilities[0])
            .unwrap()
            .for_instruction(0);
        let base_v5 = LoweringContext::new(&record, &program, 5);
        let ctx_v5 = base_v5
            .for_ability(&program.abilities[0])
            .unwrap()
            .for_instruction(0);

        let fixed_fractal = json!({
            "op": "create_token_then_counters",
            "controller": "$controller",
            "source": "$source",
            "amount": 3,
            "schema_version": 1,
            "token_mechanics": ["cr-111-tokens"],
            "token": {
                "op": "create_token",
                "controller": "$controller",
                "name": "Fractal Token",
                "quantity": 1,
                "characteristics": {
                    "type_line": "Token Creature \u{2014} Fractal",
                    "colors": ["U", "G"],
                    "power": "0",
                    "toughness": "0",
                    "literal_token_name_version": 1
                }
            }
        });
        let spec = parse_create_token_then_counters_spec(&ctx_v6, &fixed_fractal).unwrap();
        assert_eq!(spec.amount, AmountExpr::Fixed(3));
        assert_eq!(spec.counter_kind, CounterKind::PlusOnePlusOne);
        assert_eq!(spec.token.subtypes, vec!["fractal".to_string()]);
        assert!(spec.token.validate_for_pack(6));

        // Schema v5 rejects.
        assert!(parse_create_token_then_counters_spec(&ctx_v5, &fixed_fractal).is_err());

        // Dynamic cast_x_effect_amount (Wild Hypothesis / Berta / Fractal Summoning).
        let cast_x = json!({
            "op": "create_token_then_counters",
            "controller": "$controller",
            "source": "$source",
            "schema_version": 1,
            "token_mechanics": ["cr-111-tokens"],
            "amount": {
                "coefficient": 1,
                "kind": "cast_x_effect_amount",
                "schema_version": 1
            },
            "token": fixed_fractal["token"].clone()
        });
        let x_spec = parse_create_token_then_counters_spec(&ctx_v6, &cast_x).unwrap();
        assert!(matches!(x_spec.amount, AmountExpr::Captured(_)));

        // Non-v1 descriptors (Animal Friend sv=2, Gimbal sv=3) stay fail-closed.
        let mut sv2 = fixed_fractal.clone();
        sv2["schema_version"] = json!(2);
        sv2["amount"] = json!(0);
        assert!(parse_create_token_then_counters_spec(&ctx_v6, &sv2).is_err());

        let mut bad_mech = fixed_fractal.clone();
        bad_mech["token_mechanics"] = json!(["other"]);
        assert!(parse_create_token_then_counters_spec(&ctx_v6, &bad_mech).is_err());
    }

    #[test]
    fn create_role_token_spec_parses_all_seven_roles_and_fails_closed() {
        for (name, expected_role) in [
            ("Cursed", RoleTokenKind::Cursed),
            ("Monster", RoleTokenKind::Monster),
            ("Royal", RoleTokenKind::Royal),
            ("Sorcerer", RoleTokenKind::Sorcerer),
            ("Virtuous", RoleTokenKind::Virtuous),
            ("Young Hero", RoleTokenKind::YoungHero),
        ] {
            let raw = json!({
                "op": "create_role_token",
                "controller": "$controller",
                "name": name,
                "quantity": 1,
                "aura_target_ref": "$target.0",
                "characteristics": {
                    "type_line": "Token Enchantment \u{2014} Aura Role",
                    "colors": [],
                    "ability_fragments": [
                        {
                            "kind": "enchant",
                            "value": {
                                "controller_relation": "any",
                                "object_kind": "creature",
                                "schema_version": 1
                            }
                        },
                        {
                            "kind": "static_component",
                            "value": {
                                "schema_version": 1,
                                "semantic_key": "card-1:static:front:n1:role:1"
                            }
                        }
                    ]
                }
            });
            let spec = parse_create_role_token_spec(&raw, 6).expect(name);
            assert_eq!(spec.role, expected_role);
            assert_eq!(spec.aura_target_ref, "$target.0");
            assert_eq!(spec.static_semantic_key, "card-1:static:front:n1:role:1");
            assert!(spec.wicked_trigger_ability_id.is_none());
            assert!(parse_create_role_token_spec(&raw, 5).is_err());
        }

        // Wicked Role requires its canonical 3rd granted_triggered fragment.
        let wicked = json!({
            "op": "create_role_token",
            "controller": "$controller",
            "name": "Wicked",
            "quantity": 1,
            "aura_target_ref": "$source.zone_object",
            "characteristics": {
                "type_line": "Token Enchantment \u{2014} Aura Role",
                "colors": [],
                "ability_fragments": [
                    {
                        "kind": "enchant",
                        "value": {
                            "controller_relation": "any",
                            "object_kind": "creature",
                            "schema_version": 1
                        }
                    },
                    {
                        "kind": "static_component",
                        "value": {
                            "schema_version": 1,
                            "semantic_key": "card-1:static:front:n2:role:1"
                        }
                    },
                    {
                        "kind": "granted_triggered",
                        "value": {
                            "ability_id": "trigger:front:n2:granted:token:2",
                            "event": "permanent.graveyard.self",
                            "label": "When this enchantment is put into a graveyard from the battlefield, each opponent loses 1 life.",
                            "schema_version": 1,
                            "semantic_key": "card-1:trigger:front:n2:granted:token:2"
                        }
                    }
                ]
            }
        });
        let w_spec = parse_create_role_token_spec(&wicked, 6).unwrap();
        assert_eq!(w_spec.role, RoleTokenKind::Wicked);
        assert_eq!(w_spec.aura_target_ref, "$source.zone_object");
        assert_eq!(
            w_spec.wicked_trigger_ability_id.as_deref(),
            Some("trigger:front:n2:granted:token:2")
        );

        // Wicked missing 3rd fragment fails closed.
        let mut wicked_short = wicked.clone();
        wicked_short["characteristics"]["ability_fragments"]
            .as_array_mut()
            .unwrap()
            .pop();
        assert!(parse_create_role_token_spec(&wicked_short, 6).is_err());

        // Unknown Role name fails closed.
        let mut unknown = wicked;
        unknown["name"] = json!("Bystander");
        assert!(parse_create_role_token_spec(&unknown, 6).is_err());
    }

    #[test]
    fn parse_printed_i32_accepts_canonical_strings_and_exact_integers() {
        assert_eq!(parse_printed_i32(&json!("0"), "power").unwrap(), 0);
        assert_eq!(parse_printed_i32(&json!("3"), "power").unwrap(), 3);
        assert_eq!(parse_printed_i32(&json!("-1"), "toughness").unwrap(), -1);
        assert_eq!(parse_printed_i32(&json!(0), "power").unwrap(), 0);
        assert_eq!(parse_printed_i32(&json!(4), "toughness").unwrap(), 4);
        assert_eq!(parse_printed_i32(&json!(-2), "power").unwrap(), -2);
    }

    #[test]
    fn parse_printed_i32_fails_closed_on_non_canonical_or_dynamic_pt() {
        assert!(parse_printed_i32(&json!("01"), "power").is_err());
        assert!(parse_printed_i32(&json!("+1"), "power").is_err());
        assert!(parse_printed_i32(&json!(" 1"), "power").is_err());
        assert!(parse_printed_i32(&json!("*"), "power").is_err());
        assert!(parse_printed_i32(&json!(1.0), "power").is_err());
        assert!(parse_printed_i32(&json!(1.5), "power").is_err());
        assert!(parse_printed_i32(&json!(i64::from(i32::MAX) + 1), "power").is_err());
        assert!(parse_printed_i32(&json!(null), "power").is_err());
        assert!(parse_printed_i32(&json!(true), "power").is_err());

        let cast_x_err = parse_printed_i32(
            &json!({ "kind": "cast_x_effect_amount", "coefficient": 1, "schema_version": 1 }),
            "power",
        )
        .unwrap_err();
        assert!(
            format!("{cast_x_err:?}").contains("dynamic token power (cast_x_effect_amount)"),
            "unexpected error: {cast_x_err:?}"
        );

        let paid_stat_err = parse_printed_i32(
            &json!({
                "kind": "scalar_effect_amount",
                "origin": "paid_activation_creature_stat",
                "characteristic": "toughness",
                "coefficient": 1,
                "schema_version": 13
            }),
            "power",
        )
        .unwrap_err();
        assert!(
            format!("{paid_stat_err:?}")
                .contains("dynamic token power (scalar_effect_amount/paid_activation_creature_stat)"),
            "unexpected error: {paid_stat_err:?}"
        );
    }
}
