//! Standalone V6 lowering helpers and closed gap validators for wave-9
//! token-batch and token-creation opcodes.
//!
//! Mined against `np_project_v6_wave6/results.jsonl` (36,929 cards; 10,683 lowered,
//! 17,010 `blocked_native`, 9,236 `blocked_upstream`) and `corpus_enriched_jsonl` (77 blocks):
//!
//! | Opcode / Field | Corpus Cards (w6 blocked_native) | Lowerable Now | Blocker / Minimal Artifact Addition |
//! |---|---|---|---|
//! | `create_token_batch` | 32 hits (30 w6 `blocked_native`) | **16** (plain `tokens` batches) | `Operation::Sequence` + `token:v4:<sha256>` nested `InstructionPath`. Remaining: `source_entry_x_amount` (2 token entries: *Farmer Cotton*), `depleted_pilot_counter_amount` + `crew_power_bonus` (1: *Reckoner Bankbuster*), `copy_batch` (15 hits: needs `Operation::CreateTokenBatchCopy`). |
//! | `create_token_then_counters` | 18 (17) | 0 | `Operation::CreateTokenThenCounters { token, amount }` exists in AST (`instruction.rs:2345`), but `effects/admission/result_operands.rs:808` still rejects it (`invalid_artifact`). |
//! | `create_role_token` | 26 (25) | 0 | `TokenDefinition` rejects Enchantment—Aura Role subtypes and lacks `AuraEnchant`, Role uniqueness SBA (CR 303.4j), and `attach_target` on `CreateToken`. |
//! | `incubate` | 22 (20) | **All schema-v6 positive `amount` / `repetitions`** | Lowers directly to `Operation::Incubate { amount, repetitions }` (admitted in `effects/admission/result_operands.rs:792`, executed in `effects.rs:4655`). |
//! | `earthbend_land` | 28 (27) | 0 | CR 701.66 combines continuous 0/0 land animation + haste + `+1/+1` counters + delayed return-tapped trigger. Needs `Operation::Earthbend { target, amount }`. |
//! | `populate` | 27 hits / 25 cards (24 plain + 3 extended) | **24 plain** (`Operation::Populate`) | Plain `{"op":"populate"}` lowers directly to `Operation::Populate` (also registered in `instructions.rs:307`). Remaining 3: *Full Flowering* (`schema_version: 2` + `count`), *Ghired, Conclave Exile* (`attacking: true`), *Determined Iteration* (`schema_version: 3` token-only-once). |
//! | `create_distributed_tokens` | 18 hits (4 lowered, 1 blocked_upstream, 3 lowered via `Sequence`) | **`each_player`, `each_opponent`, & `controller_and_target_opponent`** | `effects/admission.rs` & `effects/batch.rs` accept `AllPlayers`, `Opponents`, and `Sequence` of `[Controller, AnnouncedTarget { slot: 0 }]`. Remaining `create_distributed_tokens` gaps (1 each): `linked_exile_owner_token_version` (*Skyclave Apparition* `d90af00a-d322-4265-9954-7b1e80702e18`), `creator_query` (*Fade from History*), `each_player_except_target` (*Death by Dragons*). |
//! | `choose_myriad_token_destinations` | 28 cards / 29 corpus nodes (21 fully lowered; 5 `blocked_native` & 2 `blocked_upstream` on other abilities) | **28/28 findings lowered** (live `OPCODE_TABLE` uses `w8_s01_keywords::lower_choose_myriad_token_destinations`) | Uniform shape `["copy_of", "copy_snapshot", "defending_player", "op", "player"]`. Lowers directly to `Operation::ChooseMyriadTokenDestinations`. |
//! | `create_token_copy` | 0 literal (2 `create_token` + `copy_of`, both lowered) | **All simple `$target.0`** | Lowers directly to `Operation::CreateTokenCopy`. |
//! | `copy_spec` (incl. *Mishra, Eminent One*, *Feldon*, *Scute Swarm*) | 222 hits | **`target`, `source`, `graveyard_target`, `event_object`, & `source_attachment` + `TokenCopyException` + `temporary_keywords`** | `Operation::CreateTokenCopy` carries `CopySpecOrigin::{Target, GraveyardTarget, Source, EventObject, SourceAttachment}`, `TokenCopyException`, `temporary_keywords`, and `TokenKeywordDuration`. Remaining: `creation_origin: "embalm"` (15), `remove_mana_cost: true` (26 total incl. 15 embalm — not yet read in `effects/`), `add_ability_fragments` (5), `event_spell` (1), `cast_target` (1), `add_supertypes` (1), `post_entry_grant` (1), top-level modifiers (7). |
//!
//! Every public handler matches the `OPCODE_TABLE` signature in
//! `super::instructions`:
//! ```ignore
//! fn(
//!     &LoweringContext<'_>,
//!     &Map<String, Value>,
//!     &[TargetRequirement],
//!     &mut Vec<TokenDefinition>,
//! ) -> LoweringResult<Operation>
//! ```

use std::collections::BTreeSet;
use std::fmt::Write as _;

use ring::digest::{SHA256, digest};
use serde::Serialize;
use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{
    AttackDestinationScope, AttackingTokenSource, CopySpecOrigin, Operation, RecipientRef,
    TokenCleanup, TokenCopyException, TokenKeywordDuration,
};
use _np_rules_native::game::artifacts::instruction_path::{InstructionBranch, InstructionPath};
use _np_rules_native::game::artifacts::quantity::AmountExpr;
use _np_rules_native::game::artifacts::{CardType, Keyword, ManaColor, TokenDefinition};

use super::context::{
    LoweringContext, LoweringError, LoweringResult, allow_keys, card_type_from_name, exact_bool,
    exact_i32, exact_nonempty_str, exact_str, exact_str_list, exact_u16, is_version_one,
    keyword_from_name, mana_color_from_symbol, require_keys,
    err,
    str_field,
    as_u16,
};
use super::quantities::lower_amount;
use super::tokens::{
    extract_token_creation_options, is_token_copy_effect, lower_fixed_token,
    parse_token_cleanup, register_token, validate_token_copy_effect,
};

// ============================================================================
// Constants (exact corpus-mined vocabularies)
// ============================================================================

const COPY_BATCH_KINDS: &[(&str, u16)] = &[
    ("controller_tokens", 1),
    ("target_player_creatures", 1),
    ("controller_nontoken_creatures", 1),
    ("controller_artifact_creatures", 1),
    ("announced_opponent_creatures", 2),
    ("announced_hasty_copies", 3),
    ("controller_entered_chosen_tokens", 4),
    ("controller_entered_tokens", 5),
    ("controller_creature_tokens", 6),
    ("opposing_entered_tokens_tapped", 7),
    ("announced_permanent_multicopies", 8),
    ("bounded_opposing_copies", 9),
    ("opposing_permanent_pair", 10),
];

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

const ROLE_ALLOWED_NAMES: &[&str] = &[
    "Cursed",
    "Monster",
    "Royal",
    "Sorcerer",
    "Virtuous",
    "Wicked",
    "Young Hero",
];

