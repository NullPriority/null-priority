//! Extended token-creation opcodes split verbatim from `w8_inst_tokens_ext.rs`:
//! - `create_token_then_counters`
//! - `create_role_token`
//! - `incubate`
//! - `earthbend_land`
//! - `encore_tokens`
//! Plus shared V6 strict-validation helpers and `PublicQueryAmountSpec`.

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::Value;

use crate::lowering::context::{
    LoweringError, LoweringResult, exact_i32, exact_nonempty_str, exact_str, exact_str_list,
    exact_u16, exact_u32, has_exact_keys, require_version_one,
};
use crate::lowering::quantities::lower_amount;
use _np_rules_native::game::artifacts::quantity::AmountExpr;

// ============================================================================
// Exact key sets & closed vocabularies (mined from corpus_enriched_jsonl)
// ============================================================================

const CREATE_TOKEN_THEN_COUNTERS_KEYS: &[&str] = &[
    "amount",
    "controller",
    "op",
    "schema_version",
    "source",
    "token",
    "token_mechanics",
];
const NESTED_TOKEN_KEYS: &[&str] = &["characteristics", "controller", "name", "op", "quantity"];
const NESTED_TOKEN_CHAR_KEYS: &[&str] = &[
    "colors",
    "literal_token_name_version",
    "power",
    "toughness",
    "type_line",
];
const CREATE_ROLE_TOKEN_KEYS: &[&str] = &[
    "aura_target_ref",
    "characteristics",
    "controller",
    "name",
    "op",
    "quantity",
];
const ROLE_CHAR_KEYS: &[&str] = &["ability_fragments", "colors", "type_line"];
const ROLE_FRAG_OUTER_KEYS: &[&str] = &["kind", "value"];
const ROLE_ENCHANT_KEYS: &[&str] = &["controller_relation", "object_kind", "schema_version"];
const ROLE_STATIC_KEYS: &[&str] = &["schema_version", "semantic_key"];
const ROLE_TRIGGERED_KEYS: &[&str] = &[
    "ability_id",
    "event",
    "label",
    "schema_version",
    "semantic_key",
];
const INCUBATE_KEYS: &[&str] = &[
    "amount",
    "controller",
    "op",
    "repetitions",
    "schema_version",
    "source",
];
const EARTHBEND_KEYS: &[&str] = &["amount", "op", "target"];
const ENCORE_TOKENS_KEYS: &[&str] = &[
    "copy_snapshot",
    "copy_source_logical_object_id",
    "op",
    "source_zone",
];
pub(crate) const SCALAR_AMOUNT_KEYS: &[&str] = &[
    "binding_id",
    "characteristic",
    "coefficient",
    "history_fact",
    "kind",
    "origin",
    "schema_version",
];
const SCALAR_COUNTER_AMOUNT_KEYS: &[&str] = &[
    "binding_id",
    "characteristic",
    "coefficient",
    "counter_name",
    "history_fact",
    "kind",
    "origin",
    "schema_version",
];
pub(crate) const CAST_X_AMOUNT_KEYS: &[&str] = &["coefficient", "kind", "schema_version"];
const CONTROLLER_PUBLIC_COUNTER_KEYS: &[&str] =
    &["coefficient", "counter", "kind", "schema_version"];
const PUBLIC_QUERY_AMOUNT_KEYS_V1: &[&str] = &["coefficient", "kind", "quantity", "schema_version"];
const PUBLIC_QUERY_AMOUNT_KEYS_V2: &[&str] = &[
    "binding_id",
    "coefficient",
    "kind",
    "quantity",
    "schema_version",
];
const ROLE_TYPE_LINE: &str = "Token Enchantment — Aura Role";
const WICKED_TRIGGER_EVENT: &str = "permanent.graveyard.self";

pub(crate) fn require_v6(schema_version: u16, op: &str) -> LoweringResult<()> {
    if schema_version < 6 {
        return Err(LoweringError::native(format!(
            "{op} requires schema-v6 (got v{schema_version})"
        )));
    }
    Ok(())
}

pub(crate) fn require_exact_str(value: &Value, expected: &str, label: &str) -> LoweringResult<()> {
    let actual = exact_str(value, label)?;
    if actual != expected {
        return Err(LoweringError::native(format!(
            "{label} must be {expected:?}, got {actual:?}"
        )));
    }
    Ok(())
}

pub(crate) fn optional_nonempty_str(value: &Value, label: &str) -> LoweringResult<Option<String>> {
    if value.is_null() {
        return Ok(None);
    }
    Ok(Some(exact_nonempty_str(value, label)?.to_string()))
}

pub(crate) fn parse_positive_i32_field(value: &Value, label: &str) -> LoweringResult<u32> {
    let n = exact_i32(value, label)?;
    if n <= 0 {
        return Err(LoweringError::native(format!(
            "{label} must be a positive i32, got {n}"
        )));
    }
    Ok(n as u32)
}

fn parse_nonnegative_i32_field(value: &Value, label: &str) -> LoweringResult<u32> {
    let n = exact_i32(value, label)?;
    if n < 0 {
        return Err(LoweringError::native(format!(
            "{label} must be a non-negative i32, got {n}"
        )));
    }
    Ok(n as u32)
}

