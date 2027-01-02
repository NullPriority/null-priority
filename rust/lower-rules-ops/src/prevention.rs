//! Strict lowering for Tier 1 and Tier 2a `create_damage_prevention_shield` effect nodes.
//!
//! Lowers directly into `Operation::CreateDamagePreventionShield` (schema v6+)
//! with zero mirror structs, zero card-name dispatch, closed `DamagePreventionScope`
//! parsing for Tier 2a filters, and fail-closed rejection of unknown scope keys
//! (including `kind: "source_entry_designation_scope"`), Tier 2b `next_instance`,
//! and all Tier 3 shapes (`chosen_source`, `aftermath`, `source_subject_version`, etc.).

#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
mod attached;
use serde_json::{Map, Value};

use np_card_program::artifacts::action_targets::TargetRequirement;
use np_card_program::artifacts::instruction::{
    CounterKind, DamagePreventionKind, DamagePreventionMode, DamagePreventionSubject,
    DamageRedirectionDestination, DamageRedirectionScope, Operation, ShieldAftermath,
};
use np_card_program::artifacts::prevention_scope::{
    DamagePreventionScope, ScopeControllerRelation, ScopeObjectRef, ScopeTargetKind,
};
use np_card_program::artifacts::quantity::{AmountExpr, BoundAmountRef};
use np_card_program::artifacts::{ManaColor, TokenDefinition};

use np_lowering_input::context::{LoweringContext, LoweringResult, err};

const ALLOWED_KEYS: &[&str] = &[
    "op",
    "source",
    "subject",
    "mode",
    "duration",
    "damage_kind",
    "amount",
    "application_group_id",
    "scope",
    "recipient_kind",
    "excluded_source_target",
    "excluded_source_target_version",
    "source_combat_direction",
    "source_subject_version",
    "chosen_source",
    "source_predicate",
    "source_next_instance_batch_version",
    "selector",
    "aftermath",
];

const ALLOWED_SCOPE_KEYS: &[&str] = &[
    "source_controller_relation",
    "target_controller_relation",
    "target_kinds",
    "source_characteristics_all",
    "source_characteristics_any",
    "source_characteristics_none",
    "source_colors_any",
    "source_colors_none",
    "target_characteristics_all",
    "target_characteristics_any",
    "target_characteristics_none",
    "target_colors_any",
    "source_ref",
    "target_ref",
    "excluded_source_ref",
    "excluded_target_ref",
    "source_power_max",
];

const TIER3_REJECTED_KEYS: &[&str] = &[
    "subject_binding_version",
    "source_controller_target",
    "source_controller_target_version",
    "target_source_next_damage_version",
    "triggered_ability",
    "base_amount",
    "kicked_amount",
    "kicker_sac_land_prevention_version",
];

fn validate_keys(map: &Map<String, Value>) -> LoweringResult<()> {
    for key in map.keys() {
        if TIER3_REJECTED_KEYS.contains(&key.as_str()) {
            return Err(err(format!(
                "unsupported Tier-3 damage prevention field `{key}`"
            )));
        }
        if !ALLOWED_KEYS.contains(&key.as_str()) {
            return Err(err(format!("unsupported damage prevention field `{key}`")));
        }
    }
    Ok(())
}

fn parse_damage_kind(map: &Map<String, Value>) -> LoweringResult<DamagePreventionKind> {
    match map.get("damage_kind") {
        None | Some(Value::Null) => Ok(DamagePreventionKind::Any),
        Some(value) => match value.as_str() {
            Some("any") => Ok(DamagePreventionKind::Any),
            Some("combat") => Ok(DamagePreventionKind::Combat),
            Some(other) => Err(err(format!(
                "unsupported damage prevention damage_kind `{other}`"
            ))),
            None => Err(err("damage prevention `damage_kind` must be a string")),
        },
    }
}

fn parse_subject(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    resolve_target_group_slot_ref: crate::ResolveTargetGroupSlotRefFn<'_>,
) -> LoweringResult<DamagePreventionSubject> {
    let raw = map
        .get("subject")
        .ok_or_else(|| err("damage prevention requires `subject` field"))?;
    let subject = raw
        .as_str()
        .ok_or_else(|| err("damage prevention `subject` must be a string"))?;
    match subject {
        "*" => Ok(DamagePreventionSubject::Any),
        "$controller" => Ok(DamagePreventionSubject::Controller),
        "$source" => Ok(DamagePreventionSubject::Source),
        "$source.zone_object" => match map.get("source_subject_version").and_then(Value::as_u64) {
            Some(1) | Some(2) => {
                if map.contains_key("source_combat_direction") {
                    return Err(err(
                        "unsupported Tier-3 damage prevention field `source_combat_direction`",
                    ));
                }
                Ok(DamagePreventionSubject::Source)
            }
            Some(3) => {
                if !map.contains_key("source_combat_direction") {
                    return Err(err(
                        "unsupported Tier-3 damage prevention field `source_subject_version`",
                    ));
                }
                match map.get("source_combat_direction").and_then(Value::as_str) {
                    Some("to") => Ok(DamagePreventionSubject::Source),
                    Some("from") => Ok(DamagePreventionSubject::Any),
                    Some(other) => Err(err(format!(
                        "unsupported damage prevention `source_combat_direction` value `{other}`"
                    ))),
                    None => Err(err(
                        "damage prevention `source_combat_direction` must be a string",
                    )),
                }
            }
            _ => Err(err(
                "unsupported Tier-3 damage prevention field `source_subject_version`",
            )),
        },
        "$target.0" => {
            if targets.is_empty() {
                return Err(err(
                    "damage prevention subject `$target.0` requires at least one target slot",
                ));
            }
            Ok(DamagePreventionSubject::Target { slot: 0 })
        }
        group if map.get("op").and_then(Value::as_str) == Some("create_damage_prevention_shield")
            && group.starts_with("$target_group.") =>
        {
            Ok(DamagePreventionSubject::Target {
                slot: prevention_creature_slot(ctx, group, targets, resolve_target_group_slot_ref)?,
            })
        }
        other => Err(err(format!(
            "unsupported damage prevention subject `{other}`"
        ))),
    }
}

fn prevention_creature_slot(
    ctx: &LoweringContext<'_>,
    reference: &str,
    targets: &[TargetRequirement],
    resolve_target_group_slot_ref: crate::ResolveTargetGroupSlotRefFn<'_>,
) -> LoweringResult<u8> {
    if ctx.schema_version < 6 || !np_lowering_input::context::is_spell_source(ctx)
        || ctx.current_mode.is_some()
        || !ctx.has_capability("damage.prevention.persistent_amount")
        || !ctx.has_capability("target.revalidate_resolution")
    {
        return Err(err("grouped prevention requires its checked resolving spell target"));
    }
    let slot = resolve_target_group_slot_ref(ctx, reference, targets)?;
    if !np_lower_targets::targets::is_creature_target_list(std::slice::from_ref(&targets[usize::from(slot)])) {
        return Err(err("grouped prevention needs a battlefield creature"));
    }
    Ok(slot)
}

fn parse_amount(ctx: &LoweringContext<'_>, value: &Value) -> LoweringResult<AmountExpr> {
    if let Some(var) = value.as_str() {
        return match var {
            "$x" => {
                let activated = ctx.schema_version >= 6 && ctx.current_ability.is_some_and(|ability| {
                    ability.event == "activate" && ability.active_zone == "battlefield"
                        && ability.has_capability("activation.mana_cost.announced_x")
                        && ability.has_capability("damage.prevention.persistent_amount")
                        && ability.cost_schema.as_ref().is_some_and(|cost|
                            cost["announced_x_symbols"] == 2 && cost["tap_source"] == true)
                        && ability.effects == [serde_json::json!({
                            "op":"create_damage_prevention_shield","source":"$source",
                            "subject":"$target.0","amount":"$x","mode":"amount",
                            "duration":"until_end_of_turn",
                        })]
                });
                if !np_lowering_input::context::is_spell_source(ctx) && !activated {
                    return Err(err("announced X shield requires its exact spell or two-X tap activation"));
                }
                Ok(AmountExpr::Captured(BoundAmountRef::AnnouncedX))
            }
            other => Err(err(format!(
                "unsupported damage prevention amount binding `{other}`"
            ))),
        };
    }
    let raw = value
        .as_i64()
        .ok_or_else(|| err("damage prevention `amount` must be a positive integer or `$x`"))?;
    let amount =
        i32::try_from(raw).map_err(|_| err("damage prevention `amount` exceeds i32 range"))?;
    if amount <= 0 {
        return Err(err("damage prevention `amount` must be positive"));
    }
    Ok(AmountExpr::Fixed(amount))
}

fn parse_mode(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    subject: DamagePreventionSubject,
    bound_next_batch: bool,
) -> LoweringResult<DamagePreventionMode> {
    let mode = map
        .get("mode")
        .and_then(Value::as_str)
        .ok_or_else(|| err("damage prevention requires a string `mode` field"))?;
    match mode {
        "all" => {
            if map.contains_key("amount") {
                return Err(err(
                    "damage prevention mode `all` must not specify `amount`",
                ));
            }
            Ok(DamagePreventionMode::All)
        }
        "amount" => {
            if subject == DamagePreventionSubject::Any {
                return Err(err(
                    "finite damage prevention shield requires a single recipient, not `*`",
                ));
            }
            let raw = map
                .get("amount")
                .ok_or_else(|| err("damage prevention mode `amount` requires `amount` field"))?;
            Ok(DamagePreventionMode::Amount {
                amount: parse_amount(ctx, raw)?,
            })
        }
        "next_instance" => {
            if bound_next_batch || (subject == DamagePreventionSubject::Any
                && map.contains_key("chosen_source")
                && map.get("source_next_instance_batch_version").and_then(Value::as_u64) == Some(1)
                && map.contains_key("aftermath")
                && matches!(
                    map.get("damage_kind").and_then(Value::as_str),
                    None | Some("any")
                ))
            {
                Ok(DamagePreventionMode::NextInstance)
            } else {
                Err(err(
                    "damage prevention mode `next_instance` is not yet supported",
                ))
            }
        }
        other => Err(err(format!("unsupported damage prevention mode `{other}`"))),
    }
}

fn parse_application_group(map: &Map<String, Value>) -> LoweringResult<Option<String>> {
    match map.get("application_group_id") {
        None | Some(Value::Null) => Ok(None),
        Some(value) => match value.as_str() {
            Some("$stack") => Ok(Some("$stack".to_string())),
            Some(other) => Err(err(format!(
                "unsupported damage prevention application_group_id `{other}`"
            ))),
            None => Err(err(
                "damage prevention `application_group_id` must be a string",
            )),
        },
    }
}

fn parse_controller_relation(
    value: &Value,
    field: &str,
) -> LoweringResult<ScopeControllerRelation> {
    match value.as_str() {
        Some("any") => Ok(ScopeControllerRelation::Any),
        Some("source_controller") => Ok(ScopeControllerRelation::SourceController),
        Some("opponent") => Ok(ScopeControllerRelation::Opponent),
        Some(other) => Err(err(format!(
            "unsupported damage prevention scope `{field}` value `{other}`"
        ))),
        None => Err(err(format!(
            "damage prevention scope `{field}` must be a string"
        ))),
    }
}

fn parse_target_kinds(value: &Value) -> LoweringResult<Vec<ScopeTargetKind>> {
    let items = value
        .as_array()
        .ok_or_else(|| err("damage prevention scope `target_kinds` must be an array"))?;
    let mut kinds = Vec::with_capacity(items.len());
    for item in items {
        let kind = match item.as_str() {
            Some("player") => ScopeTargetKind::Player,
            Some("permanent") => ScopeTargetKind::Permanent,
            Some(other) => {
                return Err(err(format!(
                    "unsupported damage prevention scope target_kind `{other}`"
                )));
            }
            None => {
                return Err(err(
                    "damage prevention scope `target_kinds` entries must be strings",
                ));
            }
        };
        kinds.push(kind);
    }
    kinds.sort();
    kinds.dedup();
    Ok(kinds)
}

fn parse_scope_colors(value: &Value, field: &str) -> LoweringResult<Vec<ManaColor>> {
    let items = value.as_array().ok_or_else(|| {
        err(format!(
            "damage prevention scope `{field}` must be an array"
        ))
    })?;
    let mut colors = Vec::with_capacity(items.len());
    for item in items {
        let color = match item.as_str() {
            Some("W") => ManaColor::White,
            Some("U") => ManaColor::Blue,
            Some("B") => ManaColor::Black,
            Some("R") => ManaColor::Red,
            Some("G") => ManaColor::Green,
            Some(other) => {
                return Err(err(format!(
                    "unsupported damage prevention scope `{field}` color `{other}`"
                )));
            }
            None => {
                return Err(err(format!(
                    "damage prevention scope `{field}` entries must be strings"
                )));
            }
        };
        colors.push(color);
    }
    colors.sort();
    colors.dedup();
    Ok(colors)
}

