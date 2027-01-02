//! Wave 7M closed lowering handlers and fail-closed gap guards for destruction,
//! bounce, source-incarnation mass destruction, and removal/type/combat guards.
//!
//! Zero `todo!`, zero `unimplemented!`, zero silent no-ops, zero card-name dispatch.

#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
use serde_json::{Map, Value};

use np_card_program::artifacts::TokenDefinition;
use np_card_program::artifacts::action_targets::TargetRequirement;
use np_card_program::artifacts::instruction::{Operation, RecipientRef};
use np_card_program::artifacts::object_predicate::ControllerRelation;
use np_card_program::artifacts::recipient::{
    DestructionBatch, RegenerationPolicy, RelativePowerScope,
};
use np_game_types::object::Zone;

use np_lowering_input::context::{
    LoweringContext, LoweringResult, as_u16, err, is_spell_source,
    require_allowed_keys_in_op as require_allowed_keys,
    require_exact_keys_for_op as require_exact_keys, str_field,
};
use np_lower_queries::predicates::{lower_mana_value_filter, lower_object_predicate};

const CAP_COUNTER_ABSENCE: &str = "state_query.permanent.counter_absence";
const CAP_MANA_VALUE_FILTER: &str = "state_query.permanent.mana_value_filter";
const CAP_DESTROY_FIXED_SET: &str = "permanent.destroy.fixed_set";

pub fn req_str<'a>(map: &'a Map<String, Value>, key: &str, op: &str) -> LoweringResult<&'a str> {
    str_field(map, key).ok_or_else(|| err(format!("`{op}` requires string field `{key}`")))
}

fn req_bool(map: &Map<String, Value>, key: &str, op: &str) -> LoweringResult<bool> {
    map.get(key)
        .and_then(Value::as_bool)
        .ok_or_else(|| err(format!("`{op}` requires boolean field `{key}`")))
}

pub fn is_source_binding(raw: &str) -> bool {
    matches!(raw, "$source" | "$source.zone_object")
}

fn is_event_zone(ctx: &LoweringContext<'_>, event: &str, zone: &str) -> bool {
    ctx.current_ability
        .is_some_and(|a| a.event == event && a.active_zone == zone)
}

fn has_sacrifice_source_cost(ctx: &LoweringContext<'_>) -> bool {
    ctx.current_ability
        .and_then(|a| a.cost_schema.as_ref())
        .and_then(Value::as_object)
        .and_then(|c| c.get("sacrifice_source"))
        .and_then(Value::as_bool)
        == Some(true)
}

fn is_battlefield_object_target(target: &TargetRequirement) -> bool {
    match target {
        TargetRequirement::Creature
        | TargetRequirement::Planeswalker
        | TargetRequirement::Battle
        | TargetRequirement::CreatureOrPlaneswalker => true,
        TargetRequirement::Object { predicate } => {
            predicate.zones.as_slice() == [Zone::Battlefield]
        }
        _ => false,
    }
}

fn parse_regeneration(map: &Map<String, Value>, op: &str) -> LoweringResult<RegenerationPolicy> {
    match map.get("regeneration_prohibited") {
        None => Ok(RegenerationPolicy::Allowed),
        Some(v) if v.as_bool() == Some(true) => Ok(RegenerationPolicy::Prohibited),
        Some(_) => Err(err(format!(
            "`{op}` requires `regeneration_prohibited` to be `true` when present"
        ))),
    }
}

fn parse_controller_relation(raw: &str, op: &str) -> LoweringResult<ControllerRelation> {
    match raw {
        "any" => Ok(ControllerRelation::Any),
        "actor" | "controller" | "self" => Ok(ControllerRelation::ContextController),
        "opponent" | "opponents" => Ok(ControllerRelation::Opponent),
        other => Err(err(format!(
            "`{op}` has unsupported controller_relation `{other}`"
        ))),
    }
}

const MAX_DESTROY_TARGET_ROLE_SLOTS: u8 = 4;

pub fn is_paid_modal_relic_destruction(node: &Value) -> bool {
    *node == serde_json::json!({"op":"destroy_targets","cards":"$target_group.target",
        "announced_target_count":true,
        "maximum_targets":{"kind":"cast_x_effect_amount","coefficient":1,"schema_version":1}})
}

pub fn lower_paid_modal_relic_destruction(
    ctx: &LoweringContext<'_>, node: &Value, targets: &[TargetRequirement],
    groups: &[np_card_program::artifacts::action_targets::TargetGroup],
    lower_mode_schema: crate::LowerModeSchemaFn<'_>,
    lower_spell_cost: crate::LowerSpellCostFn<'_>,
) -> LoweringResult<Operation> {
    use np_card_program::artifacts::{CardType, ObjectPredicate, action_targets::{TargetCount, TargetGroup, TargetGroupId}};
    let invalid = || err("modal relic destruction requires the declared up-to-X target role");
    let [group] = groups else { return Err(invalid()); };
    let ability = ctx.current_ability.ok_or_else(invalid)?;
    let ordinal = ctx.current_mode.ok_or_else(invalid)?;
    let schema = ability.target_schema.as_ref().ok_or_else(invalid)?;
    let modes = lower_mode_schema(ctx, schema)?;
    let count = TargetCount::AnnouncedX { minimum:0, coefficient:1, up_to:true };
    if ctx.schema_version < 6 || !is_spell_source(ctx) || !targets.is_empty()
        || ctx.current_instruction_index != Some(0) || ctx.has_instruction_children()
        || !is_paid_modal_relic_destruction(node) || !ability.effects.is_empty()
        || !ctx.has_capability("target.cardinality.mana_announced_x")
        || !ctx.has_capability("permanent.destroy.effect")
        || !ctx.has_capability("target.revalidate_resolution")
        || group != &TargetGroup::new(TargetGroupId(0),TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones:vec![Zone::Battlefield], types_any:vec![CardType::Artifact,CardType::Enchantment],
                ..ObjectPredicate::default()
            },
        },count)
        || !modes.branches.iter().any(|branch| branch.mode_id == u16::from(ordinal)
            && branch.targets.is_empty() && branch.target_groups == [group.clone()]
            && branch.effects == std::slice::from_ref(node))
        || !lower_spell_cost(ctx, ability)?.is_some_and(|price| price.x_units == 1)
    {
        return Err(invalid());
    }
    Ok(Operation::DestroyTargets { targets:vec![], announced_target_count:true,
        regeneration:RegenerationPolicy::Allowed })
}

/// Closed lowerer for `"destroy_targets"` with fixed `maximum_targets`.
///
/// - `cards` must be `"$targets"`.
/// - `maximum_targets` must be a fixed positive integer matching `targets.len()`.
/// - Optional `target_roles: true` (e.g. *Hull Breach*, *Decimate*) requires fixed
///   `maximum_targets` in `2..=4` matching `targets.len()`, rejects non-`true` values,
///   and cannot be combined with `announced_target_count`.
/// - Rejects `announced_target_count: true` and dynamic `maximum_targets`
///   expressions (e.g. `cast_x_effect_amount`).
/// - All declared targets must be battlefield permanent targets.
/// - Single target lowers to `Operation::Destroy { target: 0 }` (sv < 3 creature)
///   or `Operation::DestructionBatch` (sv >= 3).
/// - Multiple targets (sv >= 4) lower to `Operation::Sequence` of
///   `Operation::DestructionBatch { recipients: AnnouncedTarget { slot }, .. }`.
pub fn optional_graveyard_controller_targets(schema: &Value, effects: &[Value]) -> bool {
    schema == &serde_json::json!({"categories":["permanent"],"zones":["battlefield"],
        "types_none":["creature"],"up_to":3})
        && matches!(effects, [root] if root.as_object().is_some_and(|map| map.len() == 3)
            && root["op"] == "offer_optional_effect" && root["player"] == "$controller"
            && matches!(root["effects"].as_array().map(Vec::as_slice), Some([child])
                if child["op"] == "destroy_targets" && child["followup"]["schema_version"] == 2))
}

