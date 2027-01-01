//! Scoped and batch damage lowering (`damage_each_*`, `damage_batch`, `damage_fixed_set`,
//! `scoped_effect`) extracted from `w9_damage_modifiers`.

use serde_json::{Map, Value};
use crate::lowering::context::is_spell_source;
use crate::lowering::instructions::helpers::has_all_caps;

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;
use _np_rules_native::game::artifacts::object_predicate::{ControllerRelation, ObjectPredicate};
use _np_rules_native::game::artifacts::quantity::{AmountExpr, BoundAmountRef};
use _np_rules_native::game::artifacts::recipient::{DamageBatch, RecipientRef};
use _np_rules_native::game::artifacts::{CardType, TokenDefinition};
use _np_rules_native::game::state::Zone;

use crate::lowering::context::{
    err, req_field, require_exact_instruction_fields as require_exact_keys, str_field,
    LoweringContext, LoweringResult,
};
use crate::lowering::instructions::damage_life::targeted_damage::{
    as_positive_u32, require_announced_x,
};
use crate::lowering::instructions::modifiers_keywords::stat_changes::{req_str, require_ability};
use crate::lowering::predicates::lower_object_predicate_ext;
use crate::lowering::quantities::lower_amount_with_bindings;

pub(crate) fn req_array<'a>(map: &'a Map<String, Value>, key: &str) -> LoweringResult<&'a [Value]> {
    req_field(map, key)?
        .as_array()
        .map(Vec::as_slice)
        .ok_or_else(|| err(format!("field `{key}` must be an array")))
}

/// The source under the three-way graveyard trigger remains the permanent,
/// never the creature or card whose movement supplied the occurrence.
pub(super) fn has_bound_creature_graveyard_triggers(ctx: &LoweringContext<'_>) -> LoweringResult<bool> {
    use _np_rules_native::game::artifacts::{AbilityKind, TriggerEvent};
    use _np_rules_native::game::artifacts::trigger::PlayerRelation;
    use _np_rules_native::game::events::{Cardinality, SourceRoster, SubjectRelation, Timing, ZoneTiming};

    let ability = require_ability(ctx)?;
    let Some(AbilityKind::Triggered { event: TriggerEvent::Subscriptions(subscriptions) }) =
        crate::lowering::triggers::lower_trigger(ctx, ability)?
    else { return Ok(false) };
    if subscriptions.len() != 3 || subscriptions.iter().any(|sub| {
        sub.source != SourceRoster::Battlefield || sub.cardinality != Cardinality::EachMember
            || sub.intervening.is_some() || sub.limit.is_some()
    }) {
        return Ok(false);
    }
    let creature = |zone| ObjectPredicate {
        zones: vec![zone], types_any: vec![CardType::Creature], ..Default::default()
    };
    let leaves = subscriptions.iter().any(|sub| matches!(&sub.timing,
        Timing::LeaveGraveyard {
            owner: PlayerRelation::Controller, predicate, active_player_only: false, destination: None,
        } if *predicate == creature(Zone::Graveyard)));
    let dies = subscriptions.iter().any(|sub| matches!(&sub.timing,
        Timing::Zone {
            transition: ZoneTiming::Dies, subject: SubjectRelation::Other, predicate,
            token: None, mana_value_at_most: None, equipped: None,
        } if *predicate == creature(Zone::Battlefield)));
    let arrives = subscriptions.iter().any(|sub| matches!(&sub.timing,
        Timing::ZoneFiltered {
            transition: ZoneTiming::EnterGraveyard, subject: SubjectRelation::Any, predicate,
            token: None, mana_value_at_most: None, equipped: None,
            from_zone: None, exclude_from_zone: Some(Zone::Battlefield),
            to_zones, active_player_only: false,
        } if to_zones.is_empty() && *predicate == creature(Zone::Graveyard)));
    Ok(leaves && dies && arrives)
}

fn require_resolving_source_w9(
    ctx: &LoweringContext<'_>,
    allow_self_entry: bool,
    allow_activated: bool,
) -> LoweringResult<()> {
    const ENTRY_OR_CAST: &[&str] = &[
        "spell.cast",
        "creature.enter",
        "creature.dies",
        "creature.dies.self",
        "land.enter",
    ];
    const V6_OCCURRENCE_EVENTS: &[&str] = &[
        "permanent.enter",
        "artifact.enter",
        "permanent.leave",
        "permanent.leave.self",
        "creature.attacks",
        "step.begin",
        "card.drawn",
        "card.second_draw",
        "damage.dealt",
        "damage.dealt.self",
        "damage.received",
        "card.leave_graveyard",
        "card.discarded",
        "permanent.sacrificed",
        "permanent.tap",
        "permanent.turned_face_up",
    ];
    let ab = require_ability(ctx)?;
    if ab.event == "resolve" && ab.active_zone == "stack" {
        return Ok(());
    }
    if ab.active_zone == "battlefield"
        && ab.has_coverage("current_ability_fragment_required")
        && (ENTRY_OR_CAST.contains(&ab.event.as_str())
            || (ctx.schema_version >= 6 && V6_OCCURRENCE_EVENTS.contains(&ab.event.as_str())))
    {
        return Ok(());
    }
    if allow_self_entry
        && ctx.schema_version >= 4
        && ab.event == "permanent.enter.self"
        && ab.active_zone == "battlefield"
        && (ctx.has_capability("trigger.event.normalized_zone_change")
            || (ctx.schema_version >= 6 && ab.has_coverage("current_ability_fragment_required")))
    {
        return Ok(());
    }
    if allow_activated
        && ctx.schema_version >= 6
        && ab.event == "activate"
        && ab.active_zone == "battlefield"
    {
        return Ok(());
    }
    Err(err(format!(
        "scoped effect requires a resolving spell or admitted occurrence source frame (event={:?}, active_zone={:?})",
        ab.event, ab.active_zone
    )))
}