fn parse_characteristic_tokens(value: &Value, field: &str) -> LoweringResult<Vec<String>> {
    let items = value.as_array().ok_or_else(|| {
        err(format!(
            "damage prevention scope `{field}` must be an array"
        ))
    })?;
    let mut tokens = Vec::with_capacity(items.len());
    for item in items {
        let raw = item.as_str().ok_or_else(|| {
            err(format!(
                "damage prevention scope `{field}` entries must be strings"
            ))
        })?;
        let normalized = raw.to_ascii_lowercase();
        if normalized.is_empty()
            || normalized.trim() != normalized
            || !normalized
                .bytes()
                .all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || b == b'_' || b == b'-')
        {
            return Err(err(format!(
                "invalid damage prevention scope `{field}` token `{raw}`"
            )));
        }
        tokens.push(normalized);
    }
    tokens.sort();
    tokens.dedup();
    Ok(tokens)
}

fn parse_scope_object_ref(
    value: &Value,
    field: &str,
    targets: &[TargetRequirement],
) -> LoweringResult<ScopeObjectRef> {
    match value.as_str() {
        Some("$source") => Ok(ScopeObjectRef::Source),
        Some("$target.0") => {
            if targets.is_empty() {
                return Err(err(format!(
                    "damage prevention scope `{field}` `$target.0` requires at least one target slot"
                )));
            }
            Ok(ScopeObjectRef::Target { slot: 0 })
        }
        Some(other) => Err(err(format!(
            "unsupported damage prevention scope `{field}` ref `{other}`"
        ))),
        None => Err(err(format!(
            "damage prevention scope `{field}` must be a string"
        ))),
    }
}

fn parse_source_power_max(value: &Value) -> LoweringResult<i32> {
    let raw = value
        .as_i64()
        .ok_or_else(|| err("damage prevention scope `source_power_max` must be an integer"))?;
    let max_power = i32::try_from(raw)
        .map_err(|_| err("damage prevention scope `source_power_max` exceeds i32 range"))?;
    if max_power < 0 {
        return Err(err(
            "damage prevention scope `source_power_max` must be nonnegative",
        ));
    }
    Ok(max_power)
}

