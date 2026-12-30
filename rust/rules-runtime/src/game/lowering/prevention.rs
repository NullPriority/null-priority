//! Strict lowering for Tier 1 and Tier 2a `create_damage_prevention_shield` effect nodes.
//!
//! Lowers directly into `Operation::CreateDamagePreventionShield` (schema v6+)
//! with zero mirror structs, zero card-name dispatch, closed `DamagePreventionScope`
//! parsing for Tier 2a filters, and fail-closed rejection of unknown scope keys
//! (including `kind: "source_entry_designation_scope"`), Tier 2b `next_instance`,
//! and all Tier 3 shapes (`chosen_source`, `aftermath`, `source_subject_version`, etc.).

use serde_json::{Map, Value};

use crate::game::artifacts::action_targets::TargetRequirement;
use crate::game::artifacts::instruction::{
    DamagePreventionKind, DamagePreventionMode, DamagePreventionSubject, Operation,
};
use crate::game::artifacts::prevention_scope::{
    DamagePreventionScope, ScopeControllerRelation, ScopeObjectRef, ScopeTargetKind,
};
use crate::game::artifacts::quantity::{AmountExpr, BoundAmountRef};
use crate::game::artifacts::{ManaColor, TokenDefinition};

use super::context::{LoweringContext, LoweringError, LoweringResult};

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
    "chosen_source",
    "source_predicate",
    "aftermath",
    "source_subject_version",
    "source_combat_direction",
    "recipient_kind",
    "selector",
    "subject_binding_version",
    "source_controller_target",
    "source_controller_target_version",
    "source_next_instance_batch_version",
    "target_source_next_damage_version",
    "excluded_source_target",
    "excluded_source_target_version",
    "triggered_ability",
    "base_amount",
    "kicked_amount",
    "kicker_sac_land_prevention_version",
];

fn err(msg: impl Into<String>) -> LoweringError {
    LoweringError::native(msg)
}

fn validate_keys(map: &Map<String, Value>) -> LoweringResult<()> {
    for key in map.keys() {
        if TIER3_REJECTED_KEYS.contains(&key.as_str()) {
            return Err(err(format!(
                "unsupported Tier-3 damage prevention field `{key}`"
            )));
        }
        if !ALLOWED_KEYS.contains(&key.as_str()) {
            return Err(err(format!(
                "unsupported damage prevention field `{key}`"
            )));
        }
    }
    Ok(())
}

fn parse_damage_kind(map: &Map<String, Value>) -> LoweringResult<DamagePreventionKind> {
    match map.get("damage_kind") {
        None => Ok(DamagePreventionKind::Any),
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

fn parse_amount(value: &Value) -> LoweringResult<AmountExpr> {
    if let Some(var) = value.as_str() {
        return match var {
            "$x" => Ok(AmountExpr::Captured(BoundAmountRef::AnnouncedX)),
            other => Err(err(format!(
                "unsupported damage prevention amount binding `{other}`"
            ))),
        };
    }
    let raw = value
        .as_i64()
        .ok_or_else(|| err("damage prevention `amount` must be a positive integer or `$x`"))?;
    let amount = i32::try_from(raw)
        .map_err(|_| err("damage prevention `amount` exceeds i32 range"))?;
    if amount <= 0 {
        return Err(err("damage prevention `amount` must be positive"));
    }
    Ok(AmountExpr::Fixed(amount))
}

fn parse_mode(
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
                amount: parse_amount(raw)?,
            })
        }
        "next_instance" => Err(err(
            "damage prevention mode `next_instance` is not yet supported",
        )),
        other => Err(err(format!(
            "unsupported damage prevention mode `{other}`"
        ))),
    }
}

fn parse_application_group(map: &Map<String, Value>) -> LoweringResult<Option<String>> {
    match map.get("application_group_id") {
        None => Ok(None),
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
    let items = value
        .as_array()
        .ok_or_else(|| err(format!("damage prevention scope `{field}` must be an array")))?;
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
    let items = value
        .as_array()
        .ok_or_else(|| err(format!("damage prevention scope `{field}` must be an array")))?;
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
    if let Some(value) = scope_map.get("source_ref") {
        scope.source_ref = Some(parse_scope_object_ref(value, "source_ref", targets)?);
    }
    if let Some(value) = scope_map.get("target_ref") {
        scope.target_ref = Some(parse_scope_object_ref(value, "target_ref", targets)?);
    }
    if let Some(value) = scope_map.get("excluded_source_ref") {
        scope.excluded_source_ref = Some(parse_scope_object_ref(
            value,
            "excluded_source_ref",
            targets,
        )?);
    }
    if let Some(value) = scope_map.get("excluded_target_ref") {
        scope.excluded_target_ref = Some(parse_scope_object_ref(
            value,
            "excluded_target_ref",
            targets,
        )?);
    }
    if let Some(value) = scope_map.get("source_power_max") {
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
    let mode = parse_mode(map, subject)?;
    let application_group = parse_application_group(map)?;
    let scope = parse_scope(map, targets)?;

    Ok(Operation::CreateDamagePreventionShield {
        subject,
        mode,
        damage_kind,
        application_group,
        scope,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::lowering::input::{CardProgram, CardRecord};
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

        let panacea = lower_json(
            6,
            json!({
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": "$target.0",
                "mode": "amount",
                "amount": "$x",
                "duration": "until_end_of_turn"
            }),
            &[TargetRequirement::AnyTarget],
        )
        .expect("Panacea should lower");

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
        assert!(lower_json(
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
        .is_err());

        assert!(lower_json(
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
        .is_err());

        assert!(lower_json(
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
        .is_err());
    }

    #[test]
    fn rejects_schema_v5() {
        assert!(lower_json(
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
        .is_err());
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
            // source_subject_version (Gideon / Goblin Snowman)
            json!({
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": "$source.zone_object",
                "mode": "all",
                "duration": "until_end_of_turn",
                "source_subject_version": 1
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
