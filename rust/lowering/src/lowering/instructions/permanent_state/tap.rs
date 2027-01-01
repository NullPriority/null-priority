use std::collections::BTreeSet;

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{Operation, UntapLandsControllerScope};
use _np_rules_native::game::artifacts::object_predicate::ObjectPredicate;
use _np_rules_native::game::artifacts::{CardType, TokenDefinition};
use _np_rules_native::game::state::Zone;

use crate::lowering::context::{LoweringContext, LoweringResult, err, exact_keys, str_field};
use crate::lowering::targets::is_permanent_target_list;

fn require_exact_keys(op: &str, map: &Map<String, Value>, expected: &[&str]) -> LoweringResult<()> {
    if exact_keys(map, expected) {
        Ok(())
    } else {
        Err(err(format!(
            "{op} has unexpected fields: got {:?}, expected {:?}",
            map.keys().collect::<BTreeSet<_>>(),
            expected
        )))
    }
}

// ============================================================================
// Closed lowerers backed by existing `Operation::*` variants
// ============================================================================

/// Lower `tap_targets` into [`Operation::TapTarget`] (single plain target) or
/// [`Operation::Sequence`] of [`Operation::TapTarget`] (multiple plain targets),
/// or [`Operation::Sequence`] of `[TapTarget, ProhibitNextUntap { steps: 1 }]`
/// pairs when `prohibit_next_untap: true` (Wave 8N-5 / 8W-3).
///
/// Corpus audit (70/80 `tap_targets` nodes match these exact shapes):
/// - Plain 3-key shape (58 nodes):
///   - `{"op": "tap_targets", "cards": "$targets", "maximum_targets": 1}` (21)
///   - `{"op": "tap_targets", "cards": "$targets", "maximum_targets": 2}` (27, e.g. Amazing Acrobatics)
///   - `{"op": "tap_targets", "cards": "$targets", "maximum_targets": 3}` (8)
///   - `{"op": "tap_targets", "cards": "$targets", "maximum_targets": 4}` (2)
/// - `prohibit_next_untap: true` 4-key shape (12 nodes):
///   - `{"op": "tap_targets", "cards": "$targets", "maximum_targets": 1, "prohibit_next_untap": true}` (1: Tamiyo, Compleated Sage)
///   - `{"op": "tap_targets", "cards": "$targets", "maximum_targets": 2, "prohibit_next_untap": true}` (11: Snow Day, Sudden Storm, Frost Breath, Chilling Grasp, Will of the Naga, Frostveil Ambush, Said // Done, Decision Paralysis, Adverse Conditions, Tamiyo, Field Researcher, Saiba Trespassers)
///
/// Announced cardinalities use `lower_announced_tap` with a validated target group.
/// Other riders that fail closed explicitly:
/// - `grouped_controller_tap_state_version` (1 node)
/// - `$target_group.*` bindings (1 node)
/// - non-boolean `prohibit_next_untap` or extra unsupported keys
pub(crate) fn lower_tap_targets(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("announced_target_count") {
        return Err(err(
            "tap_targets with `announced_target_count` (dynamic X/selected count) is outside the closed Operation::TapTarget contract",
        ));
    }
    if map.contains_key("grouped_controller_tap_state_version") {
        return Err(err(
            "tap_targets with `grouped_controller_tap_state_version` is outside the closed Operation::TapTarget contract",
        ));
    }
    if ctx.schema_version < 6 {
        return Err(err("tap_targets requires schema version 6+"));
    }
    let has_prohibit = map.contains_key("prohibit_next_untap");
    if has_prohibit {
        require_exact_keys(
            "tap_targets",
            map,
            &["op", "cards", "maximum_targets", "prohibit_next_untap"],
        )?;
    } else {
        require_exact_keys("tap_targets", map, &["op", "cards", "maximum_targets"])?;
    }
    let prohibit_next_untap = match map.get("prohibit_next_untap") {
        None => false,
        Some(Value::Bool(value)) => *value,
        Some(_) => {
            return Err(err("tap_targets requires boolean `prohibit_next_untap`"));
        }
    };
    if str_field(map, "cards") != Some("$targets") {
        return Err(err("tap_targets requires `cards: \"$targets\"`"));
    }
    let max_targets = map
        .get("maximum_targets")
        .and_then(Value::as_u64)
        .filter(|&n| n >= 1)
        .ok_or_else(|| err("tap_targets requires positive integer `maximum_targets`"))?;
    let max_usize = usize::try_from(max_targets)
        .map_err(|_| err("tap_targets `maximum_targets` overflows usize"))?;
    if targets.is_empty() || targets.len() > max_usize {
        return Err(err(format!(
            "tap_targets target count {} is outside 1..={max_usize}",
            targets.len()
        )));
    }
    if targets.len() > usize::from(u8::MAX) {
        return Err(err("tap_targets target count exceeds u8 slot range"));
    }
    if !targets.iter().all(TargetRequirement::is_battlefield_object) {
        return Err(err(
            "tap_targets requires battlefield permanent target requirements only",
        ));
    }
    if prohibit_next_untap {
        let mut body = Vec::with_capacity(targets.len() * 2);
        for slot in 0..targets.len() as u8 {
            body.push(Operation::TapTarget { target: slot });
            body.push(Operation::ProhibitNextUntap {
                target: slot,
                steps: 1,
            });
        }
        return Ok(Operation::Sequence { body });
    }
    if targets.len() == 1 {
        return Ok(Operation::TapTarget { target: 0 });
    }
    let body = (0..targets.len() as u8)
        .map(|slot| Operation::TapTarget { target: slot })
        .collect();
    Ok(Operation::Sequence { body })
}