fn parse_scope(
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Option<DamagePreventionScope>> {
    let Some(raw_scope) = map.get("scope") else {
        return Ok(None);
    };
    let scope_map = raw_scope
        .as_object()
        .ok_or_else(|| err("damage prevention `scope` must be an object"))?;
    for key in scope_map.keys() {
        if !ALLOWED_SCOPE_KEYS.contains(&key.as_str()) {
            return Err(err(format!(
                "unsupported damage prevention scope field `{key}`"
            )));
        }
    }

    let mut scope = DamagePreventionScope::default();
    if let Some(value) = scope_map.get("source_controller_relation") {
        scope.source_controller_relation =
            parse_controller_relation(value, "source_controller_relation")?;
    }
    if let Some(value) = scope_map.get("target_controller_relation") {
        scope.target_controller_relation =
            parse_controller_relation(value, "target_controller_relation")?;
    }
    if let Some(value) = scope_map.get("target_kinds") {
        scope.target_kinds = parse_target_kinds(value)?;
    }
    if let Some(value) = scope_map.get("source_characteristics_all") {
        scope.source_characteristics_all =
            parse_characteristic_tokens(value, "source_characteristics_all")?;
    }
    if let Some(value) = scope_map.get("source_characteristics_any") {
        scope.source_characteristics_any =
            parse_characteristic_tokens(value, "source_characteristics_any")?;
    }
    if let Some(value) = scope_map.get("source_characteristics_none") {
        scope.source_characteristics_none =
            parse_characteristic_tokens(value, "source_characteristics_none")?;
    }
    if let Some(value) = scope_map.get("source_colors_any") {
        scope.source_colors_any = parse_scope_colors(value, "source_colors_any")?;
    }
    if let Some(value) = scope_map.get("source_colors_none") {
        scope.source_colors_none = parse_scope_colors(value, "source_colors_none")?;
    }
    if let Some(value) = scope_map.get("target_characteristics_all") {
        scope.target_characteristics_all =
            parse_characteristic_tokens(value, "target_characteristics_all")?;
    }
    if let Some(value) = scope_map.get("target_characteristics_any") {
        scope.target_characteristics_any =
            parse_characteristic_tokens(value, "target_characteristics_any")?;
    }
    if let Some(value) = scope_map.get("target_characteristics_none") {
        scope.target_characteristics_none =
            parse_characteristic_tokens(value, "target_characteristics_none")?;
    }
    if let Some(value) = scope_map.get("target_colors_any") {
        scope.target_colors_any = parse_scope_colors(value, "target_colors_any")?;
    }
    if let Some(value) = scope_map.get("source_ref").filter(|v| !v.is_null()) {
        scope.source_ref = Some(parse_scope_object_ref(value, "source_ref", targets)?);
    }
    if let Some(value) = scope_map.get("target_ref").filter(|v| !v.is_null()) {
        scope.target_ref = Some(parse_scope_object_ref(value, "target_ref", targets)?);
    }
    if let Some(value) = scope_map
        .get("excluded_source_ref")
        .filter(|v| !v.is_null())
    {
        scope.excluded_source_ref = Some(parse_scope_object_ref(
            value,
            "excluded_source_ref",
            targets,
        )?);
    }
    if let Some(value) = scope_map
        .get("excluded_target_ref")
        .filter(|v| !v.is_null())
    {
        scope.excluded_target_ref = Some(parse_scope_object_ref(
            value,
            "excluded_target_ref",
            targets,
        )?);
    }
    if let Some(value) = scope_map.get("source_power_max").filter(|v| !v.is_null()) {
        scope.source_power_max = Some(parse_source_power_max(value)?);
    }

    scope
        .validate()
        .map_err(|error| err(format!("invalid damage prevention scope: {error}")))?;
    Ok(Some(scope))
}

/// Lower a `create_damage_prevention_shield` effect node into
/// `Operation::CreateDamagePreventionShield`.
fn check_exact_keys(
    obj: &Map<String, Value>,
    required: &[&str],
    optional: &[&str],
    label: &str,
) -> LoweringResult<()> {
    for key in required {
        if !obj.contains_key(*key) {
            return Err(err(format!("{label} missing required field `{key}`")));
        }
    }
    for key in obj.keys() {
        if !required.contains(&key.as_str()) && !optional.contains(&key.as_str()) {
            return Err(err(format!("{label} has unsupported field `{key}`")));
        }
    }
    Ok(())
}

fn parse_positive_u32(val: &Value, label: &str) -> LoweringResult<u32> {
    let raw = val
        .as_u64()
        .ok_or_else(|| err(format!("{label} must be a positive integer")))?;
    let parsed = u32::try_from(raw).map_err(|_| err(format!("{label} exceeds u32 range")))?;
    if parsed == 0 {
        return Err(err(format!("{label} must be positive")));
    }
    Ok(parsed)
}

fn parse_aftermath(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    subject: DamagePreventionSubject,
    derivatives: &mut Vec<TokenDefinition>,
    lower_fixed_token: crate::LowerFixedTokenFn<'_>,
) -> LoweringResult<Option<ShieldAftermath>> {
    let Some(raw) = map.get("aftermath") else {
        return Ok(None);
    };
    let items = raw
        .as_array()
        .ok_or_else(|| err("unsupported Tier-3 damage prevention field `aftermath`"))?;
    let [item] = items.as_slice() else {
        return Err(err(
            "damage prevention `aftermath` must contain exactly one entry",
        ));
    };
    let obj = item
        .as_object()
        .ok_or_else(|| err("damage prevention `aftermath` entry must be an object"))?;
    let kind = obj
        .get("kind")
        .and_then(Value::as_str)
        .ok_or_else(|| err("damage prevention `aftermath` entry requires string `kind`"))?;
    let aftermath = match kind {
        "gain_life" => {
            check_exact_keys(
                obj,
                &["kind", "fixed_amount", "per_prevented", "player"],
                &[],
                "damage prevention gain_life aftermath",
            )?;
            if obj["fixed_amount"].as_u64() != Some(0) {
                return Err(err(
                    "damage prevention gain_life aftermath requires `fixed_amount` == 0",
                ));
            }
            let per_prevented = parse_positive_u32(
                &obj["per_prevented"],
                "damage prevention gain_life aftermath `per_prevented`",
            )?;
            if per_prevented != 1 {
                return Err(err(
                    "damage prevention gain_life aftermath currently requires `per_prevented` == 1",
                ));
            }
            if obj["player"].as_str() != Some("$controller") {
                return Err(err(
                    "damage prevention gain_life aftermath requires `player` == `$controller`",
                ));
            }
            ShieldAftermath::GainLifeToController { per_prevented }
        }
        "place_counters" => {
            check_exact_keys(
                obj,
                &[
                    "kind",
                    "counter_name",
                    "fixed_amount",
                    "per_prevented",
                    "placing_player",
                    "subject",
                ],
                &["schema_version"],
                "damage prevention place_counters aftermath",
            )?;
            if let Some(sv) = obj.get("schema_version")
                && sv.as_u64() != Some(2)
            {
                return Err(err(
                    "unsupported damage prevention place_counters aftermath `schema_version`",
                ));
            }
            if obj["fixed_amount"].as_u64() != Some(0) {
                return Err(err(
                    "damage prevention place_counters aftermath requires `fixed_amount` == 0",
                ));
            }
            let per_prevented = parse_positive_u32(
                &obj["per_prevented"],
                "damage prevention place_counters aftermath `per_prevented`",
            )?;
            if obj["placing_player"].as_str() != Some("$controller") {
                return Err(err(
                    "damage prevention place_counters aftermath requires `placing_player` == `$controller`",
                ));
            }
            let counter_name = obj["counter_name"].as_str().ok_or_else(|| {
                err("damage prevention place_counters aftermath `counter_name` must be a string")
            })?;
            let counter = CounterKind::for_name(counter_name).ok_or_else(|| {
                err(format!(
                    "damage prevention place_counters aftermath counter `{counter_name}` has no native CounterKind"
                ))
            })?;
            let shield_subject = map.get("subject").and_then(Value::as_str);
            if obj["subject"].as_str() != shield_subject
                || subject == DamagePreventionSubject::Any
            {
                return Err(err(
                    "damage prevention place_counters aftermath `subject` must match single-recipient shield subject",
                ));
            }
            ShieldAftermath::PutCountersOnRecipient {
                counter,
                per_prevented,
            }
        }
        "create_tokens" => {
            check_exact_keys(
                obj,
                &["kind", "name", "schema_version", "characteristics"],
                &[],
                "damage prevention create_tokens aftermath",
            )?;
            if obj["schema_version"].as_u64() != Some(1) {
                return Err(err(
                    "unsupported damage prevention create_tokens aftermath `schema_version`",
                ));
            }
            let synthetic = serde_json::json!({
                "op": "create_token",
                "controller": "$controller",
                "name": obj["name"],
                "quantity": 1,
                "characteristics": obj["characteristics"],
            });
            let token_def = lower_fixed_token(ctx, &synthetic)?;
            let token_id = token_def.id.clone();
            derivatives.push(token_def);
            ShieldAftermath::CreateTokens {
                token: token_id,
                per_prevented: 1,
            }
        }
        "deal_damage" => {
            check_exact_keys(
                obj,
                &[
                    "kind",
                    "fixed_amount",
                    "per_prevented",
                    "recipient",
                    "recipient_kind",
                    "source",
                ],
                &[],
                "damage prevention deal_damage aftermath",
            )?;
            if obj["fixed_amount"].as_u64() != Some(0) {
                return Err(err(
                    "damage prevention deal_damage aftermath requires `fixed_amount` == 0",
                ));
            }
            let per_prevented = parse_positive_u32(
                &obj["per_prevented"],
                "damage prevention deal_damage aftermath `per_prevented`",
            )?;
            if !obj["recipient"].is_null() {
                return Err(err(
                    "damage prevention deal_damage aftermath requires `recipient` == null",
                ));
            }
            if obj["recipient_kind"].as_str() != Some("prevented_source_creature_or_controller") {
                return Err(err(
                    "unsupported damage prevention deal_damage aftermath `recipient_kind`",
                ));
            }
            if obj["source"].as_str() != Some("$source") {
                return Err(err(
                    "damage prevention deal_damage aftermath requires `source` == `$source`",
                ));
            }
            ShieldAftermath::DealDamageToPreventedSourceCreatureOrController { per_prevented }
        }
        other => {
            return Err(err(format!(
                "unsupported damage prevention aftermath kind `{other}`"
            )));
        }
    };
    aftermath
        .validate(subject)
        .map_err(|e| err(e.to_string()))?;
    Ok(Some(aftermath))
}

fn exact_target_source_next_damage(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<bool> {
    if !map.contains_key("target_source_next_damage_version") {
        return Ok(false);
    }
    let fail = || err("next source damage shield needs its exact creature and preceding life result");
    let ability = ctx.current_ability.ok_or_else(fail)?;
    let [gain, shield] = ability.effects.as_slice() else { return Err(fail()) };
    let expected_gain = serde_json::json!({"op":"life","player":"$controller",
        "delta":{"kind":"scalar_effect_amount","origin":"target_characteristic","schema_version":1,
            "binding_id":null,"characteristic":"power","coefficient":1,"history_fact":null}});
    if !np_lowering_input::context::is_spell_source(ctx) || !np_lower_targets::targets::is_creature_target_list(targets)
        || ctx.current_mode.is_some() || ctx.has_instruction_children() || ctx.current_instruction_index != Some(1)
        || gain != &expected_gain || shield.as_object() != Some(map)
        || !["damage.prevention.persistent_amount","damage.prevention.target_source_next_instance",
            "life.change.effect","quantity_expression.scalar_effect_amount","target.revalidate_resolution"]
            .iter().all(|cap| ctx.has_capability(cap))
        || map.len() != 9 || map.get("chosen_source").and_then(Value::as_str) != Some("$target.0")
        || map.get("subject").and_then(Value::as_str) != Some("*")
        || map.get("mode").and_then(Value::as_str) != Some("next_instance")
        || map.get("source_next_instance_batch_version").and_then(Value::as_u64) != Some(2)
        || map.get("target_source_next_damage_version").and_then(Value::as_u64) != Some(1)
        || map.contains_key("aftermath") || map.contains_key("damage_kind")
        || !map.contains_key("source_predicate")
    {
        return Err(fail());
    }
    Ok(true)
}

fn lower_target_players_creature_combat(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    is_awaken_paid: crate::IsAwakenPaidFn<'_>,
) -> LoweringResult<Operation> {
    use serde_json::json;
    let fail = || err("target-player combat prevention requires its exact opponent and spell clause");
    let ability = ctx.current_ability.ok_or_else(fail)?;
    let awakened = map.get("source_controller_target").and_then(Value::as_str)
        == Some("$target_group.clause_0.0");
    if ctx.schema_version != 6 || !np_lowering_input::context::is_spell_source(ctx)
        || ctx.current_mode.is_some() || ctx.has_instruction_children()
        || ctx.current_instruction_index != Some(0)
        || ability.trust_level != "trusted" || ability.requires_arbiter
        || !ability.has_capability("damage.prevention.target_player_sources")
        || !ability.has_capability("damage.prevention.persistent_amount")
        || !ability.has_capability("target.revalidate_resolution")
        || ability.effects.first().and_then(Value::as_object) != Some(map)
        || json!({
            "op":"create_damage_prevention_shield","source":"$source","subject":"*",
            "mode":"all","damage_kind":"combat","duration":"until_end_of_turn",
            "source_controller_target": if awakened {"$target_group.clause_0.0"} else {"$target.0"},
            "source_controller_target_version":1
        }).as_object() != Some(map)
    {
        return Err(fail());
    }
    let target_matches = if awakened {
        matches!(targets, [TargetRequirement::OpponentPlayer, land] if land.is_battlefield_object())
            && is_awaken_paid(ctx, ability)?
    } else {
        targets == [TargetRequirement::OpponentPlayer] && ability.effects.len() == 1
    };
    if !target_matches {
        return Err(fail());
    }
    Ok(Operation::PreventCombatDamageFromTargetPlayersCreatures)
}

pub fn lower_create_damage_prevention_shield(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    resolve_target_group_slot_ref: crate::ResolveTargetGroupSlotRefFn<'_>,
    lower_fixed_token: crate::LowerFixedTokenFn<'_>,
    is_awaken_paid: crate::IsAwakenPaidFn<'_>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err(
            "create_damage_prevention_shield requires schema version 6+",
        ));
    }
    if map.contains_key("source_controller_target") {
        return lower_target_players_creature_combat(ctx, map, targets, is_awaken_paid);
    }
    if map.get("subject_binding_version").is_some() {
        if let Some(operation) = attached::lower_counter_shield(ctx, map, targets)? {
            return Ok(operation);
        }
    }
    let bound_next_batch = exact_target_source_next_damage(ctx, map, targets)?;
    let normalized = if bound_next_batch {
        let mut value = map.clone();
        value.remove("target_source_next_damage_version");
        Some(value)
    } else {
        None
    };
    let map = normalized.as_ref().unwrap_or(map);
    validate_keys(map)?;
    if map.get("op").and_then(Value::as_str) != Some("create_damage_prevention_shield") {
        return Err(err("expected `create_damage_prevention_shield` opcode"));
    }
    if map.get("source").and_then(Value::as_str) != Some("$source") {
        return Err(err(
            "create_damage_prevention_shield requires `source` to be `$source`",
        ));
    }
    if map.get("duration").and_then(Value::as_str) != Some("until_end_of_turn") {
        return Err(err(
            "create_damage_prevention_shield requires `duration` to be `until_end_of_turn`",
        ));
    }

    let source_pool = serde_json::json!({
        "op": "create_damage_prevention_shield", "source": "$source",
        "subject": "*", "mode": "amount", "amount": 1,
        "chosen_source": "$source", "duration": "until_end_of_turn"
    });
    if source_pool.as_object() == Some(map) {
        let exact_activation = ctx.current_ability.is_some_and(|ability| {
            ability.event == "activate" && ability.active_zone == "battlefield"
                && ability.has_capability("damage.prevention.persistent_amount")
                && ability.effects.as_slice() == std::slice::from_ref(&source_pool)
        });
        if !exact_activation || !targets.is_empty() || ctx.current_mode.is_some()
            || ctx.has_instruction_children() || ctx.current_instruction_index != Some(0)
        {
            return Err(err("shared source shield requires its exact untargeted battlefield activation"));
        }
        return Ok(Operation::CreateDamagePreventionShield {
            subject: DamagePreventionSubject::Any,
            mode: DamagePreventionMode::Amount { amount: AmountExpr::Fixed(1) },
            damage_kind: DamagePreventionKind::Any,
            application_group: None,
            scope: Some(DamagePreventionScope::only_source()),
            aftermath: None,
        });
    }

    if map.get("selector").and_then(|value| value.get("kind")).and_then(Value::as_str) == Some("shares_color_with") {
        return lower_shared_color_creature_shield(ctx, map, targets);
    }
    if let Some(selector) = map.get("selector") {
        if map.len() != 7
            || selector != &serde_json::json!({
                "kind": "current_creatures_and_players", "schema_version": 1
            })
            || map.get("subject").and_then(Value::as_str) != Some("*")
            || map.get("mode").and_then(Value::as_str) != Some("amount")
            || !targets.is_empty()
        {
            return Err(err("invalid current creature and player prevention descriptor"));
        }
        let subject = DamagePreventionSubject::CurrentCreaturesAndPlayers;
        let mode = parse_mode(ctx, map, subject, false)?;
        if !matches!(mode, DamagePreventionMode::Amount { amount: AmountExpr::Fixed(1..) }) {
            return Err(err("current creature and player shields require a positive fixed amount"));
        }
        return Ok(Operation::CreateDamagePreventionShield {
            subject,
            mode,
            damage_kind: DamagePreventionKind::Any,
            application_group: None,
            scope: None,
            aftermath: None,
        });
    }

    let damage_kind = parse_damage_kind(map)?;
    let subject = parse_subject(ctx, map, targets, resolve_target_group_slot_ref)?;
    let mode = parse_mode(ctx, map, subject, bound_next_batch)?;
    let application_group = parse_application_group(map)?;
    let mut scope = parse_scope(map, targets)?;
    if map.contains_key("source_next_instance_batch_version")
        && (!matches!(mode, DamagePreventionMode::NextInstance)
            || (map.get("source_next_instance_batch_version").and_then(Value::as_u64) != Some(1)
                && !bound_next_batch))
    {
        return Err(err(
            "unsupported Tier-3 damage prevention field `source_next_instance_batch_version`",
        ));
    }

    let has_source_combat_dir = map.contains_key("source_combat_direction");
    let has_source_subject_ver = map.contains_key("source_subject_version");
    if has_source_combat_dir || has_source_subject_ver {
        if map.get("subject").and_then(Value::as_str) != Some("$source.zone_object")
            || !matches!(mode, DamagePreventionMode::All)
        {
            return Err(err(
                "unsupported Tier-3 damage prevention field `source_subject_version`",
            ));
        }
        match map.get("source_subject_version").and_then(Value::as_u64) {
            Some(1) => {
                if has_source_combat_dir || damage_kind != DamagePreventionKind::Any {
                    return Err(err(
                        "unsupported Tier-3 damage prevention field `source_subject_version`",
                    ));
                }
            }
            Some(2) => {
                if has_source_combat_dir || damage_kind != DamagePreventionKind::Combat {
                    return Err(err(
                        "unsupported Tier-3 damage prevention field `source_subject_version`",
                    ));
                }
            }
            Some(3) => {
                if damage_kind != DamagePreventionKind::Combat {
                    return Err(err(
                        "unsupported Tier-3 damage prevention field `source_combat_direction`",
                    ));
                }
                match map.get("source_combat_direction").and_then(Value::as_str) {
                    Some("to") => {}
                    Some("from") => {
                        let s = scope.get_or_insert_with(DamagePreventionScope::default);
                        if s.source_ref.is_some_and(|r| r != ScopeObjectRef::Source)
                            || s.excluded_source_ref.is_some()
                        {
                            return Err(err(
                                "damage prevention `source_combat_direction` conflicts with scope source ref",
                            ));
                        }
                        s.source_ref = Some(ScopeObjectRef::Source);
                        s.validate().map_err(|error| {
                            err(format!("invalid damage prevention scope: {error}"))
                        })?;
                    }
                    Some(other) => {
                        return Err(err(format!(
                            "unsupported damage prevention `source_combat_direction` value `{other}`"
                        )));
                    }
                    None => {
                        return Err(err(
                            "damage prevention `source_combat_direction` must be a string",
                        ));
                    }
                }
            }
            _ => {
                return Err(err(
                    "unsupported Tier-3 damage prevention field `source_subject_version`",
                ));
            }
        }
    }

    if let Some(raw_recipient_kind) = map.get("recipient_kind") {
        match raw_recipient_kind.as_str() {
            Some("player") => {
                if subject != DamagePreventionSubject::Any {
                    return Err(err(
                        "damage prevention `recipient_kind` requires wildcard subject `*`",
                    ));
                }
                let s = scope.get_or_insert_with(DamagePreventionScope::default);
                if !s.target_kinds.is_empty() && s.target_kinds != [ScopeTargetKind::Player] {
                    return Err(err(
                        "damage prevention `recipient_kind` conflicts with scope `target_kinds`",
                    ));
                }
                s.target_kinds = vec![ScopeTargetKind::Player];
                s.validate()
                    .map_err(|error| err(format!("invalid damage prevention scope: {error}")))?;
            }
            Some(other) => {
                return Err(err(format!(
                    "unsupported Tier-3 damage prevention field `recipient_kind` value `{other}`"
                )));
            }
            None => {
                return Err(err("damage prevention `recipient_kind` must be a string"));
            }
        }
    }

    let has_excluded_src_target = map.contains_key("excluded_source_target");
    let has_excluded_src_ver = map.contains_key("excluded_source_target_version");
    if has_excluded_src_target || has_excluded_src_ver {
        if map.get("excluded_source_target").and_then(Value::as_str) != Some("$target.0")
            || map
                .get("excluded_source_target_version")
                .and_then(Value::as_u64)
                != Some(1)
            || damage_kind != DamagePreventionKind::Combat
            || !matches!(mode, DamagePreventionMode::All)
        {
            return Err(err(
                "unsupported Tier-3 damage prevention field `excluded_source_target`",
            ));
        }
        if targets.is_empty() {
            return Err(err(
                "damage prevention `excluded_source_target` `$target.0` requires at least one target slot",
            ));
        }
        let s = scope.get_or_insert_with(DamagePreventionScope::default);
        if s.source_ref.is_some()
            || s.excluded_source_ref
                .is_some_and(|r| r != ScopeObjectRef::Target { slot: 0 })
        {
            return Err(err(
                "damage prevention `excluded_source_target` conflicts with scope source ref",
            ));
        }
        s.excluded_source_ref = Some(ScopeObjectRef::Target { slot: 0 });
        if !s
            .source_characteristics_all
            .iter()
            .any(|token| token == "creature")
        {
            s.source_characteristics_all.push("creature".to_string());
            s.source_characteristics_all.sort();
            s.source_characteristics_all.dedup();
        }
        s.validate()
            .map_err(|error| err(format!("invalid damage prevention scope: {error}")))?;
    }

    if map.contains_key("chosen_source") || map.contains_key("source_predicate") {
        let (chosen_ref, require_creature_source) =
            parse_chosen_source_combat_filter(
                ctx,
                map,
                subject,
                &mode,
                damage_kind,
                targets,
                bound_next_batch,
                resolve_target_group_slot_ref,
            )?;
        let s = scope.get_or_insert_with(DamagePreventionScope::default);
        if s.source_ref.is_some_and(|r| r != chosen_ref) || s.excluded_source_ref.is_some() {
            return Err(err(
                "damage prevention `chosen_source` conflicts with scope source ref",
            ));
        }
        s.source_ref = Some(chosen_ref);
        if require_creature_source
            && !s
                .source_characteristics_all
                .iter()
                .any(|token| token == "creature")
        {
            s.source_characteristics_all.push("creature".to_string());
            s.source_characteristics_all.sort();
            s.source_characteristics_all.dedup();
        }
        s.validate()
            .map_err(|error| err(format!("invalid damage prevention scope: {error}")))?;
    }

    let aftermath = parse_aftermath(ctx, map, subject, derivatives, lower_fixed_token)?;
    Ok(Operation::CreateDamagePreventionShield {
        subject,
        mode,
        damage_kind,
        application_group,
        scope,
        aftermath,
    })
}