pub fn lower_destroy_targets(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
    bounded_destruction_group: crate::BoundedDestructionGroupFn<'_>,
    lower_fixed_token: crate::LowerFixedTokenFn<'_>,
) -> LoweringResult<Operation> {
    if let Some(followup) = map.get("followup") {
        use np_lower_tokens::tokens::register_token;
        use serde_json::json;
        let invalid = || err("unsupported destruction controller token result");
        let ability = ctx.current_ability.ok_or_else(invalid)?;
        let schema = ability.target_schema.as_ref().ok_or_else(invalid)?;
        let token = followup.get("token").ok_or_else(invalid)?;
        let graveyard_only = followup["schema_version"].as_u64() == Some(2);
        if ctx.schema_version < 6 || !targets.is_empty()
            || (!graveyard_only && ctx.has_instruction_children())
            || ctx.current_mode.is_some() || ability.effects.len() != 1
            || !["permanent.destroy.effect","resolution.effect.fixed_homogeneous_target_set",
                "target.revalidate_resolution","token.creation.fixed_definition","token.creation.fixed_distributed"]
                .iter().all(|cap| ability.has_capability(cap))
            || token["quantity"] != 1 || token.as_object().is_none_or(|obj| obj.len()!=5)
        {
            return Err(invalid());
        }
        let destroyed_only = match followup["schema_version"].as_u64() {
            Some(1) if ability.event == "resolve" && ability.active_zone == "stack"
                && ability.has_capability("permanent.destroy.announced_targets_controller_tokens")
                && ability.has_capability("target.cardinality.any_number")
                && schema == &json!({"categories":["permanent"],"zones":["battlefield"],
                    "types_any":["creature"],"count_parameter":{
                        "schema_version":2,"selection":"up_to","parameter":"any_number"}})
                && Value::Object(map.clone()) == json!({
                    "op":"destroy_targets","cards":"$targets","announced_target_count":true,
                    "maximum_targets":{"kind":"selected_target_count","schema_version":1},
                    "followup":{"schema_version":1,"token":token}
                }) => true,
            Some(2) if ability.event == "permanent.enter.self" && ability.active_zone == "battlefield"
                && ctx.current_instruction_index == Some(0)
                && ctx.instruction_path().is_some_and(|path| matches!(path.children(),
                    [child] if child.branch == np_card_program::artifacts::instruction_path::InstructionBranch::Optional
                        && child.slot == 0))
                && ability.has_capability("permanent.destroy.optional_target_graveyard_controller_tokens")
                && ability.has_capability("effect.choice.optional_fixed")
                && ability.has_capability("trigger.event.normalized_zone_change")
                && optional_graveyard_controller_targets(schema, &ability.effects)
                && ability.event_condition.as_ref().is_none_or(Value::is_null)
                && ability.trigger_limit.as_ref().is_none_or(Value::is_null)
                && ability.effects[0]["effects"][0].as_object() == Some(map)
                && Value::Object(map.clone()) == json!({
                    "op":"destroy_targets","cards":"$targets","maximum_targets":3,
                    "followup":{"schema_version":2,"token":token}
                }) => true,
            Some(3) if ability.event == "permanent.enter.self" && ability.active_zone == "battlefield"
                && ability.has_capability("permanent.destroy.controller_token_result")
                && schema == &json!({"categories":["permanent"],"zones":["battlefield"],
                    "supertypes_any":["legendary"],"up_to":1})
                && Value::Object(map.clone()) == json!({
                    "op":"destroy_targets","cards":"$targets","maximum_targets":1,
                    "followup":{"schema_version":3,"token":token}
                }) => false,
            _ => return Err(invalid()),
        };
        let definition = lower_fixed_token(ctx, token)?;
        let token = register_token(derivatives, definition);
        return Ok(Operation::DestroyForControllerTokens { token, destroyed_only, graveyard_only });
    }
    require_allowed_keys(
        map,
        &[
            "op",
            "cards",
            "maximum_targets",
            "regeneration_prohibited",
            "announced_target_count",
            "target_roles",
        ],
        "destroy_targets",
    )?;
    let has_target_roles = map.contains_key("target_roles");
    if has_target_roles {
        if map.contains_key("announced_target_count") {
            return Err(err(
                "destroy_targets cannot combine `announced_target_count` and `target_roles`",
            ));
        }
        if map.get("target_roles").and_then(Value::as_bool) != Some(true) {
            return Err(err(
                "destroy_targets `target_roles` must be literal `true`",
            ));
        }
    }
    if req_str(map, "cards", "destroy_targets")? != "$targets" {
        return Err(err("destroy_targets requires `cards: \"$targets\"`"));
    }
    let regeneration = parse_regeneration(map, "destroy_targets")?;
    if map.get("announced_target_count").and_then(Value::as_bool) == Some(true) {
        if ctx.schema_version < 6 {
            return Err(err(
                "destroy_targets with `announced_target_count: true` requires schema_version >= 6",
            ));
        }
        if ctx.current_ability.is_none() {
            return Err(err("destroy_targets requires an active ability context"));
        }
        let max_obj = map
            .get("maximum_targets")
            .and_then(Value::as_object)
            .ok_or_else(|| {
                err("destroy_targets with `announced_target_count: true` requires object `maximum_targets`")
            })?;
        match max_obj.get("kind").and_then(Value::as_str) {
            Some("selected_target_count") => {
                require_exact_keys(max_obj, &["kind", "schema_version"], "destroy_targets.maximum_targets")?;
                if as_u16(&max_obj["schema_version"]) != Some(1) {
                    return Err(err(
                        "destroy_targets `selected_target_count` requires `schema_version: 1`",
                    ));
                }
            }
            Some("cast_x_effect_amount") => {
                require_exact_keys(max_obj, &["kind", "schema_version", "coefficient"], "destroy_targets.maximum_targets")?;
                if as_u16(&max_obj["schema_version"]) != Some(1) {
                    return Err(err(
                        "destroy_targets `cast_x_effect_amount` requires `schema_version: 1`",
                    ));
                }
                let coeff = max_obj
                    .get("coefficient")
                    .and_then(Value::as_u64)
                    .filter(|&n| n > 0)
                    .ok_or_else(|| {
                        err("destroy_targets `cast_x_effect_amount` requires positive integer `coefficient`")
                    })?;
                let _ = coeff;
            }
            Some(other) => {
                return Err(err(format!(
                    "destroy_targets with `announced_target_count: true` has unsupported `maximum_targets.kind` `{other}`"
                )));
            }
            None => {
                return Err(err(
                    "destroy_targets with `announced_target_count: true` requires string `maximum_targets.kind`",
                ));
            }
        }
        if !targets.iter().all(is_battlefield_object_target) {
            return Err(err(
                "destroy_targets requires all declared targets to be battlefield permanents",
            ));
        }
        return Ok(Operation::DestroyTargets {
            targets: Vec::new(),
            regeneration,
            announced_target_count: true,
        });
    }
    let max_targets = map
        .get("maximum_targets")
        .and_then(Value::as_u64)
        .and_then(|n| u8::try_from(n).ok())
        .filter(|&n| n > 0)
        .ok_or_else(|| {
            err("destroy_targets requires a fixed positive integer `maximum_targets`")
        })?;
    if has_target_roles && !(2..=MAX_DESTROY_TARGET_ROLE_SLOTS).contains(&max_targets) {
        return Err(err(format!(
            "destroy_targets `target_roles: true` requires fixed `maximum_targets` in 2..={MAX_DESTROY_TARGET_ROLE_SLOTS}, got {max_targets}"
        )));
    }
    if targets.is_empty() && ctx.schema_version >= 6 && !has_target_roles {
        use np_card_program::artifacts::action_targets::TargetCount;
        let ability = ctx.current_ability.ok_or_else(|| err("missing destroy group owner"))?;
        let schema = ability.target_schema.as_ref().ok_or_else(|| err("missing destroy group schema"))?;
        if !bounded_destruction_group(schema, &ability.effects)
            || !["permanent.destroy.effect", "resolution.effect.fixed_homogeneous_target_set",
                "target.revalidate_resolution"].iter().all(|cap| ability.has_capability(cap))
        {
            return Err(err("destroy_targets requires the exact grouped destruction clauses"));
        }
        let groups = np_lower_targets::targets::lower_target_groups(ctx, schema)?;
        if !matches!(groups.as_slice(), [group] if group.requirement.is_battlefield_object()
            && group.division.is_none() && group.division_spec.is_none()
            && matches!(group.count, TargetCount::Range { minimum: 0 | 1, maximum }
                if maximum == u16::from(max_targets)))
        {
            return Err(err("destroy_targets maximum must equal its permanent group bound"));
        }
        return Ok(Operation::DestroyTargets {
            targets: Vec::new(), regeneration, announced_target_count: true,
        });
    }
    if targets.len() != usize::from(max_targets) {
        return Err(err(format!(
            "destroy_targets `maximum_targets` ({max_targets}) does not match declared target slot count ({})",
            targets.len()
        )));
    }
    if !targets.iter().all(is_battlefield_object_target) {
        return Err(err(
            "destroy_targets requires all declared targets to be battlefield permanents",
        ));
    }

    if ctx.schema_version < 3 {
        if max_targets == 1
            && targets == [TargetRequirement::Creature]
            && regeneration == RegenerationPolicy::Allowed
        {
            return Ok(Operation::Destroy { target: 0 });
        }
        return Err(err(
            "legacy destroy_targets (schema_version < 3) requires a single creature target without regeneration_prohibited",
        ));
    }

    if ctx.current_ability.is_none() {
        return Err(err("destroy_targets requires an active ability context"));
    }

    if max_targets == 1 {
        return Ok(Operation::DestructionBatch {
            batch: DestructionBatch {
                recipients: RecipientRef::AnnouncedTarget { slot: 0 },
                regeneration,
            },
        });
    }

    if ctx.schema_version < 4 {
        return Err(err(
            "multi-target destroy_targets requires schema_version >= 4 for Operation::Sequence",
        ));
    }

    let body = (0..max_targets)
        .map(|slot| Operation::DestructionBatch {
            batch: DestructionBatch {
                recipients: RecipientRef::AnnouncedTarget { slot },
                regeneration,
            },
        })
        .collect();
    Ok(Operation::Sequence { body })
}