const DISTRIBUTED_SCOPES: &[&str] = &[
    "each_player",
    "each_opponent",
    "controller_and_target_opponent",
    "each_player_except_target",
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
// 1. create_token_batch -> Operation::Sequence { body: [CreateToken*] }
// ============================================================================

/// Lower a closed `create_token_batch` instruction into `Operation::CreateToken` /
/// `Operation::CreateTokenAmount` (single entry) or `Operation::Sequence` (2+ entries).
///
/// Each entry inside a `Sequence` receives its own exact nested `InstructionPath`
/// (`InstructionBranch::Sequence`, `slot = idx`) and `token:v4:<sha256>` ID matching
/// `artifacts::derivative_address::derivative_id` byte-for-byte, satisfying
/// `artifacts::validation` even when two slots share identical characteristics
/// (e.g., *Somberwald Beastmaster*'s two Beast tokens).
///
/// Fails closed on:
/// - `copy_batch` (13 corpus cards — needs `Operation::CreateTokenBatchCopy`).
/// - Extra top-level keys (e.g., `depleted_pilot_counter_amount` on *Reckoner Bankbuster*).
/// - Unrepresented dynamic quantities (e.g., `source_entry_x_amount` on *Farmer Cotton*).
/// - Non-lossless `ability_fragments` (e.g., `crew_power_bonus`).
/// - Non-empty `targets` or `controller != "$controller"`.
pub fn lower_create_token_batch(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if str_field(map, "op") != Some("create_token_batch") {
        return Err(err("create_token_batch received unexpected `op`"));
    }
    if map.contains_key("copy_batch") {
        return Err(validate_copy_batch_and_explain(map));
    }
    for key in map.keys() {
        if !matches!(key.as_str(), "op" | "controller" | "tokens") {
            return Err(err(format!(
                "create_token_batch has unsupported field `{key}` (cannot lower losslessly to Operation::Sequence)"
            )));
        }
    }
    if str_field(map, "controller") != Some("$controller") {
        return Err(err(
            "create_token_batch requires `controller == \"$controller\"`",
        ));
    }
    if !targets.is_empty() {
        return Err(err("controller create_token_batch does not accept targets"));
    }
    let raw_tokens = map
        .get("tokens")
        .and_then(Value::as_array)
        .ok_or_else(|| err("create_token_batch requires a `tokens` array"))?;
    if raw_tokens.is_empty() {
        return Err(err("create_token_batch `tokens` array must be non-empty"));
    }

    let is_sequence = raw_tokens.len() > 1;
    if is_sequence {
        ctx.require_version(4, "create_token_batch Sequence nested token addressing")?;
    }
    let ability = ctx
        .current_ability
        .ok_or_else(|| err("create_token_batch requires an active parent ability"))?;
    let root = ctx
        .current_instruction_index
        .ok_or_else(|| err("create_token_batch requires an active parent instruction index"))?;
    let parent_ability = ability.key.as_str();

    let mut body = Vec::with_capacity(raw_tokens.len());
    let mut staged_tokens = Vec::with_capacity(raw_tokens.len());

    for (slot, raw_entry) in raw_tokens.iter().enumerate() {
        let entry_map = raw_entry.as_object().ok_or_else(|| {
            err(format!(
                "create_token_batch tokens[{slot}] must be an object"
            ))
        })?;
        let mut synth = entry_map.clone();
        match synth.get("op").and_then(Value::as_str) {
            None => {
                synth.insert("op".to_owned(), Value::String("create_token".to_owned()));
            }
            Some("create_token") => {}
            Some(other) => {
                return Err(err(format!(
                    "create_token_batch tokens[{slot}] has unsupported op `{other}`"
                )));
            }
        }
        match synth.get("controller").and_then(Value::as_str) {
            None => {
                synth.insert(
                    "controller".to_owned(),
                    Value::String("$controller".to_owned()),
                );
            }
            Some("$controller") => {}
            Some(other) => {
                return Err(err(format!(
                    "create_token_batch tokens[{slot}] has unsupported controller `{other}`"
                )));
            }
        }

        let (tapped, attacking, cleanup) =
            extract_token_creation_options(&mut synth, ctx.schema_version)?;

        let qty_val = synth.get("quantity").cloned().ok_or_else(|| {
            err(format!(
                "create_token_batch tokens[{slot}] missing `quantity`"
            ))
        })?;

        let (op, token_def) = if qty_val.is_object() {
            ctx.require_version(3, "create_token_batch dynamic token quantity")?;
            let amount = lower_batch_entry_amount(&qty_val, ctx.schema_version)?;
            synth.insert("quantity".to_owned(), Value::from(1));
            let mut def = lower_fixed_token(ctx, &Value::Object(synth))?;
            if is_sequence {
                readdress_sequence_token(&mut def, parent_ability, root, slot, ctx.schema_version)?;
            }
            let id = def.id.clone();
            (
                Operation::CreateTokenAmount {
                    token: id,
                    amount,
                    recipient: None,
                    tapped,
                    attacking,
                    cleanup,
                },
                def,
            )
        } else {
            let count = qty_val
                .as_u64()
                .and_then(|v| (v > 0).then(|| u32::try_from(v).ok()).flatten())
                .ok_or_else(|| {
                    err(format!(
                        "create_token_batch tokens[{slot}] quantity must be a positive u32"
                    ))
                })?;
            let mut def = lower_fixed_token(ctx, &Value::Object(synth))?;
            if is_sequence {
                readdress_sequence_token(&mut def, parent_ability, root, slot, ctx.schema_version)?;
            }
            let id = def.id.clone();
            (
                Operation::CreateToken {
                    token: id,
                    count,
                    recipient: None,
                    tapped,
                    attacking,
                    cleanup,
                },
                def,
            )
        };

        body.push(op);
        staged_tokens.push(token_def);
    }

    // Commit derivatives only after every entry in the batch lowered cleanly.
    for token_def in staged_tokens {
        if derivatives
            .iter()
            .any(|existing| existing.id == token_def.id)
        {
            return Err(err(format!(
                "create_token_batch produced duplicate derivative token id {:?}",
                token_def.id
            )));
        }
        derivatives.push(token_def);
    }

    if body.len() == 1 {
        Ok(body.pop().expect("len checked == 1"))
    } else {
        Ok(Operation::Sequence { body })
    }
}

fn lower_batch_entry_amount(raw: &Value, schema_version: u16) -> LoweringResult<AmountExpr> {
    if raw.get("kind").and_then(Value::as_str) == Some("source_entry_x_amount") {
        return Err(err(
            "create_token_batch `source_entry_x_amount` (e.g., Farmer Cotton) is not yet represented; add AmountExpr::SourceEntryX (captured X paid when source permanent entered) to artifacts::quantity",
        ));
    }
    lower_amount(raw, schema_version)
}

fn validate_copy_batch_and_explain(map: &Map<String, Value>) -> LoweringError {
    let Some(cb) = map.get("copy_batch").and_then(Value::as_object) else {
        return err("create_token_batch `copy_batch` must be an object");
    };
    let kind = cb
        .get("kind")
        .and_then(Value::as_str)
        .unwrap_or("<missing>");
    let ver = cb.get("schema_version").and_then(as_u16);
    if !COPY_BATCH_KINDS
        .iter()
        .any(|(known, expected_ver)| *known == kind && Some(*expected_ver) == ver)
    {
        return err(format!(
            "create_token_batch `copy_batch` has unrecognized kind/schema_version ({kind:?}, {ver:?})"
        ));
    }
    err(format!(
        "create_token_batch `copy_batch` ({kind}, schema_version={}) is not representable on Operation::CreateTokenCopy; add Operation::CreateTokenBatchCopy {{ selector, tapped, cleanup }}",
        ver.unwrap_or(0)
    ))
}

// ============================================================================
// 2. create_token_then_counters (closed validator — fails closed)
// ============================================================================

/// Validate a `create_token_then_counters` instruction and fail closed with the
/// exact minimal artifact addition needed.
///
/// Corpus: 18 cards (17 `blocked_native`, 1 `blocked_upstream`), all with exact
/// keys `["amount", "controller", "op", "schema_version", "source", "token", "token_mechanics"]`.
///
/// Minimal artifact addition:
/// ```ignore
/// Operation::CreateTokenThenCounters {
///     token: CardId,
///     kind: CounterKind, // +1/+1
///     amount: AmountExpr, // allow Fixed(0) for schema_version >= 2 (Animal Friend / Gimbal)
///     tapped: bool,
///     attacking: bool,
///     cleanup: Option<TokenCleanup>,
/// }
/// ```
/// plus `effects/tokens.rs` applying the counters on the newly created token(s)
/// before publishing entry/SBA so 0/0 tokens (*Fractal*, *Hydra*, *Gremlin*, *Alien*) survive.
pub fn lower_create_token_then_counters(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if str_field(map, "op") != Some("create_token_then_counters") {
        return Err(err("create_token_then_counters received unexpected `op`"));
    }
    require_keys(
        &Value::Object(map.clone()),
        &[
            "op",
            "schema_version",
            "source",
            "controller",
            "amount",
            "token",
            "token_mechanics",
        ],
        "create_token_then_counters",
    )?;
    allow_keys(
        &Value::Object(map.clone()),
        &[
            "op",
            "schema_version",
            "source",
            "controller",
            "amount",
            "token",
            "token_mechanics",
        ],
        "create_token_then_counters",
    )?;
    let ver = map
        .get("schema_version")
        .and_then(as_u16)
        .ok_or_else(|| err("create_token_then_counters requires integer `schema_version`"))?;
    if !matches!(ver, 1 | 2 | 3) {
        return Err(err(format!(
            "create_token_then_counters has unsupported schema_version {ver} (corpus uses 1..=3)"
        )));
    }
    if str_field(map, "source") != Some("$source") {
        return Err(err(
            "create_token_then_counters requires `source == \"$source\"`",
        ));
    }
    if str_field(map, "controller") != Some("$controller") {
        return Err(err(
            "create_token_then_counters requires `controller == \"$controller\"`",
        ));
    }
    let mechanics_ok = map
        .get("token_mechanics")
        .and_then(Value::as_array)
        .is_some_and(|arr| arr.len() == 1 && arr[0].as_str() == Some("cr-111-tokens"));
    if !mechanics_ok {
        return Err(err(
            "create_token_then_counters requires `token_mechanics == [\"cr-111-tokens\"]`",
        ));
    }
    let amount = &map["amount"];
    let amount_summary = if let Some(n) = amount.as_u64() {
        format!("fixed({n})")
    } else if let Some(kind) = amount.get("kind").and_then(Value::as_str) {
        kind.to_owned()
    } else {
        return Err(err(
            "create_token_then_counters `amount` must be a non-negative integer or effect-amount object",
        ));
    };
    // Validate the nested token definition if context has an ability & instruction index.
    if ctx.current_ability.is_some() && ctx.current_instruction_index.is_some() {
        let _ = lower_fixed_token(ctx, &map["token"])?;
    }
    Err(err(format!(
        "create_token_then_counters (schema_version={ver}, amount={amount_summary}) is not representable on Operation::AddCounters (no bound-created-token target); add Operation::CreateTokenThenCounters {{ token, kind: CounterKind::PlusOnePlusOne, amount, tapped, attacking, cleanup }}"
    )))
}

// ============================================================================
// 3. create_role_token (closed validator — fails closed)
// ============================================================================

/// Validate a `create_role_token` instruction (CR 111.10 / CR 303.4j) and fail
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
pub fn lower_create_role_token(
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
// ============================================================================

/// Lower an `incubate` instruction (CR 701.51) into
/// `Operation::Incubate { amount, repetitions }` (schema v6+).
///
/// Corpus: 22 cards, all with exact keys
/// `["amount", "controller", "op", "repetitions", "schema_version", "source"]`.
/// `Operation::Incubate` is validated in `artifacts::instruction`, admitted in
/// `effects/admission/result_operands.rs:792`, and executed in `effects.rs:4655`.
pub fn lower_incubate(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    ctx.require_version(6, "incubate")?;
    if str_field(map, "op") != Some("incubate") {
        return Err(err("incubate received unexpected `op`"));
    }
    if !targets.is_empty() {
        return Err(err("incubate does not accept targets"));
    }
    let raw = Value::Object(map.clone());
    require_keys(
        &raw,
        &[
            "op",
            "schema_version",
            "controller",
            "source",
            "amount",
            "repetitions",
        ],
        "incubate",
    )?;
    allow_keys(
        &raw,
        &[
            "op",
            "schema_version",
            "controller",
            "source",
            "amount",
            "repetitions",
        ],
        "incubate",
    )?;
    if !is_version_one(&map["schema_version"]) {
        return Err(err("incubate requires `schema_version == 1`"));
    }
    if str_field(map, "controller") != Some("$controller") {
        return Err(err("incubate requires `controller == \"$controller\"`"));
    }
    if str_field(map, "source") != Some("$source") {
        return Err(err("incubate requires `source == \"$source\"`"));
    }
    let repetitions = map
        .get("repetitions")
        .and_then(Value::as_u64)
        .and_then(|n| (n >= 1).then(|| u32::try_from(n).ok()).flatten())
        .ok_or_else(|| err("incubate `repetitions` must be a positive u32"))?;
    let amount = lower_copy_quantity(&map["amount"], ctx.schema_version)?;
    Ok(Operation::Incubate {
        amount,
        repetitions,
    })
}

// ============================================================================
// 5. earthbend_land (closed validator — fails closed)
// ============================================================================

/// Validate an `earthbend_land` instruction (CR 701.66) and fail closed with the
/// exact minimal artifact addition needed.
///
/// Corpus: 26 cards / 28 hits (25 `blocked_native`), all with exact keys
/// `["amount", "op", "target"]` (`target`: `"$target.0"` [20],
/// `"$target_group.target_0.0"` [2], `"$target_group.target_1.0"` [2]).
///
/// Minimal artifact addition:
/// `Operation::Earthbend { target: u8, amount: AmountExpr }` plus a continuous
/// 0/0 haste land-creature animation layer and delayed return-to-battlefield-tapped
/// zone-change trigger on die/exile.
pub fn lower_earthbend_land(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if str_field(map, "op") != Some("earthbend_land") {
        return Err(err("earthbend_land received unexpected `op`"));
    }
    let raw = Value::Object(map.clone());
    require_keys(&raw, &["op", "target", "amount"], "earthbend_land")?;
    allow_keys(&raw, &["op", "target", "amount"], "earthbend_land")?;
    let target = exact_str(&map["target"], "earthbend_land.target")?;
    if !matches!(
        target,
        "$target.0" | "$target_group.target_0.0" | "$target_group.target_1.0"
    ) {
        return Err(err(format!(
            "earthbend_land has unsupported target binding {target:?}"
        )));
    }
    let amount_ok = map["amount"].as_u64().is_some_and(|n| n >= 1)
        || map["amount"].get("kind").and_then(Value::as_str).is_some();
    if !amount_ok {
        return Err(err(
            "earthbend_land `amount` must be a positive integer or effect-amount object",
        ));
    }
    Err(err(format!(
        "earthbend_land (target={target}) is not representable on existing Operation::*; add Operation::Earthbend {{ target, amount }} with permanent 0/0 haste animation, +1/+1 counters, and delayed die/exile return-tapped trigger"
    )))
}

// ============================================================================
// 6. populate (closed validator — fails closed)
// ============================================================================

/// Lower a plain `populate` instruction (CR 701.30) into `Operation::Populate`,
/// and fail closed on extended corpus shapes with exact gap diagnostics.
///
/// Corpus: 27 hits / 25 cards (all `blocked_native` in w6):
/// - `["op"]` (24 hits): lowers directly to `Operation::Populate` (matches
///   `lowering/instructions.rs::lower_populate` and `artifacts/instruction.rs`).
/// - `["op", "schema_version", "count"]` (`schema_version == 2`, *Full Flowering*) — fails closed.
/// - `["op", "attacking"]` (*Ghired, Conclave Exile*) — fails closed.
/// - `["op", "schema_version"]` (`schema_version == 3`, *Determined Iteration*) — fails closed.
///
/// Extended shapes require extending `Operation::Populate` with
/// `{ amount: AmountExpr, attacking: bool, token_only_once: bool }`.
pub fn lower_populate(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if str_field(map, "op") != Some("populate") {
        return Err(err("populate received unexpected `op`"));
    }
    ctx.require_version(6, "populate")?;
    if !targets.is_empty() {
        return Err(err("populate does not accept targets"));
    }
    for key in map.keys() {
        if !matches!(
            key.as_str(),
            "op" | "schema_version" | "count" | "attacking"
        ) {
            return Err(err(format!("populate has unsupported field `{key}`")));
        }
    }
    if map.len() == 1 {
        return Ok(Operation::Populate);
    }
    let ver = map.get("schema_version").and_then(as_u16).unwrap_or(1);
    if !matches!(ver, 1 | 2 | 3) {
        return Err(err(format!(
            "populate has unsupported schema_version {ver}"
        )));
    }
    if ver == 2 && !map.contains_key("count") {
        return Err(err("populate schema_version 2 requires `count`"));
    }
    if let Some(att) = map.get("attacking") {
        if att.as_bool() != Some(true) {
            return Err(err(
                "populate `attacking` flag must be boolean `true` when present",
            ));
        }
    }
    let attacking = map.get("attacking").and_then(Value::as_bool) == Some(true);
    Err(err(format!(
        "populate (schema_version={ver}, attacking={attacking}) is not representable on unit Operation::Populate; extend Operation::Populate with {{ amount, attacking, token_only_once }}"
    )))
}

// ============================================================================
// 7. create_distributed_tokens (closed validator — fails closed)
// ============================================================================

/// Lower a `create_distributed_tokens` instruction.
///
/// Corpus (w6): 18 cards / 19 hits (17 `blocked_native`, 1 `blocked_upstream`):
/// - `each_player` (8 hits) & `each_opponent` (4 hits):
///   Lower directly to `Operation::CreateToken` / `Operation::CreateTokenAmount`
///   with `recipient: Some(RecipientRef::AllPlayers | RecipientRef::Opponents)`,
///   which `effects/admission.rs` and `effects/batch.rs` already support.
///   Inner token validation still fails closed on non-CR predefined profiles
///   (*Kibo*'s Banana, *Edge Rover*'s Lander) and `declaration_restriction` (*Koloth*).
/// - `controller_and_target_opponent` (3 hits: *Bloodroot Apothecary*,
///   *Oath of the Grey Host*, *Thran Spider*):
///   Requires schema v6+, `target == "$target.0"`, and exactly 1
///   `TargetRequirement::OpponentPlayer` / `Player` target slot. Lowers to
///   `Operation::Sequence` of `[CreateToken(Controller), CreateToken(AnnouncedTarget { slot: 0 })]`.
///   Inner token validation still fails closed on unsupported predefined profiles
///   (*Thran Spider*'s `tap_colorless_restricted_v1`).
///   Dynamic `quantity` fails closed because `effects/admission.rs` does not
///   admit `Operation::CreateTokenAmount` inside `Operation::Sequence`.
/// - `each_player_except_target` (1 hit: *Death by Dragons*) — fails closed.
/// - `creator_query` (1 hit: *Fade from History*) — fails closed.
/// - `linked_exile_owner_token_version` (1 hit: *Skyclave Apparition*) — fails closed.
pub fn lower_create_distributed_tokens(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if str_field(map, "op") != Some("create_distributed_tokens") {
        return Err(err("create_distributed_tokens received unexpected `op`"));
    }
    if map.contains_key("linked_exile_owner_token_version") {
        return Err(err(
            "create_distributed_tokens `linked_exile_owner_token_version` (e.g., Skyclave Apparition) requires linked-exile mana-value creature token creation for the exiled card's owner",
        ));
    }
    if map.contains_key("creator_query") {
        return Err(err(
            "create_distributed_tokens `creator_query` (e.g., Fade from History) requires per-player destroyed-permanent count mapping",
        ));
    }
    let scope = map
        .get("scope")
        .and_then(Value::as_str)
        .ok_or_else(|| err("create_distributed_tokens requires a string `scope`"))?;
    if !DISTRIBUTED_SCOPES.contains(&scope) {
        return Err(err(format!(
            "create_distributed_tokens has unsupported scope `{scope}`"
        )));
    }
    if str_field(map, "controller") != Some("$controller") {
        return Err(err(
            "create_distributed_tokens requires `controller == \"$controller\"`",
        ));
    }
    let raw_token = map
        .get("token")
        .ok_or_else(|| err("create_distributed_tokens requires `token`"))?;
    let tok_obj = raw_token
        .as_object()
        .ok_or_else(|| err("create_distributed_tokens `token` must be an object"))?;

    let controller_and_target_opponent = scope == "controller_and_target_opponent";
    let recipient = match scope {
        "each_player" => RecipientRef::AllPlayers,
        "each_opponent" => RecipientRef::Opponents,
        "controller_and_target_opponent" => {
            ctx.require_version(
                6,
                "create_distributed_tokens (scope=controller_and_target_opponent)",
            )?;
            RecipientRef::AnnouncedTarget { slot: 0 }
        }
        "each_player_except_target" => {
            return Err(err(
                "create_distributed_tokens (scope=each_player_except_target) requires RecipientRef::AllPlayersExceptTarget { slot: 0 }",
            ));
        }
        _ => unreachable!(),
    };

    for key in map.keys() {
        let allowed = if controller_and_target_opponent {
            matches!(
                key.as_str(),
                "op" | "controller" | "scope" | "target" | "token"
            )
        } else {
            matches!(key.as_str(), "op" | "controller" | "scope" | "token")
        };
        if !allowed {
            return Err(err(format!(
                "create_distributed_tokens has unsupported field `{key}`"
            )));
        }
    }
    if controller_and_target_opponent {
        if str_field(map, "target") != Some("$target.0") {
            return Err(err(
                "create_distributed_tokens (scope=controller_and_target_opponent) requires `target == \"$target.0\"`",
            ));
        }
        if !matches!(
            targets,
            [TargetRequirement::OpponentPlayer | TargetRequirement::Player]
        ) {
            return Err(err(
                "create_distributed_tokens (scope=controller_and_target_opponent) requires exactly one OpponentPlayer or Player target",
            ));
        }
    } else if !targets.is_empty() {
        return Err(err(format!(
            "create_distributed_tokens (scope={scope}) does not accept targets"
        )));
    }

    let mut normalized = tok_obj.clone();
    match normalized.get("op").and_then(Value::as_str) {
        None => {
            normalized.insert("op".to_owned(), Value::String("create_token".to_owned()));
        }
        Some("create_token") => {}
        Some(other) => {
            return Err(err(format!(
                "create_distributed_tokens inner token has unsupported op `{other}`"
            )));
        }
    }
    match normalized.get("controller").and_then(Value::as_str) {
        None => {
            normalized.insert(
                "controller".to_owned(),
                Value::String("$controller".to_owned()),
            );
        }
        Some("$controller") => {}
        Some(other) => {
            return Err(err(format!(
                "create_distributed_tokens inner token has unsupported controller `{other}`"
            )));
        }
    }
    let (tapped, attacking, cleanup) =
        extract_token_creation_options(&mut normalized, ctx.schema_version)?;
    let qty_val = normalized
        .get("quantity")
        .cloned()
        .ok_or_else(|| err("create_distributed_tokens inner token missing `quantity`"))?;

    let (op, token_def) = if qty_val.is_object() {
        if controller_and_target_opponent {
            return Err(err(
                "create_distributed_tokens (scope=controller_and_target_opponent) does not support dynamic token quantity because Sequence does not admit CreateTokenAmount",
            ));
        }
        ctx.require_version(3, "create_distributed_tokens dynamic token quantity")?;
        let amount = lower_amount(&qty_val, ctx.schema_version)?;
        normalized.insert("quantity".to_owned(), Value::from(1));
        let def = lower_fixed_token(ctx, &Value::Object(normalized))?;
        let id = def.id.clone();
        (
            Operation::CreateTokenAmount {
                token: id,
                amount,
                recipient: Some(recipient),
                tapped,
                attacking,
                cleanup,
            },
            def,
        )
    } else {
        let count = qty_val
            .as_u64()
            .and_then(|v| (v > 0).then(|| u32::try_from(v).ok()).flatten())
            .ok_or_else(|| {
                err("create_distributed_tokens inner token quantity must be a positive u32")
            })?;
        let def = lower_fixed_token(ctx, &Value::Object(normalized))?;
        if controller_and_target_opponent {
            ctx.require_version(
                4,
                "create_distributed_tokens (scope=controller_and_target_opponent) Sequence nested token addressing",
            )?;
            let ability = ctx.current_ability.ok_or_else(|| {
                err("create_distributed_tokens requires an active parent ability")
            })?;
            let root = ctx.current_instruction_index.ok_or_else(|| {
                err("create_distributed_tokens requires an active parent instruction index")
            })?;
            let parent_ability = ability.key.as_str();

            let mut def0 = def.clone();
            readdress_sequence_token(&mut def0, parent_ability, root, 0, ctx.schema_version)?;
            let id0 = def0.id.clone();

            let mut def1 = def;
            readdress_sequence_token(&mut def1, parent_ability, root, 1, ctx.schema_version)?;
            let id1 = def1.id.clone();

            if id0 == id1 {
                return Err(err(
                    "create_distributed_tokens produced identical nested derivative token ids",
                ));
            }
            for staged in [def0, def1] {
                if derivatives.iter().any(|existing| existing.id == staged.id) {
                    return Err(err(format!(
                        "create_distributed_tokens produced duplicate derivative token id {:?}",
                        staged.id
                    )));
                }
                derivatives.push(staged);
            }
            return Ok(Operation::Sequence {
                body: vec![
                    Operation::CreateToken {
                        token: id0,
                        count,
                        recipient: Some(RecipientRef::Controller),
                        tapped,
                        attacking,
                        cleanup: cleanup.clone(),
                    },
                    Operation::CreateToken {
                        token: id1,
                        count,
                        recipient: Some(recipient),
                        tapped,
                        attacking,
                        cleanup,
                    },
                ],
            });
        }
        let id = def.id.clone();
        (
            Operation::CreateToken {
                token: id,
                count,
                recipient: Some(recipient),
                tapped,
                attacking,
                cleanup,
            },
            def,
        )
    };

    if derivatives
        .iter()
        .any(|existing| existing.id == token_def.id)
    {
        return Err(err(format!(
            "create_distributed_tokens produced duplicate derivative token id {:?}",
            token_def.id
        )));
    }
    derivatives.push(token_def);
    Ok(op)
}

// ============================================================================
// 8. create_token_copy -> Operation::CreateTokenCopy
// ============================================================================

/// Lower a standalone `create_token_copy` instruction (or `create_token` carrying
/// `copy_of`) into `Operation::CreateTokenCopy`.
///
/// Requires schema v6+, `controller == "$controller"`, `copy_of == "$target.0"`,
/// exactly 1 target, and positive i32 or representable `AmountExpr` quantity.
pub fn lower_create_token_copy(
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
pub fn lower_copy_spec(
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

fn parse_copy_exception_v6(raw: &Value) -> LoweringResult<Option<TokenCopyException>> {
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
pub fn validate_copy_spec_closed(raw: &Value) -> LoweringResult<Option<TokenCleanup>> {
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

#[derive(Serialize)]
struct NestedTokenAddress<'a> {
    kind: &'static str,
    ability: &'a str,
    path: &'a InstructionPath,
}

fn lower_copy_quantity(qty: &Value, schema_version: u16) -> LoweringResult<AmountExpr> {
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

fn sha256_canonical_json(value: &impl Serialize) -> LoweringResult<String> {
    let payload = serde_json::to_value(value)
        .map_err(|e| err(format!("cannot serialize canonical payload: {e}")))?;
    let mut canonical = Vec::new();
    canonical_write(&payload, &mut canonical)
        .map_err(|e| err(format!("cannot canonicalize payload: {e}")))?;
    let hash = digest(&SHA256, &canonical);
    let mut hex = String::with_capacity(64);
    for byte in hash.as_ref() {
        write!(hex, "{byte:02x}").expect("writing to String succeeds");
    }
    Ok(hex)
}

fn compute_definition_sha256(token: &TokenDefinition) -> LoweringResult<String> {
    let mut payload = serde_json::to_value(token)
        .map_err(|e| err(format!("cannot serialize token definition: {e}")))?;
    if let Some(obj) = payload.as_object_mut() {
        obj.remove("definition_sha256");
    }
    let mut canonical = Vec::new();
    canonical_write(&payload, &mut canonical)
        .map_err(|e| err(format!("cannot canonicalize token definition: {e}")))?;
    let hash = digest(&SHA256, &canonical);
    let mut hex = String::with_capacity(64);
    for byte in hash.as_ref() {
        write!(hex, "{byte:02x}").expect("writing to String succeeds");
    }
    Ok(hex)
}

/// Re-address a `TokenDefinition` lowered at `root` to match
/// `artifacts::derivative_address::derivative_id(parent_ability, &[Sequence, slot])`
/// byte-for-byte, updating any ability id prefixes and recomputing `definition_sha256`.
fn readdress_sequence_token(
    token_def: &mut TokenDefinition,
    parent_ability: &str,
    root: usize,
    slot: usize,
    schema_version: u16,
) -> LoweringResult<()> {
    let nested_path = InstructionPath::flat(root)
        .and_then(|p| p.child(InstructionBranch::Sequence, slot))
        .ok_or_else(|| err("create_token_batch nested instruction path exceeds bound"))?;
    let address = NestedTokenAddress {
        kind: "native-nested-token-v4",
        ability: parent_ability,
        path: &nested_path,
    };
    let nested_id = format!("token:v4:{}", sha256_canonical_json(&address)?);
    let old_id = token_def.id.clone();
    for ability in &mut token_def.abilities {
        if let Some(suffix) = ability.id.strip_prefix(&old_id) {
            ability.id = format!("{nested_id}{suffix}");
        } else {
            return Err(err(format!(
                "token ability id {:?} does not share parent token prefix {:?}",
                ability.id, old_id
            )));
        }
    }
    token_def.id = nested_id;
    token_def.instruction_path = Some(nested_path);
    token_def.definition_sha256.clear();
    if !token_def.validate_for_pack(schema_version) {
        return Err(err(
            "re-addressed batch token failed artifacts::token::validate_for_pack",
        ));
    }
    token_def.definition_sha256 = compute_definition_sha256(token_def)?;
    Ok(())
}

// ============================================================================
// Unit tests
// ============================================================================

const MYRIAD_ALLOWED_KEYS: &[&str] = &[
    "copy_of",
    "copy_snapshot",
    "defending_player",
    "op",
    "player",
];

const FIXED_ATTACKING_DESTINATIONS_ALLOWED_KEYS: &[&str] = &[
    "characteristics",
    "copy_exception",
    "copy_of",
    "declared_defender_token",
    "equipped_legendary_attack_token_version",
    "name",
    "op",
    "opponent_scope",
    "original_attacker",
    "other_attacker_token_result",
    "player",
    "quantity",
    "tapped",
    "token_cleanup",
    "token_entry_version",
];

const ATTACKING_DESTINATIONS_ALLOWED_KEYS: &[&str] = &[
    "characteristics",
    "name",
    "op",
    "player",
    "quantity",
];

// ============================================================================
// 10. choose_myriad_token_destinations -> Operation::ChooseMyriadTokenDestinations
// ============================================================================

/// Lower a `choose_myriad_token_destinations` instruction (`fixed-myriad-trigger-v1`)
/// directly to `Operation::ChooseMyriadTokenDestinations`.
///
/// Corpus: 28 cards / 29 nodes, all with exact keys
/// `["copy_of", "copy_snapshot", "defending_player", "op", "player"]`.
/// Note: live `OPCODE_TABLE` (`instructions.rs:594-595`) already routes this opcode
/// to `super::w8_s01_keywords::lower_choose_myriad_token_destinations`.
pub fn lower_choose_myriad_token_destinations(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    ctx.require_version(6, "choose_myriad_token_destinations")?;
    if str_field(map, "op") != Some("choose_myriad_token_destinations") {
        return Err(err(
            "choose_myriad_token_destinations received unexpected `op`",
        ));
    }
    if !targets.is_empty() {
        return Err(err(
            "choose_myriad_token_destinations does not accept targets",
        ));
    }
    let raw = Value::Object(map.clone());
    allow_keys(&raw, MYRIAD_ALLOWED_KEYS, "choose_myriad_token_destinations")?;
    require_keys(
        &raw,
        MYRIAD_ALLOWED_KEYS,
        "choose_myriad_token_destinations",
    )?;
    if str_field(map, "copy_of") != Some("$source") {
        return Err(err(
            "choose_myriad_token_destinations requires `copy_of == \"$source\"`",
        ));
    }
    if str_field(map, "copy_snapshot") != Some("$context.myriad_copy_snapshot") {
        return Err(err(
            "choose_myriad_token_destinations requires `copy_snapshot == \"$context.myriad_copy_snapshot\"`",
        ));
    }
    if str_field(map, "defending_player") != Some("$context.defending_player") {
        return Err(err(
            "choose_myriad_token_destinations requires `defending_player == \"$context.defending_player\"`",
        ));
    }
    if str_field(map, "player") != Some("$controller") {
        return Err(err(
            "choose_myriad_token_destinations requires `player == \"$controller\"`",
        ));
    }
    Ok(Operation::ChooseMyriadTokenDestinations)
}

// ============================================================================
// 11. choose_fixed_attacking_token_destinations -> Operation::ChooseAttackingTokenDestinations
// ============================================================================

/// Lower a `choose_fixed_attacking_token_destinations` instruction into
/// `Operation::ChooseAttackingTokenDestinations`.
///
/// Corpus (`phase6_b3_enriched` / `phase6_b5b3d_5c_clean`):
/// - Fixed token (`name`, `characteristics`, `player`, `quantity`, `tapped`, `token_entry_version`)
/// - Optional `token_cleanup` (e.g., Mobilize `sacrifice` at `next_end_step`)
/// - Optional `opponent_scope` (`any_opponent_or_planeswalker`, `opponent_player`,
///   `opponent_player_or_planeswalker`)
/// - Optional `declared_defender_token` and `other_attacker_token_result` flags
/// - Copy variant (`copy_of == "$target.0"` + optional `copy_exception`, e.g., *Loki, the Deceiver*)
///
/// Strictly fails closed on:
/// - `equipped_legendary_attack_token_version` / `original_attacker` (e.g., *Andúril, Flame of the West*)
/// - Unrecognized `opponent_scope`, `player`, or `copy_of`
/// - Missing/mismatched `targets` (copy requires 1 target; fixed requires 0)
/// - Mixing fixed (`name`/`characteristics`) and copy (`copy_of`/`copy_exception`) fields
pub fn lower_choose_fixed_attacking_token_destinations(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    ctx.require_version(6, "choose_fixed_attacking_token_destinations")?;
    if str_field(map, "op") != Some("choose_fixed_attacking_token_destinations") {
        return Err(err(
            "choose_fixed_attacking_token_destinations received unexpected `op`",
        ));
    }
    if map.contains_key("equipped_legendary_attack_token_version")
        || map.contains_key("original_attacker")
    {
        return Err(err(
            "choose_fixed_attacking_token_destinations equipped legendary attack token variant (`equipped_legendary_attack_token_version` / `original_attacker`) is not supported",
        ));
    }
    let raw = Value::Object(map.clone());
    allow_keys(
        &raw,
        FIXED_ATTACKING_DESTINATIONS_ALLOWED_KEYS,
        "choose_fixed_attacking_token_destinations",
    )?;
    require_keys(
        &raw,
        &["op", "player", "quantity", "tapped", "token_entry_version"],
        "choose_fixed_attacking_token_destinations",
    )?;
    let player = exact_str(&map["player"], "choose_fixed_attacking_token_destinations.player")?;
    if !matches!(player, "$controller" | "$context.controller") {
        return Err(err(format!(
            "choose_fixed_attacking_token_destinations has unsupported `player` {player:?}"
        )));
    }
    let tapped = exact_bool(&map["tapped"], "choose_fixed_attacking_token_destinations.tapped")?;
    let entry_ver = exact_u16(
        &map["token_entry_version"],
        "choose_fixed_attacking_token_destinations.token_entry_version",
    )?;
    if entry_ver == 0 {
        return Err(err(
            "choose_fixed_attacking_token_destinations `token_entry_version` must be >= 1",
        ));
    }
    let amount = lower_copy_quantity(&map["quantity"], ctx.schema_version)?;
    let cleanup = match map.get("token_cleanup") {
        None => None,
        Some(raw_cleanup) => Some(parse_token_cleanup(raw_cleanup)?),
    };
    let destination_scope = match map.get("opponent_scope") {
        None => AttackDestinationScope::OpponentPlayerOrPlaneswalker,
        Some(v) => parse_attack_destination_scope(v)?,
    };
    let declared_defender_token = match map.get("declared_defender_token") {
        None => false,
        Some(v) => exact_bool(
            v,
            "choose_fixed_attacking_token_destinations.declared_defender_token",
        )?,
    };
    let other_attacker_token_result = match map.get("other_attacker_token_result") {
        None => false,
        Some(v) => exact_bool(
            v,
            "choose_fixed_attacking_token_destinations.other_attacker_token_result",
        )?,
    };

    let source = if map.contains_key("copy_of") {
        if map.contains_key("name") || map.contains_key("characteristics") {
            return Err(err(
                "choose_fixed_attacking_token_destinations copy variant cannot also specify `name` or `characteristics`",
            ));
        }
        let copy_of = exact_str(
            &map["copy_of"],
            "choose_fixed_attacking_token_destinations.copy_of",
        )?;
        if copy_of != "$target.0" {
            return Err(err(format!(
                "choose_fixed_attacking_token_destinations copy variant requires `copy_of == \"$target.0\"`, got {copy_of:?}"
            )));
        }
        if targets.len() != 1 {
            return Err(err(
                "choose_fixed_attacking_token_destinations copy variant requires exactly one target",
            ));
        }
        let copy_exception = match map.get("copy_exception") {
            None => None,
            Some(v) => parse_copy_exception_v6(v)?,
        };
        AttackingTokenSource::CopyOf {
            target: 0,
            copy_exception,
        }
    } else {
        if map.contains_key("copy_exception") {
            return Err(err(
                "choose_fixed_attacking_token_destinations `copy_exception` requires `copy_of`",
            ));
        }
        if !targets.is_empty() {
            return Err(err(
                "choose_fixed_attacking_token_destinations fixed variant does not accept targets",
            ));
        }
        require_keys(
            &raw,
            &["name", "characteristics"],
            "choose_fixed_attacking_token_destinations",
        )?;
        let token = lower_attacking_fixed_token(ctx, map, derivatives)?;
        AttackingTokenSource::Fixed { token }
    };

    Ok(Operation::ChooseAttackingTokenDestinations {
        source,
        amount,
        tapped,
        cleanup,
        destination_scope,
        declared_defender_token,
        other_attacker_token_result,
    })
}

fn parse_attack_destination_scope(value: &Value) -> LoweringResult<AttackDestinationScope> {
    let dest = if let Some(s) = value.as_str() {
        s
    } else if let Some(obj) = value.as_object() {
        allow_keys(
            value,
            &["schema_version", "destination"],
            "choose_fixed_attacking_token_destinations.opponent_scope",
        )?;
        require_keys(
            value,
            &["schema_version", "destination"],
            "choose_fixed_attacking_token_destinations.opponent_scope",
        )?;
        let ver = exact_u16(
            &obj["schema_version"],
            "choose_fixed_attacking_token_destinations.opponent_scope.schema_version",
        )?;
        if ver != 1 {
            return Err(err(format!(
                "choose_fixed_attacking_token_destinations.opponent_scope has unsupported `schema_version` {ver}"
            )));
        }
        exact_str(
            &obj["destination"],
            "choose_fixed_attacking_token_destinations.opponent_scope.destination",
        )?
    } else {
        return Err(err(
            "choose_fixed_attacking_token_destinations.opponent_scope must be a string or object",
        ));
    };
    match dest {
        "any_opponent_or_planeswalker" => Ok(AttackDestinationScope::AnyOpponentOrPlaneswalker),
        "opponent_player" => Ok(AttackDestinationScope::OpponentPlayer),
        "opponent_player_or_planeswalker" => {
            Ok(AttackDestinationScope::OpponentPlayerOrPlaneswalker)
        }
        other => Err(err(format!(
            "choose_fixed_attacking_token_destinations has unsupported `opponent_scope` {other:?}"
        ))),
    }
}

fn lower_attacking_fixed_token(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<String> {
    let mut synth = Map::new();
    synth.insert("op".to_owned(), Value::String("create_token".to_owned()));
    synth.insert(
        "controller".to_owned(),
        Value::String("$controller".to_owned()),
    );
    synth.insert("name".to_owned(), map["name"].clone());
    synth.insert("quantity".to_owned(), Value::from(1));
    synth.insert("characteristics".to_owned(), map["characteristics"].clone());
    let token_def = lower_fixed_token(ctx, &Value::Object(synth))?;
    Ok(register_token(derivatives, token_def))
}

// ============================================================================
// 12. choose_attacking_token_destinations -> Operation::ChooseAttackingTokenDestinations
// ============================================================================

/// Lower a `choose_attacking_token_destinations` instruction (Mobilize family)
/// into `Operation::ChooseAttackingTokenDestinations`.
///
/// Corpus (`phase6_b3_enriched`): 11 cards, all with exact keys
/// `["characteristics", "name", "op", "player", "quantity"]`.
pub fn lower_choose_attacking_token_destinations(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    ctx.require_version(6, "choose_attacking_token_destinations")?;
    if str_field(map, "op") != Some("choose_attacking_token_destinations") {
        return Err(err(
            "choose_attacking_token_destinations received unexpected `op`",
        ));
    }
    if !targets.is_empty() {
        return Err(err(
            "choose_attacking_token_destinations does not accept targets",
        ));
    }
    let raw = Value::Object(map.clone());
    allow_keys(
        &raw,
        ATTACKING_DESTINATIONS_ALLOWED_KEYS,
        "choose_attacking_token_destinations",
    )?;
    require_keys(
        &raw,
        ATTACKING_DESTINATIONS_ALLOWED_KEYS,
        "choose_attacking_token_destinations",
    )?;
    if str_field(map, "player") != Some("$controller") {
        return Err(err(
            "choose_attacking_token_destinations requires `player == \"$controller\"`",
        ));
    }
    let amount = lower_copy_quantity(&map["quantity"], ctx.schema_version)?;
    let token = lower_attacking_fixed_token(ctx, map, derivatives)?;
    Ok(Operation::ChooseAttackingTokenDestinations {
        source: AttackingTokenSource::Fixed { token },
        amount,
        tapped: true,
        cleanup: Some(TokenCleanup::SacrificeAtEndStep),
        destination_scope: AttackDestinationScope::OpponentPlayerOrPlaneswalker,
        declared_defender_token: false,
        other_attacker_token_result: false,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use _np_rules_native::game::artifacts::{CardType, Keyword, ManaColor};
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
    fn create_token_batch_lowers_mixed_creatures_and_predefined_tokens() {
        let (record, program) = test_record_program(
            "resolve",
            "stack",
            vec![
                "token.creation.fixed_definition",
                "mana.activated.fixed_output",
                "life.change.effect",
            ],
        );
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base
            .for_ability(&program.abilities[0])
            .unwrap()
            .for_instruction(0);

        // Song of Earendil shape: Treasure + Flying Bird
        let raw = json!({
            "op": "create_token_batch",
            "controller": "$controller",
            "tokens": [
                {
                    "name": "Treasure Token",
                    "quantity": 1,
                    "characteristics": {
                        "type_line": "Token Artifact \u{2014} Treasure",
                        "literal_token_name_version": 1,
                        "activated_ability_profile": "tap_sac_any_color_mana_v1",
                        "display_text": "{T}, Sacrifice this token: Add one mana of any color."
                    }
                },
                {
                    "name": "Bird Token",
                    "quantity": 2,
                    "characteristics": {
                        "type_line": "Token Creature \u{2014} Bird",
                        "colors": ["U"],
                        "power": "1",
                        "toughness": "1",
                        "keywords": ["Flying"],
                        "literal_token_name_version": 1
                    }
                }
            ]
        });
        let mut derivatives = Vec::new();
        let op = lower_create_token_batch(&ctx, raw.as_object().unwrap(), &[], &mut derivatives)
            .expect("mixed batch lowers cleanly");
        assert_eq!(derivatives.len(), 2);
        assert!(derivatives[0].id.starts_with("token:v4:"));
        assert!(derivatives[1].id.starts_with("token:v4:"));
        assert_ne!(derivatives[0].id, derivatives[1].id);
        assert!(
            derivatives[0].abilities[0]
                .id
                .starts_with(&derivatives[0].id)
        );
        assert_eq!(derivatives[0].card_types, vec![CardType::Artifact]);
        assert_eq!(derivatives[1].colors, vec![ManaColor::Blue]);
        assert_eq!(derivatives[1].keywords, vec![Keyword::Flying]);
        let Operation::Sequence { body } = op else {
            panic!("expected Operation::Sequence");
        };
        assert_eq!(body.len(), 2);
        assert!(matches!(
            &body[0],
            Operation::CreateToken { token, count: 1, .. } if token == &derivatives[0].id
        ));
        assert!(matches!(
            &body[1],
            Operation::CreateToken { token, count: 2, .. } if token == &derivatives[1].id
        ));
    }

    #[test]
    fn create_token_batch_rejects_duplicate_characteristics_dedup_collision() {
        let (record, program) = test_record_program(
            "permanent.enter.self",
            "battlefield",
            vec!["token.creation.fixed_definition"],
        );
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base
            .for_ability(&program.abilities[0])
            .unwrap()
            .for_instruction(0);

        // Somberwald Beastmaster shape: two identical Beast tokens need distinct v4 slot IDs.
        let raw = json!({
            "op": "create_token_batch",
            "controller": "$controller",
            "tokens": [
                {
                    "name": "Beast Token",
                    "quantity": 1,
                    "characteristics": {
                        "type_line": "Token Creature \u{2014} Beast",
                        "colors": ["G"],
                        "power": "3",
                        "toughness": "3",
                        "literal_token_name_version": 1
                    }
                },
                {
                    "name": "Beast Token",
                    "quantity": 1,
                    "characteristics": {
                        "type_line": "Token Creature \u{2014} Beast",
                        "colors": ["G"],
                        "power": "3",
                        "toughness": "3",
                        "literal_token_name_version": 1
                    }
                }
            ]
        });
        let mut derivatives = Vec::new();
        let op = lower_create_token_batch(&ctx, raw.as_object().unwrap(), &[], &mut derivatives)
            .expect("distinct slot IDs allow identical token characteristics");
        assert_eq!(derivatives.len(), 2);
        assert_ne!(derivatives[0].id, derivatives[1].id);
        assert!(matches!(op, Operation::Sequence { body } if body.len() == 2));
    }

    #[test]
    fn create_token_batch_fails_closed_on_copy_batch_and_farmer_cotton() {
        let (record, program) = test_record_program(
            "resolve",
            "stack",
            vec![
                "token.creation.fixed_definition",
                "mana.activated.fixed_output",
                "life.change.effect",
            ],
        );
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base
            .for_ability(&program.abilities[0])
            .unwrap()
            .for_instruction(0);

        let copy_batch = json!({
            "op": "create_token_batch",
            "controller": "$controller",
            "copy_batch": { "kind": "controller_tokens", "schema_version": 1 }
        });
        let msg =
            lower_create_token_batch(&ctx, copy_batch.as_object().unwrap(), &[], &mut Vec::new())
                .unwrap_err()
                .message;
        assert!(msg.contains("CreateTokenBatchCopy"));

        let farmer_cotton = json!({
            "op": "create_token_batch",
            "controller": "$controller",
            "tokens": [
                {
                    "name": "Halfling Token",
                    "quantity": { "coefficient": 1, "kind": "source_entry_x_amount", "schema_version": 1 },
                    "characteristics": {
                        "type_line": "Token Creature \u{2014} Halfling",
                        "colors": ["W"],
                        "power": "1",
                        "toughness": "1",
                        "literal_token_name_version": 1
                    }
                }
            ]
        });
        let msg = lower_create_token_batch(
            &ctx,
            farmer_cotton.as_object().unwrap(),
            &[],
            &mut Vec::new(),
        )
        .unwrap_err()
        .message;
        assert!(msg.contains("SourceEntryX"));
    }

    #[test]
    fn closed_validators_fail_closed_with_exact_gap_diagnostics() {
        let (record, program) = test_record_program(
            "resolve",
            "stack",
            vec![
                "token.creation.fixed_definition",
                "mana.activated.fixed_output",
                "life.change.effect",
            ],
        );
        let base = LoweringContext::new(&record, &program, 6);
        let ctx = base
            .for_ability(&program.abilities[0])
            .unwrap()
            .for_instruction(0);

        let then_cnt = json!({
            "op": "create_token_then_counters",
            "schema_version": 1,
            "source": "$source",
            "controller": "$controller",
            "amount": 3,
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
        assert!(
            lower_create_token_then_counters(
                &ctx,
                then_cnt.as_object().unwrap(),
                &[],
                &mut Vec::new()
            )
            .unwrap_err()
            .message
            .contains("CreateTokenThenCounters")
        );

        let role = json!({
            "op": "create_role_token",
            "controller": "$controller",
            "name": "Wicked",
            "quantity": 1,
            "aura_target_ref": "$target.0",
            "characteristics": { "type_line": "Token Enchantment \u{2014} Aura Role", "colors": [] }
        });
        assert!(
            lower_create_role_token(
                &ctx,
                role.as_object().unwrap(),
                &[TargetRequirement::Creature],
                &mut Vec::new()
            )
            .unwrap_err()
            .message
            .contains("303.4j")
        );

        let incubate = json!({
            "op": "incubate",
            "schema_version": 1,
            "controller": "$controller",
            "source": "$source",
            "amount": 4,
            "repetitions": 1
        });
        assert!(matches!(
            lower_incubate(&ctx, incubate.as_object().unwrap(), &[], &mut Vec::new())
                .expect("schema-v6 incubate lowers directly to Operation::Incubate"),
            Operation::Incubate {
                amount: AmountExpr::Fixed(4),
                repetitions: 1,
            }
        ));
        let mut incubate_zero = incubate.clone();
        incubate_zero["amount"] = json!(0);
        assert!(
            lower_incubate(
                &ctx,
                incubate_zero.as_object().unwrap(),
                &[],
                &mut Vec::new()
            )
            .is_err()
        );
        assert!(
            lower_incubate(
                &ctx,
                incubate.as_object().unwrap(),
                &[TargetRequirement::Creature],
                &mut Vec::new()
            )
            .is_err()
        );
        let base_v5 = LoweringContext::new(&record, &program, 5);
        let ctx_v5 = base_v5
            .for_ability(&program.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(
            lower_incubate(&ctx_v5, incubate.as_object().unwrap(), &[], &mut Vec::new())
                .unwrap_err()
                .message
                .contains("schema-v6")
        );

        let earthbend = json!({
            "op": "earthbend_land",
            "target": "$target.0",
            "amount": 2
        });
        assert!(
            lower_earthbend_land(&ctx, earthbend.as_object().unwrap(), &[], &mut Vec::new())
                .unwrap_err()
                .message
                .contains("Operation::Earthbend")
        );

        let populate = json!({ "op": "populate" });
        let pop_op = lower_populate(&ctx, populate.as_object().unwrap(), &[], &mut Vec::new())
            .expect("plain populate lowers directly to Operation::Populate");
        assert!(matches!(pop_op, Operation::Populate));

        assert!(
            lower_populate(
                &ctx,
                populate.as_object().unwrap(),
                &[TargetRequirement::Creature],
                &mut Vec::new(),
            )
            .unwrap_err()
            .message
            .contains("targets")
        );

        let pop_full_flowering = json!({
            "op": "populate",
            "schema_version": 2,
            "count": { "coefficient": 1, "kind": "cast_x_effect_amount", "schema_version": 1 }
        });
        assert!(
            lower_populate(
                &ctx,
                pop_full_flowering.as_object().unwrap(),
                &[],
                &mut Vec::new(),
            )
            .unwrap_err()
            .message
            .contains("token_only_once")
        );

        let pop_ghired = json!({ "op": "populate", "attacking": true });
        assert!(
            lower_populate(&ctx, pop_ghired.as_object().unwrap(), &[], &mut Vec::new())
                .unwrap_err()
                .message
                .contains("attacking=true")
        );

        let pop_determined = json!({ "op": "populate", "schema_version": 3 });
        assert!(
            lower_populate(
                &ctx,
                pop_determined.as_object().unwrap(),
                &[],
                &mut Vec::new(),
            )
            .unwrap_err()
            .message
            .contains("schema_version=3")
        );

        let dist = json!({
            "op": "create_distributed_tokens",
            "controller": "$controller",
            "scope": "each_player",
            "token": {
                "op": "create_token",
                "controller": "$controller",
                "name": "Plant Token",
                "quantity": 1,
                "characteristics": {
                    "type_line": "Token Creature \u{2014} Plant",
                    "colors": ["G"],
                    "power": "1",
                    "toughness": "1",
                    "literal_token_name_version": 1
                }
            }
        });
        let mut dist_derivatives = Vec::new();
        let dist_op = lower_create_distributed_tokens(
            &ctx,
            dist.as_object().unwrap(),
            &[],
            &mut dist_derivatives,
        )
        .expect("each_player plain token lowers directly to AllPlayers");
        assert_eq!(dist_derivatives.len(), 1);
        assert!(matches!(
            dist_op,
            Operation::CreateToken {
                token,
                count: 1,
                recipient: Some(RecipientRef::AllPlayers),
                tapped: false,
                attacking: false,
                cleanup: None,
            } if token == dist_derivatives[0].id
        ));

        let dist_opp = json!({
            "op": "create_distributed_tokens",
            "controller": "$controller",
            "scope": "each_opponent",
            "token": {
                "op": "create_token",
                "controller": "$controller",
                "name": "Soldier Token",
                "quantity": 1,
                "characteristics": {
                    "type_line": "Token Creature \u{2014} Soldier",
                    "colors": ["W"],
                    "power": "1",
                    "toughness": "1",
                    "literal_token_name_version": 1
                }
            }
        });
        let mut opp_derivatives = Vec::new();
        let opp_op = lower_create_distributed_tokens(
            &ctx,
            dist_opp.as_object().unwrap(),
            &[],
            &mut opp_derivatives,
        )
        .expect("each_opponent plain token lowers directly to Opponents");
        assert_eq!(opp_derivatives.len(), 1);
        assert!(matches!(
            opp_op,
            Operation::CreateToken {
                recipient: Some(RecipientRef::Opponents),
                ..
            }
        ));

        // Bloodroot Apothecary shape: Treasure token for controller and target opponent.
        let bloodroot = json!({
            "op": "create_distributed_tokens",
            "controller": "$controller",
            "scope": "controller_and_target_opponent",
            "target": "$target.0",
            "token": {
                "op": "create_token",
                "controller": "$controller",
                "name": "Treasure Token",
                "quantity": 1,
                "characteristics": {
                    "activated_ability_profile": "tap_sac_any_color_mana_v1",
                    "display_text": "{T}, Sacrifice this token: Add one mana of any color.",
                    "type_line": "Token Artifact \u{2014} Treasure",
                    "literal_token_name_version": 1
                }
            }
        });
        let mut bloodroot_derivatives = Vec::new();
        let bloodroot_op = lower_create_distributed_tokens(
            &ctx,
            bloodroot.as_object().unwrap(),
            &[TargetRequirement::OpponentPlayer],
            &mut bloodroot_derivatives,
        )
        .expect("Bloodroot Apothecary lowers to Sequence of Controller + AnnouncedTarget");
        assert_eq!(bloodroot_derivatives.len(), 2);
        let expected_id0 = bloodroot_derivatives[0].id.clone();
        let expected_id1 = bloodroot_derivatives[1].id.clone();
        assert_ne!(expected_id0, expected_id1);
        assert!(matches!(
            bloodroot_op,
            Operation::Sequence { body }
                if body.len() == 2
                    && matches!(
                        &body[0],
                        Operation::CreateToken {
                            token,
                            count: 1,
                            recipient: Some(RecipientRef::Controller),
                            tapped: false,
                            attacking: false,
                            cleanup: None,
                        } if *token == expected_id0
                    )
                    && matches!(
                        &body[1],
                        Operation::CreateToken {
                            token,
                            count: 1,
                            recipient: Some(RecipientRef::AnnouncedTarget { slot: 0 }),
                            tapped: false,
                            attacking: false,
                            cleanup: None,
                        } if *token == expected_id1
                    )
        ));

        // Oath of the Grey Host shape: Food token for controller and target opponent.
        let oath = json!({
            "op": "create_distributed_tokens",
            "controller": "$controller",
            "scope": "controller_and_target_opponent",
            "target": "$target.0",
            "token": {
                "op": "create_token",
                "controller": "$controller",
                "name": "Plant Token",
                "quantity": 1,
                "characteristics": {
                    "type_line": "Token Creature \u{2014} Plant",
                    "colors": ["G"],
                    "power": "1",
                    "toughness": "1",
                    "literal_token_name_version": 1
                }
            }
        });
        let mut oath_derivatives = Vec::new();
        let oath_op = lower_create_distributed_tokens(
            &ctx,
            oath.as_object().unwrap(),
            &[TargetRequirement::Player],
            &mut oath_derivatives,
        )
        .expect("Oath of the Grey Host lowers with Player target");
        assert_eq!(oath_derivatives.len(), 2);
        assert_ne!(oath_derivatives[0].id, oath_derivatives[1].id);
        assert!(matches!(oath_op, Operation::Sequence { body } if body.len() == 2));

        // Reject non-player target.
        assert!(
            lower_create_distributed_tokens(
                &ctx,
                oath.as_object().unwrap(),
                &[TargetRequirement::Creature],
                &mut Vec::new(),
            )
            .is_err()
        );
        // Reject schema v5.
        let base_v5 = LoweringContext::new(&record, &program, 5);
        let ctx_v5 = base_v5
            .for_ability(&program.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(
            lower_create_distributed_tokens(
                &ctx_v5,
                oath.as_object().unwrap(),
                &[TargetRequirement::OpponentPlayer],
                &mut Vec::new(),
            )
            .unwrap_err()
            .message
            .contains("schema-v6")
        );
        // Reject missing target field.
        let mut missing_target = oath.clone();
        missing_target.as_object_mut().unwrap().remove("target");
        assert!(
            lower_create_distributed_tokens(
                &ctx,
                missing_target.as_object().unwrap(),
                &[TargetRequirement::OpponentPlayer],
                &mut Vec::new(),
            )
            .unwrap_err()
            .message
            .contains("target")
        );
        // Reject missing target requirement.
        assert!(
            lower_create_distributed_tokens(&ctx, oath.as_object().unwrap(), &[], &mut Vec::new(),)
                .is_err()
        );
        // Reject extra keys.
        let mut extra_key = oath.clone();
        extra_key
            .as_object_mut()
            .unwrap()
            .insert("extra".to_owned(), json!(true));
        assert!(
            lower_create_distributed_tokens(
                &ctx,
                extra_key.as_object().unwrap(),
                &[TargetRequirement::OpponentPlayer],
                &mut Vec::new(),
            )
            .unwrap_err()
            .message
            .contains("unsupported field `extra`")
        );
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

    #[test]
    fn create_distributed_tokens_controller_and_target_opponent_emits_distinct_nested_ids() {
        let payload = json!({
            "op": "create_distributed_tokens",
            "controller": "$controller",
            "scope": "controller_and_target_opponent",
            "target": "$target.0",
            "token": {
                "op": "create_token",
                "controller": "$controller",
                "name": "Plant Token",
                "quantity": 1,
                "characteristics": {
                    "type_line": "Token Creature \u{2014} Plant",
                    "colors": ["G"],
                    "power": "1",
                    "toughness": "1",
                    "literal_token_name_version": 1
                }
            }
        });
        let (rec, prog) =
            test_record_program("resolve", "stack", vec!["token.creation.fixed_definition"]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();
        let op = lower_create_distributed_tokens(
            &ctx,
            payload.as_object().unwrap(),
            &[TargetRequirement::OpponentPlayer],
            &mut derivs,
        )
        .expect("controller_and_target_opponent should lower");

        assert_eq!(derivs.len(), 2);
        assert_ne!(derivs[0].id, derivs[1].id);
        match op {
            Operation::Sequence { body } => {
                assert_eq!(body.len(), 2);
                match (&body[0], &body[1]) {
                    (
                        Operation::CreateToken {
                            token: id0,
                            recipient: Some(RecipientRef::Controller),
                            ..
                        },
                        Operation::CreateToken {
                            token: id1,
                            recipient: Some(RecipientRef::AnnouncedTarget { slot: 0 }),
                            ..
                        },
                    ) => {
                        assert_eq!(id0, &derivs[0].id);
                        assert_eq!(id1, &derivs[1].id);
                        assert_ne!(id0, id1);
                    }
                    other => panic!("unexpected sequence body: {other:?}"),
                }
            }
            other => panic!("expected Operation::Sequence, got {other:?}"),
        }
    }

    #[test]
    fn choose_myriad_token_destinations_lowers_exact_corpus_shape() {
        let (rec, prog) = test_record_program(
            "creature.attacks",
            "battlefield",
            vec!["token.creation.fixed_copy"],
        );
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        let valid = json!({
            "op": "choose_myriad_token_destinations",
            "copy_of": "$source",
            "copy_snapshot": "$context.myriad_copy_snapshot",
            "defending_player": "$context.defending_player",
            "player": "$controller"
        });
        let op = lower_choose_myriad_token_destinations(
            &ctx,
            valid.as_object().unwrap(),
            &[],
            &mut derivs,
        )
        .unwrap();
        assert_eq!(op, Operation::ChooseMyriadTokenDestinations);
        assert!(derivs.is_empty());

        let mut bad_copy = valid.clone();
        bad_copy["copy_of"] = json!("$target.0");
        assert!(
            lower_choose_myriad_token_destinations(
                &ctx,
                bad_copy.as_object().unwrap(),
                &[],
                &mut derivs,
            )
            .unwrap_err()
            .message
            .contains("copy_of")
        );

        let mut extra = valid;
        extra["extra"] = json!(true);
        assert!(
            lower_choose_myriad_token_destinations(
                &ctx,
                extra.as_object().unwrap(),
                &[],
                &mut derivs,
            )
            .is_err()
        );
    }

    #[test]
    fn choose_attacking_token_destinations_lowers_and_fails_closed() {
        let (rec, prog) = test_record_program(
            "creature.attacks",
            "battlefield",
            vec![
                "token.creation.fixed_definition",
                "token.creation.fixed_attacking_definition",
            ],
        );
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        // Najeela, the Blade-Blossom shape (fixed, tapped=true, default scope)
        let najeela = json!({
            "op": "choose_fixed_attacking_token_destinations",
            "player": "$context.controller",
            "name": "Warrior Token",
            "quantity": 1,
            "tapped": true,
            "token_entry_version": 6,
            "characteristics": {
                "colors": ["W"],
                "literal_token_name_version": 1,
                "power": "1",
                "toughness": "1",
                "type_line": "Token Creature \u{2014} Warrior"
            }
        });
        let najeela_op = lower_choose_fixed_attacking_token_destinations(
            &ctx,
            najeela.as_object().unwrap(),
            &[],
            &mut derivs,
        )
        .expect("najeela should lower");
        assert!(matches!(
            najeela_op,
            Operation::ChooseAttackingTokenDestinations {
                source: AttackingTokenSource::Fixed { .. },
                amount: AmountExpr::Fixed(1),
                tapped: true,
                cleanup: None,
                destination_scope: AttackDestinationScope::OpponentPlayerOrPlaneswalker,
                declared_defender_token: false,
                other_attacker_token_result: false,
            }
        ));
        assert_eq!(derivs.len(), 1);

        // Fixed variant with tapped=false, explicit opponent_scope, cleanup, and flags
        let mut untapped = najeela.clone();
        untapped["tapped"] = json!(false);
        untapped["opponent_scope"] = json!("opponent_player");
        untapped["declared_defender_token"] = json!(true);
        untapped["other_attacker_token_result"] = json!(true);
        untapped["token_cleanup"] = json!({
            "action": "sacrifice",
            "kind": "created_token_cleanup",
            "schema_version": 1,
            "timing": "next_end_step"
        });
        let untapped_op = lower_choose_fixed_attacking_token_destinations(
            &ctx,
            untapped.as_object().unwrap(),
            &[],
            &mut derivs,
        )
        .expect("untapped fixed variant should lower");
        assert!(matches!(
            untapped_op,
            Operation::ChooseAttackingTokenDestinations {
                source: AttackingTokenSource::Fixed { .. },
                amount: AmountExpr::Fixed(1),
                tapped: false,
                cleanup: Some(TokenCleanup::SacrificeAtEndStep),
                destination_scope: AttackDestinationScope::OpponentPlayer,
                declared_defender_token: true,
                other_attacker_token_result: true,
            }
        ));

        // Loki, the Deceiver copy variant
        let loki = json!({
            "op": "choose_fixed_attacking_token_destinations",
            "player": "$controller",
            "copy_of": "$target.0",
            "quantity": 1,
            "tapped": true,
            "token_entry_version": 8,
            "token_cleanup": {
                "action": "sacrifice",
                "kind": "created_token_cleanup",
                "schema_version": 1,
                "timing": "next_end_step"
            },
            "copy_exception": {
                "add_ability_fragments": [],
                "add_card_types": [],
                "add_keywords": [],
                "add_subtypes": ["illusion"],
                "colors": null,
                "creature_subtypes": null,
                "power": null,
                "remove_legendary": true,
                "schema_version": 1,
                "toughness": null
            }
        });
        let loki_op = lower_choose_fixed_attacking_token_destinations(
            &ctx,
            loki.as_object().unwrap(),
            &[TargetRequirement::Creature],
            &mut derivs,
        )
        .expect("loki copy variant should lower");
        match loki_op {
            Operation::ChooseAttackingTokenDestinations {
                source:
                    AttackingTokenSource::CopyOf {
                        target: 0,
                        copy_exception: Some(exc),
                    },
                amount: AmountExpr::Fixed(1),
                tapped: true,
                cleanup: Some(TokenCleanup::SacrificeAtEndStep),
                destination_scope: AttackDestinationScope::OpponentPlayerOrPlaneswalker,
                declared_defender_token: false,
                other_attacker_token_result: false,
            } => {
                assert!(exc.remove_legendary);
                assert_eq!(exc.add_subtypes, vec!["illusion".to_owned()]);
            }
            other => panic!("unexpected loki op: {other:?}"),
        }

        // Reject equipped legendary attack token variant strictly fail-closed
        let mut anduril = najeela.clone();
        anduril["equipped_legendary_attack_token_version"] = json!(1);
        anduril["original_attacker"] = json!("$context.attacker");
        assert!(
            lower_choose_fixed_attacking_token_destinations(
                &ctx,
                anduril.as_object().unwrap(),
                &[],
                &mut derivs,
            )
            .unwrap_err()
            .message
            .contains("equipped_legendary_attack_token_version")
        );

        // Reject missing characteristics when not a copy
        let mut missing_chars = najeela.clone();
        missing_chars.as_object_mut().unwrap().remove("characteristics");
        assert!(
            lower_choose_fixed_attacking_token_destinations(
                &ctx,
                missing_chars.as_object().unwrap(),
                &[],
                &mut derivs,
            )
            .is_err()
        );

        // Stampede Surfer object opponent_scope shape
        let mut obj_scope = najeela.clone();
        obj_scope["opponent_scope"] = json!({
            "destination": "opponent_player",
            "schema_version": 1
        });
        assert!(matches!(
            lower_choose_fixed_attacking_token_destinations(
                &ctx,
                obj_scope.as_object().unwrap(),
                &[],
                &mut derivs,
            )
            .expect("object opponent_scope should lower"),
            Operation::ChooseAttackingTokenDestinations {
                destination_scope: AttackDestinationScope::OpponentPlayer,
                ..
            }
        ));

        // Reject unknown opponent_scope
        let mut bad_scope = najeela.clone();
        bad_scope["opponent_scope"] = json!("unknown_scope");
        assert!(
            lower_choose_fixed_attacking_token_destinations(
                &ctx,
                bad_scope.as_object().unwrap(),
                &[],
                &mut derivs,
            )
            .unwrap_err()
            .message
            .contains("opponent_scope")
        );

        // Reject copy variant without target
        assert!(
            lower_choose_fixed_attacking_token_destinations(
                &ctx,
                loki.as_object().unwrap(),
                &[],
                &mut derivs,
            )
            .is_err()
        );

        // Zurgo Stormrender (Mobilize) shape with standard Token characteristics
        let zurgo = json!({
            "op": "choose_attacking_token_destinations",
            "player": "$controller",
            "name": "Warrior",
            "quantity": 1,
            "characteristics": {
                "colors": ["R"],
                "literal_token_name_version": 1,
                "power": "1",
                "toughness": "1",
                "type_line": "Token Creature \u{2014} Warrior"
            }
        });
        let zurgo_op = lower_choose_attacking_token_destinations(
            &ctx,
            zurgo.as_object().unwrap(),
            &[],
            &mut derivs,
        )
        .expect("zurgo mobilize should lower");
        assert!(matches!(
            zurgo_op,
            Operation::ChooseAttackingTokenDestinations {
                source: AttackingTokenSource::Fixed { .. },
                amount: AmountExpr::Fixed(1),
                tapped: true,
                cleanup: Some(TokenCleanup::SacrificeAtEndStep),
                destination_scope: AttackDestinationScope::OpponentPlayerOrPlaneswalker,
                declared_defender_token: false,
                other_attacker_token_result: false,
            }
        ));
        assert!(
            lower_choose_attacking_token_destinations(
                &ctx,
                zurgo.as_object().unwrap(),
                &[TargetRequirement::Creature],
                &mut derivs,
            )
            .unwrap_err()
            .message
            .contains("targets")
        );
    }

    #[test]
    fn create_distributed_tokens_rejects_unrepresented_variants_closed() {
        let (rec, prog) = test_record_program(
            "permanent.leave.self",
            "battlefield",
            vec!["token.creation.linked_exile_owner_mana_value"],
        );
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        // Skyclave Apparition (d90af00a-d322-4265-9954-7b1e80702e18)
        let skyclave = json!({
            "op": "create_distributed_tokens",
            "binding_id": "ability-exile:87399790b81a8c04cfb3ed9d",
            "linked_exile_owner_token_version": 1
        });
        assert!(
            lower_create_distributed_tokens(
                &ctx,
                skyclave.as_object().unwrap(),
                &[],
                &mut derivs,
            )
            .unwrap_err()
            .message
            .contains("linked_exile_owner_token_version")
        );

        // Death by Dragons (each_player_except_target)
        let dragon = json!({
            "op": "create_distributed_tokens",
            "controller": "$controller",
            "scope": "each_player_except_target",
            "target": "$target.0",
            "token": {
                "op": "create_token",
                "controller": "$controller",
                "name": "Dragon Token",
                "quantity": 1,
                "characteristics": {
                    "type_line": "Token Creature \u{2014} Dragon",
                    "colors": ["R"],
                    "power": "5",
                    "toughness": "5",
                    "keywords": ["Flying"],
                    "literal_token_name_version": 1
                }
            }
        });
        assert!(
            lower_create_distributed_tokens(
                &ctx,
                dragon.as_object().unwrap(),
                &[TargetRequirement::Player],
                &mut derivs,
            )
            .unwrap_err()
            .message
            .contains("AllPlayersExceptTarget")
        );
    }
}