#[cfg(test)]
const TEST_NO_SLOT: crate::ResolveTargetGroupSlotRefFn<'_> = &|_ctx, _r, _t| Err(err("test stub"));
#[cfg(test)]
const TEST_NO_TOKEN: crate::LowerFixedTokenFn<'_> = &|_ctx, _v| Err(err("test stub"));
#[cfg(test)]
const TEST_NO_AWAKEN: crate::IsAwakenPaidFn<'_> = &|_ctx, _a| Ok(false);
#[cfg(test)]
#[test]
fn shared_color_shield_requires_the_actual_announced_creature_anchor() {
    use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord};
    use serde_json::json;
    let record = CardRecord::default();
    let program = CardProgram::default();
    let mut ability = AbilityIR { event: "activate".into(), active_zone: "battlefield".into(),
        effects: vec![json!({"op":"create_damage_prevention_shield","source":"$source","mode":"amount",
            "duration":"until_end_of_turn","amount":1,
            "selector":{"kind":"shares_color_with","anchor":"$target.0","types_all":["creature"]}})],
        target_schema: Some(json!({"categories":["permanent"],"count":1,"types_all":["creature"],"zones":["battlefield"]})),
        capability_dependencies: ["damage.prevention.persistent_amount","target.revalidate_resolution"].map(str::to_owned).to_vec(),
        ..Default::default()
    };
    let lower = |ability: &AbilityIR| {
        let mut ctx = LoweringContext::new(&record, &program, 6);
        ctx.current_ability = Some(ability);
        lower_create_damage_prevention_shield(&ctx, ability.effects[0].as_object().unwrap(),
            &[TargetRequirement::Creature], &mut vec![], TEST_NO_SLOT, TEST_NO_TOKEN, TEST_NO_AWAKEN)
    };
    assert!(matches!(lower(&ability).unwrap(), Operation::CreateDamagePreventionShield {
        subject: DamagePreventionSubject::TargetAndCreaturesSharingColor { slot: 0 }, ..
    }));
    ability.effects[0]["selector"]["anchor"] = json!("$target.1");
    assert!(lower(&ability).is_err());
}

fn lower_shared_color_creature_shield(
    ctx: &LoweringContext<'_>, map: &Map<String, Value>, targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use np_card_program::artifacts::{CardType, ObjectPredicate};
    use np_game_types::object::Zone;
    let amount = map.get("amount").and_then(Value::as_i64).and_then(|value| i32::try_from(value).ok())
        .filter(|&amount| amount > 0).ok_or_else(|| err("shared-color shields require a fixed positive amount"))?;
    if !ctx.current_ability.is_some_and(|ability| ability.event == "activate" && ability.active_zone == "battlefield"
        && ability.modes.is_empty() && ability.effects.len() == 1 && ability.effects[0].as_object() == Some(map)
        && ability.target_schema.as_ref() == Some(&serde_json::json!({"categories":["permanent"],
            "count":1,"types_all":["creature"],"zones":["battlefield"]})))
        || !ctx.has_capability("damage.prevention.persistent_amount") || !ctx.has_capability("target.revalidate_resolution")
        || !matches!(targets, [TargetRequirement::Creature] | [TargetRequirement::Object { predicate: _ }])
        || matches!(targets, [TargetRequirement::Object { predicate }]
            if *predicate != (ObjectPredicate { zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature], ..Default::default() }))
        || serde_json::json!({"op":"create_damage_prevention_shield","source":"$source","mode":"amount",
            "duration":"until_end_of_turn","amount":amount,
            "selector":{"kind":"shares_color_with","anchor":"$target.0","types_all":["creature"]}}).as_object() != Some(map)
    {
        return Err(err("shared-color shield requires the single announced battlefield creature"));
    }
    Ok(Operation::CreateDamagePreventionShield {
        subject: DamagePreventionSubject::TargetAndCreaturesSharingColor { slot: 0 },
        mode: DamagePreventionMode::Amount { amount: AmountExpr::Fixed(amount) },
        damage_kind: DamagePreventionKind::Any, application_group: None, scope: None, aftermath: None,
    })
}

fn parse_chosen_source_combat_filter(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    subject: DamagePreventionSubject,
    mode: &DamagePreventionMode,
    damage_kind: DamagePreventionKind,
    targets: &[TargetRequirement],
    bound_next_batch: bool,
    resolve_target_group_slot_ref: crate::ResolveTargetGroupSlotRefFn<'_>,
) -> LoweringResult<(ScopeObjectRef, bool)> {
    const ALLOWED_PREDICATE_KEYS: &[&str] = &[
        "colors_all",
        "colors_any",
        "controller",
        "exclude_ref",
        "excluded_types",
        "include_phased_out",
        "keywords_all",
        "known_to_actor",
        "owner",
        "subtypes_all",
        "supertypes_all",
        "tapped",
        "token",
        "types_all",
        "types_any",
        "zones",
    ];
    const EMPTY_ARRAY_KEYS: &[&str] = &[
        "colors_all",
        "colors_any",
        "excluded_types",
        "keywords_all",
        "subtypes_all",
        "supertypes_all",
        "types_any",
    ];
    const NULL_KEYS: &[&str] = &["controller", "exclude_ref", "owner", "tapped", "token"];

    let is_combat_all = subject == DamagePreventionSubject::Any
        && matches!(mode, DamagePreventionMode::All)
        && damage_kind == DamagePreventionKind::Combat;
    let is_any_next_instance_batch = subject == DamagePreventionSubject::Any
        && matches!(mode, DamagePreventionMode::NextInstance)
        && damage_kind == DamagePreventionKind::Any
        && map.get("source_next_instance_batch_version").and_then(Value::as_u64) == Some(1)
        && map.contains_key("aftermath");
    if !is_combat_all && !is_any_next_instance_batch && !bound_next_batch {
        return Err(err(
            "unsupported Tier-3 damage prevention field `chosen_source`",
        ));
    }
    let chosen_raw = map
        .get("chosen_source")
        .ok_or_else(|| err("unsupported Tier-3 damage prevention field `source_predicate`"))?;
    let chosen_ref = if let Some(group) = chosen_raw.as_str().filter(|value| value.starts_with("$target_group.")) {
        ScopeObjectRef::Target {
            slot: prevention_creature_slot(ctx, group, targets, resolve_target_group_slot_ref)?,
        }
    } else {
        parse_scope_object_ref(chosen_raw, "chosen_source", targets)?
    };

    let mut require_creature = false;
    if let Some(raw_pred) = map.get("source_predicate") {
        let pred = raw_pred
            .as_object()
            .ok_or_else(|| err("damage prevention `source_predicate` must be an object"))?;
        for key in pred.keys() {
            if !ALLOWED_PREDICATE_KEYS.contains(&key.as_str()) {
                return Err(err(format!(
                    "unsupported Tier-3 damage prevention `source_predicate` field `{key}`"
                )));
            }
        }
        for key in EMPTY_ARRAY_KEYS {
            if let Some(v) = pred.get(*key) {
                if !v.as_array().is_some_and(Vec::is_empty) {
                    return Err(err(format!(
                        "unsupported Tier-3 damage prevention `source_predicate` filter `{key}`"
                    )));
                }
            }
        }
        for key in NULL_KEYS {
            if let Some(v) = pred.get(*key) {
                if !v.is_null() {
                    return Err(err(format!(
                        "unsupported Tier-3 damage prevention `source_predicate` filter `{key}`"
                    )));
                }
            }
        }
        if let Some(v) = pred.get("include_phased_out") {
            if v.as_bool() != Some(false) {
                return Err(err(
                    "unsupported Tier-3 damage prevention `source_predicate` filter `include_phased_out`",
                ));
            }
        }
        if let Some(v) = pred.get("known_to_actor") {
            if v.as_bool() != Some(true) {
                return Err(err(
                    "unsupported Tier-3 damage prevention `source_predicate` filter `known_to_actor`",
                ));
            }
        }
        if let Some(v) = pred.get("zones") {
            let zones: Vec<&str> = v
                .as_array()
                .ok_or_else(|| err("damage prevention `source_predicate.zones` must be an array"))?
                .iter()
                .map(|item| {
                    item.as_str().ok_or_else(|| {
                        err("damage prevention `source_predicate.zones` entries must be strings")
                    })
                })
                .collect::<LoweringResult<_>>()?;
            if zones != ["battlefield"]
                && zones != ["battlefield", "command", "exile", "graveyard", "stack"]
            {
                return Err(err(
                    "unsupported Tier-3 damage prevention `source_predicate` filter `zones`",
                ));
            }
        }
        if let Some(v) = pred.get("types_all") {
            let types: Vec<&str> = v
                .as_array()
                .ok_or_else(|| {
                    err("damage prevention `source_predicate.types_all` must be an array")
                })?
                .iter()
                .map(|item| {
                    item.as_str().ok_or_else(|| {
                        err("damage prevention `source_predicate.types_all` entries must be strings")
                    })
                })
                .collect::<LoweringResult<_>>()?;
            match types.as_slice() {
                [] => {}
                ["creature"] => require_creature = true,
                _ => {
                    return Err(err(
                        "unsupported Tier-3 damage prevention `source_predicate` filter `types_all`",
                    ));
                }
            }
        }
    }

    Ok((chosen_ref, require_creature))
}

const REDIRECTION_ALLOWED_KEYS: &[&str] = &[
    "op",
    "source",
    "subject",
    "destination",
    "maximum_damage",
    "consume_on_application",
    "controller_damage_redirection",
];

fn parse_redirection_destination(
    value: &Value,
    targets: &[TargetRequirement],
) -> LoweringResult<DamageRedirectionDestination> {
    if let Some(token) = value.as_str() {
        return match token {
            "$source" => Ok(DamageRedirectionDestination::Source),
            "$controller" => Ok(DamageRedirectionDestination::Controller),
            other => {
                let raw_slot = other.strip_prefix("$target.").ok_or_else(|| {
                    err(format!(
                        "unsupported create_damage_redirection destination `{other}`"
                    ))
                })?;
                let slot = raw_slot.parse::<u8>().map_err(|_| {
                    err(format!(
                        "invalid create_damage_redirection target slot `{other}`"
                    ))
                })?;
                if usize::from(slot) >= targets.len() {
                    return Err(err(format!(
                        "create_damage_redirection destination `{other}` has no declared target slot"
                    )));
                }
                Ok(DamageRedirectionDestination::Target { slot })
            }
        };
    }
    if let Some(obj) = value.as_object() {
        if obj.get("kind").and_then(Value::as_str) == Some("source_attachment")
            && obj.get("relation").and_then(Value::as_str) == Some("enchanted_object")
            && obj.get("required_card_type").and_then(Value::as_str) == Some("creature")
            && obj.get("schema_version").and_then(Value::as_u64) == Some(2)
            && obj.len() == 4
        {
            return Ok(DamageRedirectionDestination::EnchantedCreature);
        }
    }
    Err(err(
        "create_damage_redirection has unsupported `destination` operand",
    ))
}