fn follows_target_creature_count_loss(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> bool {
    if ctx.schema_version < 6 || !is_spell_source(ctx)
        || ctx.current_instruction_index != Some(1) || ctx.instruction_child_depth != 0
        || !matches!(targets, [TargetRequirement::OpponentPlayer])
        || !ctx.has_capability("resolution.effect.target_creature_count_loss_then_destroy")
        || !ctx.has_capability("permanent.destroy.fixed_set")
    {
        return false;
    }
    let Some(ability) = ctx.current_ability else { return false; };
    let [first, second] = ability.effects.as_slice() else { return false; };
    let Some(first) = first.as_object() else { return false; };
    if second.as_object() != Some(map) || str_field(first, "op") != Some("lose_life")
        || str_field(first, "player") != Some("$target.0")
    {
        return false;
    }
    use np_card_program::artifacts::object_predicate::{ControllerRelation, ObjectPredicate};
    use np_card_program::artifacts::quantity::AmountExpr;
    let predicate = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        controller: ControllerRelation::ContextController,
        types_all: vec![np_card_program::artifacts::CardType::Creature],
        ..ObjectPredicate::default()
    };
    first.get("amount").is_some_and(|raw| np_lower_queries::quantities::lower_amount(raw, ctx.schema_version)
        .is_ok_and(|amount| amount == (AmountExpr::TargetPlayerBattlefieldCount { slot: 0, predicate })))
}

