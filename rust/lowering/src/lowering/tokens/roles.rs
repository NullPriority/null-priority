//! Wave-9 `create_role_token` closed validator (split verbatim from `w9_tokens_batch.rs`).

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;
use _np_rules_native::game::artifacts::TokenDefinition;

use crate::lowering::context::{
    LoweringContext,
    LoweringResult,
    allow_keys,
    err,
    exact_str,
    require_keys,
    str_field,
};

const ROLE_ALLOWED_NAMES: &[&str] = &[
    "Cursed",
    "Monster",
    "Royal",
    "Sorcerer",
    "Virtuous",
    "Wicked",
    "Young Hero",
];

/// closed with the exact minimal artifact additions needed.
///
/// Corpus: 25 cards (24 `blocked_native`), all with exact keys
/// `["aura_target_ref", "characteristics", "controller", "name", "op", "quantity"]`.
///
/// Minimal artifact additions:
/// 1. Allow `CardType::Enchantment` with `["aura", "role"]` subtypes + `aura_enchant: Option<AuraEnchant>`
///    on `TokenDefinition` (`artifacts/token.rs`).
/// 2. Add `attach_target: Option<u8>` (or `Operation::CreateAttachedRoleToken { token, target }`)
///    and CR 303.4j Role-uniqueness SBA in `game/sba.rs`.
pub(crate) fn lower_create_role_token(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if str_field(map, "op") != Some("create_role_token") {
        return Err(err("create_role_token received unexpected `op`"));
    }
    let raw = Value::Object(map.clone());
    require_keys(
        &raw,
        &[
            "op",
            "controller",
            "name",
            "quantity",
            "aura_target_ref",
            "characteristics",
        ],
        "create_role_token",
    )?;
    allow_keys(
        &raw,
        &[
            "op",
            "controller",
            "name",
            "quantity",
            "aura_target_ref",
            "characteristics",
        ],
        "create_role_token",
    )?;
    if str_field(map, "controller") != Some("$controller") {
        return Err(err(
            "create_role_token requires `controller == \"$controller\"`",
        ));
    }
    if map.get("quantity").and_then(Value::as_u64) != Some(1) {
        return Err(err("create_role_token requires `quantity == 1`"));
    }
    let role_name = exact_str(&map["name"], "role token name")?;
    if !ROLE_ALLOWED_NAMES.contains(&role_name) {
        return Err(err(format!(
            "create_role_token has unrecognized Role name {role_name:?}"
        )));
    }
    let target_ref = exact_str(&map["aura_target_ref"], "aura_target_ref")?;
    if target_ref != "$target.0" || targets.len() != 1 {
        return Err(err(format!(
            "create_role_token requires `aura_target_ref == \"$target.0\"` with 1 target (got {target_ref:?}, targets={})",
            targets.len()
        )));
    }
    let chars = map["characteristics"]
        .as_object()
        .ok_or_else(|| err("create_role_token `characteristics` must be an object"))?;
    if chars.get("type_line").and_then(Value::as_str)
        != Some("Token Enchantment \u{2014} Aura Role")
    {
        return Err(err(
            "create_role_token requires `type_line == \"Token Enchantment — Aura Role\"`",
        ));
    }
    Err(err(format!(
        "create_role_token ({role_name}) is not representable on TokenDefinition/Operation::CreateToken; add Aura Role TokenDefinition (aura_enchant + granted abilities), Operation::CreateAttachedRoleToken {{ token, target }}, and CR 303.4j Role-uniqueness SBA"
    )))
}

// ============================================================================
// 4. incubate (closed validator — fails closed)
