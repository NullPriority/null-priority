//! W8_HOOKLIST:
//! Additive Wave 8E zero-compile submodule for extended token-creation and
//! batch-copy instruction opcodes mined from `np_project_v6_wave7_final/results.jsonl`
//! and `corpus_enriched_jsonl`.
//!
//! 1. Module registration in `rust/rules-runtime/src/game/lowering/mod.rs`:
//!    ```ignore
//!    mod w8_inst_tokens_ext;
//!    ```
//!
//! 2. Hook sites in `rust/rules-runtime/src/game/lowering/instructions.rs`:
//!    - `OPCODE_TABLE`:
//!      * `("create_token_then_counters", super::w8_inst_tokens_ext::parse_create_token_then_counters)`
//!      * `("create_role_token", super::w8_inst_tokens_ext::parse_create_role_token)`
//!      * `("incubate", super::w8_inst_tokens_ext::parse_incubate)`
//!      * `("earthbend_land", super::w8_inst_tokens_ext::parse_earthbend_land)`
//!    - `create_token_batch` handler:
//!      When the instruction object contains `"copy_batch"`, delegate to
//!      `super::w8_inst_tokens_ext::parse_copy_batch(raw, ctx.schema_version)`
//!      before falling through to plain `tokens` batch lowering.
//!
//! 3. Minimal artifact / runtime deltas required to exit fail-closed gating:
//!    - `create_token_then_counters` (18 corpus occ / 18 CL cards; wave7: 18 total,
//!      17 `blocked_native`, 11 `card_issue`, 12 opcode findings):
//!      Add `Operation::CreateTokenThenCounters { token, amount, controller, source, cleanup }`
//!      and permit `TokenDefinition` registration from the nested `create_token` payload.
//!    - `create_role_token` (27 corpus occ / 26 CL cards; wave7: 19 total,
//!      18 `blocked_native`, 4 `card_issue`, 14 opcode findings):
//!      Extend `TokenDefinition` to admit `Enchantment — Aura Role` subtypes and
//!      CR 303.4j Role uniqueness SBA, plus `Operation::CreateRoleToken { role, target }`.
//!    - `incubate` (22 corpus occ / 22 CL cards; wave7: 22 total,
//!      20 `blocked_native`, 19 `card_issue`, 21 opcode findings):
//!      Add double-faced Incubator `TokenDefinition` (0/0 Phyrexian back face) and
//!      `Operation::Incubate { amount, repetitions }`.
//!    - `earthbend_land` (32 corpus occ / 28 CL cards; wave7: 26 total,
//!      25 `blocked_native`, 21 `card_issue`, 25 opcode findings):
//!      Add `Operation::Earthbend { target, amount }` implementing CR 701.66
//!      (0/0 land animation + haste + `+1/+1` counters + delayed return-tapped trigger).
//!    - `copy_batch` inside `create_token_batch` (15 corpus occ / 14 uniq cards / 13 CL;
//!      wave7: 12 total, 11 CL, 11 `blocked_native`, 10 `card_issue`):
//!      Add `Operation::CreateTokenBatchCopy { selector, predicate }` across all
//!      13 closed `(kind, schema_version)` variants.
//!
//! Zero card-name dispatch, zero silent fallbacks, zero no-ops, zero edits to existing files.

use serde::{Deserialize, Serialize};
use serde_json::Value;

use super::context::{
    LoweringError, LoweringResult, exact_i32, exact_nonempty_str, exact_str, exact_str_list,
    exact_u16, exact_u32, has_exact_keys, require_version_one,
};
use super::quantities::lower_amount;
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

const INVESTIGATE_SEQUENTIAL_KEYS: &[&str] = &["controller", "count", "op", "schema_version"];
const OPPONENTS_LARGER_HANDS_KEYS: &[&str] = &["kind", "schema_version"];

const COPY_BATCH_OUTER_KEYS: &[&str] = &["controller", "copy_batch", "op"];
const COPY_BATCH_INNER_KEYS: &[&str] = &["kind", "schema_version"];
const COPY_BATCH_PREDICATE_KEYS: &[&str] = &["kind", "predicate", "schema_version"];