/// Closed lowerer for `destroy_all` accepting `source: "$source" | "$source.zone_object"`,
/// optional `source_incarnation_exclusion_version: 1` (requiring `set.exclude_source: true`),
/// and `selection_kind: "target_relative_power_destruction"` (sv >= 6 with declared targets).
///
/// Attached destruction is limited to Curses on the trigger controller.
pub fn lower_destroy_all_source_incarnation(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 3 {
        return Err(err("`destroy_all` requires schema_version >= 3"));
    }
    if let Some(followup) = map.get("followup") {
        if !followup.is_null() {
            if ctx.schema_version >= 6 {
                if let Ok(spec) =
                    crate::destruction_destroy_regen::parse_destroy_all_spec(map, ctx.schema_version)
                {
                    return Err(err(format!(
                        "destroy_all `followup` (sv={}, {:?}) is unsupported: DestructionBatch has no per-destroyed-permanent result binding",
                        spec.followup.schema_version, spec.followup.effect
                    )));
                }
            }
            return Err(err(
                "destroy_all `followup` is unsupported: DestructionBatch has no per-destroyed-permanent result binding",
            ));
        }
    }
    require_allowed_keys(
        map,
        &[
            "op",
            "source",
            "set",
            "regeneration_prohibited",
            "source_incarnation_exclusion_version",
        ],
        "destroy_all",
    )?;
    if !is_source_binding(req_str(map, "source", "destroy_all")?) {
        return Err(err(
            "`destroy_all` requires `source` to be `\"$source\"` or `\"$source.zone_object\"`",
        ));
    }
    let source_incarnation_exclusion = match map.get("source_incarnation_exclusion_version") {
        None => false,
        Some(v) if v.as_u64() == Some(1) => true,
        Some(_) => {
            return Err(err(
                "`destroy_all` requires `source_incarnation_exclusion_version` to be `1` when present",
            ));
        }
    };
    let regeneration = parse_regeneration(map, "destroy_all")?;
    let selector = map
        .get("set")
        .and_then(Value::as_object)
        .ok_or_else(|| err("`destroy_all` requires object field `set`"))?;

    if selector.contains_key("missing_color_version") {
        return lower_creatures_missing_a_color(ctx, map, targets, selector, regeneration);
    }
    if let Some(kind) = str_field(selector, "selection_kind") {
        if kind == "attached_permanent_destruction" {
            return lower_curses_attached_to_controller(ctx, map, targets);
        }
        if kind == "target_relative_power_destruction" {
            if ctx.schema_version < 6 {
                return Err(err(
                    "`destroy_all` `target_relative_power_destruction` requires schema_version >= 6",
                ));
            }
            if targets.is_empty() {
                return Err(err(
                    "`destroy_all` `target_relative_power_destruction` requires at least one declared target",
                ));
            }
            if source_incarnation_exclusion {
                return Err(err(
                    "`destroy_all` `target_relative_power_destruction` does not support `source_incarnation_exclusion_version`",
                ));
            }
            if regeneration != RegenerationPolicy::Allowed {
                return Err(err(
                    "`destroy_all` `target_relative_power_destruction` does not support `regeneration_prohibited`",
                ));
            }
            require_exact_keys(
                selector,
                &["schema_version", "scope", "selection_kind", "target_ref"],
                "destroy_all.set",
            )?;
            if as_u16(&selector["schema_version"]) != Some(1) {
                return Err(err(
                    "`destroy_all` `target_relative_power_destruction` requires `schema_version: 1`",
                ));
            }
            if req_str(selector, "target_ref", "destroy_all.set")? != "$target.0" {
                return Err(err(
                    "`destroy_all` `target_relative_power_destruction` requires `target_ref: \"$target.0\"`",
                ));
            }
            let scope = match req_str(selector, "scope", "destroy_all.set")? {
                "greater" => RelativePowerScope::Greater,
                "less_than_controlled" => RelativePowerScope::LessThanControlled,
                other => {
                    return Err(err(format!(
                        "`destroy_all` `target_relative_power_destruction` has unsupported scope `{other}`"
                    )));
                }
            };
            return Ok(Operation::DestructionBatch {
                batch: DestructionBatch {
                    recipients: RecipientRef::BattlefieldRelativePower {
                        slot: 0,
                        scope,
                        predicate: None,
                    },
                    regeneration: RegenerationPolicy::Allowed,
                },
            });
        }
        return Err(err(format!(
            "`destroy_all` selection_kind `{kind}` has no native DestructionBatch representation"
        )));
    }

    let count_loss_sweep = !targets.is_empty() && follows_target_creature_count_loss(ctx, map, targets);
    if !targets.is_empty() && !count_loss_sweep {
        return Err(err(
            "`destroy_all` requires no targets unless using `selection_kind: \"target_relative_power_destruction\"`",
        ));
    }

    let has_mv = selector.contains_key("mana_value_filter");
    let has_counter_absence = selector
        .get("query")
        .and_then(Value::as_object)
        .and_then(|q| q.get("state_predicate"))
        .and_then(Value::as_object)
        .is_some_and(|sp| sp.contains_key("counter_absence"));

    let expected_keys: &[&str] = if has_mv {
        &[
            "controller_relation",
            "target_controller",
            "query",
            "exclude_source",
            "mana_value_filter",
        ]
    } else {
        &[
            "controller_relation",
            "target_controller",
            "query",
            "exclude_source",
        ]
    };
    require_exact_keys(selector, expected_keys, "destroy_all.set")?;
    if !selector["target_controller"].is_null() {
        return Err(err("`destroy_all.set` requires `target_controller: null`"));
    }

    if has_mv || has_counter_absence {
        if ctx.schema_version < 6 {
            return Err(err(
                "`destroy_all` mana_value_filter and counter_absence sweeps require schema_version >= 6",
            ));
        }
        let activated_sweep = has_counter_absence
            && !has_mv
            && is_event_zone(ctx, "activate", "battlefield")
            && has_sacrifice_source_cost(ctx)
            && ctx.has_capability(CAP_DESTROY_FIXED_SET)
            && ctx.has_capability(CAP_COUNTER_ABSENCE);
        if !is_spell_source(ctx) && !activated_sweep {
            return Err(err(
                "`destroy_all` filtered sweep requires a resolving spell or sacrifice-source activated sweep",
            ));
        }
        if has_counter_absence && !ctx.has_capability(CAP_COUNTER_ABSENCE) {
            return Err(err(
                "`destroy_all` counter_absence requires capability `state_query.permanent.counter_absence`",
            ));
        }
        if has_mv && !ctx.has_capability(CAP_MANA_VALUE_FILTER) {
            return Err(err(
                "`destroy_all` mana_value_filter requires capability `state_query.permanent.mana_value_filter`",
            ));
        }
    }

    let relation = parse_controller_relation(
        req_str(selector, "controller_relation", "destroy_all.set")?,
        "destroy_all.set",
    )?;
    let exclude_source = req_bool(selector, "exclude_source", "destroy_all.set")?;
    if source_incarnation_exclusion && !exclude_source {
        return Err(err(
            "`destroy_all` `source_incarnation_exclusion_version: 1` requires `set.exclude_source: true`",
        ));
    }
    let mut predicate = lower_object_predicate(
        &selector["query"],
        &[Zone::Battlefield],
        relation,
        exclude_source,
        ctx.schema_version,
        false,
        has_counter_absence,
    )?;
    if has_mv {
        predicate.mana_value = Some(lower_mana_value_filter(&selector["mana_value_filter"])?);
    }
    if count_loss_sweep {
        use np_card_program::artifacts::object_predicate::ObjectPredicate;
        if source_incarnation_exclusion || regeneration != RegenerationPolicy::Allowed
            || predicate != (ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![np_card_program::artifacts::CardType::Creature],
                ..ObjectPredicate::default()
            })
        {
            return Err(err("target creature count loss requires an unmodified all-creature sweep"));
        }
    }

    Ok(Operation::DestructionBatch {
        batch: DestructionBatch {
            recipients: RecipientRef::Battlefield { predicate },
            regeneration,
        },
    })
}

fn lower_creatures_missing_a_color(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    selector: &Map<String, Value>,
    regeneration: RegenerationPolicy,
) -> LoweringResult<Operation> {
    use np_card_program::artifacts::{CardType, ManaColor, ObjectPredicate};
    let fail = || err("missing-color destruction needs its unqualified creature sweep");
    require_exact_keys(map, &["op","source","set"], "missing-color destruction")?;
    require_exact_keys(selector, &["missing_color_version","controller_relation","exclude_source",
        "target_controller","query"], "missing-color destruction selector")?;
    if ctx.schema_version < 6 || !is_spell_source(ctx) || !targets.is_empty()
        || !ctx.has_capability("permanent.destroy.creatures_missing_a_color")
        || !ctx.has_capability(CAP_DESTROY_FIXED_SET)
        || !ctx.current_ability.is_some_and(|ability| matches!(ability.effects.as_slice(),[sole]
            if sole.as_object() == Some(map)))
        || str_field(map,"op") != Some("destroy_all") || str_field(map,"source") != Some("$source")
        || str_field(selector,"controller_relation") != Some("any")
        || selector["missing_color_version"].as_u64() != Some(1)
        || selector["exclude_source"] != Value::Bool(false) || !selector["target_controller"].is_null()
        || regeneration != RegenerationPolicy::Allowed
    {
        return Err(fail());
    }
    let mut predicate = lower_object_predicate(&selector["query"], &[Zone::Battlefield],
        ControllerRelation::Any, false, ctx.schema_version, false, false)?;
    if predicate != (ObjectPredicate {
        zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
        ..ObjectPredicate::default()
    }) {
        return Err(fail());
    }
    predicate.any_of = [ManaColor::White, ManaColor::Blue, ManaColor::Black, ManaColor::Red, ManaColor::Green]
        .into_iter().map(|color| ObjectPredicate {
            zones: vec![Zone::Battlefield], colors_none: vec![color], ..ObjectPredicate::default()
        }).collect();
    predicate.validate().map_err(|error| err(error.detail))?;
    Ok(Operation::DestructionBatch { batch: DestructionBatch {
        recipients: RecipientRef::Battlefield { predicate }, regeneration,
    } })
}