/// Dynamic cardinality belongs to the target group. Never synthesize a fixed
/// number of slots from X or from the current battlefield.
pub(crate) fn lower_announced_tap(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    groups: &[_np_rules_native::game::artifacts::action_targets::TargetGroup],
) -> LoweringResult<Operation> {
    use _np_rules_native::game::artifacts::action_targets::{TargetCount, TargetGroupId};
    use serde_json::json;
    require_exact_keys("tap_targets", map,
        &["op", "cards", "announced_target_count", "maximum_targets"])?;
    let [group] = groups else {
        return Err(err("announced tap requires exactly one group"));
    };
    let ability = ctx.current_ability.ok_or_else(|| err("announced tap requires an ability"))?;
    if ctx.schema_version < 6
        || ctx.instruction_child_depth != 0
        || ctx.current_instruction_index != Some(0)
        || ability.effects.first().and_then(Value::as_object) != Some(map)
        || !targets.is_empty()
        || group.id != TargetGroupId(0)
        || group.division.is_some()
        || group.division_spec.is_some()
        || !group.requirement.is_battlefield_object()
        || str_field(map, "op") != Some("tap_targets")
        || str_field(map, "cards") != Some("$targets")
        || map["announced_target_count"].as_bool() != Some(true)
        || !["permanent.tap.effect", "target.revalidate_resolution",
            "resolution.effect.fixed_homogeneous_target_set"]
            .iter().all(|cap| ctx.has_capability(cap))
    {
        return Err(err("announced tap requires an undivided battlefield target group"));
    }
    let spell = (ability.event.as_str(), ability.active_zone.as_str()) == ("resolve", "stack")
        && match ability.effects.as_slice() {
            [_] => true,
            [_, follow] if ctx.has_capability("resolution.effect_sequence.fixed_clauses") => {
                (ctx.has_capability("library.scry.fixed_controller")
                    && follow == &json!({"op":"scry","count":1,"player":"$controller"}))
                    || (ctx.has_capability("life.change.effect")
                        && follow == &json!({"op":"lose_life","player":"$controller",
                            "amount":{"kind":"cast_x_effect_amount","coefficient":1,"schema_version":1}}))
            }
            _ => false,
        };
    let activation = ability.effects.len() == 1
        && (ability.event.as_str(), ability.active_zone.as_str()) == ("activate", "battlefield")
        && ctx.has_capability("activation.mana_cost.announced_x");
    let exact_x = matches!(group.count, TargetCount::AnnouncedX {
        minimum: 0, coefficient: 1, up_to: false
    }) && !group.distinct_controllers
        && (activation || spell)
        && ctx.has_capability("target.cardinality.mana_announced_x")
        && ctx.has_capability("quantity_expression.declared_effect_amount")
        && map["maximum_targets"] == json!({
            "kind":"cast_x_effect_amount","schema_version":1,"coefficient":1
        });
    let selected = matches!(group.count, TargetCount::AnyNumber { minimum: 0 })
        && group.distinct_controllers
        && ability.effects.len() == 1
        && (ability.event.as_str(), ability.active_zone.as_str()) == ("creature.attacks", "battlefield")
        && ctx.has_capability("target.cardinality.any_number")
        && ctx.has_capability("target.set.one_per_player")
        && map["maximum_targets"] == json!({"kind":"selected_target_count","schema_version":1});
    if !exact_x && !selected {
        return Err(err("announced tap count does not match its target group"));
    }
    Ok(Operation::SetAnnouncedTargetsTapped { tapped: true })
}

fn is_battlefield_permanent_target(targets: &[TargetRequirement]) -> bool {
    is_permanent_target_list(targets)
        || matches!(
            targets,
            [TargetRequirement::ObjectAlternatives { predicates }]
                if !predicates.is_empty()
                    && predicates
                        .iter()
                        .all(|predicate| predicate.zones.as_slice() == [Zone::Battlefield])
        )
}