/// Lower a strictly validated V6 `w8_inst_scoped_damage::GroupedScopedDamageSpec` into
/// [`Operation::DamageBatch`] when every group and amount maps losslessly onto existing
/// `artifacts/` variants; fail closed with an exact gap diagnostic otherwise.
fn lower_w8_grouped_scoped_damage(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    spec: crate::lowering::instructions::damage_life::targeted_damage_scoped_damage::GroupedScopedDamageSpec,
) -> LoweringResult<Operation> {
    use crate::lowering::instructions::damage_life::targeted_damage_scoped_damage::{DamageGroupRecipient, ScopedDamageAmount};

    let mut recipients = Vec::with_capacity(spec.groups.len());
    for group in spec.groups {
        match group {
            DamageGroupRecipient::TargetPlayer {
                schema_version,
                target,
            } => {
                return Err(err(format!(
                    "damage_fixed_set group `target_player` (schema_version={schema_version}, target={target}) requires AnnouncedTarget support on DamageBatch::has_closed_groups"
                )));
            }
            DamageGroupRecipient::Players { relation } => match relation.as_str() {
                "opponents" => recipients.push(RecipientRef::Opponents),
                "all" => recipients.push(RecipientRef::AllPlayers),
                other => {
                    return Err(err(format!(
                        "damage_fixed_set `players` group relation `{other}` is not representable on RecipientRef"
                    )));
                }
            },
            DamageGroupRecipient::Permanents {
                controller_relation,
                target_controller,
                query,
            } => {
                if controller_relation != "any" || target_controller.is_some() {
                    return Err(err(format!(
                        "damage_fixed_set `permanents` group (controller_relation={controller_relation}, target_controller={target_controller:?}) requires target-player controller relation support on ControllerRelation"
                    )));
                }
                let predicate = lower_object_predicate_ext(
                    &query,
                    Some(&[Zone::Battlefield]),
                    Some(ControllerRelation::Any),
                    Some(false),
                    ctx.schema_version,
                    true,
                    true,
                    true,
                )?;
                recipients.push(RecipientRef::Battlefield { predicate });
            }
        }
    }

    let amount = match spec.amount {
        ScopedDamageAmount::FixedPositive(n) => {
            let n_i32 =
                i32::try_from(n).map_err(|_| err("damage_fixed_set fixed amount overflows i32"))?;
            AmountExpr::Fixed(n_i32)
        }
        ScopedDamageAmount::CastXEffectAmount {
            schema_version,
            coefficient,
        } => {
            if schema_version != 1 || coefficient != 1 {
                return Err(err(format!(
                    "damage_fixed_set cast_x_effect_amount (schema_version={schema_version}, coefficient={coefficient}) is not representable on AmountExpr without schema_version=2"
                )));
            }
            let raw_amount = req_field(map, "amount")?;
            let lowered = lower_amount_with_bindings(raw_amount, None, None, ctx.schema_version)?;
            if matches!(&lowered, AmountExpr::Captured(BoundAmountRef::AnnouncedX))
                && !(ctx.schema_version >= 6 && ctx.current_ability.is_some_and(crate::lowering::activations::has_loyalty_x))
                && !crate::lowering::activations::verified_hand_channel_x(ctx)?
            {
                require_announced_x(ctx)?;
            }
            lowered
        }
        ScopedDamageAmount::PublicQueryEffectAmount { binding_id, .. } => {
            let binding_label = binding_id.as_deref().unwrap_or("<none>");
            let raw_amount = req_field(map, "amount")?;
            if raw_amount
                .as_object()
                .is_some_and(|o| o.contains_key("schema_version"))
            {
                let lowered =
                    lower_amount_with_bindings(raw_amount, None, None, ctx.schema_version)?;
                match &lowered {
                    AmountExpr::PublicQuery { .. } | AmountExpr::SourceStat { .. } => lowered,
                    _ => {
                        return Err(err(format!(
                            "damage_fixed_set public_query_effect_amount (binding_id={binding_label}) lowered to unsupported AmountExpr"
                        )));
                    }
                }
            } else {
                return Err(err(format!(
                    "damage_fixed_set public_query_effect_amount (binding_id={binding_label}) requires `schema_version` for quantities::lower_public_amount"
                )));
            }
        }
        ScopedDamageAmount::CommittedEventAmount {
            schema_version,
            coefficient,
        } => {
            if ctx.schema_version < 6 || schema_version != 1 || coefficient <= 0 {
                return Err(err(format!(
                    "damage_fixed_set `committed_event_amount` (schema_version={schema_version}, coefficient={coefficient}) is invalid"
                )));
            }
            let base = AmountExpr::Captured(
                _np_rules_native::game::artifacts::quantity::BoundAmountRef::CommittedEventAmount,
            );
            if coefficient == 1 {
                base
            } else {
                AmountExpr::Adjusted {
                    expr: Box::new(base),
                    arithmetic: _np_rules_native::game::artifacts::quantity::AmountArithmetic {
                        multiplier: i32::try_from(coefficient).map_err(|_| {
                            err("damage_fixed_set committed_event_amount coefficient overflows i32")
                        })?,
                        offset: 0,
                        divisor: None,
                        rounding: None,
                    },
                }
            }
        }
    };

    let batch = DamageBatch { amount, recipients };
    if !batch.has_closed_groups() {
        return Err(err(
            "damage_batch group ordering/combination is not closed on DamageBatch::has_closed_groups",
        ));
    }
    Ok(Operation::DamageBatch { batch })
}

/// Collect target slots referenced by a JSON effect payload (`"$targets"` marks all slots).
fn value_collects_target_slots(value: &Value, all_targets: &mut bool, slots: &mut Vec<usize>) {
    match value {
        Value::String(s) if s == "$targets" => {
            *all_targets = true;
        }
        Value::String(s) => {
            if let Some(rest) = s.strip_prefix("$target.") {
                if let Ok(slot) = rest.parse::<usize>() {
                    if !slots.contains(&slot) {
                        slots.push(slot);
                    }
                }
            }
        }
        Value::Array(items) => {
            for item in items {
                value_collects_target_slots(item, all_targets, slots);
            }
        }
        Value::Object(map) => {
            for v in map.values() {
                value_collects_target_slots(v, all_targets, slots);
            }
        }
        _ => {}
    }
}

/// Returns `true` when `value` is an effect object that nests child effect lists/bodies.
fn is_nested_effect_container(value: &Value) -> bool {
    value.as_object().is_some_and(|obj| {
        const CONTAINER_KEYS: &[&str] = &[
            "then_body",
            "else_body",
            "then",
            "else",
            "effects",
            "body",
            "branches",
        ];
        CONTAINER_KEYS.iter().any(|k| obj.contains_key(*k))
    })
}

/// Recursively collects target slots from nested conditional/branch effect containers while
/// skipping `current_map` so the effect being lowered cannot satisfy its own target ownership.
fn collect_sibling_target_slots_excluding(
    value: &Value,
    current_map: &Map<String, Value>,
    all_targets: &mut bool,
    slots: &mut Vec<usize>,
) {
    const CONTAINER_KEYS: &[&str] = &[
        "then_body",
        "else_body",
        "then",
        "else",
        "effects",
        "body",
        "branches",
    ];
    match value {
        Value::Object(obj) => {
            if obj == current_map {
                return;
            }
            if CONTAINER_KEYS.iter().any(|k| obj.contains_key(*k)) {
                for key in CONTAINER_KEYS {
                    if let Some(child) = obj.get(*key) {
                        collect_sibling_target_slots_excluding(
                            child,
                            current_map,
                            all_targets,
                            slots,
                        );
                    }
                }
            } else {
                value_collects_target_slots(value, all_targets, slots);
            }
        }
        Value::Array(items) => {
            for item in items {
                collect_sibling_target_slots_excluding(item, current_map, all_targets, slots);
            }
        }
        _ => {}
    }
}

/// Returns `true` when every declared target slot in `0..targets.len()` is referenced by at
/// least one sibling effect in the active ability (including siblings inside nested conditional
/// `then_body` / `else_body` / `effects` / `branches` containers), so `Operation::DamageBatch`
/// does not drop any declared target. Final admission is still enforced by `effects/admission.rs`.
fn all_target_slots_owned_by_siblings(
    ctx: &LoweringContext<'_>,
    targets: &[TargetRequirement],
    current_map: &Map<String, Value>,
) -> bool {
    let Some(ab) = ctx.current_ability else {
        return false;
    };
    if targets.is_empty() || ab.effects.is_empty() || ctx.current_instruction_index.is_none() {
        return false;
    }
    let mut all_targets = false;
    let mut slots = Vec::new();
    for (idx, effect) in ab.effects.iter().enumerate() {
        if Some(idx) == ctx.current_instruction_index {
            if is_nested_effect_container(effect) {
                collect_sibling_target_slots_excluding(
                    effect,
                    current_map,
                    &mut all_targets,
                    &mut slots,
                );
            }
            if all_targets {
                return true;
            }
            continue;
        }
        value_collects_target_slots(effect, &mut all_targets, &mut slots);
        if all_targets {
            return true;
        }
    }
    (0..targets.len()).all(|slot| slots.contains(&slot))
}

/// This aggregate version encodes "other permanents" through the explicit
/// source capability. Its query has no separate source-exclusion operand.
fn saga_other_permanents_damage(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Option<Operation>> {
    use _np_rules_native::game::artifacts::quantity::{ObjectRead, QueryDomain, QueryQuantity, QueryReduction};

    let Some(ability) = ctx.current_ability else { return Ok(None); };
    if ctx.schema_version < 6 || !targets.is_empty() || ctx.has_instruction_children()
        || ability.active_zone != "battlefield"
        || crate::lowering::saga::parse_saga_chapter_event(&ability.event).is_err()
        || !ability.has_coverage("current_ability_fragment_required")
        || !["counter.producer.saga_lore", "damage.amount.positive", "damage.batch.fixed_set",
            "damage.result.player_life", "damage.source.stack_current_or_lki",
            "quantity_expression.other_controlled_permanent_mana_value_sum",
            "quantity_expression.public_characteristic_aggregate",
            "quantity_expression.scalar_effect_amount", "trigger.placement.apnap"]
            .iter().all(|capability| ctx.has_capability(capability))
        || !matches!(ability.effects.as_slice(), [effect] if effect.as_object() == Some(map))
        || str_field(map, "op") != Some("damage_each_opponent")
        || str_field(map, "source") != Some("$source")
    {
        return Ok(None);
    }
    require_exact_keys(map, &["op", "source", "amount"])?;
    let expected = serde_json::json!({
        "aggregate": {
            "characteristic": "mana_value", "controller_relation": "source_controller",
            "query": {
                "colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null,
                "excluded_types": [], "include_phased_out": false, "keywords_all": [],
                "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [],
                "tapped": null, "token": null, "types_all": [], "types_any": [],
                "zones": ["battlefield"]
            },
            "reduction": "sum", "schema_version": 3
        },
        "binding_id": null, "characteristic": null, "coefficient": 1, "history_fact": null,
        "kind": "scalar_effect_amount", "origin": "public_characteristic_aggregate", "schema_version": 3
    });
    if map.get("amount") != Some(&expected) {
        return Err(err("Saga mana value damage requires the exact other controlled permanents aggregate"));
    }
    let quantity = QueryQuantity {
        domain: QueryDomain::Battlefield,
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController,
            exclude_source: true, ..ObjectPredicate::default()
        },
        reduction: QueryReduction::SumManaValue,
    };
    quantity.validate().map_err(|error| err(error.to_string()))?;
    Ok(Some(Operation::DamageBatch { batch: DamageBatch {
        amount: AmountExpr::PublicQuery { quantity, read: ObjectRead::Current },
        recipients: vec![RecipientRef::Opponents],
    }}))
}