/// Closed lowerer for `"bounce"` supporting:
/// - `card == "$source" | "$source.zone_object"` -> `Operation::ReturnSourceToHand`
///   (permits sibling instructions to consume declared targets, e.g. tap/reanimate + self-bounce).
/// - `card == "$target.<slot>"` -> `Operation::ReturnToHand { target: slot }`.
/// - `card == "$target_group.clause_0.0"` -> `Operation::ReturnToHand { target: 0 }`.
/// - Explicitly rejects `$event.permanent_object` (no native `Operation`).
pub fn lower_curses_attached_to_controller(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    let exact = serde_json::json!({
        "op":"destroy_all", "source":"$source", "set":{
            "selection_kind":"attached_permanent_destruction",
            "schema_version":1, "scope":"curses_on_actor", "target_ref":null,
        },
    });
    if ctx.schema_version < 6
        || ctx.has_instruction_children()
        || !targets.is_empty()
        || !is_event_zone(ctx, "permanent.enter.self", "battlefield")
        || !ctx.has_capability("permanent.destroy.attached_set")
        || !ctx.has_capability("permanent.destroy.fixed_set")
        || !ctx.has_capability("trigger.event.normalized_zone_change")
        || exact.as_object() != Some(map)
    {
        return Err(err("unsupported attached_permanent_destruction envelope"));
    }
    Ok(Operation::DestructionBatch {
        batch: DestructionBatch {
            recipients: RecipientRef::CursesAttachedToController,
            regeneration: RegenerationPolicy::Allowed,
        },
    })
}

pub fn lower_bounce_extended(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    require_exact_keys(map, &["op", "card"], "bounce")?;
    let card = req_str(map, "card", "bounce")?;

    if is_source_binding(card) {
        return Ok(Operation::ReturnSourceToHand);
    }
    if card == "$event.permanent_object" {
        return Err(err(
            "bounce on `$event.permanent_object` has no native Operation variant",
        ));
    }

    let slot: u8 = if let Some(rest) = card.strip_prefix("$target.") {
        rest.parse::<u8>()
            .map_err(|_| err(format!("bounce has invalid target slot `{card}`")))?
    } else if card == "$target_group.clause_0.0" {
        0
    } else {
        return Err(err(format!(
            "bounce has unsupported `card` reference `{card}`"
        )));
    };

    let target = targets
        .get(usize::from(slot))
        .ok_or_else(|| err(format!("bounce target slot `{slot}` is not declared")))?;
    if *target == TargetRequirement::Creature
        || (ctx.schema_version >= 4 && is_battlefield_object_target(target))
    {
        return Ok(Operation::ReturnToHand { target: slot });
    }
    Err(err(
        "bounce requires a creature or V4+ battlefield permanent target",
    ))
}

pub fn lower_conditional_type_removal_guard(
    _ctx: &LoweringContext<'_>,
    _map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err(
        "conditional creature type removal is a continuous static modifier (handled in continuous/static_effects.rs via PublicCondition::QuantityAtMost and AttachedFormChange::RemoveCreature on sv>=6), not an effect Operation",
    ))
}

pub fn lower_source_modifier_remove_keywords_guard(
    _ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("remove_keywords") {
        return Err(err(
            "source modifier `remove_keywords` is unsupported: layers::Modifier has no keyword-removal field",
        ));
    }
    Err(err(
        "lower_source_modifier_remove_keywords_guard called without `remove_keywords`",
    ))
}

pub fn lower_attached_type_operation_guard(
    _ctx: &LoweringContext<'_>,
    _map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err(
        "unsupported attached type operation (subtypes, remove_types): no native continuous-effect Operation",
    ))
}

pub fn lower_mass_destruction_counter_mv_guard(
    _ctx: &LoweringContext<'_>,
    _map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err(
        "mass destruction counter-based mana_value_filter requires dynamic AmountExpr on ManaValueFilter (currently literal u32 only)",
    ))
}

pub fn self_prevention_suspension_price(
    ctx: &LoweringContext<'_>,
    ability: &np_lowering_input::input::AbilityIR,
    matches_printed_legacy_activation: crate::MatchesPrintedLegacyActivationFn<'_>,
    printed_activation_line: crate::PrintedActivationLineFn<'_>,
) -> Option<u16> {
    let exact = serde_json::json!({"op":"remove_ability_fragment","card":"$source",
        "fragment":{"kind":"static_component","value":{"schema_version":1,
            "semantic_key":"prevent_all_damage_to_self"}}});
    if !matches_printed_legacy_activation(ctx, ability, &exact,
        "activation.permission.public_battlefield")
        || !["continuous.resolution.fixed_characteristics_until_end_of_turn","damage.prevention.static_fixed"]
            .iter().all(|cap| ability.has_capability(cap))
    {
        return None;
    }
    let printed = printed_activation_line(ctx, ability)?;
    let (cost, rest) = printed.split_once(": ")?;
    if rest != r#"Until end of turn, this creature loses "Prevent all damage that would be dealt to this creature." Any player may activate this ability."# {
        return None;
    }
    cost.strip_prefix('{')?.strip_suffix('}')?.parse::<u16>().ok().filter(|cost| matches!(cost, 2 | 3))
}

pub fn lower_remove_ability_fragment_guard(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
    matches_printed_legacy_activation: crate::MatchesPrintedLegacyActivationFn<'_>,
    printed_activation_line: crate::PrintedActivationLineFn<'_>,
    lower_damage_rule: crate::LowerAbilityFn<'_>,
) -> LoweringResult<Operation> {
    use np_card_program::artifacts::AbilityKind;
    let invalid = || err("ability suspension needs a unique printed unconditional self-prevention rule");
    let ability = ctx.current_ability.ok_or_else(invalid)?;
    if self_prevention_suspension_price(ctx, ability, matches_printed_legacy_activation, printed_activation_line).is_none() || !targets.is_empty()
        || ctx.current_instruction_index != Some(0) || ctx.has_instruction_children()
        || ability.effects[0].as_object() != Some(map)
    {
        return Err(invalid());
    }
    let mut rules = ctx.program.abilities.iter().filter(|rule|
        ctx.is_current_face(rule) && printed_activation_line(ctx, rule)
            == Some("Prevent all damage that would be dealt to this creature."));
    let rule = rules.next().ok_or_else(invalid)?;
    if rules.next().is_some() || rule.trust_level != "trusted" || rule.requires_arbiter
        || !matches!(lower_damage_rule(&ctx.for_ability(rule)?, rule)?,
            Some(AbilityKind::DamageRule { rule }) if rule.is_unconditional_self_prevention())
    {
        return Err(invalid());
    }
    Ok(Operation::SuppressSourceSelfPrevention { ability: rule.key.clone() })
}