/// Extended `tap` handler preserving closed `$target.0` -> [`Operation::TapTarget`]
/// and lowering `$source.zone_object` / `$source` -> [`Operation::SetPublicTapState`]
/// with `ObjectPredicate { zones: [Battlefield], is_source: true, .. }`, while
/// emitting exact missing-variant diagnostics for the remaining non-target
/// `tap` bindings (`source_attachment` / Waterknot / Freed from the Real,
/// `$event.damaged_permanent`, `$event.block_counterpart`).
pub(crate) fn lower_tap_ext(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("tap_enchanted_unattach_equipment") {
        return Err(err(
            "tap with `tap_enchanted_unattach_equipment` requires missing Operation::TapAttachedAndUnattachEquipment",
        ));
    }
    require_exact_keys("tap", map, &["op", "card"])?;
    match map.get("card") {
        Some(Value::String(binding)) if binding == "$target.0" => {
            if targets.len() != 1 {
                return Err(err("tap requires `$target.0` and exactly one target"));
            }
            if ctx.schema_version >= 6 {
                if !is_battlefield_permanent_target(targets) {
                    return Err(err("tap requires a battlefield permanent target"));
                }
                return Ok(Operation::TapTarget { target: 0 });
            }
            Err(err("tap requires schema version 6+"))
        }
        Some(Value::Object(obj))
            if obj.get("kind").and_then(Value::as_str) == Some("source_attachment")
                && matches!(
                    obj.get("relation").and_then(Value::as_str),
                    Some("enchanted_object" | "equipped_object")
                ) =>
        {
            let relation = obj.get("relation").and_then(Value::as_str).unwrap_or("");
            if !exact_keys(
                obj,
                &["kind", "relation", "required_card_type", "schema_version"],
            ) {
                return Err(err(
                    "tap `source_attachment` descriptor has unexpected fields",
                ));
            }
            let required_type = obj
                .get("required_card_type")
                .and_then(Value::as_str)
                .ok_or_else(|| err("tap `source_attachment` requires string `required_card_type`"))?;
            let schema_version = obj
                .get("schema_version")
                .and_then(Value::as_u64)
                .ok_or_else(|| err("tap `source_attachment` requires integer `schema_version`"))?;
            if ctx.schema_version < 6 {
                return Err(err(format!(
                    "tap on `source_attachment` (`{relation}`, required_card_type={required_type}, schema_version={schema_version}) requires schema version 6+"
                )));
            }
            if !targets.is_empty() {
                return Err(err("tap on `source_attachment` requires zero targets"));
            }
            let types_all = match required_type {
                "creature" => vec![CardType::Creature],
                "land" => vec![CardType::Land],
                "artifact" => vec![CardType::Artifact],
                "enchantment" => vec![CardType::Enchantment],
                "planeswalker" => vec![CardType::Planeswalker],
                "battle" => vec![CardType::Battle],
                "permanent" | "any" => Vec::new(),
                other => {
                    return Err(err(format!(
                        "tap `source_attachment` has unsupported required_card_type `{other}`"
                    )));
                }
            };
            Ok(Operation::SetPublicTapState {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all,
                    is_source_attached_object: Some(true),
                    ..ObjectPredicate::default()
                },
                tapped: true,
                exclude_source: false,
                target_player: None,
            })
        }
        Some(Value::String(binding)) if binding == "$source.zone_object" || binding == "$source" => {
            if ctx.schema_version < 6 {
                return Err(err(format!(
                    "tap on `{binding}` requires schema version 6+"
                )));
            }
            if !targets.is_empty() {
                return Err(err(format!("tap on `{binding}` requires zero targets")));
            }
            Ok(Operation::SetPublicTapState {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    is_source: true,
                    ..ObjectPredicate::default()
                },
                tapped: true,
                exclude_source: false,
                target_player: None,
            })
        }
        Some(Value::String(binding))
            if binding == "$event.damaged_permanent" || binding == "$event.block_counterpart" =>
        {
            Err(err(format!(
                "tap on `{binding}` requires missing variant Operation::TapEventObject"
            )))
        }
        Some(Value::String(binding)) if binding.starts_with("$target_group.") => Err(err(format!(
            "tap on `{binding}` requires target-group slot resolution"
        ))),
        _ => Err(err("tap requires `$target.0` and exactly one target")),
    }
}

// ============================================================================
// Explicitly fail-closed gap handlers (no existing `Operation::*` variant)
// ============================================================================

