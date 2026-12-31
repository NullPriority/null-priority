//! Strict lowering for Tier 1 and Tier 2a `create_damage_prevention_shield` effect nodes.
//!
//! Lowers directly into `Operation::CreateDamagePreventionShield` (schema v6+)
//! with zero mirror structs, zero card-name dispatch, closed `DamagePreventionScope`
//! parsing for Tier 2a filters, and fail-closed rejection of unknown scope keys
//! (including `kind: "source_entry_designation_scope"`), Tier 2b `next_instance`,
//! and all Tier 3 shapes (`chosen_source`, `aftermath`, `source_subject_version`, etc.).

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{
    DamagePreventionKind, DamagePreventionMode, DamagePreventionSubject, Operation,
};
use _np_rules_native::game::artifacts::prevention_scope::{
    DamagePreventionScope, ScopeControllerRelation, ScopeObjectRef, ScopeTargetKind,
};
use _np_rules_native::game::artifacts::quantity::{AmountExpr, BoundAmountRef};
use _np_rules_native::game::artifacts::{ManaColor, TokenDefinition};

use super::context::{LoweringContext, LoweringResult, err};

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
    "aftermath",
    "selector",
    "subject_binding_version",
    "source_controller_target",
    "source_controller_target_version",
    "source_next_instance_batch_version",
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
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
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
        other => Err(err(format!(
            "unsupported damage prevention subject `{other}`"
        ))),
    }
}

fn parse_amount(ctx: &LoweringContext<'_>, value: &Value) -> LoweringResult<AmountExpr> {
    if let Some(var) = value.as_str() {
        return match var {
            "$x" => {
                if !super::context::is_spell_source(ctx) {
                    return Err(err(
                        "announced X damage prevention shield on non-spell ability requires activated X runtime support",
                    ));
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
        "next_instance" => Err(err(
            "damage prevention mode `next_instance` is not yet supported",
        )),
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
pub(super) fn lower_create_damage_prevention_shield(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err(
            "create_damage_prevention_shield requires schema version 6+",
        ));
    }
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

    let damage_kind = parse_damage_kind(map)?;
    let subject = parse_subject(map, targets)?;
    let mode = parse_mode(ctx, map, subject)?;
    let application_group = parse_application_group(map)?;
    let mut scope = parse_scope(map, targets)?;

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
            parse_chosen_source_combat_filter(map, subject, &mode, damage_kind, targets)?;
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

    Ok(Operation::CreateDamagePreventionShield {
        subject,
        mode,
        damage_kind,
        application_group,
        scope,
    })
}

fn parse_chosen_source_combat_filter(
    map: &Map<String, Value>,
    subject: DamagePreventionSubject,
    mode: &DamagePreventionMode,
    damage_kind: DamagePreventionKind,
    targets: &[TargetRequirement],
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

    if subject != DamagePreventionSubject::Any
        || !matches!(mode, DamagePreventionMode::All)
        || damage_kind != DamagePreventionKind::Combat
    {
        return Err(err(
            "unsupported Tier-3 damage prevention field `chosen_source`",
        ));
    }
    let chosen_raw = map
        .get("chosen_source")
        .ok_or_else(|| err("unsupported Tier-3 damage prevention field `source_predicate`"))?;
    let chosen_ref = parse_scope_object_ref(chosen_raw, "chosen_source", targets)?;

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

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{CardProgram, CardRecord};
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
        lower_create_damage_prevention_shield(&ctx, map, targets, &mut derivatives)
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
        // Non-spell contexts without activated X runtime support must fail closed.
        let non_spell_err =
            lower_json(6, panacea_ir.clone(), &[TargetRequirement::AnyTarget]).unwrap_err();
        assert!(
            non_spell_err
                .message
                .contains("activated X runtime support")
        );

        let (record, mut program) = test_data();
        program.faces.push(crate::lowering::input::FaceIR::default());
        program.abilities.push(crate::lowering::input::AbilityIR {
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
            &mut derivatives,
        )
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
            }
        );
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
}