pub fn lower_remove_from_combat_guard(
    _ctx: &LoweringContext<'_>,
    _map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    Err(err(
        "unsupported effect instruction opcode `remove_from_combat`: no native Operation::RemoveFromCombat variant",
    ))
}

#[cfg(test)]
mod tests {
    use super::*;
    fn lower_destroy_targets(
        ctx: &LoweringContext<'_>,
        map: &Map<String, Value>,
        targets: &[TargetRequirement],
        derivatives: &mut Vec<TokenDefinition>,
    ) -> LoweringResult<Operation> {
        super::lower_destroy_targets(ctx, map, targets, derivatives, &|_, _| false, &crate::test_lower_fixed_token)
    }
    use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use crate::sacrifice_removal_sac::{
        lower_apnap_any_number_sacrifice_guard, lower_apnap_greatest_power_sacrifice_guard,
        lower_apnap_keep_three_then_sacrifice_guard,
        lower_apnap_target_sacrifice_toughness_life_guard,
        lower_etb_opponent_sacrifice_unless_pay_guard,
        lower_optional_payment_affected_sacrifice_alt_guard,
        lower_upkeep_destroy_least_power_self_sac_guard, lower_ward_v3_sacrifice_scope_guard,
        lower_zone_change_sacrifice_price_guard,
    };
    use np_card_program::artifacts::object_predicate::ObjectPredicate;
    use serde_json::json;



    fn make_ctx_data(
        event: &str,
        zone: &str,
        caps: Vec<&str>,
        cost_schema: Option<Value>,
        effects: Vec<Value>,
    ) -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: format!("card-1:{event}:front:n1"),
            ability_id: format!("card-1:{event}:front:n1"),
            face_id: Some("front".to_string()),
            event: event.to_string(),
            active_zone: zone.to_string(),
            destination: (event == "resolve").then(|| "graveyard".to_string()),
            trust_level: "trusted".to_string(),
            capability_dependencies: caps.into_iter().map(str::to_string).collect(),
            coverage: vec!["generated_oracle_ir".to_string()],
            cost_schema,
            effects,
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "card-1".to_string(),
            name: "Test Card".to_string(),
            layout: "normal".to_string(),
            type_line: if event == "resolve" {
                "Sorcery"
            } else {
                "Creature"
            }
            .to_string(),
            mana_cost: Some("{1}{B}".to_string()),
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

    fn as_map(v: &Value) -> &Map<String, Value> {
        v.as_object().expect("test JSON must be an object")
    }