/// Lower v1 `choose_untap_lands` into `Operation::ChooseUntapLands`.
///
/// Closed schema matches `quorune/untargeted_untap_model.py`:
/// `{"op": "choose_untap_lands", "player": "$controller", "maximum": 1..=10, "controller_scope": "any" | "controller"}`.
/// Scheduled v2 (`schema_version: 2`) remains fail-closed until a scheduled
/// land-untap participant binding is lowered.
pub(crate) fn lower_choose_untap_lands(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("choose_untap_lands requires schema version 6+"));
    }
    if map.contains_key("schema_version") {
        use serde_json::json;
        let ability = ctx.current_ability.ok_or_else(|| err("scheduled land untap lacks its source"))?;
        if !targets.is_empty() || ability.event != "step.begin" || ability.active_zone != "battlefield"
            || ability.target_schema.as_ref().is_some_and(|value| !value.is_null()) || !ability.modes.is_empty()
            || !["permanent.untap.effect","permanent.untap.fixed_land_choice",
                "trigger.event.scheduled_player_result","trigger.placement.apnap"]
                .iter().all(|capability| ability.has_capability(capability))
            || ability.event_condition.as_ref() != Some(&json!({"all":[
                {"field":"step","op":"eq","value":"upkeep"}
            ]}))
            || ability.effects.as_slice() != [json!({
                "op":"choose_untap_lands","schema_version":2,"player":"$context.player",
                "maximum":1,"controller_scope":"controller"
            })]
            || ability.effects[0].as_object() != Some(map)
        {
            return Err(err("choose_untap_lands scheduled schema_version=2 requires its exact upkeep participant"));
        }
        return Ok(Operation::ChooseUntapLands {
            maximum:1,controller_scope:UntapLandsControllerScope::ScheduledUpkeepPlayer,
        });
    }
    require_exact_keys(
        "choose_untap_lands",
        map,
        &["op", "player", "maximum", "controller_scope"],
    )?;
    if str_field(map, "player") != Some("$controller") {
        return Err(err(
            "choose_untap_lands requires `player: \"$controller\"`",
        ));
    }
    let maximum = map
        .get("maximum")
        .and_then(Value::as_u64)
        .filter(|n| (1..=10).contains(n))
        .and_then(|n| u32::try_from(n).ok())
        .ok_or_else(|| err("choose_untap_lands requires integer `maximum` in 1..=10"))?;
    let controller_scope = match str_field(map, "controller_scope") {
        Some("any") => UntapLandsControllerScope::Any,
        Some("controller") => UntapLandsControllerScope::Controller,
        other => {
            return Err(err(format!(
                "choose_untap_lands has unsupported `controller_scope`: {other:?}"
            )));
        }
    };
    Ok(Operation::ChooseUntapLands {
        maximum,
        controller_scope,
    })
}