pub(crate) fn validate_public_query_object(
    raw: &Value,
    schema_version: u16,
    label: &str,
) -> LoweringResult<PublicQueryAmountSpec> {
    let map = raw
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{label} must be a JSON object")))?;
    let expected = if map.contains_key("binding_id") {
        PUBLIC_QUERY_AMOUNT_KEYS_V2
    } else {
        PUBLIC_QUERY_AMOUNT_KEYS_V1
    };
    let obj = has_exact_keys(raw, expected, label)?;
    require_exact_str(
        &obj["kind"],
        "public_query_effect_amount",
        &format!("{label}.kind"),
    )?;
    let amount_sv = exact_u16(&obj["schema_version"], &format!("{label}.schema_version"))?;
    if amount_sv != 1 && amount_sv != 2 {
        return Err(LoweringError::native(format!(
            "{label}.schema_version must be 1 or 2, got {amount_sv}"
        )));
    }
    let coefficient =
        parse_positive_i32_field(&obj["coefficient"], &format!("{label}.coefficient"))?;
    let binding_id = match obj.get("binding_id") {
        Some(v) => Some(exact_nonempty_str(v, &format!("{label}.binding_id"))?.to_string()),
        None => None,
    };
    if amount_sv == 2 && binding_id.is_none() {
        return Err(LoweringError::native(format!(
            "{label} schema_version 2 requires non-empty `binding_id`"
        )));
    }
    let quantity = &obj["quantity"];
    let qty_obj = quantity
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{label}.quantity must be a JSON object")))?;
    let quantity_schema_version = exact_u16(
        qty_obj.get("schema_version").ok_or_else(|| {
            LoweringError::native(format!("{label}.quantity missing `schema_version`"))
        })?,
        &format!("{label}.quantity.schema_version"),
    )?;
    // Reuse the committed quantities lowerer when supported; record exact fallback otherwise.
    let lowered_expr = lower_amount(raw, schema_version).ok();
    Ok(PublicQueryAmountSpec {
        schema_version: amount_sv,
        coefficient,
        binding_id,
        quantity_schema_version,
        lowered_expr,
    })
}

/// Shared strict representation for `public_query_effect_amount` nodes.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub(crate) struct PublicQueryAmountSpec {
    pub(crate) schema_version: u16,
    pub(crate) coefficient: u32,
    pub(crate) binding_id: Option<String>,
    pub(crate) quantity_schema_version: u16,
    #[serde(skip)]
    pub(crate) lowered_expr: Option<AmountExpr>,
}