/// Lower `damage_each_opponent`, `damage_each_creature`, `damage_batch`, and plain `damage_fixed_set`
/// into [`Operation::DamageBatch`], wiring V6-gated `w8_inst_scoped_damage` and
/// `w8_power_damage_ext` parsers while failing closed on unrepresented riders.
pub(crate) fn lower_modal_fixed_roles(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    groups: &[_np_rules_native::game::artifacts::action_targets::TargetGroup],
) -> LoweringResult<Operation> {
    use _np_rules_native::game::artifacts::allocated_damage::{AllocatedDamage, RoleDamage};
    use crate::lowering::targets::is_creature_target_list;
    let mode = ctx.current_mode.ok_or_else(|| err("missing modal damage role"))?;
    let ability = require_ability(ctx)?;
    let name = format!("mode_{}", usize::from(mode) + 1);
    let outer = ability.target_schema.as_ref().ok_or_else(|| err("missing modal schema"))?;
    let selected = outer.get("modes").and_then(|modes| modes.get(&name));
    let spec = super::targeted_damage_scoped_damage::parse_fixed_target_role_damage(
        ctx.schema_version, map, ctx.has_capability("damage.source.stack_current_or_lki"),
    )?;
    if !is_spell_source(ctx) || !targets.is_empty() || ctx.has_instruction_children()
        || ctx.current_instruction_index != Some(0) || outer["mode_count"] != 1
        || outer.get("max_modes").is_some_and(|max| max != 1)
        || outer.get("min_modes").is_some_and(|min| min != 1)
        || outer.get("allow_repeat_modes").is_some_and(|repeat| repeat != false)
        || outer.get("cast_mode_limit").is_some()
        || !has_all_caps(ctx, &["choice.modal.fixed_one", "damage.batch.fixed_set",
            "damage.batch.fixed_target_roles", "damage.amount.positive", "target.revalidate_resolution"])
        || !matches!(selected.and_then(|branch| branch.get("effects")).and_then(Value::as_array).map(Vec::as_slice),
            Some([only]) if only.as_object() == Some(map))
        || groups.len() != spec.rider.amounts.len()
    {
        return Err(err("fixed damage roles need a single selected spell mode and its exact group declaration"));
    }
    let mut roles = Vec::with_capacity(groups.len());
    for (index, group) in groups.iter().enumerate() {
        if usize::from(group.id.0) != index
            || u32::from(group.count.minimum()) != spec.rider.minimums[index]
            || group.count.fixed_maximum().map(u32::from) != Some(spec.rider.maximums[index])
            || group.division.is_some() || group.division_spec.is_some()
            || !(group.requirement == TargetRequirement::AnyTarget
                || is_creature_target_list(std::slice::from_ref(&group.requirement)))
        {
            return Err(err("modal damage count differs from its exact damageable role"));
        }
        roles.push(RoleDamage { group: group.id, amount: spec.rider.amounts[index] });
    }
    Ok(Operation::AllocatedDamage { allocation: AllocatedDamage::FixedTargetRoles { roles } })
}

pub(crate) fn lower_bounded_spell_x_damage(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    groups: &[_np_rules_native::game::artifacts::action_targets::TargetGroup],
) -> LoweringResult<Operation> {
    use _np_rules_native::game::artifacts::action_targets::TargetCount;
    use _np_rules_native::game::artifacts::allocated_damage::AllocatedDamage;
    let ability = require_ability(ctx)?;
    let [group] = groups else { return Err(err("bounded X damage requires one group")) };
    let raw = serde_json::json!({"op":"damage_fixed_set","source":"$source","spell_x_each_target_version":1});
    if ctx.schema_version < 6 || !is_spell_source(ctx) || ctx.current_mode.is_some()
        || ctx.has_instruction_children() || !targets.is_empty()
        || !matches!(ability.effects.as_slice(), [only] if only == &raw)
        || raw.as_object() != Some(map) || group.id.0 != 0
        || !matches!(group.count, TargetCount::Range { minimum: 0, maximum: 1.. })
        || group.requirement != TargetRequirement::AnyTarget
        || group.division.is_some() || group.division_spec.is_some()
        || !has_all_caps(ctx, &["damage.amount.positive","damage.batch.announced_x_each_target",
            "damage.batch.fixed_set","damage.source.stack_current_or_lki","target.revalidate_resolution"])
    {
        return Err(err("bounded X damage requires its exact paid X and damageable target range"));
    }
    crate::lowering::instructions::helpers::require_announced_x(ctx)?;
    if !crate::lowering::costs::lower_spell_cost(ctx, ability)?.is_some_and(|price| price.x_units > 0) {
        return Err(err("bounded X damage lacks an exact X declaration"));
    }
    Ok(Operation::AllocatedDamage { allocation: AllocatedDamage::EachTarget {
        group: group.id, amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
    }})
}

fn attack_counter_then_modified_damage(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Option<Operation>> {
    use _np_rules_native::game::artifacts::object_predicate::ObjectStatePredicate;
    use _np_rules_native::game::artifacts::quantity::{ObjectRead, QueryDomain, QueryQuantity, QueryReduction};
    use serde_json::json;

    let Some(ability) = ctx.current_ability else { return Ok(None) };
    let [first, second] = ability.effects.as_slice() else { return Ok(None) };
    let own_creature = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        controller: ControllerRelation::ContextController,
        types_any: vec![CardType::Creature],
        ..Default::default()
    };
    if ctx.schema_version < 6 || ctx.has_instruction_children() || ctx.current_mode.is_some()
        || ctx.current_instruction_index != Some(1) || second.as_object() != Some(map)
        || str_field(map, "op") != Some("damage_each_opponent") || str_field(map, "source") != Some("$source")
        || !ability.modes.is_empty() || ability.event != "creature.attacks" || ability.active_zone != "battlefield"
        || ability.trigger_limit.as_ref().is_some_and(|limit| !limit.is_null())
        || ability.event_condition.as_ref() != Some(&json!({"field":"card","op":"eq","value":"$source.ref"}))
        || !matches!(targets, [TargetRequirement::Object { predicate }] if *predicate == own_creature)
        || first != &json!({"op":"place_counters", "card":"$target.0", "counter":"+1/+1", "amount":1, "source":"$source"})
        || !has_all_caps(ctx, &[
            "trigger.event.normalized_self_attack", "counter.producer.fixed_event_trigger",
            "counter.producer.fixed_effect", "target.revalidate_resolution", "damage.source.stack_current_or_lki",
            "damage.result.player_life", "quantity_expression.public_query_effect_amount",
            "quantity_expression.live_qualified_creature_count",
        ])
    {
        return Ok(None);
    }
    require_exact_keys(map, &["op", "source", "amount"])?;
    let amount = lower_amount_with_bindings(req_field(map, "amount")?, None, None, ctx.schema_version)?;
    let expected = AmountExpr::PublicQuery {
        read: ObjectRead::Current,
        quantity: QueryQuantity {
            domain: QueryDomain::Battlefield,
            reduction: QueryReduction::Count,
            predicate: ObjectPredicate {
                types_all: vec![CardType::Creature],
                types_any: Vec::new(),
                exclude_source: true,
                state_predicate: Some(ObjectStatePredicate { modified: Some(true), ..Default::default() }),
                ..own_creature
            },
        },
    };
    if amount != expected {
        return Err(err("attack counter damage must count other modified creatures you control"));
    }
    Ok(Some(Operation::DamageBatch { batch: DamageBatch {
        amount, recipients: vec![RecipientRef::Opponents],
    }}))
}