/// Lower a `create_damage_redirection` effect node into
/// `Operation::CreateDamageRedirection` (schema v6+).
///
/// Covers both:
/// - Next-N-damage redirection (en-Kor, Zealous Inquisitor, Daughter of Autumn, Vassal's Duty)
/// - Controller damage redirection until end of turn (Heroic Sacrifice, Saving Grace)
pub fn lower_create_damage_redirection(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
    resolve_target_group_slot_ref: crate::ResolveTargetGroupSlotRefFn<'_>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err(
            "create_damage_redirection requires schema version 6+",
        ));
    }
    for key in map.keys() {
        if !REDIRECTION_ALLOWED_KEYS.contains(&key.as_str()) {
            return Err(err(format!(
                "create_damage_redirection has unsupported key `{key}`"
            )));
        }
    }
    if map.get("op").and_then(Value::as_str) != Some("create_damage_redirection") {
        return Err(err("expected `create_damage_redirection` opcode"));
    }
    if map.get("source").and_then(Value::as_str) != Some("$source") {
        return Err(err(
            "create_damage_redirection requires `source` to be `$source`",
        ));
    }
    let destination_val = map
        .get("destination")
        .ok_or_else(|| err("create_damage_redirection requires `destination`"))?;
    let destination = parse_redirection_destination(destination_val, targets)?;

    if let Some(ctrl_val) = map.get("controller_damage_redirection") {
        let ctrl = ctrl_val
            .as_str()
            .ok_or_else(|| err("controller_damage_redirection must be a string"))?;
        if map.contains_key("subject") || map.contains_key("maximum_damage") {
            return Err(err(
                "controller_damage_redirection cannot be combined with subject/maximum_damage",
            ));
        }
        let consume = map
            .get("consume_on_application")
            .and_then(Value::as_bool)
            .ok_or_else(|| err("controller_damage_redirection requires consume_on_application: false"))?;
        if consume {
            return Err(err(
                "controller_damage_redirection requires consume_on_application: false",
            ));
        }
        let scope = match ctrl {
            "targeted_creature" => {
                if !matches!(destination, DamageRedirectionDestination::Target { .. }) {
                    return Err(err(
                        "controller_damage_redirection=targeted_creature requires target destination",
                    ));
                }
                DamageRedirectionScope::ControllerAndControlledCreatures
            }
            "enchanted_creature" => {
                if !matches!(destination, DamageRedirectionDestination::EnchantedCreature) {
                    return Err(err(
                        "controller_damage_redirection=enchanted_creature requires enchanted_object destination",
                    ));
                }
                DamageRedirectionScope::ControllerAndControlledPermanents
            }
            other => {
                return Err(err(format!(
                    "unsupported controller_damage_redirection `{other}`"
                )));
            }
        };
        return Ok(Operation::CreateDamageRedirection {
            scope,
            destination,
            maximum_damage: None,
            consume_on_application: false,
        });
    }

    if map.get("subject").and_then(Value::as_str) == Some("$attached") {
        return attached::lower_next_point_redirection(ctx, map, targets);
    }
    let subject = parse_subject(ctx, map, targets, resolve_target_group_slot_ref)?;
    if matches!(subject, DamagePreventionSubject::Any) {
        return Err(err(
            "create_damage_redirection requires a single `subject`",
        ));
    }
    let max_damage = map
        .get("maximum_damage")
        .and_then(Value::as_u64)
        .ok_or_else(|| err("create_damage_redirection requires positive integer `maximum_damage`"))?;
    let maximum_damage = u32::try_from(max_damage)
        .ok()
        .filter(|&n| n > 0)
        .ok_or_else(|| err("create_damage_redirection `maximum_damage` must be a positive u32"))?;
    let consume_on_application = match map.get("consume_on_application") {
        None => true,
        Some(v) => v
            .as_bool()
            .ok_or_else(|| err("consume_on_application must be a boolean"))?,
    };
    if !consume_on_application {
        return Err(err(
            "create_damage_redirection with maximum_damage requires consume_on_application: true",
        ));
    }
    Ok(Operation::CreateDamageRedirection {
        scope: DamageRedirectionScope::Subject { subject },
        destination,
        maximum_damage: Some(maximum_damage),
        consume_on_application: true,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use np_lowering_input::input::{CardProgram, CardRecord};
    use serde_json::json;

    fn test_data() -> (CardRecord, CardProgram) {
        let record = CardRecord {
            oracle_id: "card-prev".to_string(),
            name: "Prevention Test".to_string(),
            layout: "normal".to_string(),
            type_line: "Instant".to_string(),
            commander_legal: true,
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: "card-prev".to_string(),
            oracle_source_hash: "0".repeat(64),
            rulings_source_hash: "0".repeat(64),
            fingerprint: "0".repeat(64),
            trust_level: "trusted".to_string(),
            ..Default::default()
        };
        (record, program)
    }

    fn lower_json(
        schema_version: u16,
        value: Value,
        targets: &[TargetRequirement],
    ) -> LoweringResult<Operation> {
        let (record, program) = test_data();
        let ctx = LoweringContext::new(&record, &program, schema_version);
        let map = value.as_object().expect("effect must be an object");
        let mut derivatives = Vec::new();
        lower_create_damage_prevention_shield(&ctx, map, targets, &mut derivatives, TEST_NO_SLOT, TEST_NO_TOKEN, TEST_NO_AWAKEN)
    }

    #[test]
    fn targeted_opponent_combat_prevention_requires_the_exact_source_filter() {
        use np_lowering_input::input::AbilityIR;
        let (record, program) = test_data();
        let mut ability = AbilityIR {
            event: "resolve".into(), active_zone: "stack".into(), trust_level: "trusted".into(),
            capability_dependencies: ["damage.prevention.target_player_sources", "damage.prevention.persistent_amount",
                "target.revalidate_resolution"].map(str::to_owned).to_vec(),
            effects: vec![json!({"op":"create_damage_prevention_shield","source":"$source","subject":"*",
                "mode":"all","damage_kind":"combat","duration":"until_end_of_turn",
                "source_controller_target":"$target.0","source_controller_target_version":1})],
            ..Default::default()
        };
        let lower = |ability: &AbilityIR, target| {
            let mut ctx = LoweringContext::new(&record, &program, 6).for_instruction(0);
            ctx.current_ability = Some(ability);
            lower_create_damage_prevention_shield(&ctx, ability.effects[0].as_object().unwrap(), &[target], &mut vec![], TEST_NO_SLOT, TEST_NO_TOKEN, TEST_NO_AWAKEN)
        };
        assert_eq!(lower(&ability, TargetRequirement::OpponentPlayer).unwrap(),
            Operation::PreventCombatDamageFromTargetPlayersCreatures);
        assert!(lower(&ability, TargetRequirement::Player).is_err());
        ability.effects[0]["damage_kind"] = json!("any");
        assert!(lower(&ability, TargetRequirement::OpponentPlayer).is_err());
    }

    #[test]
    #[ignore = "requires np-lowering resolve_target_group_slot_ref callback; verify in np-lowering"]
    fn grouped_prevention_preserves_the_two_creature_roles_and_rejects_a_missing_member() {
        use np_lowering_input::input::AbilityIR;
        let (record,program)=test_data();
        let mut ctx=LoweringContext::new(&record,&program,6);
        let ability=AbilityIR {
            event:"resolve".into(),active_zone:"stack".into(),
            capability_dependencies:["damage.prevention.persistent_amount","target.revalidate_resolution"]
                .map(str::to_owned).to_vec(),
            target_schema:Some(json!({"groups":[
                {"id":"clause_0","categories":["permanent"],"zones":["battlefield"],"types_all":["creature"],"min":1,"max":1},
                {"id":"clause_1","categories":["permanent"],"zones":["battlefield"],"types_all":["creature"],"min":1,"max":1}
            ]})),..AbilityIR::default()
        };
        ctx.current_ability=Some(&ability);
        let from=json!({"chosen_source":"$target_group.clause_0.0","damage_kind":"combat",
            "duration":"until_end_of_turn","mode":"all","op":"create_damage_prevention_shield",
            "source":"$source","subject":"*","source_predicate":{"types_all":["creature"]}});
        let mut to=json!({"damage_kind":"combat","duration":"until_end_of_turn","mode":"all",
            "op":"create_damage_prevention_shield","source":"$source","subject":"$target_group.clause_1.0"});
        let targets=[TargetRequirement::Creature,TargetRequirement::Creature];
        let lower=|effect:&Value|lower_create_damage_prevention_shield(&ctx,effect.as_object().unwrap(),
            &targets,&mut vec![], TEST_NO_SLOT, TEST_NO_TOKEN, TEST_NO_AWAKEN);
        assert!(matches!(lower(&from).unwrap(), Operation::CreateDamagePreventionShield {
            subject:DamagePreventionSubject::Any,scope:Some(scope),.. }
            if scope.source_ref==Some(ScopeObjectRef::Target{slot:0})));
        assert!(matches!(lower(&to).unwrap(),Operation::CreateDamagePreventionShield {
            subject:DamagePreventionSubject::Target{slot:1},scope:None,.. }));
        to["subject"]=json!("$target_group.clause_1.1");
        assert!(lower(&to).is_err());
    }

    #[test]
    fn next_damage_from_the_target_requires_the_original_life_gain_prefix() {
        use np_lowering_input::input::AbilityIR;
        let (record,program)=test_data();
        let gain=json!({"op":"life","player":"$controller",
            "delta":{"kind":"scalar_effect_amount","origin":"target_characteristic","schema_version":1,
                "binding_id":null,"characteristic":"power","coefficient":1,"history_fact":null}});
        let shield=json!({"chosen_source":"$target.0","duration":"until_end_of_turn","mode":"next_instance",
            "op":"create_damage_prevention_shield","source":"$source","source_next_instance_batch_version":2,
            "source_predicate":{"types_all":[],"known_to_actor":true,"zones":["battlefield","command","exile","graveyard","stack"]},
            "subject":"*","target_source_next_damage_version":1});
        let mut ability=AbilityIR {
            event:"resolve".into(),active_zone:"stack".into(),effects:vec![gain,shield.clone()],
            capability_dependencies:["damage.prevention.persistent_amount","damage.prevention.target_source_next_instance",
                "life.change.effect","quantity_expression.scalar_effect_amount","target.revalidate_resolution"]
                .map(str::to_owned).to_vec(),..AbilityIR::default()
        };
        let lower=|ability:&AbilityIR| {
            let mut ctx=LoweringContext::new(&record,&program,6).for_instruction(1);
            ctx.current_ability=Some(ability);
            lower_create_damage_prevention_shield(&ctx,shield.as_object().unwrap(),&[TargetRequirement::Creature],&mut vec![], TEST_NO_SLOT, TEST_NO_TOKEN, TEST_NO_AWAKEN)
        };
        assert!(matches!(lower(&ability).unwrap(),Operation::CreateDamagePreventionShield{
            subject:DamagePreventionSubject::Any,mode:DamagePreventionMode::NextInstance,scope:Some(scope),..}
            if scope.source_ref==Some(ScopeObjectRef::Target{slot:0})));
        ability.effects[0]["delta"]["characteristic"]=json!("toughness");
        assert!(lower(&ability).is_err());
    }

    #[test]
    fn shared_source_shield_requires_its_fixed_activated_clause() {
        use np_lowering_input::input::AbilityIR;

        let (record, program) = test_data();
        let node = json!({"op":"create_damage_prevention_shield","source":"$source",
            "subject":"*","mode":"amount","amount":1,"chosen_source":"$source",
            "duration":"until_end_of_turn"});
        let lower = |node: &Value, event: &str| {
            let ability = AbilityIR {
                event: event.into(), active_zone: "battlefield".into(), effects: vec![node.clone()],
                capability_dependencies: vec!["damage.prevention.persistent_amount".into()],
                ..Default::default()
            };
            let mut ctx = LoweringContext::new(&record, &program, 6).for_instruction(0);
            ctx.current_ability = Some(&ability);
            lower_create_damage_prevention_shield(
                &ctx, node.as_object().unwrap(), &[], &mut Vec::new(), TEST_NO_SLOT, TEST_NO_TOKEN, TEST_NO_AWAKEN)
        };
        let operation = lower(&node, "activate").unwrap();
        assert_eq!(operation, Operation::CreateDamagePreventionShield {
            subject: DamagePreventionSubject::Any,
            mode: DamagePreventionMode::Amount { amount: AmountExpr::Fixed(1) },
            damage_kind: DamagePreventionKind::Any,
            application_group: None,
            scope: Some(DamagePreventionScope::only_source()),
            aftermath: None,
        });
        operation.validate().unwrap();
        assert!(lower(&node, "step.begin").is_err());
        let mut wrong = node;
        wrong["amount"] = json!(2);
        assert!(lower(&wrong, "activate").is_err());
    }

    #[test]
    fn lowers_exact_current_creatures_and_players_prevention() {
        let descriptor = json!({
            "amount": 1,
            "duration": "until_end_of_turn",
            "mode": "amount",
            "op": "create_damage_prevention_shield",
            "selector": {"kind": "current_creatures_and_players", "schema_version": 1},
            "source": "$source",
            "subject": "*"
        });
        assert!(matches!(
            lower_json(6, descriptor.clone(), &[]).unwrap(),
            Operation::CreateDamagePreventionShield {
                subject: DamagePreventionSubject::CurrentCreaturesAndPlayers,
                mode: DamagePreventionMode::Amount { amount: AmountExpr::Fixed(1) },
                ..
            }
        ));
        for (field, invalid) in [
            ("subject", json!("$source")),
            ("selector", json!({"kind": "current_creatures_and_players", "schema_version": 2})),
            ("amount", json!(0)),
            ("amount", json!("$x")),
            ("duration", json!("permanent")),
            ("damage_kind", json!("combat")),
        ] {
            let mut malformed = descriptor.clone();
            malformed[field] = invalid;
            assert!(lower_json(6, malformed, &[]).is_err(), "invalid {field} lowered");
        }
    }

    #[test]
    fn lowers_fog_combat_all_shield() {
        let op = lower_json(
            6,
            json!({
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": "*",
                "mode": "all",
                "damage_kind": "combat",
                "duration": "until_end_of_turn"
            }),
            &[],
        )
        .expect("Fog should lower");

        assert_eq!(
            op,
            Operation::CreateDamagePreventionShield {
                subject: DamagePreventionSubject::Any,
                mode: DamagePreventionMode::All,
                damage_kind: DamagePreventionKind::Combat,
                application_group: None,
                scope: None,
                aftermath: None,
            }
        );
    }

    #[test]
    fn lowers_healing_salve_fixed_amount_shield() {
        let op = lower_json(
            6,
            json!({
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": "$target.0",
                "mode": "amount",
                "amount": 3,
                "duration": "until_end_of_turn"
            }),
            &[TargetRequirement::AnyTarget],
        )
        .expect("Healing Salve mode 2 should lower");

        assert_eq!(
            op,
            Operation::CreateDamagePreventionShield {
                subject: DamagePreventionSubject::Target { slot: 0 },
                mode: DamagePreventionMode::Amount {
                    amount: AmountExpr::Fixed(3),
                },
                damage_kind: DamagePreventionKind::Any,
                application_group: None,
                scope: None,
                aftermath: None,
            }
        );
    }

    #[test]
    fn lowers_riot_control_and_panacea_variants() {
        let riot = lower_json(
            6,
            json!({
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": "$controller",
                "mode": "all",
                "duration": "until_end_of_turn"
            }),
            &[],
        )
        .expect("Riot Control should lower");

        assert_eq!(
            riot,
            Operation::CreateDamagePreventionShield {
                subject: DamagePreventionSubject::Controller,
                mode: DamagePreventionMode::All,
                damage_kind: DamagePreventionKind::Any,
                application_group: None,
                scope: None,
                aftermath: None,
            }
        );

        let panacea_ir = json!({
            "op": "create_damage_prevention_shield",
            "source": "$source",
            "subject": "$target.0",
            "mode": "amount",
            "amount": "$x",
            "duration": "until_end_of_turn"
        });
        // Announced X needs a spell or the exact activated price contract.
        let non_spell_err =
            lower_json(6, panacea_ir.clone(), &[TargetRequirement::AnyTarget]).unwrap_err();
        assert_eq!(
            non_spell_err.message,
            "announced X shield requires its exact spell or two-X tap activation"
        );

        let (record, mut program) = test_data();
        program.faces.push(np_lowering_input::input::FaceIR::default());
        program.abilities.push(np_lowering_input::input::AbilityIR {
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            ..Default::default()
        });
        let spell_ctx = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0])
            .unwrap();
        let mut derivatives = Vec::new();
        let panacea = lower_create_damage_prevention_shield(
            &spell_ctx,
            panacea_ir.as_object().expect("effect must be an object"),
            &[TargetRequirement::AnyTarget],
            &mut derivatives, TEST_NO_SLOT, TEST_NO_TOKEN, TEST_NO_AWAKEN)
        .expect("Panacea spell should lower");

        assert_eq!(
            panacea,
            Operation::CreateDamagePreventionShield {
                subject: DamagePreventionSubject::Target { slot: 0 },
                mode: DamagePreventionMode::Amount {
                    amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
                },
                damage_kind: DamagePreventionKind::Any,
                application_group: None,
                scope: None,
                aftermath: None,
            }
        );

        let active = &mut program.abilities[0];
        active.event = "activate".into();
        active.active_zone = "battlefield".into();
        active.effects = vec![panacea_ir.clone()];
        active.cost_schema = Some(json!({
            "announced_x_symbols": 2, "choices": [], "complex_symbols": [],
            "discard_source": false, "energy_payment": 0, "exile_source": false,
            "life_payment": 0, "loyalty_delta": null,
            "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0},
            "sacrifice_source": false, "source_counter_removal_cost": null, "tap_source": true,
            "text": "{X}{X}, {T}", "uncompiled_costs": [], "untap_source": false
        }));
        active.target_schema = Some(json!({
            "categories": ["player", "permanent"], "count": 1, "predicate": "damageable",
            "zones": ["player", "battlefield"]
        }));
        active.capability_dependencies = [
            "activation.mana_cost.announced_x",
            "damage.prevention.persistent_amount",
            "target.public.player_or_damageable_permanent",
            "target.revalidate_resolution",
        ].map(str::to_owned).to_vec();
        let lower_activation = |program: &CardProgram| {
            let ctx = LoweringContext::new(&record, program, 6)
                .for_ability(&program.abilities[0]).unwrap().for_instruction(0);
            lower_create_damage_prevention_shield(
                &ctx,
                panacea_ir.as_object().unwrap(),
                &[TargetRequirement::AnyTarget],
                &mut Vec::new(), TEST_NO_SLOT, TEST_NO_TOKEN, TEST_NO_AWAKEN)
        };
        assert_eq!(lower_activation(&program).unwrap(), panacea);

        for (field, value) in [("announced_x_symbols", json!(1)), ("tap_source", json!(false))] {
            let mut invalid = program.clone();
            invalid.abilities[0].cost_schema.as_mut().unwrap()[field] = value;
            assert_eq!(
                lower_activation(&invalid).unwrap_err().message,
                "announced X shield requires its exact spell or two-X tap activation"
            );
        }
    }

    #[test]
    fn lowers_stack_application_group_id() {
        let op = lower_json(
            6,
            json!({
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": "$source",
                "mode": "all",
                "damage_kind": "combat",
                "application_group_id": "$stack",
                "duration": "until_end_of_turn"
            }),
            &[],
        )
        .expect("stack application group should lower");

        assert_eq!(
            op,
            Operation::CreateDamagePreventionShield {
                subject: DamagePreventionSubject::Source,
                mode: DamagePreventionMode::All,
                damage_kind: DamagePreventionKind::Combat,
                application_group: Some("$stack".to_string()),
                scope: None,
                aftermath: None,
            }
        );
    }

    #[test]
    fn rejects_zero_negative_and_wildcard_amounts() {
        assert!(
            lower_json(
                6,
                json!({
                    "op": "create_damage_prevention_shield",
                    "source": "$source",
                    "subject": "$target.0",
                    "mode": "amount",
                    "amount": 0,
                    "duration": "until_end_of_turn"
                }),
                &[TargetRequirement::AnyTarget],
            )
            .is_err()
        );

        assert!(
            lower_json(
                6,
                json!({
                    "op": "create_damage_prevention_shield",
                    "source": "$source",
                    "subject": "$target.0",
                    "mode": "amount",
                    "amount": -2,
                    "duration": "until_end_of_turn"
                }),
                &[TargetRequirement::AnyTarget],
            )
            .is_err()
        );

        assert!(
            lower_json(
                6,
                json!({
                    "op": "create_damage_prevention_shield",
                    "source": "$source",
                    "subject": "*",
                    "mode": "amount",
                    "amount": 3,
                    "duration": "until_end_of_turn"
                }),
                &[],
            )
            .is_err()
        );
    }

    #[test]
    fn rejects_schema_v5() {
        assert!(
            lower_json(
                5,
                json!({
                    "op": "create_damage_prevention_shield",
                    "source": "$source",
                    "subject": "*",
                    "mode": "all",
                    "damage_kind": "combat",
                    "duration": "until_end_of_turn"
                }),
                &[],
            )
            .is_err()
        );
    }

    #[test]
    fn lowers_tier2a_scopes_for_safe_passage_obscuring_haze_maze_of_ith_and_radiant_kavu() {
        let safe_passage = lower_json(
            6,
            json!({
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": "*",
                "mode": "all",
                "damage_kind": "any",
                "duration": "until_end_of_turn",
                "scope": {
                    "target_controller_relation": "source_controller",
                    "target_kinds": ["permanent"],
                    "target_characteristics_all": ["Creature"]
                }
            }),
            &[],
        )
        .expect("Safe Passage should lower");
        assert_eq!(
            safe_passage,
            Operation::CreateDamagePreventionShield {
                subject: DamagePreventionSubject::Any,
                mode: DamagePreventionMode::All,
                damage_kind: DamagePreventionKind::Any,
                application_group: None,
                scope: Some(DamagePreventionScope {
                    target_controller_relation: ScopeControllerRelation::SourceController,
                    target_kinds: vec![ScopeTargetKind::Permanent],
                    target_characteristics_all: vec!["creature".into()],
                    ..DamagePreventionScope::default()
                }),
                aftermath: None,
            }
        );

        let obscuring_haze = lower_json(
            6,
            json!({
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": "*",
                "mode": "all",
                "damage_kind": "any",
                "duration": "until_end_of_turn",
                "scope": {
                    "source_controller_relation": "opponent",
                    "source_characteristics_all": ["creature"]
                }
            }),
            &[],
        )
        .expect("Obscuring Haze should lower");
        assert_eq!(
            obscuring_haze,
            Operation::CreateDamagePreventionShield {
                subject: DamagePreventionSubject::Any,
                mode: DamagePreventionMode::All,
                damage_kind: DamagePreventionKind::Any,
                application_group: None,
                scope: Some(DamagePreventionScope {
                    source_controller_relation: ScopeControllerRelation::Opponent,
                    source_characteristics_all: vec!["creature".into()],
                    ..DamagePreventionScope::default()
                }),
                aftermath: None,
            }
        );

        let maze_of_ith = lower_json(
            6,
            json!({
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": "*",
                "mode": "all",
                "damage_kind": "combat",
                "duration": "until_end_of_turn",
                "scope": {
                    "source_ref": "$target.0"
                }
            }),
            &[TargetRequirement::AnyTarget],
        )
        .expect("Maze of Ith should lower");
        assert_eq!(
            maze_of_ith,
            Operation::CreateDamagePreventionShield {
                subject: DamagePreventionSubject::Any,
                mode: DamagePreventionMode::All,
                damage_kind: DamagePreventionKind::Combat,
                application_group: None,
                scope: Some(DamagePreventionScope {
                    source_ref: Some(ScopeObjectRef::Target { slot: 0 }),
                    ..DamagePreventionScope::default()
                }),
                aftermath: None,
            }
        );

        let radiant_kavu = lower_json(
            6,
            json!({
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": "*",
                "mode": "all",
                "damage_kind": "combat",
                "duration": "until_end_of_turn",
                "scope": {
                    "source_characteristics_all": ["creature"],
                    "source_colors_any": ["B", "U", "B"]
                }
            }),
            &[],
        )
        .expect("Radiant Kavu should lower");
        let mut expected_colors = vec![ManaColor::Blue, ManaColor::Black];
        expected_colors.sort();
        assert_eq!(
            radiant_kavu,
            Operation::CreateDamagePreventionShield {
                subject: DamagePreventionSubject::Any,
                mode: DamagePreventionMode::All,
                damage_kind: DamagePreventionKind::Combat,
                application_group: None,
                scope: Some(DamagePreventionScope {
                    source_characteristics_all: vec!["creature".into()],
                    source_colors_any: expected_colors,
                    ..DamagePreventionScope::default()
                }),
                aftermath: None,
            }
        );
    }

    #[test]
    fn rejects_unknown_and_invalid_scope_keys() {
        let cases = vec![
            json!({
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": "*",
                "mode": "all",
                "duration": "until_end_of_turn",
                "scope": {
                    "kind": "source_entry_designation_scope"
                }
            }),
            json!({
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": "*",
                "mode": "all",
                "duration": "until_end_of_turn",
                "scope": {
                    "unknown_field": true
                }
            }),
            // $target.0 without target requirement
            json!({
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": "*",
                "mode": "all",
                "duration": "until_end_of_turn",
                "scope": {
                    "source_ref": "$target.0"
                }
            }),
            // Negative source_power_max
            json!({
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": "*",
                "mode": "all",
                "duration": "until_end_of_turn",
                "scope": {
                    "source_power_max": -1
                }
            }),
        ];

        for case in cases {
            assert!(
                lower_json(6, case.clone(), &[]).is_err(),
                "expected scope rejection for {case}"
            );
        }
    }

    #[test]
    fn lowers_null_optional_scope_refs_and_application_group_id() {
        let op = lower_json(
            6,
            json!({
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": "*",
                "mode": "all",
                "damage_kind": "combat",
                "application_group_id": null,
                "duration": "until_end_of_turn",
                "scope": {
                    "source_controller_relation": "any",
                    "target_controller_relation": "any",
                    "target_kinds": [],
                    "source_characteristics_all": ["creature"],
                    "source_characteristics_any": [],
                    "source_characteristics_none": [],
                    "source_colors_any": [],
                    "source_colors_none": [],
                    "target_characteristics_all": [],
                    "target_characteristics_any": [],
                    "target_characteristics_none": [],
                    "target_colors_any": [],
                    "source_ref": null,
                    "target_ref": null,
                    "excluded_source_ref": null,
                    "excluded_target_ref": null,
                    "source_power_max": null
                }
            }),
            &[],
        )
        .expect("null optional scope refs should lower");

        assert_eq!(
            op,
            Operation::CreateDamagePreventionShield {
                subject: DamagePreventionSubject::Any,
                mode: DamagePreventionMode::All,
                damage_kind: DamagePreventionKind::Combat,
                application_group: None,
                scope: Some(DamagePreventionScope {
                    source_characteristics_all: vec!["creature".into()],
                    ..DamagePreventionScope::default()
                }),
                aftermath: None,
            }
        );
    }

    #[test]
    fn lowers_recipient_kind_player_excluded_source_target_and_goblin_snowman() {
        let defend = lower_json(
            6,
            json!({
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": "*",
                "mode": "all",
                "damage_kind": "combat",
                "recipient_kind": "player",
                "duration": "until_end_of_turn"
            }),
            &[],
        )
        .expect("Defend the Hearth should lower");
        assert_eq!(
            defend,
            Operation::CreateDamagePreventionShield {
                subject: DamagePreventionSubject::Any,
                mode: DamagePreventionMode::All,
                damage_kind: DamagePreventionKind::Combat,
                application_group: None,
                scope: Some(DamagePreventionScope {
                    target_kinds: vec![ScopeTargetKind::Player],
                    ..DamagePreventionScope::default()
                }),
                aftermath: None,
            }
        );

        let terrifying = lower_json(
            6,
            json!({
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": "*",
                "mode": "all",
                "damage_kind": "combat",
                "excluded_source_target": "$target.0",
                "excluded_source_target_version": 1,
                "duration": "until_end_of_turn"
            }),
            &[TargetRequirement::AnyTarget],
        )
        .expect("Terrifying Presence should lower");
        assert_eq!(
            terrifying,
            Operation::CreateDamagePreventionShield {
                subject: DamagePreventionSubject::Any,
                mode: DamagePreventionMode::All,
                damage_kind: DamagePreventionKind::Combat,
                application_group: None,
                scope: Some(DamagePreventionScope {
                    source_characteristics_all: vec!["creature".into()],
                    excluded_source_ref: Some(ScopeObjectRef::Target { slot: 0 }),
                    ..DamagePreventionScope::default()
                }),
                aftermath: None,
            }
        );

        let snowman_to = lower_json(
            6,
            json!({
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": "$source.zone_object",
                "source_subject_version": 3,
                "source_combat_direction": "to",
                "mode": "all",
                "damage_kind": "combat",
                "application_group_id": "$stack",
                "duration": "until_end_of_turn"
            }),
            &[],
        )
        .expect("Goblin Snowman to-shield should lower");
        assert_eq!(
            snowman_to,
            Operation::CreateDamagePreventionShield {
                subject: DamagePreventionSubject::Source,
                mode: DamagePreventionMode::All,
                damage_kind: DamagePreventionKind::Combat,
                application_group: Some("$stack".to_string()),
                scope: None,
                aftermath: None,
            }
        );

        let snowman_from = lower_json(
            6,
            json!({
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": "$source.zone_object",
                "source_subject_version": 3,
                "source_combat_direction": "from",
                "mode": "all",
                "damage_kind": "combat",
                "application_group_id": "$stack",
                "duration": "until_end_of_turn"
            }),
            &[],
        )
        .expect("Goblin Snowman from-shield should lower");
        assert_eq!(
            snowman_from,
            Operation::CreateDamagePreventionShield {
                subject: DamagePreventionSubject::Any,
                mode: DamagePreventionMode::All,
                damage_kind: DamagePreventionKind::Combat,
                application_group: Some("$stack".to_string()),
                scope: Some(DamagePreventionScope {
                    source_ref: Some(ScopeObjectRef::Source),
                    ..DamagePreventionScope::default()
                }),
                aftermath: None,
            }
        );
    }

    #[test]
    fn lowers_chosen_source_combat_shields() {
        let from_self = lower_json(
            6,
            json!({
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": "*",
                "chosen_source": "$source",
                "mode": "all",
                "damage_kind": "combat",
                "duration": "until_end_of_turn",
                "source_predicate": {
                    "colors_all": [],
                    "colors_any": [],
                    "controller": null,
                    "exclude_ref": null,
                    "excluded_types": [],
                    "include_phased_out": false,
                    "keywords_all": [],
                    "known_to_actor": true,
                    "owner": null,
                    "subtypes_all": [],
                    "supertypes_all": [],
                    "tapped": null,
                    "token": null,
                    "types_all": [],
                    "types_any": [],
                    "zones": ["battlefield", "command", "exile", "graveyard", "stack"]
                }
            }),
            &[],
        )
        .expect("Moonlight Geist / Urborg Phantom from-self shield should lower");
        assert_eq!(
            from_self,
            Operation::CreateDamagePreventionShield {
                subject: DamagePreventionSubject::Any,
                mode: DamagePreventionMode::All,
                damage_kind: DamagePreventionKind::Combat,
                application_group: None,
                scope: Some(DamagePreventionScope {
                    source_ref: Some(ScopeObjectRef::Source),
                    ..DamagePreventionScope::default()
                }),
                aftermath: None,
            }
        );

        let by_target_creature = lower_json(
            6,
            json!({
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": "*",
                "chosen_source": "$target.0",
                "mode": "all",
                "damage_kind": "combat",
                "duration": "until_end_of_turn",
                "source_predicate": {
                    "colors_all": [],
                    "colors_any": [],
                    "controller": null,
                    "exclude_ref": null,
                    "excluded_types": [],
                    "include_phased_out": false,
                    "keywords_all": [],
                    "known_to_actor": true,
                    "owner": null,
                    "subtypes_all": [],
                    "supertypes_all": [],
                    "tapped": null,
                    "token": null,
                    "types_all": ["creature"],
                    "types_any": [],
                    "zones": ["battlefield", "command", "exile", "graveyard", "stack"]
                }
            }),
            &[TargetRequirement::AnyTarget],
        )
        .expect("Horn of Deafening / Lady Evangela shield should lower");
        assert_eq!(
            by_target_creature,
            Operation::CreateDamagePreventionShield {
                subject: DamagePreventionSubject::Any,
                mode: DamagePreventionMode::All,
                damage_kind: DamagePreventionKind::Combat,
                application_group: None,
                scope: Some(DamagePreventionScope {
                    source_ref: Some(ScopeObjectRef::Target { slot: 0 }),
                    source_characteristics_all: vec!["creature".into()],
                    ..DamagePreventionScope::default()
                }),
                aftermath: None,
            }
        );

        let by_target_battlefield = lower_json(
            6,
            json!({
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": "*",
                "chosen_source": "$target.0",
                "mode": "all",
                "damage_kind": "combat",
                "duration": "until_end_of_turn",
                "source_predicate": {
                    "colors_all": [],
                    "colors_any": [],
                    "controller": null,
                    "exclude_ref": null,
                    "excluded_types": [],
                    "include_phased_out": false,
                    "keywords_all": [],
                    "known_to_actor": true,
                    "owner": null,
                    "subtypes_all": [],
                    "supertypes_all": [],
                    "tapped": null,
                    "token": null,
                    "types_all": [],
                    "types_any": [],
                    "zones": ["battlefield"]
                }
            }),
            &[TargetRequirement::AnyTarget],
        )
        .expect("Telekinesis / Subdue combat prevention shield should lower");
        assert_eq!(
            by_target_battlefield,
            Operation::CreateDamagePreventionShield {
                subject: DamagePreventionSubject::Any,
                mode: DamagePreventionMode::All,
                damage_kind: DamagePreventionKind::Combat,
                application_group: None,
                scope: Some(DamagePreventionScope {
                    source_ref: Some(ScopeObjectRef::Target { slot: 0 }),
                    ..DamagePreventionScope::default()
                }),
                aftermath: None,
            }
        );

        // Fail closed on non-empty predicate filter or non-combat damage
        assert!(
            lower_json(
                6,
                json!({
                    "op": "create_damage_prevention_shield",
                    "source": "$source",
                    "subject": "*",
                    "chosen_source": "$target.0",
                    "mode": "all",
                    "damage_kind": "combat",
                    "duration": "until_end_of_turn",
                    "source_predicate": {
                        "colors_any": ["R"]
                    }
                }),
                &[TargetRequirement::AnyTarget],
            )
            .is_err()
        );

        assert!(
            lower_json(
                6,
                json!({
                    "op": "create_damage_prevention_shield",
                    "source": "$source",
                    "subject": "*",
                    "chosen_source": "$target.0",
                    "mode": "all",
                    "duration": "until_end_of_turn"
                }),
                &[TargetRequirement::AnyTarget],
            )
            .is_err()
        );

        assert!(
            lower_json(
                6,
                json!({
                    "op": "create_damage_prevention_shield",
                    "source": "$source",
                    "subject": "*",
                    "chosen_source": "$source",
                    "mode": "amount",
                    "amount": 1,
                    "duration": "until_end_of_turn"
                }),
                &[],
            )
            .is_err()
        );
    }

    #[test]
    fn lowers_source_subject_version_1_and_2() {
        let gideon = lower_json(
            6,
            json!({
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": "$source.zone_object",
                "source_subject_version": 1,
                "mode": "all",
                "duration": "until_end_of_turn"
            }),
            &[],
        )
        .expect("Gideon source_subject_version 1 should lower");
        assert_eq!(
            gideon,
            Operation::CreateDamagePreventionShield {
                subject: DamagePreventionSubject::Source,
                mode: DamagePreventionMode::All,
                damage_kind: DamagePreventionKind::Any,
                application_group: None,
                scope: None,
                aftermath: None,
            }
        );

        let avenger = lower_json(
            6,
            json!({
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": "$source.zone_object",
                "source_subject_version": 2,
                "mode": "all",
                "damage_kind": "combat",
                "duration": "until_end_of_turn"
            }),
            &[],
        )
        .expect("Oketra's Avenger source_subject_version 2 should lower");
        assert_eq!(
            avenger,
            Operation::CreateDamagePreventionShield {
                subject: DamagePreventionSubject::Source,
                mode: DamagePreventionMode::All,
                damage_kind: DamagePreventionKind::Combat,
                application_group: None,
                scope: None,
                aftermath: None,
            }
        );

        // Adjacent rejects: v1 with combat, v2 without combat, v1/v2 with direction,
        // non-all mode, mismatched subject, or unknown version.
        for bad in [
            json!({
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": "$source.zone_object",
                "source_subject_version": 1,
                "mode": "all",
                "damage_kind": "combat",
                "duration": "until_end_of_turn"
            }),
            json!({
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": "$source.zone_object",
                "source_subject_version": 2,
                "mode": "all",
                "duration": "until_end_of_turn"
            }),
            json!({
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": "$source.zone_object",
                "source_subject_version": 1,
                "source_combat_direction": "to",
                "mode": "all",
                "duration": "until_end_of_turn"
            }),
            json!({
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": "$source.zone_object",
                "source_subject_version": 2,
                "mode": "amount",
                "amount": 2,
                "damage_kind": "combat",
                "duration": "until_end_of_turn"
            }),
            json!({
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": "$source",
                "source_subject_version": 1,
                "mode": "all",
                "duration": "until_end_of_turn"
            }),
            json!({
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": "$source.zone_object",
                "source_subject_version": 4,
                "mode": "all",
                "duration": "until_end_of_turn"
            }),
        ] {
            assert!(
                lower_json(6, bad.clone(), &[]).is_err(),
                "expected rejection for {bad}"
            );
        }
    }

    #[test]
    fn rejects_tier3_and_unsupported_shapes() {
        let cases = vec![
            // chosen_source / source_predicate (Dazzling Reflection)
            json!({
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": "$controller",
                "mode": "all",
                "duration": "until_end_of_turn",
                "chosen_source": "$target.0"
            }),
            // aftermath (Comeuppance / Inkshield / Deflecting Palm)
            json!({
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": "$controller",
                "mode": "all",
                "duration": "until_end_of_turn",
                "aftermath": { "op": "create_tokens" }
            }),
            // source_subject_version without combat direction for v3
            json!({
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": "$source.zone_object",
                "mode": "all",
                "damage_kind": "combat",
                "duration": "until_end_of_turn",
                "source_subject_version": 3
            }),
            // selector (Wojek Apothecary)
            json!({
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": "$target.0",
                "mode": "all",
                "duration": "until_end_of_turn",
                "selector": "shares_color_with"
            }),
            // recipient_kind (Defend the Hearth)
            json!({
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": "$controller",
                "mode": "all",
                "duration": "until_end_of_turn",
                "recipient_kind": "player"
            }),
            // dict subject (Kithkin Armor)
            json!({
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": { "kind": "source_attachment" },
                "mode": "all",
                "duration": "until_end_of_turn",
                "subject_binding_version": 1
            }),
            // next_instance deferred
            json!({
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": "$controller",
                "mode": "next_instance",
                "duration": "until_end_of_turn"
            }),
            // noncombat absent from corpus
            json!({
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": "*",
                "mode": "all",
                "damage_kind": "noncombat",
                "duration": "until_end_of_turn"
            }),
            // unknown extra key
            json!({
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": "*",
                "mode": "all",
                "duration": "until_end_of_turn",
                "unexpected": true
            }),
        ];

        for case in cases {
            assert!(
                lower_json(6, case.clone(), &[TargetRequirement::AnyTarget]).is_err(),
                "expected rejection for {case}"
            );
        }
    }

    fn lower_redir_json(
        schema_version: u16,
        value: Value,
        targets: &[TargetRequirement],
    ) -> LoweringResult<Operation> {
        let (record, program) = test_data();
        let ctx = LoweringContext::new(&record, &program, schema_version);
        let map = value.as_object().expect("effect must be an object");
        let mut derivatives = Vec::new();
        lower_create_damage_redirection(&ctx, map, targets, &mut derivatives, TEST_NO_SLOT)
    }

    #[test]
    fn lowers_all_create_damage_redirection_shapes() {
        // en-Kor / Zealous Inquisitor: source -> target.0 (max 1)
        let op = lower_redir_json(
            6,
            json!({
                "op": "create_damage_redirection",
                "source": "$source",
                "subject": "$source",
                "destination": "$target.0",
                "maximum_damage": 1
            }),
            &[TargetRequirement::AnyTarget],
        )
        .unwrap();
        assert_eq!(
            op,
            Operation::CreateDamageRedirection {
                scope: DamageRedirectionScope::Subject {
                    subject: DamagePreventionSubject::Source,
                },
                destination: DamageRedirectionDestination::Target { slot: 0 },
                maximum_damage: Some(1),
                consume_on_application: true,
            }
        );

        // Daughter of Autumn: target.0 -> source (max 1)
        let op = lower_redir_json(
            6,
            json!({
                "op": "create_damage_redirection",
                "source": "$source",
                "subject": "$target.0",
                "destination": "$source",
                "maximum_damage": 1
            }),
            &[TargetRequirement::AnyTarget],
        )
        .unwrap();
        assert_eq!(
            op,
            Operation::CreateDamageRedirection {
                scope: DamageRedirectionScope::Subject {
                    subject: DamagePreventionSubject::Target { slot: 0 },
                },
                destination: DamageRedirectionDestination::Source,
                maximum_damage: Some(1),
                consume_on_application: true,
            }
        );

        // Vassal's Duty: target.0 -> controller (max 1)
        let op = lower_redir_json(
            6,
            json!({
                "op": "create_damage_redirection",
                "source": "$source",
                "subject": "$target.0",
                "destination": "$controller",
                "maximum_damage": 1
            }),
            &[TargetRequirement::AnyTarget],
        )
        .unwrap();
        assert_eq!(
            op,
            Operation::CreateDamageRedirection {
                scope: DamageRedirectionScope::Subject {
                    subject: DamagePreventionSubject::Target { slot: 0 },
                },
                destination: DamageRedirectionDestination::Controller,
                maximum_damage: Some(1),
                consume_on_application: true,
            }
        );

        // Heroic Sacrifice: controller + creatures -> target.0 (until EOT, non-consuming)
        let op = lower_redir_json(
            6,
            json!({
                "op": "create_damage_redirection",
                "source": "$source",
                "destination": "$target.0",
                "controller_damage_redirection": "targeted_creature",
                "consume_on_application": false
            }),
            &[TargetRequirement::AnyTarget],
        )
        .unwrap();
        assert_eq!(
            op,
            Operation::CreateDamageRedirection {
                scope: DamageRedirectionScope::ControllerAndControlledCreatures,
                destination: DamageRedirectionDestination::Target { slot: 0 },
                maximum_damage: None,
                consume_on_application: false,
            }
        );

        // Saving Grace: controller + permanents -> enchanted creature (until EOT, non-consuming)
        let op = lower_redir_json(
            6,
            json!({
                "op": "create_damage_redirection",
                "source": "$source",
                "destination": {
                    "kind": "source_attachment",
                    "relation": "enchanted_object",
                    "required_card_type": "creature",
                    "schema_version": 2
                },
                "controller_damage_redirection": "enchanted_creature",
                "consume_on_application": false
            }),
            &[],
        )
        .unwrap();
        assert_eq!(
            op,
            Operation::CreateDamageRedirection {
                scope: DamageRedirectionScope::ControllerAndControlledPermanents,
                destination: DamageRedirectionDestination::EnchantedCreature,
                maximum_damage: None,
                consume_on_application: false,
            }
        );
    }

    #[test]
    fn rejects_invalid_create_damage_redirection_shapes() {
        // Schema v5 rejected
        assert!(
            lower_redir_json(
                5,
                json!({
                    "op": "create_damage_redirection",
                    "source": "$source",
                    "subject": "$source",
                    "destination": "$target.0",
                    "maximum_damage": 1
                }),
                &[TargetRequirement::AnyTarget],
            )
            .is_err()
        );
        // Zero maximum_damage rejected
        assert!(
            lower_redir_json(
                6,
                json!({
                    "op": "create_damage_redirection",
                    "source": "$source",
                    "subject": "$source",
                    "destination": "$target.0",
                    "maximum_damage": 0
                }),
                &[TargetRequirement::AnyTarget],
            )
            .is_err()
        );
        // Unknown key rejected
        assert!(
            lower_redir_json(
                6,
                json!({
                    "op": "create_damage_redirection",
                    "source": "$source",
                    "subject": "$source",
                    "destination": "$target.0",
                    "maximum_damage": 1,
                    "extra": true
                }),
                &[TargetRequirement::AnyTarget],
            )
            .is_err()
        );
    }

    #[test]
    #[ignore = "requires np-lowering lower_fixed_token callback (Inkshield); verify in np-lowering"]
    fn lowers_all_eight_aftermath_prevention_shapes() {
        // 1. Test of Faith (fixed amount + +1/+1 counters)
        let test_of_faith = lower_json(
            6,
            json!({
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": "$target.0",
                "mode": "amount",
                "amount": 3,
                "duration": "until_end_of_turn",
                "aftermath": [{
                    "kind": "place_counters",
                    "counter_name": "+1/+1",
                    "fixed_amount": 0,
                    "per_prevented": 1,
                    "placing_player": "$controller",
                    "subject": "$target.0"
                }]
            }),
            &[TargetRequirement::Creature],
        )
        .expect("Test of Faith should lower");
        assert!(matches!(
            test_of_faith,
            Operation::CreateDamagePreventionShield {
                aftermath: Some(ShieldAftermath::PutCountersOnRecipient {
                    counter: CounterKind::PlusOnePlusOne,
                    per_prevented: 1,
                }),
                ..
            }
        ));

        // 2. Temper ($x amount + +1/+1 counters)
        let (record, mut program) = test_data();
        program.faces.push(np_lowering_input::input::FaceIR::default());
        program.abilities.push(np_lowering_input::input::AbilityIR {
            key: "spell:front".to_string(),
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            capability_dependencies: vec!["token.creation.fixed_definition".to_string()],
            ..Default::default()
        });
        let spell_ctx = LoweringContext::new(&record, &program, 6)
            .for_ability(&program.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivatives = Vec::new();
        let temper_ir = json!({
            "op": "create_damage_prevention_shield",
            "source": "$source",
            "subject": "$target.0",
            "mode": "amount",
            "amount": "$x",
            "duration": "until_end_of_turn",
            "aftermath": [{
                "kind": "place_counters",
                "counter_name": "+1/+1",
                "fixed_amount": 0,
                "per_prevented": 1,
                "placing_player": "$controller",
                "subject": "$target.0"
            }]
        });
        let temper = lower_create_damage_prevention_shield(
            &spell_ctx,
            temper_ir.as_object().unwrap(),
            &[TargetRequirement::Creature],
            &mut derivatives, TEST_NO_SLOT, TEST_NO_TOKEN, TEST_NO_AWAKEN)
        .expect("Temper should lower");
        assert!(matches!(
            temper,
            Operation::CreateDamagePreventionShield {
                mode: DamagePreventionMode::Amount {
                    amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
                },
                aftermath: Some(ShieldAftermath::PutCountersOnRecipient {
                    counter: CounterKind::PlusOnePlusOne,
                    per_prevented: 1,
                }),
                ..
            }
        ));

        // 3. Gatta and Luzzu (all + +1/+1 counters with schema_version: 2)
        let gatta = lower_json(
            6,
            json!({
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": "$target.0",
                "mode": "all",
                "duration": "until_end_of_turn",
                "aftermath": [{
                    "kind": "place_counters",
                    "counter_name": "+1/+1",
                    "fixed_amount": 0,
                    "per_prevented": 1,
                    "placing_player": "$controller",
                    "schema_version": 2,
                    "subject": "$target.0"
                }]
            }),
            &[TargetRequirement::Creature],
        )
        .expect("Gatta and Luzzu should lower");
        assert!(matches!(
            gatta,
            Operation::CreateDamagePreventionShield {
                mode: DamagePreventionMode::All,
                aftermath: Some(ShieldAftermath::PutCountersOnRecipient {
                    counter: CounterKind::PlusOnePlusOne,
                    per_prevented: 1,
                }),
                ..
            }
        ));

        // 4. Candles' Glow (amount 3 + gain_life)
        let candles = lower_json(
            6,
            json!({
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": "$target.0",
                "mode": "amount",
                "amount": 3,
                "duration": "until_end_of_turn",
                "aftermath": [{
                    "kind": "gain_life",
                    "fixed_amount": 0,
                    "per_prevented": 1,
                    "player": "$controller"
                }]
            }),
            &[TargetRequirement::AnyTarget],
        )
        .expect("Candles' Glow should lower");
        assert!(matches!(
            candles,
            Operation::CreateDamagePreventionShield {
                aftermath: Some(ShieldAftermath::GainLifeToController { per_prevented: 1 }),
                ..
            }
        ));

        // 5. Chant of Vitu-Ghazi (all from creatures + gain_life)
        let chant = lower_json(
            6,
            json!({
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": "*",
                "damage_kind": "any",
                "mode": "all",
                "duration": "until_end_of_turn",
                "scope": {
                    "source_characteristics_all": ["creature"],
                    "source_controller_relation": "any",
                    "target_controller_relation": "any"
                },
                "aftermath": [{
                    "kind": "gain_life",
                    "fixed_amount": 0,
                    "per_prevented": 1,
                    "player": "$controller"
                }]
            }),
            &[],
        )
        .expect("Chant of Vitu-Ghazi should lower");
        assert!(matches!(
            chant,
            Operation::CreateDamagePreventionShield {
                aftermath: Some(ShieldAftermath::GainLifeToController { per_prevented: 1 }),
                ..
            }
        ));

        // 6. Inkshield (combat all to controller + create_tokens Inkling Token)
        let inkshield_ir = json!({
            "op": "create_damage_prevention_shield",
            "source": "$source",
            "subject": "$controller",
            "damage_kind": "combat",
            "mode": "all",
            "duration": "until_end_of_turn",
            "aftermath": [{
                "kind": "create_tokens",
                "name": "Inkling Token",
                "schema_version": 1,
                "characteristics": {
                    "colors": ["W", "B"],
                    "keywords": ["Flying"],
                    "literal_token_name_version": 1,
                    "power": "2",
                    "toughness": "1",
                    "type_line": "Token Creature — Inkling"
                }
            }]
        });
        let inkshield = lower_create_damage_prevention_shield(
            &spell_ctx,
            inkshield_ir.as_object().unwrap(),
            &[],
            &mut derivatives, TEST_NO_SLOT, TEST_NO_TOKEN, TEST_NO_AWAKEN)
        .expect("Inkshield should lower");
        assert_eq!(derivatives.len(), 1);
        assert_eq!(derivatives[0].name, "Inkling Token");
        assert!(matches!(
            inkshield,
            Operation::CreateDamagePreventionShield {
                aftermath: Some(ShieldAftermath::CreateTokens { per_prevented: 1, .. }),
                ..
            }
        ));

        // 7. Comeuppance (paired $stack shields + deal_damage aftermath)
        let comeuppance = lower_json(
            6,
            json!({
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": "*",
                "application_group_id": "$stack",
                "damage_kind": "any",
                "mode": "all",
                "duration": "until_end_of_turn",
                "scope": {
                    "source_controller_relation": "opponent",
                    "target_controller_relation": "source_controller",
                    "target_kinds": ["player"]
                },
                "aftermath": [{
                    "kind": "deal_damage",
                    "fixed_amount": 0,
                    "per_prevented": 1,
                    "recipient": null,
                    "recipient_kind": "prevented_source_creature_or_controller",
                    "source": "$source"
                }]
            }),
            &[],
        )
        .expect("Comeuppance should lower");
        assert!(matches!(
            comeuppance,
            Operation::CreateDamagePreventionShield {
                application_group: Some(ref g),
                aftermath: Some(ShieldAftermath::DealDamageToPreventedSourceCreatureOrController {
                    per_prevented: 1,
                }),
                ..
            } if g == "$stack"
        ));

        // 8. Awe Strike (chosen_source + next_instance + batch_version=1 + gain_life)
        let awe_strike = lower_json(
            6,
            json!({
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": "*",
                "chosen_source": "$target.0",
                "mode": "next_instance",
                "source_next_instance_batch_version": 1,
                "duration": "until_end_of_turn",
                "source_predicate": {
                    "colors_all": [],
                    "colors_any": [],
                    "controller": null,
                    "exclude_ref": null,
                    "excluded_types": [],
                    "include_phased_out": false,
                    "keywords_all": [],
                    "known_to_actor": true,
                    "owner": null,
                    "subtypes_all": [],
                    "supertypes_all": [],
                    "tapped": null,
                    "token": null,
                    "types_all": [],
                    "types_any": [],
                    "zones": ["battlefield", "command", "exile", "graveyard", "stack"]
                },
                "aftermath": [{
                    "kind": "gain_life",
                    "fixed_amount": 0,
                    "per_prevented": 1,
                    "player": "$controller"
                }]
            }),
            &[TargetRequirement::Creature],
        )
        .expect("Awe Strike should lower");
        assert!(matches!(
            awe_strike,
            Operation::CreateDamagePreventionShield {
                mode: DamagePreventionMode::NextInstance,
                aftermath: Some(ShieldAftermath::GainLifeToController { per_prevented: 1 }),
                ..
            }
        ));

        // Malformed aftermath shapes remain rejected.
        for bad in [
            json!({
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": "$controller",
                "mode": "all",
                "duration": "until_end_of_turn",
                "aftermath": []
            }),
            json!({
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": "$controller",
                "mode": "all",
                "duration": "until_end_of_turn",
                "aftermath": [{
                    "kind": "gain_life",
                    "fixed_amount": 1,
                    "per_prevented": 1,
                    "player": "$controller"
                }]
            }),
            json!({
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": "$target.0",
                "mode": "all",
                "duration": "until_end_of_turn",
                "aftermath": [{
                    "kind": "place_counters",
                    "counter_name": "+1/+1",
                    "fixed_amount": 0,
                    "per_prevented": 1,
                    "placing_player": "$controller",
                    "subject": "$source"
                }]
            }),
            json!({
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": "*",
                "mode": "all",
                "duration": "until_end_of_turn",
                "aftermath": [{
                    "kind": "deal_damage",
                    "fixed_amount": 0,
                    "per_prevented": 1,
                    "recipient": "$controller",
                    "recipient_kind": "prevented_source_creature_or_controller",
                    "source": "$source"
                }]
            }),
        ] {
            assert!(
                lower_json(6, bad.clone(), &[TargetRequirement::Creature]).is_err(),
                "expected rejection for {bad}"
            );
        }
    }
}