// ============================================================================
// 1. `create_token_then_counters` (18 corpus occ / 18 CL; wave7: 11 card_issue)
// ============================================================================

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum TokenCounterScalarOrigin {
    /// `schema_version == 2`, requires non-empty `counter_name` (Lattice Library, Paradox Zone).
    SourceCharacteristicCounter,
    /// `schema_version == 1`, requires non-empty `history_fact` (Fractal Anomaly).
    PublicTurnHistory,
    /// `schema_version == 1` (Primo, the Unbounded).
    CommittedEventAmount,
    /// `schema_version == 1` (Zaxara, the Exemplary).
    CommittedCastSpellXValue,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case")]
pub(crate) enum TokenCounterAmountSpec {
    Fixed {
        value: u32,
    },
    CastX {
        coefficient: u32,
        schema_version: u16,
    },
    Scalar {
        origin: TokenCounterScalarOrigin,
        schema_version: u16,
        coefficient: u32,
        binding_id: Option<String>,
        counter_name: Option<String>,
        history_fact: Option<String>,
    },
    PublicQuery(PublicQueryAmountSpec),
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub(crate) struct NestedTokenSpec {
    pub(crate) name: String,
    pub(crate) quantity: u32,
    pub(crate) type_line: String,
    pub(crate) colors: Vec<String>,
    pub(crate) power: String,
    pub(crate) toughness: String,
    pub(crate) literal_token_name_version: u16,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub(crate) struct TokenThenCountersSpec {
    /// Observed corpus versions: `1` (16), `2` (Animal Friend), `3` (Gimbal, Gremlin Prodigy).
    pub(crate) schema_version: u16,
    pub(crate) controller: String,
    pub(crate) source: String,
    pub(crate) token_mechanics: Vec<String>,
    pub(crate) amount: TokenCounterAmountSpec,
    pub(crate) token: NestedTokenSpec,
}

fn parse_token_counter_amount(
    raw: &Value,
    schema_version: u16,
) -> LoweringResult<TokenCounterAmountSpec> {
    if raw.is_i64() || raw.is_u64() {
        return Ok(TokenCounterAmountSpec::Fixed {
            value: parse_nonnegative_i32_field(raw, "create_token_then_counters.amount")?,
        });
    }
    let map = raw.as_object().ok_or_else(|| {
        LoweringError::native(
            "create_token_then_counters.amount must be a non-negative integer or effect-amount object",
        )
    })?;
    let kind = exact_str(
        map.get("kind").ok_or_else(|| {
            LoweringError::native("create_token_then_counters.amount missing `kind`")
        })?,
        "create_token_then_counters.amount.kind",
    )?;
    match kind {
        "cast_x_effect_amount" => {
            let obj = has_exact_keys(raw, CAST_X_AMOUNT_KEYS, "cast_x_effect_amount")?;
            require_version_one(
                &obj["schema_version"],
                "cast_x_effect_amount.schema_version",
            )?;
            let coefficient =
                parse_positive_i32_field(&obj["coefficient"], "cast_x_effect_amount.coefficient")?;
            Ok(TokenCounterAmountSpec::CastX {
                coefficient,
                schema_version: 1,
            })
        }
        "scalar_effect_amount" => {
            let expected = if map.contains_key("counter_name") {
                SCALAR_COUNTER_AMOUNT_KEYS
            } else {
                SCALAR_AMOUNT_KEYS
            };
            let obj = has_exact_keys(raw, expected, "scalar_effect_amount")?;
            let sv = exact_u16(
                &obj["schema_version"],
                "scalar_effect_amount.schema_version",
            )?;
            let coefficient =
                parse_positive_i32_field(&obj["coefficient"], "scalar_effect_amount.coefficient")?;
            let binding_id =
                optional_nonempty_str(&obj["binding_id"], "scalar_effect_amount.binding_id")?;
            let history_fact =
                optional_nonempty_str(&obj["history_fact"], "scalar_effect_amount.history_fact")?;
            if !obj["characteristic"].is_null() {
                return Err(LoweringError::native(
                    "create_token_then_counters scalar_effect_amount does not accept non-null `characteristic`",
                ));
            }
            let origin_str = exact_str(&obj["origin"], "scalar_effect_amount.origin")?;
            let (origin, counter_name) = match origin_str {
                "source_characteristic" => {
                    if sv != 2 {
                        return Err(LoweringError::native(format!(
                            "source_characteristic counter amount requires schema_version 2, got {sv}"
                        )));
                    }
                    let cname = exact_nonempty_str(
                        obj.get("counter_name").ok_or_else(|| {
                            LoweringError::native(
                                "source_characteristic counter amount missing `counter_name`",
                            )
                        })?,
                        "scalar_effect_amount.counter_name",
                    )?
                    .to_string();
                    (
                        TokenCounterScalarOrigin::SourceCharacteristicCounter,
                        Some(cname),
                    )
                }
                "public_turn_history" => {
                    if sv != 1 || history_fact.is_none() {
                        return Err(LoweringError::native(
                            "public_turn_history counter amount requires schema_version 1 and non-empty `history_fact`",
                        ));
                    }
                    (TokenCounterScalarOrigin::PublicTurnHistory, None)
                }
                "committed_event_amount" => {
                    if sv != 1 {
                        return Err(LoweringError::native(format!(
                            "committed_event_amount requires schema_version 1, got {sv}"
                        )));
                    }
                    (TokenCounterScalarOrigin::CommittedEventAmount, None)
                }
                "committed_cast_spell_x_value" => {
                    if sv != 1 {
                        return Err(LoweringError::native(format!(
                            "committed_cast_spell_x_value requires schema_version 1, got {sv}"
                        )));
                    }
                    (TokenCounterScalarOrigin::CommittedCastSpellXValue, None)
                }
                other => {
                    return Err(LoweringError::native(format!(
                        "unsupported create_token_then_counters scalar origin `{other}`"
                    )));
                }
            };
            Ok(TokenCounterAmountSpec::Scalar {
                origin,
                schema_version: sv,
                coefficient,
                binding_id,
                counter_name,
                history_fact,
            })
        }
        "public_query_effect_amount" => Ok(TokenCounterAmountSpec::PublicQuery(
            validate_public_query_object(raw, schema_version, "create_token_then_counters.amount")?,
        )),
        other => Err(LoweringError::native(format!(
            "unsupported create_token_then_counters amount kind `{other}`"
        ))),
    }
}

fn parse_nested_token(raw: &Value) -> LoweringResult<NestedTokenSpec> {
    let obj = has_exact_keys(raw, NESTED_TOKEN_KEYS, "create_token_then_counters.token")?;
    require_exact_str(
        &obj["op"],
        "create_token",
        "create_token_then_counters.token.op",
    )?;
    require_exact_str(
        &obj["controller"],
        "$controller",
        "create_token_then_counters.token.controller",
    )?;
    let name =
        exact_nonempty_str(&obj["name"], "create_token_then_counters.token.name")?.to_string();
    let quantity = parse_positive_i32_field(
        &obj["quantity"],
        "create_token_then_counters.token.quantity",
    )?;
    let chars = has_exact_keys(
        &obj["characteristics"],
        NESTED_TOKEN_CHAR_KEYS,
        "create_token_then_counters.token.characteristics",
    )?;
    let type_line = exact_nonempty_str(
        &chars["type_line"],
        "create_token_then_counters.token.characteristics.type_line",
    )?
    .to_string();
    let colors = exact_str_list(
        &chars["colors"],
        "create_token_then_counters.token.characteristics.colors",
    )?
    .into_iter()
    .map(str::to_string)
    .collect();
    let power = exact_nonempty_str(
        &chars["power"],
        "create_token_then_counters.token.characteristics.power",
    )?
    .to_string();
    let toughness = exact_nonempty_str(
        &chars["toughness"],
        "create_token_then_counters.token.characteristics.toughness",
    )?
    .to_string();
    let literal_token_name_version = exact_u16(
        &chars["literal_token_name_version"],
        "create_token_then_counters.token.characteristics.literal_token_name_version",
    )?;
    if literal_token_name_version != 1 {
        return Err(LoweringError::native(format!(
            "unsupported literal_token_name_version {literal_token_name_version}"
        )));
    }
    Ok(NestedTokenSpec {
        name,
        quantity,
        type_line,
        colors,
        power,
        toughness,
        literal_token_name_version,
    })
}

pub(crate) fn parse_create_token_then_counters(
    raw: &Value,
    schema_version: u16,
) -> LoweringResult<TokenThenCountersSpec> {
    require_v6(schema_version, "create_token_then_counters")?;
    let obj = has_exact_keys(
        raw,
        CREATE_TOKEN_THEN_COUNTERS_KEYS,
        "create_token_then_counters",
    )?;
    require_exact_str(
        &obj["op"],
        "create_token_then_counters",
        "create_token_then_counters.op",
    )?;
    let sv = exact_u16(
        &obj["schema_version"],
        "create_token_then_counters.schema_version",
    )?;
    if !matches!(sv, 1..=3) {
        return Err(LoweringError::native(format!(
            "create_token_then_counters schema_version must be 1..=3, got {sv}"
        )));
    }
    require_exact_str(
        &obj["controller"],
        "$controller",
        "create_token_then_counters.controller",
    )?;
    require_exact_str(
        &obj["source"],
        "$source",
        "create_token_then_counters.source",
    )?;
    let token_mechanics: Vec<String> = exact_str_list(
        &obj["token_mechanics"],
        "create_token_then_counters.token_mechanics",
    )?
    .into_iter()
    .map(str::to_string)
    .collect();
    if token_mechanics.as_slice() != ["cr-111-tokens"] {
        return Err(LoweringError::native(format!(
            "create_token_then_counters.token_mechanics must be [\"cr-111-tokens\"], got {token_mechanics:?}"
        )));
    }
    let amount = parse_token_counter_amount(&obj["amount"], schema_version)?;
    let token = parse_nested_token(&obj["token"])?;
    let spec = TokenThenCountersSpec {
        schema_version: sv,
        controller: "$controller".to_string(),
        source: "$source".to_string(),
        token_mechanics,
        amount,
        token,
    };
    validate_create_token_then_counters(&spec)?;
    Ok(spec)
}

pub(crate) fn validate_create_token_then_counters(spec: &TokenThenCountersSpec) -> LoweringResult<()> {
    if !matches!(spec.schema_version, 1..=3) {
        return Err(LoweringError::native(format!(
            "invalid create_token_then_counters schema_version {}",
            spec.schema_version
        )));
    }
    if spec.controller != "$controller" || spec.source != "$source" {
        return Err(LoweringError::native(
            "create_token_then_counters requires controller=$controller and source=$source",
        ));
    }
    if spec.token.quantity == 0 {
        return Err(LoweringError::native(
            "create_token_then_counters.token.quantity must be >= 1",
        ));
    }
    Ok(())
}

// ============================================================================
// 2. `create_role_token` (27 corpus occ / 26 CL; wave7: 14 opcode findings)
// ============================================================================

#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub(crate) enum RoleKind {
    Cursed,
    Monster,
    Royal,
    Sorcerer,
    Virtuous,
    Wicked,
    YoungHero,
}

impl RoleKind {
    pub(crate) fn parse(raw: &str) -> Option<Self> {
        match raw {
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

    pub(crate) const fn as_str(self) -> &'static str {
        match self {
            Self::Cursed => "Cursed",
            Self::Monster => "Monster",
            Self::Royal => "Royal",
            Self::Sorcerer => "Sorcerer",
            Self::Virtuous => "Virtuous",
            Self::Wicked => "Wicked",
            Self::YoungHero => "Young Hero",
        }
    }

    /// Wicked Role tokens carry the graveyard life-loss trigger in CR 303.7.
    pub(crate) const fn requires_graveyard_trigger(self) -> bool {
        matches!(self, Self::Wicked)
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum RoleAuraTargetRef {
    Target0,
    TargetGroupClause1_0,
    SourceZoneObject,
}

impl RoleAuraTargetRef {
    pub(crate) fn parse(raw: &str) -> Option<Self> {
        match raw {
            "$target.0" => Some(Self::Target0),
            "$target_group.clause_1.0" => Some(Self::TargetGroupClause1_0),
            "$source.zone_object" => Some(Self::SourceZoneObject),
            _ => None,
        }
    }
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub(crate) struct RoleGrantedTriggeredSpec {
    pub(crate) ability_id: String,
    pub(crate) event: String,
    pub(crate) label: String,
    pub(crate) semantic_key: String,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub(crate) struct RoleTokenSpec {
    pub(crate) role: RoleKind,
    pub(crate) controller: String,
    pub(crate) aura_target_ref: RoleAuraTargetRef,
    pub(crate) quantity: u32,
    pub(crate) static_semantic_key: String,
    pub(crate) granted_triggered: Option<RoleGrantedTriggeredSpec>,
}

pub(crate) fn parse_create_role_token(raw: &Value, schema_version: u16) -> LoweringResult<RoleTokenSpec> {
    require_v6(schema_version, "create_role_token")?;
    let obj = has_exact_keys(raw, CREATE_ROLE_TOKEN_KEYS, "create_role_token")?;
    require_exact_str(&obj["op"], "create_role_token", "create_role_token.op")?;
    require_exact_str(
        &obj["controller"],
        "$controller",
        "create_role_token.controller",
    )?;
    let role_name = exact_str(&obj["name"], "create_role_token.name")?;
    let role = RoleKind::parse(role_name).ok_or_else(|| {
        LoweringError::native(format!(
            "unsupported CR 303.7 Role token name `{role_name}`"
        ))
    })?;
    let target_raw = exact_str(&obj["aura_target_ref"], "create_role_token.aura_target_ref")?;
    let aura_target_ref = RoleAuraTargetRef::parse(target_raw).ok_or_else(|| {
        LoweringError::native(format!(
            "unsupported create_role_token.aura_target_ref `{target_raw}`"
        ))
    })?;
    let quantity = exact_u32(&obj["quantity"], "create_role_token.quantity")?;
    if quantity != 1 {
        return Err(LoweringError::native(format!(
            "create_role_token.quantity must be 1, got {quantity}"
        )));
    }
    let chars = has_exact_keys(
        &obj["characteristics"],
        ROLE_CHAR_KEYS,
        "create_role_token.characteristics",
    )?;
    require_exact_str(
        &chars["type_line"],
        ROLE_TYPE_LINE,
        "create_role_token.characteristics.type_line",
    )?;
    let colors = exact_str_list(&chars["colors"], "create_role_token.characteristics.colors")?;
    if !colors.is_empty() {
        return Err(LoweringError::native(format!(
            "create_role_token must be colorless, got colors {colors:?}"
        )));
    }
    let frags = chars["ability_fragments"].as_array().ok_or_else(|| {
        LoweringError::native(
            "create_role_token.characteristics.ability_fragments must be an array",
        )
    })?;

    let mut saw_enchant = false;
    let mut static_semantic_key: Option<String> = None;
    let mut granted_triggered: Option<RoleGrantedTriggeredSpec> = None;

    for frag in frags {
        let fobj = has_exact_keys(frag, ROLE_FRAG_OUTER_KEYS, "role.ability_fragment")?;
        let fkind = exact_str(&fobj["kind"], "role.ability_fragment.kind")?;
        match fkind {
            "enchant" => {
                if saw_enchant {
                    return Err(LoweringError::native(
                        "duplicate `enchant` fragment in Role token",
                    ));
                }
                let eobj = has_exact_keys(&fobj["value"], ROLE_ENCHANT_KEYS, "role.enchant")?;
                require_exact_str(
                    &eobj["controller_relation"],
                    "any",
                    "role.enchant.controller_relation",
                )?;
                require_exact_str(&eobj["object_kind"], "creature", "role.enchant.object_kind")?;
                require_version_one(&eobj["schema_version"], "role.enchant.schema_version")?;
                saw_enchant = true;
            }
            "static_component" => {
                if static_semantic_key.is_some() {
                    return Err(LoweringError::native(
                        "duplicate `static_component` fragment in Role token",
                    ));
                }
                let sobj =
                    has_exact_keys(&fobj["value"], ROLE_STATIC_KEYS, "role.static_component")?;
                require_version_one(
                    &sobj["schema_version"],
                    "role.static_component.schema_version",
                )?;
                static_semantic_key = Some(
                    exact_nonempty_str(
                        &sobj["semantic_key"],
                        "role.static_component.semantic_key",
                    )?
                    .to_string(),
                );
            }
            "granted_triggered" => {
                if granted_triggered.is_some() {
                    return Err(LoweringError::native(
                        "duplicate `granted_triggered` fragment in Role token",
                    ));
                }
                let tobj = has_exact_keys(
                    &fobj["value"],
                    ROLE_TRIGGERED_KEYS,
                    "role.granted_triggered",
                )?;
                require_version_one(
                    &tobj["schema_version"],
                    "role.granted_triggered.schema_version",
                )?;
                require_exact_str(
                    &tobj["event"],
                    WICKED_TRIGGER_EVENT,
                    "role.granted_triggered.event",
                )?;
                granted_triggered = Some(RoleGrantedTriggeredSpec {
                    ability_id: exact_nonempty_str(
                        &tobj["ability_id"],
                        "role.granted_triggered.ability_id",
                    )?
                    .to_string(),
                    event: WICKED_TRIGGER_EVENT.to_string(),
                    label: exact_nonempty_str(&tobj["label"], "role.granted_triggered.label")?
                        .to_string(),
                    semantic_key: exact_nonempty_str(
                        &tobj["semantic_key"],
                        "role.granted_triggered.semantic_key",
                    )?
                    .to_string(),
                });
            }
            other => {
                return Err(LoweringError::native(format!(
                    "unsupported Role ability_fragment kind `{other}`"
                )));
            }
        }
    }

    if !saw_enchant {
        return Err(LoweringError::native(
            "Role token missing required `enchant` fragment",
        ));
    }
    let static_semantic_key = static_semantic_key.ok_or_else(|| {
        LoweringError::native("Role token missing required `static_component` fragment")
    })?;
    let spec = RoleTokenSpec {
        role,
        controller: "$controller".to_string(),
        aura_target_ref,
        quantity,
        static_semantic_key,
        granted_triggered,
    };
    validate_create_role_token(&spec)?;
    Ok(spec)
}

pub(crate) fn validate_create_role_token(spec: &RoleTokenSpec) -> LoweringResult<()> {
    if spec.quantity != 1 {
        return Err(LoweringError::native(
            "create_role_token quantity must be 1",
        ));
    }
    if spec.role.requires_graveyard_trigger() && spec.granted_triggered.is_none() {
        return Err(LoweringError::native(
            "Wicked Role token requires `granted_triggered` permanent.graveyard.self fragment",
        ));
    }
    if !spec.role.requires_graveyard_trigger() && spec.granted_triggered.is_some() {
        return Err(LoweringError::native(format!(
            "{} Role token must not carry `granted_triggered` fragment",
            spec.role.as_str()
        )));
    }
    Ok(())
}

// ============================================================================
// 3. `incubate` (22 corpus occ / 22 CL; wave7: 19 card_issue)
// ============================================================================

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum IncubateScalarOrigin {
    SourceCharacteristicPower,
    CommittedCastSpellManaValue,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case")]
pub(crate) enum IncubateAmountSpec {
    Fixed {
        value: u32,
    },
    Scalar {
        origin: IncubateScalarOrigin,
        schema_version: u16,
        coefficient: u32,
        binding_id: Option<String>,
    },
    PublicQuery(PublicQueryAmountSpec),
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub(crate) struct IncubateSpec {
    pub(crate) schema_version: u16,
    pub(crate) controller: String,
    pub(crate) source: String,
    pub(crate) repetitions: u32,
    pub(crate) amount: IncubateAmountSpec,
}

fn parse_incubate_amount(raw: &Value, schema_version: u16) -> LoweringResult<IncubateAmountSpec> {
    if raw.is_i64() || raw.is_u64() {
        return Ok(IncubateAmountSpec::Fixed {
            value: parse_positive_i32_field(raw, "incubate.amount")?,
        });
    }
    let map = raw.as_object().ok_or_else(|| {
        LoweringError::native("incubate.amount must be a positive integer or effect-amount object")
    })?;
    let kind = exact_str(
        map.get("kind")
            .ok_or_else(|| LoweringError::native("incubate.amount missing `kind`"))?,
        "incubate.amount.kind",
    )?;
    match kind {
        "scalar_effect_amount" => {
            let obj = has_exact_keys(raw, SCALAR_AMOUNT_KEYS, "incubate.amount")?;
            let sv = exact_u16(&obj["schema_version"], "incubate.amount.schema_version")?;
            let coefficient =
                parse_positive_i32_field(&obj["coefficient"], "incubate.amount.coefficient")?;
            let binding_id =
                optional_nonempty_str(&obj["binding_id"], "incubate.amount.binding_id")?;
            if !obj["history_fact"].is_null() {
                return Err(LoweringError::native(
                    "incubate scalar amount does not accept non-null `history_fact`",
                ));
            }
            let characteristic =
                exact_str(&obj["characteristic"], "incubate.amount.characteristic")?;
            let origin_str = exact_str(&obj["origin"], "incubate.amount.origin")?;
            let origin = match (origin_str, characteristic, sv) {
                ("source_characteristic", "power", 1) => {
                    IncubateScalarOrigin::SourceCharacteristicPower
                }
                ("committed_cast_spell_mana_value", "mana_value", 8) => {
                    IncubateScalarOrigin::CommittedCastSpellManaValue
                }
                _ => {
                    return Err(LoweringError::native(format!(
                        "unsupported incubate scalar amount ({origin_str}, {characteristic}, sv={sv})"
                    )));
                }
            };
            Ok(IncubateAmountSpec::Scalar {
                origin,
                schema_version: sv,
                coefficient,
                binding_id,
            })
        }
        "public_query_effect_amount" => Ok(IncubateAmountSpec::PublicQuery(
            validate_public_query_object(raw, schema_version, "incubate.amount")?,
        )),
        other => Err(LoweringError::native(format!(
            "unsupported incubate.amount kind `{other}`"
        ))),
    }
}

pub(crate) fn parse_incubate(raw: &Value, schema_version: u16) -> LoweringResult<IncubateSpec> {
    require_v6(schema_version, "incubate")?;
    let obj = has_exact_keys(raw, INCUBATE_KEYS, "incubate")?;
    require_exact_str(&obj["op"], "incubate", "incubate.op")?;
    require_version_one(&obj["schema_version"], "incubate.schema_version")?;
    require_exact_str(&obj["controller"], "$controller", "incubate.controller")?;
    require_exact_str(&obj["source"], "$source", "incubate.source")?;
    let repetitions = parse_positive_i32_field(&obj["repetitions"], "incubate.repetitions")?;
    let amount = parse_incubate_amount(&obj["amount"], schema_version)?;
    let spec = IncubateSpec {
        schema_version: 1,
        controller: "$controller".to_string(),
        source: "$source".to_string(),
        repetitions,
        amount,
    };
    validate_incubate(&spec)?;
    Ok(spec)
}

pub(crate) fn validate_incubate(spec: &IncubateSpec) -> LoweringResult<()> {
    if spec.schema_version != 1 {
        return Err(LoweringError::native("incubate requires schema_version 1"));
    }
    if spec.repetitions == 0 {
        return Err(LoweringError::native("incubate.repetitions must be >= 1"));
    }
    if let IncubateAmountSpec::Fixed { value } = spec.amount {
        if value == 0 {
            return Err(LoweringError::native("incubate fixed amount must be >= 1"));
        }
    }
    Ok(())
}

// ============================================================================
// 4. `earthbend_land` (32 corpus occ / 28 CL; wave7: 21 card_issue)
// ============================================================================

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum EarthbendTargetRef {
    Target0,
    TargetGroup0,
    TargetGroup1,
}

impl EarthbendTargetRef {
    pub(crate) fn parse(raw: &str) -> Option<Self> {
        match raw {
            "$target.0" => Some(Self::Target0),
            "$target_group.target_0.0" => Some(Self::TargetGroup0),
            "$target_group.target_1.0" => Some(Self::TargetGroup1),
            _ => None,
        }
    }
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case")]
pub(crate) enum EarthbendAmountSpec {
    Fixed {
        value: u32,
    },
    ControllerPublicCounter {
        counter: String,
        coefficient: u32,
        schema_version: u16,
    },
    PublicQuery(PublicQueryAmountSpec),
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub(crate) struct EarthbendLandSpec {
    pub(crate) target: EarthbendTargetRef,
    pub(crate) amount: EarthbendAmountSpec,
}

fn parse_earthbend_amount(raw: &Value, schema_version: u16) -> LoweringResult<EarthbendAmountSpec> {
    if raw.is_i64() || raw.is_u64() {
        return Ok(EarthbendAmountSpec::Fixed {
            value: parse_positive_i32_field(raw, "earthbend_land.amount")?,
        });
    }
    let map = raw.as_object().ok_or_else(|| {
        LoweringError::native(
            "earthbend_land.amount must be a positive integer or effect-amount object",
        )
    })?;
    let kind = exact_str(
        map.get("kind")
            .ok_or_else(|| LoweringError::native("earthbend_land.amount missing `kind`"))?,
        "earthbend_land.amount.kind",
    )?;
    match kind {
        "controller_public_counter_count" => {
            let obj = has_exact_keys(
                raw,
                CONTROLLER_PUBLIC_COUNTER_KEYS,
                "controller_public_counter_count",
            )?;
            require_version_one(
                &obj["schema_version"],
                "controller_public_counter_count.schema_version",
            )?;
            let coefficient = parse_positive_i32_field(
                &obj["coefficient"],
                "controller_public_counter_count.coefficient",
            )?;
            let counter =
                exact_nonempty_str(&obj["counter"], "controller_public_counter_count.counter")?
                    .to_string();
            Ok(EarthbendAmountSpec::ControllerPublicCounter {
                counter,
                coefficient,
                schema_version: 1,
            })
        }
        "public_query_effect_amount" => Ok(EarthbendAmountSpec::PublicQuery(
            validate_public_query_object(raw, schema_version, "earthbend_land.amount")?,
        )),
        other => Err(LoweringError::native(format!(
            "unsupported earthbend_land.amount kind `{other}`"
        ))),
    }
}

pub(crate) fn parse_earthbend_land(raw: &Value, schema_version: u16) -> LoweringResult<EarthbendLandSpec> {
    require_v6(schema_version, "earthbend_land")?;
    let obj = has_exact_keys(raw, EARTHBEND_KEYS, "earthbend_land")?;
    require_exact_str(&obj["op"], "earthbend_land", "earthbend_land.op")?;
    let target_raw = exact_str(&obj["target"], "earthbend_land.target")?;
    let target = EarthbendTargetRef::parse(target_raw).ok_or_else(|| {
        LoweringError::native(format!("unsupported earthbend_land.target `{target_raw}`"))
    })?;
    let amount = parse_earthbend_amount(&obj["amount"], schema_version)?;
    let spec = EarthbendLandSpec { target, amount };
    validate_earthbend_land(&spec)?;
    Ok(spec)
}

pub(crate) fn validate_earthbend_land(spec: &EarthbendLandSpec) -> LoweringResult<()> {
    match &spec.amount {
        EarthbendAmountSpec::Fixed { value } if *value == 0 => Err(LoweringError::native(
            "earthbend_land fixed amount must be >= 1",
        )),
        EarthbendAmountSpec::ControllerPublicCounter {
            counter,
            coefficient,
            ..
        } if counter.is_empty() || *coefficient == 0 => Err(LoweringError::native(
            "earthbend_land counter amount requires non-empty counter and positive coefficient",
        )),
        _ => Ok(()),
    }
}

// ============================================================================
// 6. `encore_tokens` (27 corpus occ / 26 distinct cards; CR 702.141a)
//    Note: kept standalone from `TokensExtSpec` to avoid breaking exhaustive
//    matches in `w7_inst_tokens_transform.rs`.
// ============================================================================

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub(crate) struct EncoreTokensSpec {
    pub(crate) copy_snapshot: String,
    pub(crate) copy_source_logical_object_id: String,
    pub(crate) source_zone: String,
}

pub(crate) fn parse_encore_tokens(raw: &Value, schema_version: u16) -> LoweringResult<EncoreTokensSpec> {
    require_v6(schema_version, "encore_tokens")?;
    let obj = has_exact_keys(raw, ENCORE_TOKENS_KEYS, "encore_tokens")?;
    require_exact_str(&obj["op"], "encore_tokens", "encore_tokens.op")?;
    require_exact_str(
        &obj["copy_snapshot"],
        "$context.encore_copy_snapshot",
        "encore_tokens.copy_snapshot",
    )?;
    require_exact_str(
        &obj["copy_source_logical_object_id"],
        "$context.encore_copy_source_logical_object_id",
        "encore_tokens.copy_source_logical_object_id",
    )?;
    require_exact_str(
        &obj["source_zone"],
        "$context.encore_source_zone",
        "encore_tokens.source_zone",
    )?;
    let spec = EncoreTokensSpec {
        copy_snapshot: "$context.encore_copy_snapshot".to_string(),
        copy_source_logical_object_id: "$context.encore_copy_source_logical_object_id".to_string(),
        source_zone: "$context.encore_source_zone".to_string(),
    };
    validate_encore_tokens(&spec)?;
    Ok(spec)
}

pub(crate) fn validate_encore_tokens(spec: &EncoreTokensSpec) -> LoweringResult<()> {
    if spec.copy_snapshot != "$context.encore_copy_snapshot"
        || spec.copy_source_logical_object_id != "$context.encore_copy_source_logical_object_id"
        || spec.source_zone != "$context.encore_source_zone"
    {
        return Err(LoweringError::native(
            "encore_tokens requires exact $context.encore_* bindings",
        ));
    }
    Ok(())
}

// ============================================================================
// Focused unit tests
// ============================================================================

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn schema_v6_gate_rejects_pre_v6() {
        let earthbend = json!({
            "op": "earthbend_land",
            "target": "$target.0",
            "amount": 2
        });
        assert!(parse_earthbend_land(&earthbend, 5).is_err());
        assert!(parse_earthbend_land(&earthbend, 6).is_ok());
        assert!(
            parse_incubate(
                &json!({
                    "op": "incubate",
                    "amount": 3,
                    "controller": "$controller",
                    "repetitions": 1,
                    "schema_version": 1,
                    "source": "$source"
                }),
                5
            )
            .is_err()
        );
    }

    #[test]
    fn create_role_token_enforces_closed_roles_and_wicked_trigger_invariant() {
        let wicked = json!({
            "op": "create_role_token",
            "name": "Wicked",
            "controller": "$controller",
            "aura_target_ref": "$target.0",
            "quantity": 1,
            "characteristics": {
                "type_line": "Token Enchantment — Aura Role",
                "colors": [],
                "ability_fragments": [
                    {
                        "kind": "enchant",
                        "value": { "controller_relation": "any", "object_kind": "creature", "schema_version": 1 }
                    },
                    {
                        "kind": "static_component",
                        "value": { "schema_version": 1, "semantic_key": "k:static:role:1" }
                    },
                    {
                        "kind": "granted_triggered",
                        "value": {
                            "ability_id": "trigger:front:n1:granted:token:2",
                            "event": "permanent.graveyard.self",
                            "label": "When this enchantment is put into a graveyard from the battlefield, each opponent loses 1 life.",
                            "schema_version": 1,
                            "semantic_key": "k:trigger:role:2"
                        }
                    }
                ]
            }
        });
        let spec = parse_create_role_token(&wicked, 6).unwrap();
        assert_eq!(spec.role, RoleKind::Wicked);
        assert!(spec.granted_triggered.is_some());

        let mut monster_with_wicked_trigger = wicked.clone();
        monster_with_wicked_trigger["name"] = json!("Monster");
        assert!(parse_create_role_token(&monster_with_wicked_trigger, 6).is_err());

        let mut wicked_missing_trigger = wicked;
        wicked_missing_trigger["characteristics"]["ability_fragments"]
            .as_array_mut()
            .unwrap()
            .pop();
        assert!(parse_create_role_token(&wicked_missing_trigger, 6).is_err());
    }

    #[test]
    fn incubate_and_earthbend_validate_bounds_targets_and_dynamic_amounts() {
        assert!(
            parse_incubate(
                &json!({
                    "op": "incubate",
                    "amount": 0,
                    "controller": "$controller",
                    "repetitions": 1,
                    "schema_version": 1,
                    "source": "$source"
                }),
                6
            )
            .is_err()
        );
        let inc = parse_incubate(
            &json!({
                "op": "incubate",
                "amount": {
                    "kind": "scalar_effect_amount",
                    "origin": "committed_cast_spell_mana_value",
                    "characteristic": "mana_value",
                    "coefficient": 1,
                    "binding_id": "front:front:n2:scalar:x:04c7",
                    "history_fact": null,
                    "schema_version": 8
                },
                "controller": "$controller",
                "repetitions": 2,
                "schema_version": 1,
                "source": "$source"
            }),
            6,
        )
        .unwrap();
        assert_eq!(inc.repetitions, 2);

        assert!(
            parse_earthbend_land(
                &json!({ "op": "earthbend_land", "target": "$target.1", "amount": 2 }),
                6
            )
            .is_err()
        );
        let eb = parse_earthbend_land(
            &json!({
                "op": "earthbend_land",
                "target": "$target_group.target_1.0",
                "amount": {
                    "kind": "controller_public_counter_count",
                    "counter": "experience",
                    "coefficient": 1,
                    "schema_version": 1
                }
            }),
            6,
        )
        .unwrap();
        assert_eq!(eb.target, EarthbendTargetRef::TargetGroup1);
    }

    #[test]
    fn encore_tokens_requires_v6_and_exact_context_bindings() {
        let valid = json!({
            "op": "encore_tokens",
            "copy_snapshot": "$context.encore_copy_snapshot",
            "copy_source_logical_object_id": "$context.encore_copy_source_logical_object_id",
            "source_zone": "$context.encore_source_zone"
        });
        assert!(parse_encore_tokens(&valid, 5).is_err());
        let spec = parse_encore_tokens(&valid, 6).unwrap();
        assert_eq!(spec.copy_snapshot, "$context.encore_copy_snapshot");

        let mut wrong_binding = valid.clone();
        wrong_binding["source_zone"] = json!("graveyard");
        assert!(parse_encore_tokens(&wrong_binding, 6).is_err());

        let mut extra = valid;
        extra
            .as_object_mut()
            .unwrap()
            .insert("extra".into(), json!(1));
        assert!(parse_encore_tokens(&extra, 6).is_err());
    }
}