/// `prohibit_next_untap` with player-scoped `scope` (Kefnet's Last Word,
/// `dist=3` / `solo=3`) — fails closed until a native player/set untap
/// prohibition `Operation` exists (`Operation::ProhibitNextUntap` only carries
/// `{ target: u8, steps: u8 }`).
pub(crate) fn lower_prohibit_next_untap_player_scope(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    use _np_rules_native::game::artifacts::CardType;
    let expected = serde_json::json!({"op":"prohibit_next_untap","player":"$controller","schema_version":2,"scope":"lands"});
    let gain = serde_json::json!({"op":"gain_control","card":"$target.0","controller":"$controller",
        "duration":"zone_object","source":"$source"});
    if ctx.schema_version >= 6 && crate::lowering::context::is_spell_source(ctx)
        && ctx.current_mode.is_none() && !ctx.has_instruction_children() && ctx.current_instruction_index == Some(1)
        && expected.as_object() == Some(map)
        && ctx.current_ability.is_some_and(|ability| ability.effects == [gain,expected.clone()])
        && matches!(targets,[TargetRequirement::Object {predicate}]
            if predicate.zones == [_np_rules_native::game::state::Zone::Battlefield]
                && predicate.types_any.len() == 3 && [CardType::Artifact,CardType::Creature,CardType::Enchantment]
                    .iter().all(|kind|predicate.types_any.contains(kind)))
        && ["continuous.control.fixed_resolution","target.revalidate_resolution","untap.step.prohibit_next_controller",
            "untap.step.prohibit_next_own_lands_after_control"].iter().all(|cap|ctx.has_capability(cap))
    {
        return Ok(Operation::ProhibitControllerLandsNextUntap);
    }
    if ctx.schema_version >= 6 && crate::lowering::context::is_spell_source(ctx)
        && ctx.current_mode.is_none() && !ctx.has_instruction_children() && ctx.current_instruction_index == Some(1)
        && targets.is_empty() && expected.as_object() == Some(map)
        && ctx.has_capability("permanent.destroy.fixed_set")
        && ctx.has_capability("untap.step.prohibit_next_controller")
        && ctx.current_ability.is_some_and(|ability| matches!(ability.effects.as_slice(),
            [first, second] if *second == expected
            && crate::lowering::instructions::zone_moves::destruction::is_all_creature_destroy_clause(ctx,first)))
    {
        return Ok(Operation::ProhibitControllerLandsNextUntap);
    }
    let scope = str_field(map, "scope").unwrap_or("<missing>");
    Err(err(format!(
        "prohibit_next_untap player-scoped set (`scope: {scope}`) requires a player/set untap prohibition Operation"
    )))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    fn make_ctx_data() -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: "a1".to_string(),
            ability_id: "a1".to_string(),
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            destination: Some("graveyard".to_string()),
            trust_level: "trusted".to_string(),
            capability_dependencies: Vec::new(),
            coverage: vec!["generated_oracle_ir".to_string()],
            effects: Vec::new(),
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "card-w7".to_string(),
            name: "Test Card".to_string(),
            faces: vec![FaceIR {
                face_id: "front".to_string(),
                name: "Test Card".to_string(),
                type_line: "Instant".to_string(),
                ..Default::default()
            }],
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: "card-w7".to_string(),
            abilities: vec![ability],
            ..Default::default()
        };
        (record, program)
    }

    fn creature_target() -> TargetRequirement {
        TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
        }
    }

    fn as_map(value: Value) -> Map<String, Value> {
        match value {
            Value::Object(map) => map,
            other => panic!("expected JSON object, got {other:?}"),
        }
    }

    #[test]
    fn announced_tap_keeps_exact_x_and_distinct_controller_counts_separate() {
        use _np_rules_native::game::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};
        let (record, program) = make_ctx_data();
        for x in [true, false] {
            let mut group = TargetGroup::new(TargetGroupId(0), creature_target(), if x {
                TargetCount::AnnouncedX { minimum: 0, coefficient: 1, up_to: false }
            } else {
                TargetCount::AnyNumber { minimum: 0 }
            });
            group.distinct_controllers = !x;
            let mut map = as_map(json!({"op":"tap_targets", "cards":"$targets",
                "announced_target_count":true, "maximum_targets":{"schema_version":1,"kind":"selected_target_count"}}));
            if x {
                map.insert("maximum_targets".into(), json!({"schema_version":1,"kind":"cast_x_effect_amount","coefficient":1}));
            }
            let mut ab = AbilityIR::default();
            ab.active_zone = "battlefield".into();
            ab.event = if x { "activate" } else { "creature.attacks" }.into();
            ab.effects = vec![Value::Object(map.clone())];
            ab.capability_dependencies = ["permanent.tap.effect", "target.revalidate_resolution",
                "resolution.effect.fixed_homogeneous_target_set", "target.cardinality.any_number",
                "target.set.one_per_player", "activation.mana_cost.announced_x",
                "target.cardinality.mana_announced_x", "quantity_expression.declared_effect_amount"]
                .into_iter().map(String::from).collect();
            let mut ctx = LoweringContext::new(&record, &program, 6);
            ctx.current_instruction_index = Some(0);
            ctx.current_ability = Some(&ab);
            let lower = |map: &Map<String, Value>, group: &TargetGroup| {
                lower_announced_tap(&ctx, map, &[], std::slice::from_ref(group))
            };
            assert_eq!(lower(&map, &group).unwrap(), Operation::SetAnnouncedTargetsTapped { tapped: true });
            group.distinct_controllers = x;
            assert!(lower(&map, &group).is_err());
            group.distinct_controllers = !x;
            map.insert("prohibit_next_untap".into(), json!(true));
            assert!(lower(&map, &group).is_err());
        }
    }

    #[test]
    fn tap_targets_accepts_single_and_multi_plain_shapes() {
        let (record, program) = make_ctx_data();
        let ctx = LoweringContext::new(&record, &program, 6);
        let mut defs = Vec::new();

        let single = as_map(json!({
            "op": "tap_targets",
            "cards": "$targets",
            "maximum_targets": 1
        }));
        assert_eq!(
            lower_tap_targets(&ctx, &single, &[creature_target()], &mut defs).unwrap(),
            Operation::TapTarget { target: 0 }
        );

        let double = as_map(json!({
            "op": "tap_targets",
            "cards": "$targets",
            "maximum_targets": 2
        }));
        assert_eq!(
            lower_tap_targets(
                &ctx,
                &double,
                &[creature_target(), creature_target()],
                &mut defs
            )
            .unwrap(),
            Operation::Sequence {
                body: vec![
                    Operation::TapTarget { target: 0 },
                    Operation::TapTarget { target: 1 },
                ],
            }
        );
    }

    #[test]
    fn tap_targets_accepts_single_and_multi_prohibit_next_untap() {
        let (record, program) = make_ctx_data();
        let ctx = LoweringContext::new(&record, &program, 6);
        let mut defs = Vec::new();

        // Single-target freeze (e.g. Tamiyo, Compleated Sage).
        let single_freeze = as_map(json!({
            "op": "tap_targets",
            "cards": "$targets",
            "maximum_targets": 1,
            "prohibit_next_untap": true
        }));
        assert_eq!(
            lower_tap_targets(&ctx, &single_freeze, &[creature_target()], &mut defs).unwrap(),
            Operation::Sequence {
                body: vec![
                    Operation::TapTarget { target: 0 },
                    Operation::ProhibitNextUntap {
                        target: 0,
                        steps: 1,
                    },
                ],
            }
        );

        // Multi-target freeze (e.g. Snow Day / Sudden Storm / Frost Breath).
        let double_freeze = as_map(json!({
            "op": "tap_targets",
            "cards": "$targets",
            "maximum_targets": 2,
            "prohibit_next_untap": true
        }));
        assert_eq!(
            lower_tap_targets(
                &ctx,
                &double_freeze,
                &[creature_target(), creature_target()],
                &mut defs
            )
            .unwrap(),
            Operation::Sequence {
                body: vec![
                    Operation::TapTarget { target: 0 },
                    Operation::ProhibitNextUntap {
                        target: 0,
                        steps: 1,
                    },
                    Operation::TapTarget { target: 1 },
                    Operation::ProhibitNextUntap {
                        target: 1,
                        steps: 1,
                    },
                ],
            }
        );

        // Explicit `prohibit_next_untap: false` behaves as plain tap_targets.
        let false_freeze = as_map(json!({
            "op": "tap_targets",
            "cards": "$targets",
            "maximum_targets": 1,
            "prohibit_next_untap": false
        }));
        assert_eq!(
            lower_tap_targets(&ctx, &false_freeze, &[creature_target()], &mut defs).unwrap(),
            Operation::TapTarget { target: 0 }
        );
    }

    #[test]
    fn tap_targets_rejects_riders_bad_counts_and_non_battlefield_targets() {
        let (record, program) = make_ctx_data();
        let ctx = LoweringContext::new(&record, &program, 6);
        let ctx_v5 = LoweringContext::new(&record, &program, 5);
        let mut defs = Vec::new();

        // Non-boolean `prohibit_next_untap` fails closed.
        let bad_bool_str = as_map(json!({
            "op": "tap_targets",
            "cards": "$targets",
            "maximum_targets": 2,
            "prohibit_next_untap": "yes"
        }));
        assert!(
            lower_tap_targets(
                &ctx,
                &bad_bool_str,
                &[creature_target(), creature_target()],
                &mut defs
            )
            .is_err()
        );

        let bad_bool_int = as_map(json!({
            "op": "tap_targets",
            "cards": "$targets",
            "maximum_targets": 1,
            "prohibit_next_untap": 2
        }));
        assert!(lower_tap_targets(&ctx, &bad_bool_int, &[creature_target()], &mut defs).is_err());

        // Extra unsupported key alongside `prohibit_next_untap` fails closed.
        let extra_key = as_map(json!({
            "op": "tap_targets",
            "cards": "$targets",
            "maximum_targets": 2,
            "prohibit_next_untap": true,
            "announced_target_count": true
        }));
        assert!(
            lower_tap_targets(
                &ctx,
                &extra_key,
                &[creature_target(), creature_target()],
                &mut defs
            )
            .is_err()
        );

        let unknown_key = as_map(json!({
            "op": "tap_targets",
            "cards": "$targets",
            "maximum_targets": 1,
            "prohibit_next_untap": true,
            "steps": 2
        }));
        assert!(lower_tap_targets(&ctx, &unknown_key, &[creature_target()], &mut defs).is_err());

        // Schema v5 rejected for both plain and `prohibit_next_untap`.
        let freeze = as_map(json!({
            "op": "tap_targets",
            "cards": "$targets",
            "maximum_targets": 2,
            "prohibit_next_untap": true
        }));
        assert!(
            lower_tap_targets(
                &ctx_v5,
                &freeze,
                &[creature_target(), creature_target()],
                &mut defs
            )
            .is_err()
        );

        // Dynamic X count fails closed.
        let dynamic = as_map(json!({
            "op": "tap_targets",
            "cards": "$targets",
            "maximum_targets": { "kind": "cast_x_effect_amount" },
            "announced_target_count": true
        }));
        assert!(lower_tap_targets(&ctx, &dynamic, &[creature_target()], &mut defs).is_err());

        // Schema v5 rejected.
        let plain = as_map(json!({
            "op": "tap_targets",
            "cards": "$targets",
            "maximum_targets": 2
        }));
        assert!(lower_tap_targets(&ctx_v5, &plain, &[creature_target()], &mut defs).is_err());

        // Empty or over-max target list rejected.
        assert!(lower_tap_targets(&ctx, &plain, &[], &mut defs).is_err());
        assert!(
            lower_tap_targets(
                &ctx,
                &plain,
                &[creature_target(), creature_target(), creature_target()],
                &mut defs
            )
            .is_err()
        );

        // Non-battlefield target rejected.
        assert!(lower_tap_targets(&ctx, &plain, &[TargetRequirement::Player], &mut defs).is_err());
    }

    #[test]
    fn tap_ext_accepts_target_and_rejects_non_target_bindings_explicitly() {
        let (record, program) = make_ctx_data();
        let ctx = LoweringContext::new(&record, &program, 6);
        let mut defs = Vec::new();

        let target_tap = as_map(json!({ "op": "tap", "card": "$target.0" }));
        assert_eq!(
            lower_tap_ext(&ctx, &target_tap, &[creature_target()], &mut defs).unwrap(),
            Operation::TapTarget { target: 0 }
        );

        let enchanted_tap = as_map(json!({
            "op": "tap",
            "card": {
                "kind": "source_attachment",
                "relation": "enchanted_object",
                "required_card_type": "creature",
                "schema_version": 1
            }
        }));
        assert_eq!(
            lower_tap_ext(&ctx, &enchanted_tap, &[], &mut defs).unwrap(),
            Operation::SetPublicTapState {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    is_source_attached_object: Some(true),
                    ..ObjectPredicate::default()
                },
                tapped: true,
                exclude_source: false,
                target_player: None,
            }
        );

        let source_tap = as_map(json!({ "op": "tap", "card": "$source.zone_object" }));
        assert_eq!(
            lower_tap_ext(&ctx, &source_tap, &[], &mut defs).unwrap(),
            Operation::SetPublicTapState {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    is_source: true,
                    ..ObjectPredicate::default()
                },
                tapped: true,
                exclude_source: false,
                target_player: None,
            }
        );

        let damaged_tap = as_map(json!({ "op": "tap", "card": "$event.damaged_permanent" }));
        let msg = lower_tap_ext(&ctx, &damaged_tap, &[], &mut defs)
            .unwrap_err()
            .to_string();
        assert!(msg.contains("Operation::TapEventObject"));

        let block_tap = as_map(json!({ "op": "tap", "card": "$event.block_counterpart" }));
        let msg = lower_tap_ext(&ctx, &block_tap, &[], &mut defs)
            .unwrap_err()
            .to_string();
        assert!(msg.contains("Operation::TapEventObject"));
    }

    #[test]
    fn tap_ext_accepts_battlefield_object_alternatives_and_rejects_invalid_alternatives() {
        let (record, program) = make_ctx_data();
        let ctx_v6 = LoweringContext::new(&record, &program, 6);
        let ctx_v5 = LoweringContext::new(&record, &program, 5);
        let mut defs = Vec::new();
        let target_tap = as_map(json!({ "op": "tap", "card": "$target.0" }));

        let stall_out_target = TargetRequirement::ObjectAlternatives {
            predicates: vec![
                ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                },
                ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    subtypes_any: vec!["vehicle".to_string()],
                    ..ObjectPredicate::default()
                },
            ],
        };
        assert_eq!(
            lower_tap_ext(&ctx_v6, &target_tap, &[stall_out_target.clone()], &mut defs).unwrap(),
            Operation::TapTarget { target: 0 }
        );
        assert!(
            lower_tap_ext(&ctx_v5, &target_tap, &[stall_out_target], &mut defs)
                .unwrap_err()
                .to_string()
                .contains("schema version 6+")
        );

        let empty_alts = TargetRequirement::ObjectAlternatives {
            predicates: Vec::new(),
        };
        assert!(
            lower_tap_ext(&ctx_v6, &target_tap, &[empty_alts], &mut defs)
                .unwrap_err()
                .to_string()
                .contains("battlefield permanent target")
        );

        let mixed_zone_alts = TargetRequirement::ObjectAlternatives {
            predicates: vec![
                ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                },
                ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                },
            ],
        };
        assert!(
            lower_tap_ext(&ctx_v6, &target_tap, &[mixed_zone_alts], &mut defs)
                .unwrap_err()
                .to_string()
                .contains("battlefield permanent target")
        );
    }

    #[test]
    fn tap_ext_source_zone_object_enforces_v6_and_zero_targets() {
        let (record, program) = make_ctx_data();
        let ctx_v6 = LoweringContext::new(&record, &program, 6);
        let ctx_v5 = LoweringContext::new(&record, &program, 5);
        let mut defs = Vec::new();

        let source_tap = as_map(json!({ "op": "tap", "card": "$source.zone_object" }));

        // Pre-v6 gate rejected.
        let v5_err = lower_tap_ext(&ctx_v5, &source_tap, &[], &mut defs)
            .unwrap_err()
            .to_string();
        assert!(v5_err.contains("schema version 6+"));

        // Adjacent reject: unexpected target requirement on self-tap.
        let target_err = lower_tap_ext(&ctx_v6, &source_tap, &[creature_target()], &mut defs)
            .unwrap_err()
            .to_string();
        assert!(target_err.contains("zero targets"));

        // Adjacent reject: extra key fails closed.
        let extra = as_map(json!({
            "op": "tap",
            "card": "$source.zone_object",
            "prohibit_next_untap": true
        }));
        assert!(lower_tap_ext(&ctx_v6, &extra, &[], &mut defs).is_err());

        // Pre-v6 gate on `$target.0` also rejected.
        let target_tap = as_map(json!({ "op": "tap", "card": "$target.0" }));
        assert!(lower_tap_ext(&ctx_v5, &target_tap, &[creature_target()], &mut defs).is_err());

        // `$source` alias matches `$source.zone_object` behavior and gates.
        let source_alias = as_map(json!({ "op": "tap", "card": "$source" }));
        assert_eq!(
            lower_tap_ext(&ctx_v6, &source_alias, &[], &mut defs).unwrap(),
            Operation::SetPublicTapState {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    is_source: true,
                    ..ObjectPredicate::default()
                },
                tapped: true,
                exclude_source: false,
                target_player: None,
            }
        );
        assert!(
            lower_tap_ext(&ctx_v5, &source_alias, &[], &mut defs)
                .unwrap_err()
                .to_string()
                .contains("schema version 6+")
        );
        assert!(
            lower_tap_ext(&ctx_v6, &source_alias, &[creature_target()], &mut defs)
                .unwrap_err()
                .to_string()
                .contains("zero targets")
        );

        // `source_attachment` lowers to SetPublicTapState and preserves required_card_type.
        let enchanted_perm = as_map(json!({
            "op": "tap",
            "card": {
                "kind": "source_attachment",
                "relation": "enchanted_object",
                "required_card_type": "permanent",
                "schema_version": 1
            }
        }));
        assert_eq!(
            lower_tap_ext(&ctx_v6, &enchanted_perm, &[], &mut defs).unwrap(),
            Operation::SetPublicTapState {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: Vec::new(),
                    is_source_attached_object: Some(true),
                    ..ObjectPredicate::default()
                },
                tapped: true,
                exclude_source: false,
                target_player: None,
            }
        );

        let enchanted_extra = as_map(json!({
            "op": "tap",
            "card": {
                "kind": "source_attachment",
                "relation": "enchanted_object",
                "required_card_type": "creature",
                "schema_version": 1,
                "extra": true
            }
        }));
        assert!(
            lower_tap_ext(&ctx_v6, &enchanted_extra, &[], &mut defs)
                .unwrap_err()
                .to_string()
                .contains("unexpected fields")
        );

        let equipped_creature = as_map(json!({
            "op": "tap",
            "card": {
                "kind": "source_attachment",
                "relation": "equipped_object",
                "required_card_type": "creature",
                "schema_version": 2
            }
        }));
        assert_eq!(
            lower_tap_ext(&ctx_v6, &equipped_creature, &[], &mut defs).unwrap(),
            Operation::SetPublicTapState {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    is_source_attached_object: Some(true),
                    ..ObjectPredicate::default()
                },
                tapped: true,
                exclude_source: false,
                target_player: None,
            }
        );
        assert!(
            lower_tap_ext(&ctx_v5, &equipped_creature, &[], &mut defs)
                .unwrap_err()
                .to_string()
                .contains("schema version 6+")
        );
    }

    #[test]
    fn tap_fail_closed_gap_handlers_report_exact_missing_variants() {
        let (record, program) = make_ctx_data();
        let ctx = LoweringContext::new(&record, &program, 6);
        let mut defs = Vec::new();

        let ctx_v5 = LoweringContext::new(&record, &program, 5);
        let palinchron = as_map(json!({
            "op": "choose_untap_lands",
            "player": "$controller",
            "maximum": 7,
            "controller_scope": "any"
        }));
        assert_eq!(
            lower_choose_untap_lands(&ctx, &palinchron, &[], &mut defs).unwrap(),
            Operation::ChooseUntapLands {
                maximum: 7,
                controller_scope: UntapLandsControllerScope::Any,
            }
        );
        let own_lands = as_map(json!({
            "op": "choose_untap_lands",
            "player": "$controller",
            "maximum": 2,
            "controller_scope": "controller"
        }));
        assert_eq!(
            lower_choose_untap_lands(&ctx, &own_lands, &[], &mut defs).unwrap(),
            Operation::ChooseUntapLands {
                maximum: 2,
                controller_scope: UntapLandsControllerScope::Controller,
            }
        );
        assert!(
            lower_choose_untap_lands(&ctx_v5, &palinchron, &[], &mut defs)
                .unwrap_err()
                .to_string()
                .contains("schema version 6+")
        );
        for bad in [
            json!({"op": "choose_untap_lands", "player": "$controller", "maximum": 0, "controller_scope": "any"}),
            json!({"op": "choose_untap_lands", "player": "$controller", "maximum": 11, "controller_scope": "any"}),
            json!({"op": "choose_untap_lands", "player": "$controller", "maximum": 2, "controller_scope": "opponent"}),
            json!({"op": "choose_untap_lands", "player": "$target.0", "maximum": 2, "controller_scope": "any"}),
            json!({"op": "choose_untap_lands", "player": "$context.player", "maximum": 1, "controller_scope": "controller", "schema_version": 2}),
        ] {
            assert!(
                lower_choose_untap_lands(&ctx, &as_map(bad), &[], &mut defs).is_err()
            );
        }

        let kefnet = as_map(json!({
            "op": "prohibit_next_untap",
            "player": "$controller",
            "schema_version": 2,
            "scope": "lands"
        }));
        assert!(
            lower_prohibit_next_untap_player_scope(&ctx, &kefnet, &[], &mut defs)
                .unwrap_err()
                .to_string()
                .contains("scope: lands")
        );
    }
}


pub(crate) fn lower_dungeon_creature_untap(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version != 6 || !targets.is_empty()
        || ctx.current_instruction_index != Some(0) || ctx.instruction_child_depth != 0
        || ctx.current_mode.is_some()
        || !ctx.current_ability.is_some_and(|source| {
            source.event == "step.begin" && source.active_zone == "battlefield"
                && source.effects.len() == 1 && source.target_schema.is_none()
                && source.has_capability("permanent.untap.opponent_upkeep_dungeon")
                && source.event_condition.as_ref() == Some(&serde_json::json!({"all":[
                    {"field":"step","op":"eq","value":"upkeep"},
                    {"field":"player","op":"ne","value":"$source.controller"},
                ]}))
        })
        || Value::Object(map.clone()) != serde_json::json!({
            "op": "choose_untap_creature", "player": "$controller", "upkeep_dungeon_untap_version": 1,
        })
    {
        return Err(err("dungeon creature untap requires its exact untargeted upkeep clause"));
    }
    Ok(Operation::UntapControlledCreaturesAfterDungeon)
}