    fn battlefield_target() -> TargetRequirement {
        TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..ObjectPredicate::default()
            },
        }
    }

    #[test]
    fn destruction_token_followup_preserves_controller_basis_and_token_identity() {
        let mut effect = json!({
            "op":"destroy_targets", "cards":"$targets","announced_target_count":true,
            "maximum_targets":{"kind":"selected_target_count","schema_version":1},
            "followup":{"schema_version":1,"token":{
                "op":"create_token","controller":"$controller","name":"Dragon Token","quantity":1,
                "characteristics":{"type_line":"Token Creature — Dragon","power":"4","toughness":"4",
                    "colors":["R"],"keywords":["Flying"],"literal_token_name_version":1}
            }}
        });
        let (record, mut program) = make_ctx_data("resolve","stack",vec![
            "permanent.destroy.effect", "target.revalidate_resolution",
            "resolution.effect.fixed_homogeneous_target_set",
            "permanent.destroy.announced_targets_controller_tokens",
            "target.cardinality.any_number","token.creation.fixed_definition",
            "token.creation.fixed_distributed","combat.block.flying",
        ],None,vec![effect.clone()]);
        program.abilities[0].target_schema = Some(json!({
            "categories":["permanent"],"zones":["battlefield"],"types_any":["creature"],
            "count_parameter":{"schema_version":2,"parameter":"any_number","selection":"up_to"}
        }));
        let ctx = LoweringContext::new(&record,&program,6)
            .for_ability(&program.abilities[0]).unwrap().for_instruction(0);
        let mut tokens = Vec::new();
        let op = lower_destroy_targets(&ctx, as_map(&effect), &[], &mut tokens).unwrap();
        assert!(matches!(op,Operation::DestroyForControllerTokens { token, destroyed_only:true, graveyard_only:false }
            if token == tokens[0].id));
        assert_eq!(tokens[0].power, Some(4));
        effect["followup"]["schema_version"] = json!(3);
        assert!(lower_destroy_targets(&ctx, as_map(&effect), &[], &mut tokens).is_err());
        assert_eq!(tokens.len(),1);
    }


    #[test]
    fn destroy_targets_accepts_single_and_multi_and_rejects_dynamic_x() {
        let (rec, prog) = make_ctx_data("resolve", "stack", vec![], None, vec![]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut deriv = Vec::new();

        // Single target (Rock Soldiers shape)
        let single = json!({"op": "destroy_targets", "cards": "$targets", "maximum_targets": 1});
        let op = lower_destroy_targets(&ctx, as_map(&single), &[battlefield_target()], &mut deriv)
            .unwrap();
        assert!(matches!(
            op,
            Operation::DestructionBatch {
                batch: DestructionBatch {
                    recipients: RecipientRef::AnnouncedTarget { slot: 0 },
                    regeneration: RegenerationPolicy::Allowed,
                }
            }
        ));

        // Two targets (Peace and Quiet / Rain of Salt shape)
        let pair = json!({"op": "destroy_targets", "cards": "$targets", "maximum_targets": 2});
        let op2 = lower_destroy_targets(
            &ctx,
            as_map(&pair),
            &[battlefield_target(), battlefield_target()],
            &mut deriv,
        )
        .unwrap();
        assert!(matches!(op2, Operation::Sequence { body } if body.len() == 2));

        // Dynamic X with announced_target_count: true lowers to Operation::DestroyTargets
        let dyn_x = json!({
            "op": "destroy_targets",
            "cards": "$targets",
            "announced_target_count": true,
            "maximum_targets": {"coefficient": 1, "kind": "cast_x_effect_amount", "schema_version": 1}
        });
        let op_x = lower_destroy_targets(&ctx, as_map(&dyn_x), &[battlefield_target()], &mut deriv)
            .unwrap();
        assert!(matches!(
            op_x,
            Operation::DestroyTargets {
                ref targets,
                regeneration: RegenerationPolicy::Allowed,
                announced_target_count: true,
            } if targets.is_empty()
        ));

        // selected_target_count (Dismantling Wave / Windgrace's Judgment shape)
        let sel = json!({
            "op": "destroy_targets",
            "cards": "$targets",
            "announced_target_count": true,
            "maximum_targets": {"kind": "selected_target_count", "schema_version": 1}
        });
        let op_sel = lower_destroy_targets(&ctx, as_map(&sel), &[], &mut deriv).unwrap();
        assert!(matches!(
            op_sel,
            Operation::DestroyTargets {
                ref targets,
                regeneration: RegenerationPolicy::Allowed,
                announced_target_count: true,
            } if targets.is_empty()
        ));

        // Adjacent reject: dynamic object without announced_target_count
        let missing_flag = json!({
            "op": "destroy_targets",
            "cards": "$targets",
            "maximum_targets": {"coefficient": 1, "kind": "cast_x_effect_amount", "schema_version": 1}
        });
        assert!(
            lower_destroy_targets(&ctx, as_map(&missing_flag), &[battlefield_target()], &mut deriv)
                .is_err()
        );

        // Adjacent reject: mismatched target slot count
        assert!(
            lower_destroy_targets(&ctx, as_map(&pair), &[battlefield_target()], &mut deriv)
                .is_err()
        );
    }

    #[test]
    fn destroy_targets_target_roles_validates_bounds_and_preserves_regen() {
        let (rec, prog) = make_ctx_data("resolve", "stack", vec![], None, vec![]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut deriv = Vec::new();

        // Two role slots (Hull Breach shape)
        let two_roles = json!({
            "op": "destroy_targets",
            "cards": "$targets",
            "maximum_targets": 2,
            "target_roles": true
        });
        let op2 = lower_destroy_targets(
            &ctx,
            as_map(&two_roles),
            &[battlefield_target(), battlefield_target()],
            &mut deriv,
        )
        .unwrap();
        assert_eq!(
            op2,
            Operation::Sequence {
                body: vec![
                    Operation::DestructionBatch {
                        batch: DestructionBatch {
                            recipients: RecipientRef::AnnouncedTarget { slot: 0 },
                            regeneration: RegenerationPolicy::Allowed,
                        },
                    },
                    Operation::DestructionBatch {
                        batch: DestructionBatch {
                            recipients: RecipientRef::AnnouncedTarget { slot: 1 },
                            regeneration: RegenerationPolicy::Allowed,
                        },
                    },
                ],
            }
        );

        // Four role slots with regeneration_prohibited (Decimate / Plague Spores shapes)
        let four_roles_no_regen = json!({
            "op": "destroy_targets",
            "cards": "$targets",
            "maximum_targets": 4,
            "target_roles": true,
            "regeneration_prohibited": true
        });
        let four_targets = [
            battlefield_target(),
            battlefield_target(),
            battlefield_target(),
            battlefield_target(),
        ];
        let op4 = lower_destroy_targets(&ctx, as_map(&four_roles_no_regen), &four_targets, &mut deriv)
            .unwrap();
        assert_eq!(
            op4,
            Operation::Sequence {
                body: (0..4)
                    .map(|slot| Operation::DestructionBatch {
                        batch: DestructionBatch {
                            recipients: RecipientRef::AnnouncedTarget { slot },
                            regeneration: RegenerationPolicy::Prohibited,
                        },
                    })
                    .collect(),
            }
        );

        // Negative: partial slot count
        assert!(
            lower_destroy_targets(&ctx, as_map(&two_roles), &[battlefield_target()], &mut deriv)
                .is_err()
        );
        // Negative: target_roles must be literal true
        let roles_false = json!({
            "op": "destroy_targets",
            "cards": "$targets",
            "maximum_targets": 2,
            "target_roles": false
        });
        assert!(
            lower_destroy_targets(
                &ctx,
                as_map(&roles_false),
                &[battlefield_target(), battlefield_target()],
                &mut deriv,
            )
            .is_err()
        );
        // Negative: maximum_targets < 2
        let roles_one = json!({
            "op": "destroy_targets",
            "cards": "$targets",
            "maximum_targets": 1,
            "target_roles": true
        });
        assert!(
            lower_destroy_targets(&ctx, as_map(&roles_one), &[battlefield_target()], &mut deriv)
                .is_err()
        );
        // Negative: maximum_targets > 4
        let roles_five = json!({
            "op": "destroy_targets",
            "cards": "$targets",
            "maximum_targets": 5,
            "target_roles": true
        });
        let five_targets = [
            battlefield_target(),
            battlefield_target(),
            battlefield_target(),
            battlefield_target(),
            battlefield_target(),
        ];
        assert!(
            lower_destroy_targets(&ctx, as_map(&roles_five), &five_targets, &mut deriv).is_err()
        );
        // Negative: combining target_roles with announced_target_count
        let combined = json!({
            "op": "destroy_targets",
            "cards": "$targets",
            "maximum_targets": 2,
            "target_roles": true,
            "announced_target_count": false
        });
        assert!(
            lower_destroy_targets(
                &ctx,
                as_map(&combined),
                &[battlefield_target(), battlefield_target()],
                &mut deriv,
            )
            .is_err()
        );
        // Negative: unknown key alongside target_roles
        let extra_key = json!({
            "op": "destroy_targets",
            "cards": "$targets",
            "maximum_targets": 2,
            "target_roles": true,
            "extra": true
        });
        assert!(
            lower_destroy_targets(
                &ctx,
                as_map(&extra_key),
                &[battlefield_target(), battlefield_target()],
                &mut deriv,
            )
            .is_err()
        );
        // Negative: schema_version < 4
        let base_v3 = LoweringContext::new(&rec, &prog, 3);
        let ctx_v3 = base_v3
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(
            lower_destroy_targets(
                &ctx_v3,
                as_map(&two_roles),
                &[battlefield_target(), battlefield_target()],
                &mut deriv,
            )
            .is_err()
        );
    }


    #[test]
    fn destroy_all_source_incarnation_accepts_worldslayer_and_relative_power_v6() {
        let (rec, prog) =
            make_ctx_data("combat_damage.player", "battlefield", vec![], None, vec![]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut deriv = Vec::new();

        let worldslayer = json!({
            "op": "destroy_all",
            "source": "$source.zone_object",
            "source_incarnation_exclusion_version": 1,
            "set": {
                "controller_relation": "any",
                "target_controller": null,
                "exclude_source": true,
                "query": {
                    "colors_all": [], "colors_any": [], "controller": null,
                    "exclude_ref": null, "excluded_types": [],
                    "include_phased_out": false, "keywords_all": [],
                    "known_to_actor": null, "owner": null,
                    "subtypes_all": [], "supertypes_all": [],
                    "tapped": null, "token": null,
                    "types_all": [], "types_any": [],
                    "zones": ["battlefield"]
                }
            }
        });
        let op = lower_destroy_all_source_incarnation(&ctx, as_map(&worldslayer), &[], &mut deriv)
            .unwrap();
        assert!(matches!(op, Operation::DestructionBatch { .. }));

        // target_relative_power_destruction without targets fails closed
        let fell = json!({
            "op": "destroy_all",
            "source": "$source",
            "set": {
                "schema_version": 1,
                "scope": "greater",
                "selection_kind": "target_relative_power_destruction",
                "target_ref": "$target.0"
            }
        });
        assert!(
            lower_destroy_all_source_incarnation(&ctx, as_map(&fell), &[], &mut deriv).is_err()
        );

        // target_relative_power_destruction with target at sv >= 6 lowers (Fell the Mighty / Mandate of Abaddon)
        let fell_op = lower_destroy_all_source_incarnation(
            &ctx,
            as_map(&fell),
            &[battlefield_target()],
            &mut deriv,
        )
        .unwrap();
        assert_eq!(
            fell_op,
            Operation::DestructionBatch {
                batch: DestructionBatch {
                    recipients: RecipientRef::BattlefieldRelativePower {
                        slot: 0,
                        scope: RelativePowerScope::Greater,
                        predicate: None,
                    },
                    regeneration: RegenerationPolicy::Allowed,
                },
            }
        );

        let mandate = json!({
            "op": "destroy_all",
            "source": "$source",
            "set": {
                "schema_version": 1,
                "scope": "less_than_controlled",
                "selection_kind": "target_relative_power_destruction",
                "target_ref": "$target.0"
            }
        });
        let mandate_op = lower_destroy_all_source_incarnation(
            &ctx,
            as_map(&mandate),
            &[battlefield_target()],
            &mut deriv,
        )
        .unwrap();
        assert_eq!(
            mandate_op,
            Operation::DestructionBatch {
                batch: DestructionBatch {
                    recipients: RecipientRef::BattlefieldRelativePower {
                        slot: 0,
                        scope: RelativePowerScope::LessThanControlled,
                        predicate: None,
                    },
                    regeneration: RegenerationPolicy::Allowed,
                },
            }
        );

        // Schema-v6 gate for target_relative_power_destruction
        let base_v5 = LoweringContext::new(&rec, &prog, 5);
        let ctx_v5 = base_v5
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(
            lower_destroy_all_source_incarnation(
                &ctx_v5,
                as_map(&fell),
                &[battlefield_target()],
                &mut deriv,
            )
            .is_err()
        );

        // Adjacent reject: source_incarnation_exclusion_version without exclude_source
        let bad_excl = json!({
            "op": "destroy_all",
            "source": "$source.zone_object",
            "source_incarnation_exclusion_version": 1,
            "set": {
                "controller_relation": "any",
                "target_controller": null,
                "exclude_source": false,
                "query": {"zones": ["battlefield"]}
            }
        });
        assert!(
            lower_destroy_all_source_incarnation(&ctx, as_map(&bad_excl), &[], &mut deriv).is_err()
        );
    }

    #[test]
    fn bounce_extended_accepts_source_and_clause_group_and_rejects_event_object() {
        let (rec, prog) = make_ctx_data("activate", "battlefield", vec![], None, vec![]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut deriv = Vec::new();

        // Source self-bounce even with sibling target (Mtenda Griffin / Cyclopean Snare)
        let self_b = json!({"op": "bounce", "card": "$source"});
        assert_eq!(
            lower_bounce_extended(
                &ctx,
                as_map(&self_b),
                &[TargetRequirement::Creature],
                &mut deriv
            )
            .unwrap(),
            Operation::ReturnSourceToHand
        );

        // Clause 0 group target (Aether Helix)
        let grp = json!({"op": "bounce", "card": "$target_group.clause_0.0"});
        assert_eq!(
            lower_bounce_extended(&ctx, as_map(&grp), &[battlefield_target()], &mut deriv).unwrap(),
            Operation::ReturnToHand { target: 0 }
        );

        // Adjacent reject: $event.permanent_object (Dissipation Field)
        let ev = json!({"op": "bounce", "card": "$event.permanent_object"});
        assert!(lower_bounce_extended(&ctx, as_map(&ev), &[], &mut deriv).is_err());
    }

    #[test]
    fn all_fail_closed_guards_return_err() {
        let (rec, prog) = make_ctx_data("resolve", "stack", vec![], None, vec![]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut deriv = Vec::new();

        let cases = [
            json!({"followup": {}}),
            json!({"remove_keywords": ["Trample"]}),
            json!({"any_number_sacrifice_result": {}}),
            json!({"greatest_power_sacrifice": {}}),
            json!({"target_sacrifice_toughness_life": {}}),
            json!({"keep_three_then_sacrifice": 1}),
            json!({"affected_player_sacrifice_alternative": 2}),
        ];
        assert!(
            lower_conditional_type_removal_guard(&ctx, as_map(&cases[0]), &[], &mut deriv).is_err()
        );
        assert!(
            lower_source_modifier_remove_keywords_guard(&ctx, as_map(&cases[1]), &[], &mut deriv)
                .is_err()
        );
        assert!(
            lower_apnap_any_number_sacrifice_guard(&ctx, as_map(&cases[2]), &[], &mut deriv)
                .is_err()
        );
        assert!(
            lower_attached_type_operation_guard(&ctx, as_map(&cases[0]), &[], &mut deriv).is_err()
        );
        assert!(
            lower_mass_destruction_counter_mv_guard(&ctx, as_map(&cases[0]), &[], &mut deriv)
                .is_err()
        );
        assert!(
            lower_apnap_greatest_power_sacrifice_guard(&ctx, as_map(&cases[3]), &[], &mut deriv)
                .is_err()
        );
        assert!(
            lower_ward_v3_sacrifice_scope_guard(&ctx, as_map(&cases[0]), &[], &mut deriv).is_err()
        );
        assert!(
            lower_apnap_target_sacrifice_toughness_life_guard(
                &ctx,
                as_map(&cases[4]),
                &[],
                &mut deriv
            )
            .is_err()
        );
        assert!(
            lower_etb_opponent_sacrifice_unless_pay_guard(&ctx, as_map(&cases[0]), &[], &mut deriv)
                .is_err()
        );
        assert!(
            lower_zone_change_sacrifice_price_guard(&ctx, as_map(&cases[0]), &[], &mut deriv)
                .is_err()
        );
        assert!(
            lower_upkeep_destroy_least_power_self_sac_guard(
                &ctx,
                as_map(&cases[0]),
                &[],
                &mut deriv
            )
            .is_err()
        );
        assert!(
            lower_remove_ability_fragment_guard(
                &ctx,
                as_map(&cases[0]),
                &[],
                &mut deriv,
                &|_, _, _, _| false,
                &|_, _| None,
                &|_, _| Ok(None),
            )
            .is_err()
        );
        assert!(
            lower_apnap_keep_three_then_sacrifice_guard(&ctx, as_map(&cases[5]), &[], &mut deriv)
                .is_err()
        );
        assert!(lower_remove_from_combat_guard(&ctx, as_map(&cases[0]), &[], &mut deriv).is_err());
        assert!(
            lower_optional_payment_affected_sacrifice_alt_guard(
                &ctx,
                as_map(&cases[6]),
                &[],
                &mut deriv
            )
            .is_err()
        );
    }

    #[test]
    fn destroy_all_followup_uses_w8_destroy_regen_diagnostic() {
        let (rec, prog) = make_ctx_data("resolve", "stack", vec![], None, vec![]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut deriv = Vec::new();

        let life_followup = json!({
            "op": "destroy_all",
            "source": "$source",
            "set": {"controller_relation": "any", "exclude_source": false, "query": {}},
            "followup": {
                "schema_version": 1,
                "scope": {"controller_relation": "any"},
                "effect": {"op": "life", "delta": 2, "player": "$controller"}
            }
        });
        let err_inc =
            lower_destroy_all_source_incarnation(&ctx, as_map(&life_followup), &[], &mut deriv)
                .unwrap_err();
        assert!(err_inc.message.contains("sv=1"));
        assert!(err_inc.message.contains("LifeDelta"));
    }

}