pub(crate) fn lower_damage_batch_w9(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 3 {
        return Err(err("scoped damage batch requires schema version 3+"));
    }
    let v6 = ctx.schema_version >= 6;
    let has_stack_cap = ctx.has_capability("damage.source.stack_current_or_lki");

    if map.contains_key("death_exile_scope") {
        if v6 {
            return match crate::lowering::instructions::damage_life::creature_power_power_damage_ext::parse_death_exile_damage_v6(
                ctx.schema_version,
                map,
            ) {
                Ok(spec) => Err(err(format!(
                    "damage_fixed_set with `death_exile_scope` (validated w8 spec: {spec:?}) requires a death-exile rider on Operation::DamageBatch"
                ))),
                Err(parse_err) => {
                    let scope = str_field(map, "death_exile_scope").unwrap_or("unknown");
                    Err(err(format!(
                        "damage_fixed_set with `death_exile_scope` (`{scope}`) requires a death-exile rider on Operation::DamageBatch ({parse_err})"
                    )))
                }
            };
        }
        let scope = str_field(map, "death_exile_scope").unwrap_or("unknown");
        return Err(err(format!(
            "damage_fixed_set with `death_exile_scope` (`{scope}`) requires a death-exile rider on Operation::DamageBatch"
        )));
    }
    if map.contains_key("fixed_target_controller_damage") {
        if v6 {
            return match crate::lowering::instructions::damage_life::targeted_damage_scoped_damage::parse_fixed_target_controller_damage(
                ctx.schema_version,
                map,
                has_stack_cap,
            ) {
                Ok(spec) if targets.len() == 1 => Ok(Operation::Sequence {
                    body: vec![
                        Operation::Damage {
                            target: 0,
                            amount: spec.rider.target_amount,
                        },
                        Operation::DamageTo {
                            amount: spec.rider.controller_amount,
                            recipient: RecipientRef::TargetController { slot: 0 },
                        },
                    ],
                }),
                Ok(spec) => Err(err(format!(
                    "damage_fixed_set with `fixed_target_controller_damage` (sv={}, target_amount={}, controller_amount={}) requires exactly 1 target slot (got {})",
                    spec.rider.schema_version,
                    spec.rider.target_amount,
                    spec.rider.controller_amount,
                    targets.len()
                ))),
                Err(parse_err) => Err(err(format!(
                    "damage_fixed_set with `fixed_target_controller_damage` requires split target+controller amounts on Operation::DamageBatch ({parse_err})"
                ))),
            };
        }
        return Err(err(
            "damage_fixed_set with `fixed_target_controller_damage` requires split target+controller amounts on Operation::DamageBatch",
        ));
    }
    if map.contains_key("fixed_target_role_damage") {
        if v6 {
            return match crate::lowering::instructions::damage_life::targeted_damage_scoped_damage::parse_fixed_target_role_damage(
                ctx.schema_version,
                map,
                has_stack_cap,
            ) {
                Ok(spec) => {
                    if !targets.is_empty() {
                        return Err(err(
                            "damage_fixed_set with `fixed_target_role_damage` requires target_groups lowering (not flat targets)",
                        ));
                    }
                    let roles = spec
                        .rider
                        .amounts
                        .iter()
                        .enumerate()
                        .map(|(i, &amount)| {
                            u16::try_from(i)
                                .map(|id| {
                                    _np_rules_native::game::artifacts::allocated_damage::RoleDamage {
                                        group: _np_rules_native::game::artifacts::action_targets::TargetGroupId(id),
                                        amount,
                                    }
                                })
                                .map_err(|_| {
                                    err("damage_fixed_set with `fixed_target_role_damage` role index overflows u16")
                                })
                        })
                        .collect::<LoweringResult<Vec<_>>>()?;
                    Ok(Operation::AllocatedDamage {
                        allocation: _np_rules_native::game::artifacts::allocated_damage::AllocatedDamage::FixedTargetRoles {
                            roles,
                        },
                    })
                }
                Err(parse_err) => Err(err(format!(
                    "damage_fixed_set with `fixed_target_role_damage` requires role-indexed multi-target amounts on Operation::AllocatedDamage ({parse_err})"
                ))),
            };
        }
        return Err(err(
            "damage_fixed_set with `fixed_target_role_damage` requires role-indexed multi-target amounts on Operation::AllocatedDamage",
        ));
    }
    if map.contains_key("target_and_controlled_creatures_version") {
        if v6 {
            return match crate::lowering::instructions::damage_life::targeted_damage_scoped_damage::parse_target_and_controlled_creatures(
                ctx.schema_version,
                map,
                has_stack_cap,
            ) {
                Ok(spec) => Err(err(format!(
                    "damage_fixed_set with `target_and_controlled_creatures_version` (v={}) requires target-player+controlled-creatures support on Operation::DamageBatch",
                    spec.version
                ))),
                Err(parse_err) => Err(err(format!(
                    "damage_fixed_set with `target_and_controlled_creatures_version` requires target-player+controlled-creatures support on Operation::DamageBatch ({parse_err})"
                ))),
            };
        }
        return Err(err(
            "damage_fixed_set with `target_and_controlled_creatures_version` requires target-player+controlled-creatures support on Operation::DamageBatch",
        ));
    }
    if map.contains_key("spell_x_each_target_version") {
        if !v6 {
            return Err(err(
                "damage_fixed_set with `spell_x_each_target_version` requires schema_version >= 6",
            ));
        }
        require_exact_keys(map, &["op", "source", "spell_x_each_target_version"])?;
        if str_field(map, "op") != Some("damage_fixed_set")
            || str_field(map, "source") != Some("$source")
            || map.get("spell_x_each_target_version").and_then(Value::as_u64) != Some(1)
        {
            return Err(err(
                "damage_fixed_set with `spell_x_each_target_version` requires op=damage_fixed_set, source=$source, version=1",
            ));
        }
        require_resolving_source_w9(ctx, v6, v6)?;
        require_announced_x(ctx)?;
        if targets.len() != 1 {
            return Err(err(format!(
                "damage_fixed_set with `spell_x_each_target_version` requires exactly 1 target slot (got {})",
                targets.len()
            )));
        }
        if !has_stack_cap && !ctx.has_capability("damage.batch.announced_x_each_target") {
            return Err(err(
                "damage_fixed_set with `spell_x_each_target_version` lacks announced_x_each_target capability",
            ));
        }
        return Ok(Operation::AllocatedDamage {
            allocation: _np_rules_native::game::artifacts::allocated_damage::AllocatedDamage::EachTarget {
                group: _np_rules_native::game::artifacts::action_targets::TargetGroupId(0),
                amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
            },
        });
    }
    if map.contains_key("announced_allocation")
        || map.contains_key("multikicker_target_spell_version")
    {
        return Err(err(
            "allocated damage riders must be dispatched through `instructions::lower_allocated_damage`",
        ));
    }
    if v6
        && str_field(map, "op") == Some("damage_each_opponent")
        && map.get("source").is_some_and(Value::is_object)
    {
        return match crate::lowering::instructions::damage_life::targeted_damage_scoped_damage::parse_event_source_each_opponent_damage(
            ctx.schema_version,
            map,
            has_stack_cap,
        ) {
            Ok(spec) => Err(err(format!(
                "damage_each_opponent with `event_damage_source` (event={:?}, combat_dealer_scope={:?}, exclude_original_damaged_player={}) requires event-dealer source and committed_event_amount support on Operation::DamageBatch",
                spec.source.event, spec.combat_dealer_scope, spec.exclude_original_damaged_player
            ))),
            Err(parse_err) => Err(err(format!(
                "damage_each_opponent with `event_damage_source` requires event-dealer source support on Operation::DamageBatch ({parse_err})"
            ))),
        };
    }

    let declared_player_attack = if v6
        && str_field(map, "op") == Some("damage_each_opponent")
        && ["trigger.event.player_attack_declared_count", "trigger.effect.fixed_event"]
            .iter().all(|capability| ctx.has_capability(capability))
        && let Some(ability) = ctx.current_ability
        && ability.event == "player.attacks"
        && ability.has_coverage("current_ability_fragment_required")
    {
        crate::lowering::triggers::combat::player_attacked::lower_player_attacks_subscription(
            ctx.schema_version, ability,
        )?.is_some()
    } else {
        false
    };
    let exact_hand_channel = v6 && targets.is_empty() && str_field(map, "op") == Some("damage_fixed_set")
        && str_field(map, "source") == Some("$source")
        && map.get("amount") == Some(&serde_json::json!({"kind":"cast_x_effect_amount","schema_version":1,"coefficient":1}))
        && ctx.current_ability.is_some_and(|ability| ability.effects.as_slice() == [Value::Object(map.clone())])
        && ctx.has_capability("damage.batch.fixed_set")
        && !ctx.has_instruction_children()
        && crate::lowering::activations::verified_hand_channel_x(ctx)?;
    if let Some(damage) = saga_other_permanents_damage(ctx, map, targets)? {
        return Ok(damage);
    }
    if !declared_player_attack && !exact_hand_channel {
        require_resolving_source_w9(ctx, v6, v6)?;
    }
    if let Some(operation) = attack_counter_then_modified_damage(ctx, map, targets)? {
        return Ok(operation);
    }
    if !targets.is_empty() || str_field(map, "source") != Some("$source") || !has_stack_cap {
        if v6 && has_stack_cap && !targets.is_empty() && str_field(map, "source") == Some("$source")
        {
            if str_field(map, "op") == Some("damage_fixed_set") && map.contains_key("groups") {
                if let Ok(spec) = crate::lowering::instructions::damage_life::targeted_damage_scoped_damage::parse_grouped_scoped_damage(
                    ctx.schema_version,
                    map,
                    has_stack_cap,
                ) {
                    use super::targeted_damage_scoped_damage::{DamageGroupRecipient, ScopedDamageAmount};
                    if let [DamageGroupRecipient::TargetPlayer { .. },
                        DamageGroupRecipient::Permanents { controller_relation, target_controller, query }]
                        = spec.groups.as_slice()
                        && controller_relation == "target_player"
                        && target_controller.as_deref() == Some("$target.0")
                        && let ScopedDamageAmount::FixedPositive(n) = &spec.amount
                        && targets == [TargetRequirement::Player]
                        && ctx.current_ability.is_some_and(|a| a.event == "activate" && a.active_zone == "battlefield")
                        && ["damage.amount.positive", "damage.batch.fixed_set", "damage.result.multitype_permanent",
                            "damage.result.player_life", "target.revalidate_resolution"].iter().all(|cap| ctx.has_capability(cap))
                    {
                        use _np_rules_native::game::artifacts::object_predicate::ControllerSeatBinding;
                        let mut predicate = lower_object_predicate_ext(
                            query, Some(&[Zone::Battlefield]), Some(ControllerRelation::Any),
                            Some(false), ctx.schema_version, false, false, false,
                        )?;
                        if predicate.controller_seat.is_some() {
                            return Err(err("unexpected controller binding in damage_fixed_set query"));
                        }
                        predicate.controller_seat = Some(ControllerSeatBinding::TargetPlayer);
                        let batch = DamageBatch {
                            amount: AmountExpr::Fixed(i32::try_from(*n).map_err(|_| err("damage amount overflow"))?),
                            recipients: vec![RecipientRef::AnnouncedTarget { slot: 0 }, RecipientRef::Battlefield { predicate }],
                        };
                        if !batch.has_closed_groups() {
                            return Err(err("unsupported target_player damage batch"));
                        }
                        return Ok(Operation::DamageBatch { batch });
                    }
                    if all_target_slots_owned_by_siblings(ctx, targets, map) {
                        return lower_w8_grouped_scoped_damage(ctx, map, spec);
                    }
                    return match lower_w8_grouped_scoped_damage(ctx, map, spec) {
                        Err(gap) => Err(gap),
                        Ok(_) => Err(err(
                            "scoped damage lacks its checked source or has extra targets (unused target slots cannot be dropped on Operation::DamageBatch)",
                        )),
                    };
                }
            }
            if str_field(map, "op") == Some("damage_each_opponent") {
                if map.get("amount").and_then(Value::as_i64) == Some(1)
                    && require_exact_keys(map, &["op", "source", "amount"]).is_ok()
                    && all_target_slots_owned_by_siblings(ctx, targets, map)
                {
                    let batch = DamageBatch {
                        amount: AmountExpr::Fixed(1),
                        recipients: vec![RecipientRef::Opponents],
                    };
                    if batch.has_closed_groups() {
                        return Ok(Operation::DamageBatch { batch });
                    }
                }
                if let Ok(spec) =
                    crate::lowering::instructions::damage_life::targeted_damage_scoped_damage::parse_sibling_targeted_each_opponent_damage(
                        ctx.schema_version,
                        map,
                        has_stack_cap,
                    )
                {
                    return Err(err(format!(
                        "damage_each_opponent with sibling targets (validated w8 spec: {:?}) requires sibling target-use admission and `schema_version` on public_query_effect_amount",
                        spec.amount
                    )));
                }
            }
        }
        return Err(err(
            "scoped damage lacks its checked source or has extra targets",
        ));
    }

    let op = req_str(map, "op")?;
    let recipients = match op {
        "damage_each_opponent" => {
            require_exact_keys(map, &["op", "source", "amount"])?;
            vec![RecipientRef::Opponents]
        }
        "damage_each_creature" => {
            let predicate = if map.contains_key("predicate") {
                require_exact_keys(map, &["op", "source", "amount", "predicate"])?;
                lower_object_predicate_ext(
                    req_field(map, "predicate")?,
                    Some(&[Zone::Battlefield]),
                    None,
                    None,
                    ctx.schema_version,
                    v6,
                    v6,
                    v6,
                )?
            } else {
                require_exact_keys(map, &["op", "source", "amount"])?;
                ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: ControllerRelation::Any,
                    types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                }
            };
            vec![RecipientRef::Battlefield { predicate }]
        }
        "damage_batch" | "damage_fixed_set" => {
            if v6 && op == "damage_fixed_set" && map.contains_key("groups") {
                if let Ok(spec) = crate::lowering::instructions::damage_life::targeted_damage_scoped_damage::parse_grouped_scoped_damage(
                    ctx.schema_version,
                    map,
                    has_stack_cap,
                ) {
                    return lower_w8_grouped_scoped_damage(ctx, map, spec);
                }
            }
            require_exact_keys(map, &["op", "source", "amount", "groups"])?;
            let groups = req_array(map, "groups")?;
            if groups.is_empty() || groups.len() > 2 {
                return Err(err(
                    "damage_batch requires one battlefield group or opponents/all players plus one battlefield group",
                ));
            }
            let mut out = Vec::with_capacity(groups.len());
            for g in groups {
                let obj = g
                    .as_object()
                    .ok_or_else(|| err("damage_batch group must be an object"))?;
                match str_field(obj, "kind") {
                    Some("opponents") => out.push(RecipientRef::Opponents),
                    Some("all_players") if v6 => out.push(RecipientRef::AllPlayers),
                    Some("battlefield") | None => {
                        let pred_val = obj.get("predicate").unwrap_or(g);
                        let predicate = lower_object_predicate_ext(
                            pred_val,
                            Some(&[Zone::Battlefield]),
                            None,
                            None,
                            ctx.schema_version,
                            v6,
                            v6,
                            v6,
                        )?;
                        out.push(RecipientRef::Battlefield { predicate });
                    }
                    Some(other) => {
                        return Err(err(format!(
                            "unsupported damage_batch group kind `{other}`"
                        )));
                    }
                }
            }
            out
        }
        other => return Err(err(format!("unexpected damage batch opcode `{other}`"))),
    };

    let amount_val = req_field(map, "amount")?;
    let amount = if let Some(n) = as_positive_u32(amount_val) {
        AmountExpr::Fixed(n as i32)
    } else if v6 && amount_val.is_object() {
        lower_amount_with_bindings(amount_val, None, None, ctx.schema_version)?
    } else {
        return Err(err(
            "damage batch amount must be a positive integer or V6 amount expression",
        ));
    };

    let batch = DamageBatch { amount, recipients };
    if !batch.has_closed_groups() {
        return Err(err(
            "damage_batch group ordering/combination is not closed on DamageBatch::has_closed_groups",
        ));
    }
    Ok(Operation::DamageBatch { batch })
}