const SCALAR_AMOUNT_KEYS: &[&str] = &[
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
const CAST_X_AMOUNT_KEYS: &[&str] = &["coefficient", "kind", "schema_version"];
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
const CHOSEN_CREATURE_TYPE_PREDICATE: &str = "source_chosen_creature_type";
const WICKED_TRIGGER_EVENT: &str = "permanent.graveyard.self";

fn require_v6(schema_version: u16, op: &str) -> LoweringResult<()> {
    if schema_version < 6 {
        return Err(LoweringError::native(format!(
            "{op} requires schema-v6 (got v{schema_version})"
        )));
    }
    Ok(())
}

fn require_exact_str(value: &Value, expected: &str, label: &str) -> LoweringResult<()> {
    let actual = exact_str(value, label)?;
    if actual != expected {
        return Err(LoweringError::native(format!(
            "{label} must be {expected:?}, got {actual:?}"
        )));
    }
    Ok(())
}

fn optional_nonempty_str(value: &Value, label: &str) -> LoweringResult<Option<String>> {
    if value.is_null() {
        return Ok(None);
    }
    Ok(Some(exact_nonempty_str(value, label)?.to_string()))
}

fn parse_positive_i32_field(value: &Value, label: &str) -> LoweringResult<u32> {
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

fn validate_public_query_object(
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

// ============================================================================
// Unified spec & disposition types
// ============================================================================

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "op", rename_all = "snake_case")]
pub enum TokensExtSpec {
    CreateTokenThenCounters(TokenThenCountersSpec),
    CreateRoleToken(RoleTokenSpec),
    Incubate(IncubateSpec),
    EarthbendLand(EarthbendLandSpec),
    CopyBatch(CopyBatchSpec),
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum TokensExtDisposition {
    NeedsCreateTokenThenCountersOp,
    NeedsCreateRoleTokenOpAndSba,
    NeedsIncubateOpAndDfcToken,
    NeedsEarthbendOp,
    NeedsCreateTokenBatchCopyOp,
}

impl TokensExtSpec {
    pub const fn disposition(&self) -> TokensExtDisposition {
        match self {
            Self::CreateTokenThenCounters(_) => {
                TokensExtDisposition::NeedsCreateTokenThenCountersOp
            }
            Self::CreateRoleToken(_) => TokensExtDisposition::NeedsCreateRoleTokenOpAndSba,
            Self::Incubate(_) => TokensExtDisposition::NeedsIncubateOpAndDfcToken,
            Self::EarthbendLand(_) => TokensExtDisposition::NeedsEarthbendOp,
            Self::CopyBatch(_) => TokensExtDisposition::NeedsCreateTokenBatchCopyOp,
        }
    }
}

/// Shared strict representation for `public_query_effect_amount` nodes.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct PublicQueryAmountSpec {
    pub schema_version: u16,
    pub coefficient: u32,
    pub binding_id: Option<String>,
    pub quantity_schema_version: u16,
    #[serde(skip)]
    pub lowered_expr: Option<AmountExpr>,
}

// ============================================================================
// 1. `create_token_then_counters` (18 corpus occ / 18 CL; wave7: 11 card_issue)
// ============================================================================

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum TokenCounterScalarOrigin {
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
pub enum TokenCounterAmountSpec {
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
pub struct NestedTokenSpec {
    pub name: String,
    pub quantity: u32,
    pub type_line: String,
    pub colors: Vec<String>,
    pub power: String,
    pub toughness: String,
    pub literal_token_name_version: u16,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct TokenThenCountersSpec {
    /// Observed corpus versions: `1` (16), `2` (Animal Friend), `3` (Gimbal, Gremlin Prodigy).
    pub schema_version: u16,
    pub controller: String,
    pub source: String,
    pub token_mechanics: Vec<String>,
    pub amount: TokenCounterAmountSpec,
    pub token: NestedTokenSpec,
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

pub fn parse_create_token_then_counters(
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

pub fn validate_create_token_then_counters(spec: &TokenThenCountersSpec) -> LoweringResult<()> {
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
pub enum RoleKind {
    Cursed,
    Monster,
    Royal,
    Sorcerer,
    Virtuous,
    Wicked,
    YoungHero,
}

impl RoleKind {
    pub fn parse(raw: &str) -> Option<Self> {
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

    pub const fn as_str(self) -> &'static str {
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
    pub const fn requires_graveyard_trigger(self) -> bool {
        matches!(self, Self::Wicked)
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum RoleAuraTargetRef {
    Target0,
    TargetGroupClause1_0,
    SourceZoneObject,
}

impl RoleAuraTargetRef {
    pub fn parse(raw: &str) -> Option<Self> {
        match raw {
            "$target.0" => Some(Self::Target0),
            "$target_group.clause_1.0" => Some(Self::TargetGroupClause1_0),
            "$source.zone_object" => Some(Self::SourceZoneObject),
            _ => None,
        }
    }
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct RoleGrantedTriggeredSpec {
    pub ability_id: String,
    pub event: String,
    pub label: String,
    pub semantic_key: String,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct RoleTokenSpec {
    pub role: RoleKind,
    pub controller: String,
    pub aura_target_ref: RoleAuraTargetRef,
    pub quantity: u32,
    pub static_semantic_key: String,
    pub granted_triggered: Option<RoleGrantedTriggeredSpec>,
}

pub fn parse_create_role_token(raw: &Value, schema_version: u16) -> LoweringResult<RoleTokenSpec> {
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

pub fn validate_create_role_token(spec: &RoleTokenSpec) -> LoweringResult<()> {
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
pub enum IncubateScalarOrigin {
    SourceCharacteristicPower,
    CommittedCastSpellManaValue,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case")]
pub enum IncubateAmountSpec {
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
pub struct IncubateSpec {
    pub schema_version: u16,
    pub controller: String,
    pub source: String,
    pub repetitions: u32,
    pub amount: IncubateAmountSpec,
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

pub fn parse_incubate(raw: &Value, schema_version: u16) -> LoweringResult<IncubateSpec> {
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

pub fn validate_incubate(spec: &IncubateSpec) -> LoweringResult<()> {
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
pub enum EarthbendTargetRef {
    Target0,
    TargetGroup0,
    TargetGroup1,
}

impl EarthbendTargetRef {
    pub fn parse(raw: &str) -> Option<Self> {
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
pub enum EarthbendAmountSpec {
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
pub struct EarthbendLandSpec {
    pub target: EarthbendTargetRef,
    pub amount: EarthbendAmountSpec,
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

pub fn parse_earthbend_land(raw: &Value, schema_version: u16) -> LoweringResult<EarthbendLandSpec> {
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

pub fn validate_earthbend_land(spec: &EarthbendLandSpec) -> LoweringResult<()> {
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
// 5. `copy_batch` (15 corpus occ / 13 CL; wave7: 11 CL / 10 card_issue)
// ============================================================================

#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum CopyBatchKind {
    ControllerTokens,
    TargetPlayerCreatures,
    ControllerNontokenCreatures,
    ControllerArtifactCreatures,
    AnnouncedOpponentCreatures,
    AnnouncedHastyCopies,
    ControllerEnteredChosenTokens,
    ControllerEnteredTokens,
    ControllerCreatureTokens,
    OpposingEnteredTokensTapped,
    AnnouncedPermanentMulticopies,
    BoundedOpposingCopies,
    OpposingPermanentPair,
}

impl CopyBatchKind {
    pub fn parse_with_version(kind: &str, schema_version: u16) -> Option<Self> {
        match (kind, schema_version) {
            ("controller_tokens", 1) => Some(Self::ControllerTokens),
            ("target_player_creatures", 1) => Some(Self::TargetPlayerCreatures),
            ("controller_nontoken_creatures", 1) => Some(Self::ControllerNontokenCreatures),
            ("controller_artifact_creatures", 1) => Some(Self::ControllerArtifactCreatures),
            ("announced_opponent_creatures", 2) => Some(Self::AnnouncedOpponentCreatures),
            ("announced_hasty_copies", 3) => Some(Self::AnnouncedHastyCopies),
            ("controller_entered_chosen_tokens", 4) => Some(Self::ControllerEnteredChosenTokens),
            ("controller_entered_tokens", 5) => Some(Self::ControllerEnteredTokens),
            ("controller_creature_tokens", 6) => Some(Self::ControllerCreatureTokens),
            ("opposing_entered_tokens_tapped", 7) => Some(Self::OpposingEnteredTokensTapped),
            ("announced_permanent_multicopies", 8) => Some(Self::AnnouncedPermanentMulticopies),
            ("bounded_opposing_copies", 9) => Some(Self::BoundedOpposingCopies),
            ("opposing_permanent_pair", 10) => Some(Self::OpposingPermanentPair),
            _ => None,
        }
    }

    pub const fn expected_schema_version(self) -> u16 {
        match self {
            Self::ControllerTokens
            | Self::TargetPlayerCreatures
            | Self::ControllerNontokenCreatures
            | Self::ControllerArtifactCreatures => 1,
            Self::AnnouncedOpponentCreatures => 2,
            Self::AnnouncedHastyCopies => 3,
            Self::ControllerEnteredChosenTokens => 4,
            Self::ControllerEnteredTokens => 5,
            Self::ControllerCreatureTokens => 6,
            Self::OpposingEnteredTokensTapped => 7,
            Self::AnnouncedPermanentMulticopies => 8,
            Self::BoundedOpposingCopies => 9,
            Self::OpposingPermanentPair => 10,
        }
    }

    pub const fn requires_chosen_creature_type_predicate(self) -> bool {
        matches!(self, Self::ControllerEnteredChosenTokens)
    }
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct CopyBatchSpec {
    pub controller: String,
    pub kind: CopyBatchKind,
    pub schema_version: u16,
    pub predicate: Option<String>,
}

pub fn parse_copy_batch(raw: &Value, schema_version: u16) -> LoweringResult<CopyBatchSpec> {
    require_v6(schema_version, "create_token_batch.copy_batch")?;
    let outer = has_exact_keys(raw, COPY_BATCH_OUTER_KEYS, "create_token_batch.copy_batch")?;
    require_exact_str(&outer["op"], "create_token_batch", "copy_batch.op")?;
    require_exact_str(&outer["controller"], "$controller", "copy_batch.controller")?;
    let inner_val = &outer["copy_batch"];
    let inner_map = inner_val.as_object().ok_or_else(|| {
        LoweringError::native("create_token_batch.copy_batch must be a JSON object")
    })?;
    let expected = if inner_map.contains_key("predicate") {
        COPY_BATCH_PREDICATE_KEYS
    } else {
        COPY_BATCH_INNER_KEYS
    };
    let inner = has_exact_keys(inner_val, expected, "create_token_batch.copy_batch")?;
    let kind_raw = exact_str(&inner["kind"], "copy_batch.kind")?;
    let sv = exact_u16(&inner["schema_version"], "copy_batch.schema_version")?;
    let kind = CopyBatchKind::parse_with_version(kind_raw, sv).ok_or_else(|| {
        LoweringError::native(format!(
            "unsupported copy_batch variant ({kind_raw}, schema_version={sv})"
        ))
    })?;
    let predicate = match inner.get("predicate") {
        Some(v) => Some(exact_nonempty_str(v, "copy_batch.predicate")?.to_string()),
        None => None,
    };
    let spec = CopyBatchSpec {
        controller: "$controller".to_string(),
        kind,
        schema_version: sv,
        predicate,
    };
    validate_copy_batch(&spec)?;
    Ok(spec)
}

pub fn validate_copy_batch(spec: &CopyBatchSpec) -> LoweringResult<()> {
    if spec.schema_version != spec.kind.expected_schema_version() {
        return Err(LoweringError::native(format!(
            "copy_batch {:?} requires schema_version {}, got {}",
            spec.kind,
            spec.kind.expected_schema_version(),
            spec.schema_version
        )));
    }
    if spec.kind.requires_chosen_creature_type_predicate() {
        if spec.predicate.as_deref() != Some(CHOSEN_CREATURE_TYPE_PREDICATE) {
            return Err(LoweringError::native(
                "controller_entered_chosen_tokens requires predicate `source_chosen_creature_type`",
            ));
        }
    } else if spec.predicate.is_some() {
        return Err(LoweringError::native(format!(
            "copy_batch {:?} does not accept `predicate`",
            spec.kind
        )));
    }
    Ok(())
}

// ============================================================================
// 6. `encore_tokens` (27 corpus occ / 26 distinct cards; CR 702.141a)
//    Note: kept standalone from `TokensExtSpec` to avoid breaking exhaustive
//    matches in `w7_inst_tokens_transform.rs`.
// ============================================================================

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct EncoreTokensSpec {
    pub copy_snapshot: String,
    pub copy_source_logical_object_id: String,
    pub source_zone: String,
}

pub fn parse_encore_tokens(raw: &Value, schema_version: u16) -> LoweringResult<EncoreTokensSpec> {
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

pub fn validate_encore_tokens(spec: &EncoreTokensSpec) -> LoweringResult<()> {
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
// 7. `investigate_sequential` (15 corpus occ / 14 distinct cards; CR 701.35)
//    Note: kept standalone from `TokensExtSpec` to avoid breaking exhaustive
//    matches in `w7_inst_tokens_transform.rs`.
// ============================================================================

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case")]
pub enum InvestigateCountSpec {
    Fixed {
        value: u32,
    },
    CommittedEventAmount {
        coefficient: u32,
        binding_id: Option<String>,
        schema_version: u16,
    },
    CastX {
        coefficient: u32,
        schema_version: u16,
    },
    PublicQuery(PublicQueryAmountSpec),
    OpponentsWithLargerHands {
        schema_version: u16,
    },
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct InvestigateSequentialSpec {
    pub schema_version: u16,
    pub controller: String,
    pub count: InvestigateCountSpec,
}

fn parse_investigate_count(
    raw: &Value,
    schema_version: u16,
) -> LoweringResult<InvestigateCountSpec> {
    if raw.is_i64() || raw.is_u64() {
        return Ok(InvestigateCountSpec::Fixed {
            value: parse_positive_i32_field(raw, "investigate_sequential.count")?,
        });
    }
    let map = raw.as_object().ok_or_else(|| {
        LoweringError::native(
            "investigate_sequential.count must be a positive integer or count object",
        )
    })?;
    let kind = exact_str(
        map.get("kind").ok_or_else(|| {
            LoweringError::native("investigate_sequential.count missing `kind`")
        })?,
        "investigate_sequential.count.kind",
    )?;
    match kind {
        "scalar_effect_amount" => {
            let obj = has_exact_keys(raw, SCALAR_AMOUNT_KEYS, "investigate_sequential.count")?;
            require_version_one(
                &obj["schema_version"],
                "investigate_sequential.count.schema_version",
            )?;
            require_exact_str(
                &obj["origin"],
                "committed_event_amount",
                "investigate_sequential.count.origin",
            )?;
            if !obj["characteristic"].is_null() || !obj["history_fact"].is_null() {
                return Err(LoweringError::native(
                    "investigate_sequential scalar_effect_amount requires null `characteristic` and `history_fact`",
                ));
            }
            let coefficient = parse_positive_i32_field(
                &obj["coefficient"],
                "investigate_sequential.count.coefficient",
            )?;
            let binding_id = optional_nonempty_str(
                &obj["binding_id"],
                "investigate_sequential.count.binding_id",
            )?;
            Ok(InvestigateCountSpec::CommittedEventAmount {
                coefficient,
                binding_id,
                schema_version: 1,
            })
        }
        "cast_x_effect_amount" => {
            let obj = has_exact_keys(raw, CAST_X_AMOUNT_KEYS, "investigate_sequential.count")?;
            require_version_one(
                &obj["schema_version"],
                "investigate_sequential.count.schema_version",
            )?;
            let coefficient = parse_positive_i32_field(
                &obj["coefficient"],
                "investigate_sequential.count.coefficient",
            )?;
            Ok(InvestigateCountSpec::CastX {
                coefficient,
                schema_version: 1,
            })
        }
        "public_query_effect_amount" => Ok(InvestigateCountSpec::PublicQuery(
            validate_public_query_object(raw, schema_version, "investigate_sequential.count")?,
        )),
        "opponents_with_larger_hands" => {
            let obj = has_exact_keys(
                raw,
                OPPONENTS_LARGER_HANDS_KEYS,
                "investigate_sequential.count",
            )?;
            require_version_one(
                &obj["schema_version"],
                "investigate_sequential.count.schema_version",
            )?;
            Ok(InvestigateCountSpec::OpponentsWithLargerHands { schema_version: 1 })
        }
        other => Err(LoweringError::native(format!(
            "unsupported investigate_sequential.count kind `{other}`"
        ))),
    }
}

pub fn parse_investigate_sequential(
    raw: &Value,
    schema_version: u16,
) -> LoweringResult<InvestigateSequentialSpec> {
    require_v6(schema_version, "investigate_sequential")?;
    let obj = has_exact_keys(raw, INVESTIGATE_SEQUENTIAL_KEYS, "investigate_sequential")?;
    require_exact_str(
        &obj["op"],
        "investigate_sequential",
        "investigate_sequential.op",
    )?;
    require_version_one(
        &obj["schema_version"],
        "investigate_sequential.schema_version",
    )?;
    require_exact_str(
        &obj["controller"],
        "$controller",
        "investigate_sequential.controller",
    )?;
    let count = parse_investigate_count(&obj["count"], schema_version)?;
    let spec = InvestigateSequentialSpec {
        schema_version: 1,
        controller: "$controller".to_string(),
        count,
    };
    validate_investigate_sequential(&spec)?;
    Ok(spec)
}

pub fn validate_investigate_sequential(spec: &InvestigateSequentialSpec) -> LoweringResult<()> {
    if spec.schema_version != 1 {
        return Err(LoweringError::native(
            "investigate_sequential requires schema_version 1",
        ));
    }
    if spec.controller != "$controller" {
        return Err(LoweringError::native(
            "investigate_sequential requires controller=$controller",
        ));
    }
    match &spec.count {
        InvestigateCountSpec::Fixed { value } if *value == 0 => Err(LoweringError::native(
            "investigate_sequential fixed count must be >= 1",
        )),
        InvestigateCountSpec::CommittedEventAmount { coefficient, .. }
        | InvestigateCountSpec::CastX { coefficient, .. }
            if *coefficient == 0 =>
        {
            Err(LoweringError::native(
                "investigate_sequential coefficient must be >= 1",
            ))
        }
        _ => Ok(()),
    }
}

// ============================================================================
// Unified dispatcher
// ============================================================================

pub fn parse_tokens_ext_op(raw: &Value, schema_version: u16) -> LoweringResult<TokensExtSpec> {
    let map = raw
        .as_object()
        .ok_or_else(|| LoweringError::native("tokens_ext instruction must be a JSON object"))?;
    let op = exact_str(
        map.get("op")
            .ok_or_else(|| LoweringError::native("tokens_ext instruction missing `op`"))?,
        "tokens_ext.op",
    )?;
    match op {
        "create_token_then_counters" => Ok(TokensExtSpec::CreateTokenThenCounters(
            parse_create_token_then_counters(raw, schema_version)?,
        )),
        "create_role_token" => Ok(TokensExtSpec::CreateRoleToken(parse_create_role_token(
            raw,
            schema_version,
        )?)),
        "incubate" => Ok(TokensExtSpec::Incubate(parse_incubate(
            raw,
            schema_version,
        )?)),
        "earthbend_land" => Ok(TokensExtSpec::EarthbendLand(parse_earthbend_land(
            raw,
            schema_version,
        )?)),
        "create_token_batch" if map.contains_key("copy_batch") => Ok(TokensExtSpec::CopyBatch(
            parse_copy_batch(raw, schema_version)?,
        )),
        other => Err(LoweringError::native(format!(
            "unsupported tokens_ext opcode `{other}`"
        ))),
    }
}

pub fn validate_tokens_ext_spec(spec: &TokensExtSpec) -> LoweringResult<()> {
    match spec {
        TokensExtSpec::CreateTokenThenCounters(inner) => validate_create_token_then_counters(inner),
        TokensExtSpec::CreateRoleToken(inner) => validate_create_role_token(inner),
        TokensExtSpec::Incubate(inner) => validate_incubate(inner),
        TokensExtSpec::EarthbendLand(inner) => validate_earthbend_land(inner),
        TokensExtSpec::CopyBatch(inner) => validate_copy_batch(inner),
    }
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
    fn create_token_then_counters_parses_fixed_and_dynamic_and_rejects_extra_keys() {
        let fixed = json!({
            "op": "create_token_then_counters",
            "schema_version": 1,
            "controller": "$controller",
            "source": "$source",
            "token_mechanics": ["cr-111-tokens"],
            "amount": 3,
            "token": {
                "op": "create_token",
                "controller": "$controller",
                "name": "Fractal Token",
                "quantity": 1,
                "characteristics": {
                    "type_line": "Token Creature — Fractal",
                    "colors": ["U", "G"],
                    "power": "0",
                    "toughness": "0",
                    "literal_token_name_version": 1
                }
            }
        });
        let parsed = parse_tokens_ext_op(&fixed, 6).unwrap();
        assert_eq!(
            parsed.disposition(),
            TokensExtDisposition::NeedsCreateTokenThenCountersOp
        );

        let mut extra = fixed.clone();
        extra
            .as_object_mut()
            .unwrap()
            .insert("extra".into(), json!(true));
        assert!(parse_create_token_then_counters(&extra, 6).is_err());

        let mut dynamic = fixed;
        dynamic["amount"] = json!({
            "kind": "scalar_effect_amount",
            "origin": "source_characteristic",
            "schema_version": 2,
            "coefficient": 1,
            "binding_id": "front:front:n2:scalar:x:abc",
            "characteristic": null,
            "counter_name": "growth",
            "history_fact": null
        });
        let dyn_spec = parse_create_token_then_counters(&dynamic, 6).unwrap();
        assert!(matches!(
            dyn_spec.amount,
            TokenCounterAmountSpec::Scalar {
                origin: TokenCounterScalarOrigin::SourceCharacteristicCounter,
                ..
            }
        ));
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
    fn copy_batch_enforces_exact_kind_version_matrix_and_predicate() {
        let valid_chosen = json!({
            "op": "create_token_batch",
            "controller": "$controller",
            "copy_batch": {
                "kind": "controller_entered_chosen_tokens",
                "schema_version": 4,
                "predicate": "source_chosen_creature_type"
            }
        });
        let spec = parse_copy_batch(&valid_chosen, 6).unwrap();
        assert_eq!(spec.kind, CopyBatchKind::ControllerEnteredChosenTokens);

        let wrong_version = json!({
            "op": "create_token_batch",
            "controller": "$controller",
            "copy_batch": {
                "kind": "controller_tokens",
                "schema_version": 2
            }
        });
        assert!(parse_copy_batch(&wrong_version, 6).is_err());

        let unexpected_predicate = json!({
            "op": "create_token_batch",
            "controller": "$controller",
            "copy_batch": {
                "kind": "bounded_opposing_copies",
                "schema_version": 9,
                "predicate": "source_chosen_creature_type"
            }
        });
        assert!(parse_copy_batch(&unexpected_predicate, 6).is_err());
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

    #[test]
    fn investigate_sequential_parses_all_corpus_count_shapes_and_gates_v6() {
        let fixed = json!({
            "op": "investigate_sequential",
            "controller": "$controller",
            "count": 2,
            "schema_version": 1
        });
        assert!(parse_investigate_sequential(&fixed, 5).is_err());
        assert_eq!(
            parse_investigate_sequential(&fixed, 6).unwrap().count,
            InvestigateCountSpec::Fixed { value: 2 }
        );

        let committed = json!({
            "op": "investigate_sequential",
            "controller": "$controller",
            "schema_version": 1,
            "count": {
                "kind": "scalar_effect_amount",
                "origin": "committed_event_amount",
                "binding_id": null,
                "characteristic": null,
                "coefficient": 1,
                "history_fact": null,
                "schema_version": 1
            }
        });
        assert!(matches!(
            parse_investigate_sequential(&committed, 6).unwrap().count,
            InvestigateCountSpec::CommittedEventAmount { coefficient: 1, .. }
        ));

        let cast_x = json!({
            "op": "investigate_sequential",
            "controller": "$controller",
            "schema_version": 1,
            "count": {
                "kind": "cast_x_effect_amount",
                "coefficient": 1,
                "schema_version": 1
            }
        });
        assert!(matches!(
            parse_investigate_sequential(&cast_x, 6).unwrap().count,
            InvestigateCountSpec::CastX { coefficient: 1, .. }
        ));

        let larger_hands = json!({
            "op": "investigate_sequential",
            "controller": "$controller",
            "schema_version": 1,
            "count": {
                "kind": "opponents_with_larger_hands",
                "schema_version": 1
            }
        });
        assert!(matches!(
            parse_investigate_sequential(&larger_hands, 6)
                .unwrap()
                .count,
            InvestigateCountSpec::OpponentsWithLargerHands { schema_version: 1 }
        ));

        let public_query = json!({
            "op": "investigate_sequential",
            "controller": "$controller",
            "schema_version": 1,
            "count": {
                "kind": "public_query_effect_amount",
                "binding_id": "front:front:n2:x:c6cda680468a3a5a3d9efdcd",
                "coefficient": 1,
                "schema_version": 2,
                "quantity": {
                    "counter_name": null,
                    "exclude_attached_object": false,
                    "exclude_source": false,
                    "mana_colors": [],
                    "multiplier": 1,
                    "offset": 0,
                    "query": null,
                    "reduction": "object_count",
                    "schema_version": 2,
                    "scope": "controller_opponent_count"
                }
            }
        });
        assert!(matches!(
            parse_investigate_sequential(&public_query, 6)
                .unwrap()
                .count,
            InvestigateCountSpec::PublicQuery(_)
        ));

        let mut zero_fixed = fixed;
        zero_fixed["count"] = json!(0);
        assert!(parse_investigate_sequential(&zero_fixed, 6).is_err());
    }
}
