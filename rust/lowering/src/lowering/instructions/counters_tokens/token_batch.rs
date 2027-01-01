//! Wave-9 token-batch, token-then-counters, and distributed-token lowering helpers
//! (split verbatim from `w9_tokens_batch.rs`).

use std::fmt::Write as _;

use ring::digest::{SHA256, digest};
use serde::Serialize;
use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{TokenCopyBatchSubjects, Operation, RecipientRef};
use _np_rules_native::game::artifacts::instruction_path::{InstructionBranch, InstructionPath};
use _np_rules_native::game::artifacts::quantity::AmountExpr;
use _np_rules_native::game::artifacts::TokenDefinition;

use crate::lowering::context::{
    LoweringContext,
    LoweringError,
    LoweringResult,
    allow_keys,
    as_u16,
    err,
    require_keys,
    str_field,
};
use crate::lowering::quantities::lower_amount;
use crate::lowering::tokens::{extract_token_creation_options, lower_fixed_token};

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

const DISTRIBUTED_SCOPES: &[&str] = &[
    "each_player",
    "each_opponent",
    "controller_and_target_opponent",
    "each_player_except_target",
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
/// - Copy-batch shapes outside the three supported controller scopes.
/// - Extra top-level keys (e.g., `depleted_pilot_counter_amount` on *Reckoner Bankbuster*).
/// - Unrepresented dynamic quantities (e.g., `source_entry_x_amount` on *Farmer Cotton*).
/// - Non-lossless `ability_fragments` (e.g., `crew_power_bonus`).
/// - Non-empty `targets` or `controller != "$controller"`.
pub(crate) fn lower_create_token_batch(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if str_field(map, "op") != Some("create_token_batch") {
        return Err(err("create_token_batch received unexpected `op`"));
    }
    if map.contains_key("copy_batch") {
        return lower_controlled_token_copies(ctx, map, targets);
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
            let amount = lower_batch_entry_amount(ctx, &qty_val)?;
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

    let entry_x_cohort = is_sequence && raw_tokens.iter().any(|token|
        token["quantity"]["kind"].as_str() == Some("source_entry_x_amount"));
    if entry_x_cohort {
        if ctx.schema_version < 6 || ctx.has_instruction_children() || ctx.current_mode.is_some()
            || ability.event != "permanent.enter.self" || ability.active_zone != "battlefield"
            || !matches!(ability.effects.as_slice(), [effect] if effect.as_object() == Some(map))
            || !ability.has_capability("quantity_expression.source_entry_x")
            || !ability.has_capability("token.creation.fixed_definition")
        {
            return Err(err("entry-X token cohort requires one exact self-entry trigger"));
        }
        let cohort = Operation::EntryXTokenCohort { body: body.clone() };
        cohort.validate().map_err(|error| err(error.detail))?;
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

    if entry_x_cohort {
        Ok(Operation::EntryXTokenCohort { body })
    } else if body.len() == 1 {
        Ok(body.pop().expect("len checked == 1"))
    } else {
        Ok(Operation::Sequence { body })
    }
}

fn lower_batch_entry_amount(ctx: &LoweringContext<'_>, raw: &Value) -> LoweringResult<AmountExpr> {
    if raw.get("kind").and_then(Value::as_str) == Some("source_entry_x_amount") {
        return super::super::helpers::lower_batch_amount(ctx, raw, "quantity");
    }
    lower_amount(raw, ctx.schema_version)
}

fn lower_controlled_token_copies(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    ctx.require_version(6, "controlled token copies")?;
    let descriptor = map["copy_batch"].as_object()
        .ok_or_else(|| err("copy_batch must be an object"))?;
    let (subjects, event, zone) = match (
        str_field(descriptor, "kind"), descriptor.get("schema_version").and_then(as_u16),
    ) {
        (Some("controller_tokens"), Some(1)) =>
            (TokenCopyBatchSubjects::Tokens, "resolve", "stack"),
        (Some("controller_creature_tokens"), Some(6)) =>
            (TokenCopyBatchSubjects::CreatureTokens, "activate", "battlefield"),
        (Some("controller_nontoken_creatures"), Some(1)) =>
            (TokenCopyBatchSubjects::NontokenCreaturesWithoutLegendary, "resolve", "stack"),
        (Some("controller_artifact_creatures"), Some(1)) =>
            (TokenCopyBatchSubjects::ControlledArtifactCreatures, "resolve", "stack"),
        _ => return Err(validate_copy_batch_and_explain(map)),
    };
    let fail = || err("controlled token copy batch has an unexpected source or operand");
    let ability = ctx.current_ability.ok_or_else(fail)?;
    if map.len() != 3 || descriptor.len() != 2 || str_field(map, "controller") != Some("$controller")
        || !targets.is_empty() || ctx.instruction_child_depth != 0 || ctx.current_mode.is_some()
        || ability.event != event || ability.active_zone != zone || !ability.modes.is_empty()
        || !matches!(ability.effects.as_slice(), [node] if node.as_object() == Some(map))
        || !ctx.has_capability("token.creation.current_battlefield_copy_batch")
        || !ctx.has_capability("token.creation.fixed_copy")
    {
        return Err(fail());
    }
    if subjects == TokenCopyBatchSubjects::ControlledArtifactCreatures
        && (ability.target_schema.is_some()
            || crate::lowering::cast_permissions::overload_mana(ctx, ability)?.is_none())
    {
        return Err(err("controlled artifact creature copies require their checked, targetless Overload body"));
    }
    Ok(Operation::CreateTokenCopyBatch { subjects })
}

pub(crate) fn lower_announced_opponent_copy_batch(
    ctx: &LoweringContext<'_>,
    effect: &Value,
    targets: &[TargetRequirement],
    groups: &[_np_rules_native::game::artifacts::action_targets::TargetGroup],
) -> LoweringResult<Operation> {
    let fail = || err("announced copy batch requires one retained creature per opposing controller");
    let ability = ctx.current_ability.ok_or_else(fail)?;
    if ctx.schema_version < 6 || ability.event != "resolve" || ability.active_zone != "stack"
        || !targets.is_empty() || ctx.has_instruction_children() || ctx.current_mode.is_some()
        || groups != [TokenCopyBatchSubjects::opposing_creature_group()]
        || ![
            "token.creation.announced_opponent_copy_batch", "token.creation.current_battlefield_copy_batch",
            "token.creation.fixed_copy", "target.set.one_per_player", "target.revalidate_resolution",
        ].into_iter().all(|cap| ctx.has_capability(cap))
        || ability.effects.as_slice() != std::slice::from_ref(effect)
        || ability.target_schema.as_ref() != Some(&serde_json::json!({
            "categories":["permanent"], "zones":["battlefield"], "types_any":["creature"],
            "controller_relation":"opponent", "distinct_controllers":true, "retain_controller":true,
            "count_parameter":{"parameter":"any_number","schema_version":2,"selection":"up_to"}
        }))
        || effect != &serde_json::json!({
            "op":"create_token_batch", "controller":"$controller",
            "copy_batch":{"kind":"announced_opponent_creatures","schema_version":2}
        })
    {
        return Err(fail());
    }
    Ok(Operation::CreateTokenCopyBatch { subjects: TokenCopyBatchSubjects::AnnouncedOpposingCreatures })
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
pub(crate) fn lower_create_token_then_counters(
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
/// - `each_player_except_target` creates one token simultaneously for every other player.
/// - `creator_query` (1 hit: *Fade from History*) — fails closed.
/// - `linked_exile_owner_token_version` (1 hit: *Skyclave Apparition*) — fails closed.
pub(crate) fn lower_create_distributed_tokens(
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
    let except_target = scope == "each_player_except_target";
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
            ctx.require_version(6, "create_distributed_tokens (scope=each_player_except_target)")?;
            if str_field(map, "target") != Some("$target.0")
                || targets != [TargetRequirement::Player]
                || !ctx.current_ability.is_some_and(|ability| {
                    ability.event == "resolve" && ability.active_zone == "stack"
                        && ability.effects.len() == 1 && ability.modes.is_empty()
                        && ability.has_capability("token.creation.fixed_distributed")
                })
            {
                return Err(err("token recipient exclusion requires a resolving spell and one player target"));
            }
            RecipientRef::AllPlayersExceptTarget { slot: 0 }
        }
        _ => unreachable!(),
    };

    for key in map.keys() {
        let allowed = if controller_and_target_opponent || except_target {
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
    } else if !except_target && !targets.is_empty() {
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

    if except_target && (qty_val.as_u64() != Some(1) || tapped || attacking || cleanup.is_some()) {
        return Err(err("token recipient exclusion requires exactly one ordinary token for each other player"));
    }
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


#[derive(Serialize)]
struct NestedTokenAddress<'a> {
    kind: &'static str,
    ability: &'a str,
    path: &'a InstructionPath,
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

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::tokens::earthbend::lower_earthbend_land;
    use crate::lowering::tokens::incubate::lower_incubate;
    // Match the same handler registered for the populate opcode.
    use crate::lowering::instructions::counters_tokens::lower_populate;
    use crate::lowering::tokens::roles::lower_create_role_token;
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
    fn announced_copy_batch_preserves_the_distinct_retained_opponent_group() {
        let (record, mut program) = test_record_program("resolve", "stack", vec![
            "token.creation.announced_opponent_copy_batch", "token.creation.current_battlefield_copy_batch",
            "token.creation.fixed_copy", "target.set.one_per_player", "target.revalidate_resolution",
        ]);
        let effect = json!({"op":"create_token_batch","controller":"$controller","copy_batch":{
            "kind":"announced_opponent_creatures","schema_version":2
        }});
        program.abilities[0].effects = vec![effect.clone()];
        program.abilities[0].target_schema = Some(json!({
            "categories":["permanent"], "zones":["battlefield"], "types_any":["creature"],
            "controller_relation":"opponent", "distinct_controllers":true, "retain_controller":true,
            "count_parameter":{"parameter":"any_number","schema_version":2,"selection":"up_to"}
        }));
        let check = |program: &CardProgram| {
            let ability = &program.abilities[0];
            let ctx = LoweringContext::new(&record, program, 6).for_ability(ability).unwrap().for_instruction(0);
            let groups = crate::lowering::targets::lower_target_groups(&ctx, ability.target_schema.as_ref().unwrap())?;
            crate::lowering::instructions::lower_instruction_with_groups(&ctx, &ability.effects[0], &[], &groups, &mut vec![])
        };
        assert_eq!(check(&program).unwrap(), Operation::CreateTokenCopyBatch {
            subjects: TokenCopyBatchSubjects::AnnouncedOpposingCreatures,
        });
        program.abilities[0].target_schema.as_mut().unwrap()["retain_controller"] = json!(false);
        assert!(check(&program).is_err());
    }

    #[test]
    fn controlled_token_copy_batches_keep_their_exact_selector_and_authority() {
        for (kind, version, event, zone, subjects) in [
            ("controller_tokens", 1, "resolve", "stack", TokenCopyBatchSubjects::Tokens),
            ("controller_creature_tokens", 6, "activate", "battlefield", TokenCopyBatchSubjects::CreatureTokens),
            ("controller_nontoken_creatures", 1, "resolve", "stack", TokenCopyBatchSubjects::NontokenCreaturesWithoutLegendary),
        ] {
            let node = json!({"op": "create_token_batch", "controller": "$controller",
                "copy_batch": {"kind": kind, "schema_version": version}});
            let (record, mut program) = test_record_program(event, zone,
                vec!["token.creation.current_battlefield_copy_batch", "token.creation.fixed_copy"]);
            program.abilities[0].effects = vec![node.clone()];
            let check = |program: &CardProgram, node: &Value, targets: &[TargetRequirement]| {
                let ctx = LoweringContext::new(&record, program, 6)
                    .for_ability(&program.abilities[0]).unwrap().for_instruction(0);
                lower_create_token_batch(&ctx, node.as_object().unwrap(), targets, &mut vec![])
            };
            assert_eq!(check(&program, &node, &[]).unwrap(),
                Operation::CreateTokenCopyBatch { subjects });
            assert!(check(&program, &node, &[TargetRequirement::Creature]).is_err());
            for (field, value) in [("/controller", json!("$opponent")),
                ("/copy_batch/schema_version", json!(99))] {
                let mut malformed = node.clone();
                *malformed.pointer_mut(field).unwrap() = value;
                program.abilities[0].effects = vec![malformed.clone()];
                assert!(check(&program, &malformed, &[]).is_err());
            }
            program.abilities[0].effects = vec![node.clone()];
            program.abilities[0].active_zone = "graveyard".into();
            assert!(check(&program, &node, &[]).is_err());
        }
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
            "copy_batch": { "kind": "opposing_permanent_pair", "schema_version": 10 }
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
        assert!(msg.contains("source_entry_x"));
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
        assert_eq!(
            lower_create_role_token(
                &ctx,
                role.as_object().unwrap(),
                &[TargetRequirement::Creature],
                &mut Vec::new()
            )
            .unwrap_err()
            .message,
            r#"create_role_token.characteristics is missing required key "ability_fragments""#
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
        assert!(matches!(
            lower_earthbend_land(&ctx, earthbend.as_object().unwrap(), &[], &mut Vec::new())
                .expect("schema-v6 earthbend_land lowers directly to Operation::Earthbend"),
            Operation::Earthbend {
                target: 0,
                amount: AmountExpr::Fixed(2),
            }
        ));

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

        // Sundering Growth's destroy clause supplies the ability's target.
        let mut sundering_growth = program.clone();
        let ability = &mut sundering_growth.abilities[0];
        ability.target_schema = Some(json!({
            "categories": ["permanent"], "count": 1,
            "types_any": ["artifact", "enchantment"], "zones": ["battlefield"]
        }));
        ability.effects = vec![json!({"card": "$target.0", "op": "destroy"}), populate.clone()];
        let base = LoweringContext::new(&record, &sundering_growth, 6);
        let sundering_ctx = base.for_ability(&sundering_growth.abilities[0]).unwrap()
            .for_instruction(1);
        let targets = [TargetRequirement::Object {
            predicate: _np_rules_native::game::artifacts::ObjectPredicate {
                zones: vec![_np_rules_native::game::state::Zone::Battlefield],
                types_any: vec![CardType::Artifact, CardType::Enchantment],
                ..Default::default()
            },
        }];
        assert_eq!(
            lower_populate(&sundering_ctx, populate.as_object().unwrap(), &targets, &mut Vec::new())
                .unwrap(),
            Operation::Populate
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
            .contains("unexpected instruction fields: got {\"count\", \"op\", \"schema_version\"}, expected [\"op\"]")
        );

        let pop_ghired = json!({ "op": "populate", "attacking": true });
        assert!(
            lower_populate(&ctx, pop_ghired.as_object().unwrap(), &[], &mut Vec::new())
                .unwrap_err()
                .message
                .contains("unexpected instruction fields: got {\"attacking\", \"op\"}, expected [\"op\"]")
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
            .contains("unexpected instruction fields: got {\"op\", \"schema_version\"}, expected [\"op\"]")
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
        let mut dragon = json!({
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
        assert!(lower_create_distributed_tokens(
            &ctx, dragon.as_object().unwrap(), &[TargetRequirement::Player], &mut derivs,
        ).is_err());
        let (rec, mut prog) = test_record_program(
            "resolve",
            "stack",
            vec![
                "combat.block.flying",
                "target.revalidate_resolution",
                "token.creation.fixed_definition",
                "token.creation.fixed_distributed",
            ],
        );
        prog.abilities[0].effects = vec![dragon.clone()];
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap().for_instruction(0);
        assert!(matches!(lower_create_distributed_tokens(
            &ctx, dragon.as_object().unwrap(), &[TargetRequirement::Player], &mut derivs,
        ).unwrap(), Operation::CreateToken {
            count: 1, recipient: Some(RecipientRef::AllPlayersExceptTarget { slot: 0 }), ..
        }));
        let mut missing_definition = prog.clone();
        missing_definition.abilities[0].capability_dependencies
            .retain(|capability| capability != "token.creation.fixed_definition");
        let missing_ctx = LoweringContext::new(&rec, &missing_definition, 6)
            .for_ability(&missing_definition.abilities[0]).unwrap().for_instruction(0);
        assert!(lower_create_distributed_tokens(
            &missing_ctx, dragon.as_object().unwrap(), &[TargetRequirement::Player], &mut derivs,
        ).unwrap_err().message.contains("token.creation.fixed_definition"));
        dragon["target"] = json!("$target.1");
        assert!(lower_create_distributed_tokens(
            &ctx, dragon.as_object().unwrap(), &[TargetRequirement::Player], &mut derivs,
        ).is_err());
    }
}