/// Fail-closed lowering gate for `scoped_effect` frames.
pub(crate) fn lower_scoped_effect_w9(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let v6 = ctx.schema_version >= 6;
    require_resolving_source_w9(ctx, v6, v6)?;
    let op = str_field(map, "op").unwrap_or("scoped_effect");
    Err(err(format!(
        "opcode `{op}` has an admitted source frame but requires an inner Operation payload"
    )))
}

#[cfg(test)]

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use crate::lowering::instructions::damage_life::targeted_damage::lower_damage_w9;
    use _np_rules_native::game::artifacts::action_targets::TargetGroupId;
    use _np_rules_native::game::artifacts::allocated_damage::{AllocatedDamage, RoleDamage};
    use _np_rules_native::game::artifacts::instruction::DeathExileScope;
    use serde_json::json;

    fn ability_with(event: &str, zone: &str, caps: &[&str], coverage: &[&str]) -> AbilityIR {
        let mut ab = AbilityIR {
            event: event.into(),
            active_zone: zone.into(),
            capability_dependencies: caps.iter().map(|s| (*s).to_owned()).collect(),
            ..AbilityIR::default()
        };
        if !coverage.is_empty() {
            ab.coverage = coverage.iter().map(|s| (*s).to_owned()).collect();
        }
        ab
    }

    fn run(
        schema_version: u16,
        ab: &AbilityIR,
        value: Value,
        targets: &[TargetRequirement],
        handler: fn(
            &LoweringContext<'_>,
            &Map<String, Value>,
            &[TargetRequirement],
            &mut Vec<TokenDefinition>,
        ) -> LoweringResult<Operation>,
    ) -> LoweringResult<Operation> {
        let record = CardRecord {
            oracle_id: "oracle-w9".into(),
            ..CardRecord::default()
        };
        let program = CardProgram {
            faces: vec![FaceIR {
                face_id: "front".into(),
                ..FaceIR::default()
            }],
            ..CardProgram::default()
        };
        let base_ctx = LoweringContext::new(&record, &program, schema_version);
        let ctx = base_ctx.for_ability(ab)?;
        let map = value.as_object().expect("effect must be an object");
        let mut derivatives = Vec::new();
        handler(&ctx, map, targets, &mut derivatives)
    }

    #[test]
    fn lowers_damage_each_creature_and_rejects_death_exile_scope() {
        let ab_spell = ability_with(
            "resolve",
            "stack",
            &["damage.source.stack_current_or_lki"],
            &[],
        );
        let op = run(
            6,
            &ab_spell,
            json!({
                "op": "damage_each_creature",
                "source": "$source",
                "amount": 2
            }),
            &[],
            lower_damage_batch_w9,
        )
        .expect("damage_each_creature should lower");
        match op {
            Operation::DamageBatch { batch } => {
                assert_eq!(batch.amount, AmountExpr::Fixed(2));
                assert!(batch.has_closed_groups());
            }
            other => panic!("unexpected op: {other:?}"),
        }

        let op = run(
            6,
            &ab_spell,
            json!({
                "op": "damage",
                "source": "$source",
                "target": "$target.0",
                "amount": 3,
                "death_exile_scope": "dealt_creature_incarnations"
            }),
            &[TargetRequirement::Creature],
            lower_damage_w9,
        )
        .expect("v6 death_exile_scope should lower to DamageWithDeathExile");
        assert_eq!(
            op,
            Operation::DamageWithDeathExile {
                amount: AmountExpr::Fixed(3),
                target: 0,
                scope: DeathExileScope::DealtCreatureIncarnations,
            }
        );

        for (raw_scope, expected_scope) in [
            ("target_incarnation", DeathExileScope::TargetIncarnation),
            (
                "target_creature_or_planeswalker_incarnation",
                DeathExileScope::TargetCreatureOrPlaneswalkerIncarnation,
            ),
            (
                "dealt_creature_incarnations",
                DeathExileScope::DealtCreatureIncarnations,
            ),
            (
                "dealt_permanent_incarnations",
                DeathExileScope::DealtPermanentIncarnations,
            ),
        ] {
            let scoped_op = run(
                6,
                &ab_spell,
                json!({
                    "op": "damage",
                    "source": "$source",
                    "target": "$target.0",
                    "amount": 2,
                    "death_exile_scope": raw_scope
                }),
                &[TargetRequirement::Creature],
                lower_damage_w9,
            )
            .expect("v6 death_exile_scope variant should lower");
            assert_eq!(
                scoped_op,
                Operation::DamageWithDeathExile {
                    amount: AmountExpr::Fixed(2),
                    target: 0,
                    scope: expected_scope,
                }
            );
        }

        let v5_err = run(
            5,
            &ab_spell,
            json!({
                "op": "damage",
                "source": "$source",
                "target": "$target.0",
                "amount": 3,
                "death_exile_scope": "target_incarnation"
            }),
            &[TargetRequirement::Creature],
            lower_damage_w9,
        )
        .expect_err("death_exile_scope must fail closed on schema version < 6");
        assert!(v5_err.message.contains("death_exile_scope"));

        let bad_scope_err = run(
            6,
            &ab_spell,
            json!({
                "op": "damage",
                "source": "$source",
                "target": "$target.0",
                "amount": 3,
                "death_exile_scope": "unknown_scope"
            }),
            &[TargetRequirement::Creature],
            lower_damage_w9,
        )
        .expect_err("unknown death_exile_scope must fail closed");
        assert!(bad_scope_err.message.contains("death_exile_scope"));

        let no_target_err = run(
            6,
            &ab_spell,
            json!({
                "op": "damage",
                "source": "$source",
                "target": "$target.0",
                "amount": 3,
                "death_exile_scope": "target_incarnation"
            }),
            &[],
            lower_damage_w9,
        )
        .expect_err("death_exile_scope without target slot must fail closed");
        assert!(no_target_err.message.contains("death_exile_scope"));
    }


    #[test]
    fn fixed_opponent_damage_admits_exact_declared_player_attack() {
        let mut ability = ability_with(
            "player.attacks",
            "battlefield",
            &["damage.source.stack_current_or_lki", "trigger.event.player_attack_declared_count",
              "trigger.effect.fixed_event"],
            &["current_ability_fragment_required", "fixed-typed-event-effect-trigger"],
        );
        ability.event_condition = Some(json!({"field": "attacker_count", "op": "gte", "value": 5}));
        let damage = json!({"op": "damage_each_opponent", "source": "$source", "amount": 3});
        let operation = run(6, &ability, damage.clone(), &[], lower_damage_batch_w9).unwrap();
        assert!(matches!(operation, Operation::DamageBatch { batch }
            if batch.amount == AmountExpr::Fixed(3) && batch.recipients == [RecipientRef::Opponents]));
        assert!(run(5, &ability, damage.clone(), &[], lower_damage_batch_w9).is_err());
        let mut wrong_source = damage.clone();
        wrong_source["source"] = json!("$context.card");
        assert!(run(6, &ability, wrong_source, &[], lower_damage_batch_w9).is_err());
        ability.event_condition.as_mut().unwrap()["value"] = json!(true);
        assert!(run(6, &ability, damage, &[], lower_damage_batch_w9).is_err());
    }

    #[test]
    fn admits_v6_damage_batch_occurrence_events_and_rejects_without_coverage() {
        let ab_leave_gy = ability_with(
            "card.leave_graveyard",
            "battlefield",
            &["damage.source.stack_current_or_lki"],
            &["current_ability_fragment_required"],
        );
        let op = run(
            6,
            &ab_leave_gy,
            json!({
                "op": "damage_each_opponent",
                "source": "$source",
                "amount": 1
            }),
            &[],
            lower_damage_batch_w9,
        )
        .expect("V6 card.leave_graveyard trigger should admit damage_each_opponent");
        match op {
            Operation::DamageBatch { batch } => {
                assert_eq!(batch.amount, AmountExpr::Fixed(1));
                assert_eq!(batch.recipients, vec![RecipientRef::Opponents]);
            }
            other => panic!("unexpected op: {other:?}"),
        }

        // Adjacent reject: missing current_ability_fragment_required coverage.
        let ab_no_cov = ability_with(
            "card.leave_graveyard",
            "battlefield",
            &["damage.source.stack_current_or_lki"],
            &[],
        );
        let err_no_cov = run(
            6,
            &ab_no_cov,
            json!({
                "op": "damage_each_opponent",
                "source": "$source",
                "amount": 1
            }),
            &[],
            lower_damage_batch_w9,
        )
        .expect_err("missing coverage must fail closed");
        assert!(err_no_cov.message.contains("source frame"));
    }

    #[test]
    fn player_and_controlled_damage_requires_exact_scope() {
        let ability = ability_with("activate", "battlefield", &[
            "damage.source.stack_current_or_lki", "damage.amount.positive", "damage.batch.fixed_set",
            "damage.result.multitype_permanent", "damage.result.player_life", "target.revalidate_resolution",
        ], &[]);
        let mut raw = json!({"amount": 10, "groups": [{"kind": "target_player", "schema_version": 1, "target": "$target.0"}, {"controller_relation": "target_player", "kind": "permanents", "query": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": ["creature", "planeswalker"], "zones": ["battlefield"]}, "target_controller": "$target.0"}], "op": "damage_fixed_set", "source": "$source"});
        let lower = |value: &Value, target| run(6, &ability, value.clone(), &[target], lower_damage_batch_w9);
        let op = lower(&raw, TargetRequirement::Player).unwrap();
        assert_eq!(op.target_slot(), Some(0));
        assert_eq!(serde_json::from_value::<Operation>(serde_json::to_value(&op).unwrap()).unwrap(), op);
        assert!(lower(&raw, TargetRequirement::Creature).is_err());
        raw["groups"][1]["query"]["types_any"] = json!(["creature"]);
        assert!(lower(&raw, TargetRequirement::Player).is_ok());
        raw["groups"][1]["query"]["types_any"] = json!(["artifact"]);
        assert!(lower(&raw, TargetRequirement::Player).is_err());
    }

    #[test]
    fn lowers_w8_grouped_scoped_damage_lossless_and_rejects_unrepresented_w8_riders() {
        let ab_leave_gy = ability_with(
            "card.leave_graveyard",
            "battlefield",
            &["damage.source.stack_current_or_lki"],
            &["current_ability_fragment_required"],
        );
        let op = run(
            6,
            &ab_leave_gy,
            json!({
                "op": "damage_fixed_set",
                "source": "$source",
                "amount": 2,
                "groups": [
                    { "kind": "players", "relation": "opponents" },
                    {
                        "kind": "permanents",
                        "controller_relation": "any",
                        "target_controller": null,
                        "query": { "zones": ["battlefield"], "types_all": ["creature"] }
                    }
                ]
            }),
            &[],
            lower_damage_batch_w9,
        )
        .expect("lossless V6 grouped scoped damage should lower to DamageBatch");
        match op {
            Operation::DamageBatch { batch } => {
                assert_eq!(batch.amount, AmountExpr::Fixed(2));
                assert_eq!(batch.recipients.len(), 2);
                assert!(matches!(batch.recipients[0], RecipientRef::Opponents));
                assert!(matches!(
                    batch.recipients[1],
                    RecipientRef::Battlefield { .. }
                ));
                assert!(batch.has_closed_groups());
            }
            other => panic!("unexpected op: {other:?}"),
        }

        // Lossless all-players + battlefield group (reversed order).
        let op_all = run(
            6,
            &ab_leave_gy,
            json!({
                "op": "damage_fixed_set",
                "source": "$source",
                "amount": 3,
                "groups": [
                    {
                        "kind": "permanents",
                        "controller_relation": "any",
                        "target_controller": null,
                        "query": { "zones": ["battlefield"], "types_all": ["creature"] }
                    },
                    { "kind": "players", "relation": "all" }
                ]
            }),
            &[],
            lower_damage_batch_w9,
        )
        .expect("lossless V6 reversed all-players grouped damage should lower");
        match op_all {
            Operation::DamageBatch { batch } => {
                assert_eq!(batch.amount, AmountExpr::Fixed(3));
                assert!(matches!(
                    batch.recipients[0],
                    RecipientRef::Battlefield { .. }
                ));
                assert!(matches!(batch.recipients[1], RecipientRef::AllPlayers));
                assert!(batch.has_closed_groups());
            }
            other => panic!("unexpected op: {other:?}"),
        }

        // Unrepresented grouped target_player fails closed with exact gap.
        let ab_spell = ability_with(
            "resolve",
            "stack",
            &["damage.source.stack_current_or_lki"],
            &[],
        );
        let tp_err = run(
            6,
            &ab_spell,
            json!({
                "op": "damage_fixed_set",
                "source": "$source",
                "amount": 10,
                "groups": [
                    { "kind": "target_player", "schema_version": 1, "target": "$target.0" },
                    {
                        "kind": "permanents",
                        "controller_relation": "target_player",
                        "target_controller": "$target.0",
                        "query": { "zones": ["battlefield"], "types_all": ["creature"] }
                    }
                ]
            }),
            &[TargetRequirement::Creature],
            lower_damage_batch_w9,
        )
        .expect_err("target_player grouped damage must fail closed");
        assert!(tp_err.message.contains("target_player"));

        // death_exile_scope on damage_fixed_set validated via w8_power_damage_ext and fails closed.
        let de_err = run(
            6,
            &ab_spell,
            json!({
                "op": "damage_fixed_set",
                "source": "$source",
                "amount": 3,
                "death_exile_scope": "dealt_creature_incarnations",
                "groups": [
                    {
                        "kind": "permanents",
                        "controller_relation": "any",
                        "target_controller": null,
                        "query": { "types_all": ["creature"] }
                    }
                ]
            }),
            &[],
            lower_damage_batch_w9,
        )
        .expect_err("damage_fixed_set death_exile_scope must fail closed");
        assert!(de_err.message.contains("death_exile_scope"));

        // fixed_target_controller_damage lowers to Sequence([Damage, DamageTo(TargetController)]) on v6 with 1 target.
        let ftc_op = run(
            6,
            &ab_spell,
            json!({
                "op": "damage_fixed_set",
                "source": "$source",
                "amount": 2,
                "fixed_target_controller_damage": {
                    "schema_version": 2,
                    "target_amount": 1,
                    "controller_amount": 1,
                    "recipient": "target_controller"
                }
            }),
            &[TargetRequirement::Creature],
            lower_damage_batch_w9,
        )
        .expect("fixed_target_controller_damage should lower on v6 with 1 target");
        assert_eq!(
            ftc_op,
            Operation::Sequence {
                body: vec![
                    Operation::Damage {
                        target: 0,
                        amount: 1,
                    },
                    Operation::DamageTo {
                        amount: 1,
                        recipient: RecipientRef::TargetController { slot: 0 },
                    },
                ],
            }
        );

        // Non-single target count still fails closed.
        let ftc_multi_err = run(
            6,
            &ab_spell,
            json!({
                "op": "damage_fixed_set",
                "source": "$source",
                "amount": 2,
                "fixed_target_controller_damage": {
                    "schema_version": 2,
                    "target_amount": 1,
                    "controller_amount": 1,
                    "recipient": "target_controller"
                }
            }),
            &[],
            lower_damage_batch_w9,
        )
        .expect_err("fixed_target_controller_damage without 1 target must fail closed");
        assert!(ftc_multi_err.message.contains("fixed_target_controller_damage"));
        assert!(ftc_multi_err.message.contains("exactly 1 target slot"));

        // Non-v6 still fails closed.
        let ftc_v5_err = run(
            5,
            &ab_spell,
            json!({
                "op": "damage_fixed_set",
                "source": "$source",
                "amount": 2,
                "fixed_target_controller_damage": {
                    "schema_version": 2,
                    "target_amount": 1,
                    "controller_amount": 1,
                    "recipient": "target_controller"
                }
            }),
            &[TargetRequirement::Creature],
            lower_damage_batch_w9,
        )
        .expect_err("fixed_target_controller_damage on v5 must fail closed");
        assert!(ftc_v5_err.message.contains("fixed_target_controller_damage"));

        // fixed_target_role_damage lowers to AllocatedDamage::FixedTargetRoles on v6 when flat targets are empty.
        let ftr_op = run(
            6,
            &ab_spell,
            json!({
                "op": "damage_fixed_set",
                "source": "$source",
                "amount": 8,
                "fixed_target_role_damage": {
                    "schema_version": 1,
                    "amounts": [6, 2],
                    "minimums": [1, 0],
                    "maximums": [1, 1]
                }
            }),
            &[],
            lower_damage_batch_w9,
        )
        .expect("fixed_target_role_damage should lower on v6");
        assert_eq!(
            ftr_op,
            Operation::AllocatedDamage {
                allocation: AllocatedDamage::FixedTargetRoles {
                    roles: vec![
                        RoleDamage {
                            group: TargetGroupId(0),
                            amount: 6,
                        },
                        RoleDamage {
                            group: TargetGroupId(1),
                            amount: 2,
                        },
                    ],
                },
            }
        );

        // Flat targets are rejected because fixed_target_role_damage requires target_groups lowering.
        let ftr_flat_err = run(
            6,
            &ab_spell,
            json!({
                "op": "damage_fixed_set",
                "source": "$source",
                "amount": 8,
                "fixed_target_role_damage": {
                    "schema_version": 1,
                    "amounts": [6, 2],
                    "minimums": [1, 0],
                    "maximums": [1, 1]
                }
            }),
            &[TargetRequirement::Creature],
            lower_damage_batch_w9,
        )
        .expect_err("fixed_target_role_damage with flat targets must fail closed");
        assert!(ftr_flat_err.message.contains("target_groups lowering"));

        // Non-v6 still fails closed.
        let ftr_v5_err = run(
            5,
            &ab_spell,
            json!({
                "op": "damage_fixed_set",
                "source": "$source",
                "amount": 8,
                "fixed_target_role_damage": {
                    "schema_version": 1,
                    "amounts": [6, 2],
                    "minimums": [1, 0],
                    "maximums": [1, 1]
                }
            }),
            &[TargetRequirement::Creature],
            lower_damage_batch_w9,
        )
        .expect_err("fixed_target_role_damage on v5 must fail closed");
        assert!(ftr_v5_err.message.contains("fixed_target_role_damage"));

        // Parse error still fails closed.
        let ftr_parse_err = run(
            6,
            &ab_spell,
            json!({
                "op": "damage_fixed_set",
                "source": "$source",
                "amount": 9,
                "fixed_target_role_damage": {
                    "schema_version": 1,
                    "amounts": [6, 2],
                    "minimums": [1, 0],
                    "maximums": [1, 1]
                }
            }),
            &[TargetRequirement::Creature],
            lower_damage_batch_w9,
        )
        .expect_err("fixed_target_role_damage with bad total must fail closed");
        assert!(ftr_parse_err.message.contains("fixed_target_role_damage"));

        // target_and_controlled_creatures_version validated via w8_inst_scoped_damage and fails closed.
        let tac_err = run(
            6,
            &ab_spell,
            json!({
                "op": "damage_fixed_set",
                "source": "$source",
                "amount": 3,
                "creature_amount": 1,
                "target_and_controlled_creatures_version": 2
            }),
            &[TargetRequirement::Creature],
            lower_damage_batch_w9,
        )
        .expect_err("target_and_controlled_creatures_version must fail closed");
        assert!(
            tac_err
                .message
                .contains("target_and_controlled_creatures_version")
        );

        // event_damage_source validated via w8_inst_scoped_damage and fails closed.
        let ev_err = run(
            6,
            &ab_spell,
            json!({
                "op": "damage_each_opponent",
                "source": {
                    "schema_version": 1,
                    "kind": "event_damage_source",
                    "event": "creature.attacks"
                },
                "amount": 5
            }),
            &[],
            lower_damage_batch_w9,
        )
        .expect_err("event_damage_source must fail closed");
        assert!(ev_err.message.contains("event_damage_source"));

        // sibling_targeted_each_opponent validated via w8_inst_scoped_damage and fails closed.
        let sib_err = run(
            6,
            &ab_spell,
            json!({
                "op": "damage_each_opponent",
                "source": "$source",
                "amount": {
                    "kind": "public_query_effect_amount",
                    "binding_id": "front:front:n2:x:test",
                    "coefficient": 1,
                    "quantity": { "kind": "live_battlefield_quantity" }
                }
            }),
            &[TargetRequirement::Creature],
            lower_damage_batch_w9,
        )
        .expect_err("sibling_targeted_each_opponent must fail closed");
        assert!(sib_err.message.contains("sibling"));
    }

    #[test]
    fn lowers_sibling_targeted_grouped_damage_and_rejects_unowned_targets() {
        fn run_at_index(
            ab: &AbilityIR,
            idx: Option<usize>,
            value: Value,
            targets: &[TargetRequirement],
        ) -> LoweringResult<Operation> {
            let record = CardRecord {
                oracle_id: "oracle-w9-sibling".into(),
                ..CardRecord::default()
            };
            let program = CardProgram {
                faces: vec![FaceIR {
                    face_id: "front".into(),
                    ..FaceIR::default()
                }],
                ..CardProgram::default()
            };
            let base_ctx = LoweringContext::new(&record, &program, 6);
            let mut ctx = base_ctx.for_ability(ab)?;
            if let Some(i) = idx {
                ctx = ctx.for_instruction(i);
            }
            let map = value.as_object().expect("effect must be an object");
            let mut derivatives = Vec::new();
            lower_damage_batch_w9(&ctx, map, targets, &mut derivatives)
        }

        let dmg_creatures = json!({
            "op": "damage_fixed_set",
            "source": "$source",
            "amount": 20,
            "groups": [
                {
                    "kind": "permanents",
                    "controller_relation": "any",
                    "target_controller": null,
                    "query": { "zones": ["battlefield"], "types_any": ["creature", "planeswalker"] }
                }
            ]
        });

        // Star of Extinction shape: sibling destroy owns $target.0.
        let mut ab_star = ability_with(
            "resolve",
            "stack",
            &["damage.source.stack_current_or_lki"],
            &[],
        );
        ab_star.effects = vec![
            json!({ "op": "destroy", "card": "$target.0" }),
            dmg_creatures.clone(),
        ];
        let op = run_at_index(&ab_star, Some(1), dmg_creatures.clone(), &[TargetRequirement::Creature])
            .expect("sibling-targeted grouped damage should lower");
        match op {
            Operation::DamageBatch { batch } => {
                assert_eq!(batch.amount, AmountExpr::Fixed(20));
                assert_eq!(batch.recipients.len(), 1);
                assert!(matches!(batch.recipients[0], RecipientRef::Battlefield { .. }));
                assert!(batch.has_closed_groups());
            }
            other => panic!("unexpected op: {other:?}"),
        }

        // Devastate shape: sibling destroy owns $target.0, batch hits creatures + all players.
        let dmg_devastate = json!({
            "op": "damage_fixed_set",
            "source": "$source",
            "amount": 1,
            "groups": [
                {
                    "kind": "permanents",
                    "controller_relation": "any",
                    "target_controller": null,
                    "query": { "zones": ["battlefield"], "types_all": ["creature"] }
                },
                { "kind": "players", "relation": "all" }
            ]
        });
        let mut ab_dev = ability_with(
            "resolve",
            "stack",
            &["damage.source.stack_current_or_lki"],
            &[],
        );
        ab_dev.effects = vec![
            json!({ "op": "destroy", "card": "$target.0" }),
            dmg_devastate.clone(),
        ];
        let op_dev =
            run_at_index(&ab_dev, Some(1), dmg_devastate, &[TargetRequirement::Creature])
                .expect("Devastate-shape grouped damage should lower");
        match op_dev {
            Operation::DamageBatch { batch } => {
                assert_eq!(batch.amount, AmountExpr::Fixed(1));
                assert_eq!(batch.recipients.len(), 2);
                assert!(matches!(batch.recipients[1], RecipientRef::AllPlayers));
                assert!(batch.has_closed_groups());
            }
            other => panic!("unexpected op: {other:?}"),
        }

        // Lavaball Trap shape: sibling destroy_targets with "$targets" owns both slots.
        let mut ab_lava = ability_with(
            "resolve",
            "stack",
            &["damage.source.stack_current_or_lki"],
            &[],
        );
        ab_lava.effects = vec![
            json!({ "op": "destroy_targets", "cards": "$targets", "maximum_targets": 2 }),
            dmg_creatures.clone(),
        ];
        assert!(run_at_index(
            &ab_lava,
            Some(1),
            dmg_creatures.clone(),
            &[TargetRequirement::Creature, TargetRequirement::Creature],
        )
        .is_ok());

        // Reject: sibling owns only slot 0 while ability declares 2 target slots.
        let err_partial = run_at_index(
            &ab_star,
            Some(1),
            dmg_creatures.clone(),
            &[TargetRequirement::Creature, TargetRequirement::Creature],
        )
        .expect_err("partially owned targets must fail closed");
        assert!(err_partial.message.contains("unused target slots"));

        // Reject: no instruction index context.
        let err_no_idx = run_at_index(&ab_star, None, dmg_creatures.clone(), &[TargetRequirement::Creature])
            .expect_err("missing instruction index must fail closed");
        assert!(err_no_idx.message.contains("unused target slots"));

        // Reject: standalone damage_fixed_set with extra target and no sibling.
        let mut ab_solo = ability_with(
            "resolve",
            "stack",
            &["damage.source.stack_current_or_lki"],
            &[],
        );
        ab_solo.effects = vec![dmg_creatures.clone()];
        let err_solo = run_at_index(&ab_solo, Some(0), dmg_creatures, &[TargetRequirement::Creature])
            .expect_err("standalone extra target must fail closed");
        assert!(err_solo.message.contains("unused target slots"));
    }

}
