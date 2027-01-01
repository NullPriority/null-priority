//! Damage, allocated damage, creature-power damage, life/drain, and draw lowering.

pub(crate) mod allocated_damage;
pub(crate) mod allocated_damage_damage_combat;
pub(crate) mod creature_power_power_damage_ext;
pub(crate) mod life_changes_life;
pub(crate) mod life_changes_mill_draw_life;
pub(crate) mod targeted_damage_damage_combat;
pub(crate) mod targeted_damage_damage_ext;
pub(crate) mod targeted_damage_scoped_damage;

pub(crate) mod creature_power;
pub(crate) mod life_changes;
pub(crate) mod scoped_damage;
pub(crate) mod targeted_damage;

use serde_json::{Map, Value};
use _np_rules_native::game::artifacts::action_targets::{TargetGroupId, TargetRequirement};
use _np_rules_native::game::artifacts::allocated_damage::AllocatedDamage;
use _np_rules_native::game::artifacts::cost::CostSlotId;
use _np_rules_native::game::artifacts::instruction::{
    ChooseDamageSourceOutcome, ChooseDamageSourcePredicate, DamagePreventionMode,
    DamagePreventionSubject, Operation, RecipientRef,
};
use _np_rules_native::game::artifacts::object_predicate::{ControllerRelation, ObjectPredicate};
use _np_rules_native::game::artifacts::quantity::{AmountExpr, BoundAmountRef, EffectiveStat};
use _np_rules_native::game::artifacts::recipient::{CompanionGain, DamageBatch, LifeBatch};
use _np_rules_native::game::artifacts::{CardType, TokenDefinition};
use _np_rules_native::game::combat::creature_damage::CreatureDamageMode;
use _np_rules_native::game::layers::Duration;
use _np_rules_native::game::state::Zone;
use super::super::context::{
    LoweringContext,
    LoweringResult,
    as_u16,
    err,
    exact_keys,
    is_spell_source,
    req_field,
    str_field,
};
use super::super::predicates::{
    parse_card_type, parse_color, parse_keyword, parse_seat_relation, parse_zone,
};
use super::super::quantities::lower_amount_with_bindings;
use super::super::targets::{is_creature_target_list, is_permanent_target_list};
use crate::lowering::choose_option::damage_source::{ChooseDamageSourceOutcomeSpec, DamageShieldModeSpec, DamageSourceFilterPredicateSpec, DamageSourcePredicateSpec, parse_choose_damage_source_v6};

use super::helpers::*;

pub(super) fn lower_damage(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match lower_damage_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => {
            let w9_err = match targeted_damage::lower_damage_w9(ctx, map, targets, derivatives) {
                Ok(op) => return Ok(op),
                Err(e) => e,
            };
            let paid_err = match crate::lowering::costs::sacrifice::lower_paid_damage_w7(
                ctx,
                map,
                targets,
                derivatives,
            ) {
                Ok(op) => return Ok(op),
                Err(e) => e,
            };
            let w7_err = match crate::lowering::instructions::damage_life::targeted_damage_damage_combat::lower_targeted_damage_w7(
                ctx,
                map,
                targets,
                derivatives,
            ) {
                Ok(op) => return Ok(op),
                Err(e) => e,
            };
            let mut details = vec![existing_err.message.clone()];
            let mut seen = vec![existing_err.message.as_str()];
            for (label, fallback_err) in [("w9", &w9_err), ("paid_w7", &paid_err), ("w7", &w7_err)] {
                if !seen.contains(&fallback_err.message.as_str()) {
                    seen.push(fallback_err.message.as_str());
                    details.push(format!("{label}: {}", fallback_err.message));
                }
            }
            Err(err(details.join("; ")))
        }
    }
}

fn resolve_target_group_slot_ref(
    ctx: &LoweringContext<'_>,
    raw: &str,
    targets: &[TargetRequirement],
) -> LoweringResult<u8> {
    let rest = raw
        .strip_prefix("$target_group.")
        .ok_or_else(|| err("expected `$target_group.<group_id>.<member>` target reference"))?;
    let (group_id, member_str) = rest.rsplit_once('.').ok_or_else(|| {
        err(format!(
            "target-group reference `{raw}` must have form `$target_group.<group_id>.<member>`"
        ))
    })?;
    if group_id.is_empty()
        || group_id.contains('.')
        || member_str.is_empty()
        || !member_str.bytes().all(|b| b.is_ascii_digit())
        || (member_str.len() > 1 && member_str.starts_with('0'))
    {
        return Err(err(format!(
            "target-group reference `{raw}` has an invalid group id or member index"
        )));
    }
    let member_idx = member_str.parse::<usize>().map_err(|_| {
        err(format!(
            "target-group reference `{raw}` member index overflows usize"
        ))
    })?;
    let ability = require_ability(ctx)?;
    let groups = ability
        .target_schema
        .as_ref()
        .and_then(Value::as_object)
        .and_then(|schema| schema.get("groups"))
        .and_then(Value::as_array)
        .ok_or_else(|| {
            err(format!(
                "target-group reference `{raw}` lacks declared `target_schema.groups`"
            ))
        })?;

    let mut offset = 0usize;
    let mut matched_slot = None;
    for group_val in groups {
        let group = group_val.as_object().ok_or_else(|| {
            err("target_schema.groups entry must be an object for target-group resolution")
        })?;
        let id = group
            .get("id")
            .and_then(Value::as_str)
            .filter(|s| !s.is_empty())
            .ok_or_else(|| {
                err("target_schema.groups entry is missing a non-empty string `id`")
            })?;
        if id == group_id {
            if matched_slot.is_some() {
                return Err(err(format!(
                    "target-group reference `{raw}` matches duplicate group id `{group_id}`"
                )));
            }
            let min = group
                .get("min")
                .and_then(as_u16)
                .ok_or_else(|| {
                    err(format!(
                        "target group `{group_id}` is missing integer `min` cardinality"
                    ))
                })?;
            let max = group
                .get("max")
                .and_then(as_u16)
                .ok_or_else(|| {
                    err(format!(
                        "target group `{group_id}` is missing integer `max` cardinality"
                    ))
                })?;
            if min != max || min == 0 {
                return Err(err(format!(
                    "target group `{group_id}` has non-fixed cardinality ({min}..={max}) and cannot map to a static flat slot"
                )));
            }
            let count = usize::from(max);
            if member_idx >= count {
                return Err(err(format!(
                    "target-group reference `{raw}` member index {member_idx} is out of range for group `{group_id}` (count {count})"
                )));
            }
            let slot = offset.checked_add(member_idx).ok_or_else(|| {
                err(format!(
                    "target-group reference `{raw}` flat slot overflows usize"
                ))
            })?;
            matched_slot = Some(slot);
        } else if matched_slot.is_none() {
            let min = group.get("min").and_then(as_u16).ok_or_else(|| {
                err(format!(
                    "preceding target group `{id}` is missing integer `min` cardinality"
                ))
            })?;
            let max = group.get("max").and_then(as_u16).ok_or_else(|| {
                err(format!(
                    "preceding target group `{id}` is missing integer `max` cardinality"
                ))
            })?;
            if min != max {
                return Err(err(format!(
                    "preceding target group `{id}` has variable cardinality ({min}..={max}); refusing to compact slot mapping for `{raw}`"
                )));
            }
            offset = offset.checked_add(usize::from(max)).ok_or_else(|| {
                err(format!(
                    "target-group offset before `{group_id}` overflows usize"
                ))
            })?;
        }
    }

    let slot = matched_slot.ok_or_else(|| {
        err(format!(
            "target group `{group_id}` in `{raw}` is absent from `target_schema.groups`"
        ))
    })?;
    if slot >= targets.len() {
        return Err(err(format!(
            "target-group reference `{raw}` resolves to slot {slot}, outside declared target slots (len {})",
            targets.len()
        )));
    }
    u8::try_from(slot).map_err(|_| {
        err(format!(
            "target-group reference `{raw}` resolves to slot {slot}, which exceeds u8"
        ))
    })
}

fn lower_damage_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if str_field(map, "source") != Some("$source") {
        return Err(err("damage instruction requires `$source` binding"));
    }

    // Declared attacker recipient damage (V1: version 1, V3+: versions 1..=3).
    if let Some(version_val) = map.get("declared_attacker_recipient_damage") {
        require_exact_keys(
            map,
            &[
                "op",
                "source",
                "target",
                "amount",
                "declared_attacker_recipient_damage",
            ],
        )?;
        let declared_version = as_u16(version_val)
            .ok_or_else(|| err("declared_attacker_recipient_damage must be an integer"))?;
        let allowed = if ctx.schema_version >= 3 {
            matches!(declared_version, 1..=3)
        } else {
            declared_version == 1
        };
        if !allowed
            || !targets.is_empty()
            || str_field(map, "target") != Some("$context.defender")
            || !ctx.has_capability("trigger.event.qualified_attack_singular")
        {
            return Err(err(
                "declared attacker recipient damage lacks its exact scope",
            ));
        }
        let amount = req_positive_u32(map, "amount")?;
        return Ok(Operation::DamageTo {
            amount,
            recipient: RecipientRef::DeclaredAttack,
        });
    }

    require_exact_keys(map, &["op", "source", "target", "amount"])?;
    let target_ref = req_str(map, "target")?;

    // Controller self-tap damage.
    if target_ref == "$controller" {
        if ctx.schema_version < 4 || !targets.is_empty() {
            return Err(err(
                "controller damage requires schema version 4+ and no targets",
            ));
        }
        let ability = require_ability(ctx)?;
        if ability.event != "permanent.tap"
            || ability.target_schema.is_some()
            || !has_all_caps(
                ctx,
                &[
                    "damage.amount.positive",
                    "damage.result.player_life",
                    "damage.source.stack_current_or_lki",
                ],
            )
        {
            return Err(err(
                "controller damage needs the exact committed self-tap subscription",
            ));
        }
        let amount = req_positive_u32(map, "amount")?;
        return Ok(Operation::DamageTo {
            amount,
            recipient: RecipientRef::Controller,
        });
    }

    // Context-player trigger damage (step.begin / spell.cast / card.drawn).
    if target_ref == "$context.player" {
        if ctx.schema_version < 6 || !targets.is_empty() {
            return Err(err(
                "context player damage requires schema version 6+ and no targets",
            ));
        }
        let ability = require_ability(ctx)?;
        if !matches!(
            ability.event.as_str(),
            "step.begin" | "spell.cast" | "card.drawn"
        ) || ability.active_zone != "battlefield"
        {
            return Err(err(
                "context player damage requires a battlefield step/spell/draw trigger",
            ));
        }
        let amount = req_positive_u32(map, "amount")?;
        return Ok(Operation::DamageTo {
            amount,
            recipient: RecipientRef::ContextPlayer,
        });
    }

    // Targeted damage ($target.0; V6+ also supports multi-slot $target.<slot>
    // and fixed-cardinality $target_group.<group_id>.<member>).
    let target_slot = if ctx.schema_version >= 6 {
        if let Some(slot) = parse_target_slot_ref(target_ref) {
            if usize::from(slot) < targets.len() {
                slot
            } else {
                return Err(err(
                    "targeted damage requires `$target.<slot>` within declared target slots",
                ));
            }
        } else if target_ref.starts_with("$target_group.") {
            resolve_target_group_slot_ref(ctx, target_ref, targets)?
        } else {
            return Err(err(
                "targeted damage requires `$target.<slot>` within declared target slots",
            ));
        }
    } else if target_ref == "$target.0" && targets.len() == 1 {
        0
    } else {
        return Err(err(
            "targeted damage requires `$target.0` and one target slot",
        ));
    };
    if !is_admitted_targeted_damage_source(ctx) {
        return Err(err(
            "targeted damage requires a spell or admitted source ability",
        ));
    }
    let amount_val = req_field(map, "amount")?;
    if let Some(amount) = as_positive_i32_as_u32(amount_val) {
        return Ok(Operation::Damage {
            amount,
            target: target_slot,
        });
    }
    if ctx.schema_version >= 3
        && is_spell_source(ctx)
        && amount_val
            .as_object()
            .and_then(|obj| str_field(obj, "origin"))
            == Some("paid_sacrifice_creature_stat")
    {
        require_single_sacrifice_cost(ctx)?;
        let amount =
            lower_amount_with_bindings(amount_val, Some(CostSlotId(0)), None, ctx.schema_version)?;
        return Ok(Operation::DamageAmount {
            amount,
            target: target_slot,
        });
    }
    if ctx.schema_version >= 6 && amount_val.is_object() {
        let amount = lower_amount_with_bindings(amount_val, None, None, ctx.schema_version)?;
        match &amount {
            AmountExpr::Captured(BoundAmountRef::AnnouncedX) => {
                if !is_spell_source(ctx) {
                    return Err(err(
                        "announced X targeted damage requires a resolving spell",
                    ));
                }
                require_announced_x(ctx)?;
            }
            AmountExpr::Captured(BoundAmountRef::CommittedCastManaValue) => {
                return Err(err(
                    "targeted damage does not admit committed cast mana value operand",
                ));
            }
            AmountExpr::Fixed(v) if *v <= 0 => {
                return Err(err("targeted damage amount must be positive"));
            }
            _ => {}
        }
        return Ok(Operation::DamageAmount {
            amount,
            target: target_slot,
        });
    }
    Err(err("targeted damage has an unsupported amount operand"))
}

pub(super) fn lower_damage_batch(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match lower_damage_batch_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => {
            scoped_damage::lower_damage_batch_w9(ctx, map, targets, derivatives)
                .map_err(|w9_err| {
                    if w9_err.message == existing_err.message {
                        existing_err
                    } else {
                        err(format!("{existing_err}; w9: {w9_err}"))
                    }
                })
        }
    }
}

fn lower_damage_batch_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 3 {
        return Err(err("scoped damage batch requires schema version 3+"));
    }
    let v6 = ctx.schema_version >= 6;
    require_resolving_source(ctx, v6, v6)?;
    if !targets.is_empty()
        || str_field(map, "source") != Some("$source")
        || !ctx.has_capability("damage.source.stack_current_or_lki")
    {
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
        "damage_fixed_set" => {
            require_exact_keys(map, &["op", "source", "amount", "groups"])?;
            let groups = req_array(map, "groups")?;
            match groups.as_slice() {
                [only] if is_all_players_group(only) => {
                    if !v6 {
                        return Err(err(
                            "damage_fixed_set all-players group requires schema version 6+",
                        ));
                    }
                    vec![RecipientRef::AllPlayers]
                }
                [only] => vec![lower_battlefield_group(only, false, ctx.schema_version)?],
                [first, second] if is_opponents_player_group(first) => vec![
                    RecipientRef::Opponents,
                    lower_battlefield_group(second, false, ctx.schema_version)?,
                ],
                [first, second] if is_all_players_group(first) => {
                    if !v6 {
                        return Err(err(
                            "damage_fixed_set all-players group requires schema version 6+",
                        ));
                    }
                    vec![
                        RecipientRef::AllPlayers,
                        lower_battlefield_group(second, false, ctx.schema_version)?,
                    ]
                }
                [first, second] if is_all_players_group(second) => {
                    if !v6 {
                        return Err(err(
                            "damage_fixed_set all-players group requires schema version 6+",
                        ));
                    }
                    vec![
                        lower_battlefield_group(first, false, ctx.schema_version)?,
                        RecipientRef::AllPlayers,
                    ]
                }
                _ => {
                    return Err(err(
                        "damage_fixed_set requires one permanent set, all players, or opponents/all players plus one permanent set",
                    ));
                }
            }
        }
        _ => return Err(err("unexpected damage batch opcode")),
    };
    let amount = lower_batch_amount(ctx, req_field(map, "amount")?, "amount")?;
    Ok(Operation::DamageBatch {
        batch: DamageBatch { amount, recipients },
    })
}

pub(super) fn lower_damage_fixed_set(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if map.contains_key("announced_allocation")
        || map.contains_key("multikicker_target_spell_version")
    {
        return lower_allocated_damage(ctx, map);
    }
    lower_damage_batch(ctx, map, targets, derivatives)
}

fn lower_allocated_damage(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
) -> LoweringResult<Operation> {
    match lower_allocated_damage_base(ctx, map) {
        Ok(op) => Ok(op),
        Err(existing_err) if map.contains_key("announced_allocation") => {
            crate::lowering::instructions::damage_life::allocated_damage_damage_combat::lower_allocated_damage_w7(ctx, map)
                .map_err(|w7_err| {
                    if w7_err.message == existing_err.message {
                        existing_err
                    } else {
                        err(format!("{existing_err}; w7: {w7_err}"))
                    }
                })
        }
        Err(existing_err) => Err(existing_err),
    }
}

fn lower_allocated_damage_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("allocated damage requires schema version 6+"));
    }
    let ability = require_ability(ctx)?;
    if !is_spell_source(ctx) || ability.effects.len() != 1 {
        return Err(err(
            "allocated damage needs its exact single resolving spell body",
        ));
    }
    if map.get("announced_allocation").and_then(Value::as_bool) == Some(true) {
        require_exact_keys(map, &["op", "source", "amount", "announced_allocation"])?;
        if str_field(map, "source") != Some("$source")
            || !ctx.has_capability("damage.batch.announced_allocation")
        {
            return Err(err("divided damage lacks its source or capability"));
        }
        let total = req_positive_u32(map, "amount")?;
        let schema = ability
            .target_schema
            .as_ref()
            .ok_or_else(|| err("divided damage requires a target schema"))?
            .as_object()
            .ok_or_else(|| err("divided damage target schema must be an object"))?;
        require_exact_keys(schema, &["damage_allocation", "groups"])?;
        let alloc = schema["damage_allocation"]
            .as_object()
            .ok_or_else(|| err("damage_allocation must be an object"))?;
        if as_u16(&alloc["schema_version"]) != Some(1)
            || as_positive_i32_as_u32(&alloc["total"]) != Some(total)
        {
            return Err(err("damage_allocation does not match declared fixed total"));
        }
        let groups = req_array(schema, "groups")?;
        if groups.len() != 1 {
            return Err(err("divided damage requires exactly one damageable group"));
        }
        let group = groups[0]
            .as_object()
            .ok_or_else(|| err("divided damage group must be an object"))?;
        let min = group.get("min").and_then(as_u16);
        let max = group.get("max").and_then(as_positive_i32_as_u32);
        if !is_damageable_group(group)
            || min != Some(1)
            || max.is_none_or(|m| m == 0 || m > total)
        {
            return Err(err("divided damage group bounds do not match fixed total"));
        }
        return Ok(Operation::AllocatedDamage {
            allocation: AllocatedDamage::Split {
                group: TargetGroupId(0),
                total,
            },
        });
    }

    // Multikicker each-target damage.
    require_exact_keys(map, &["op", "source", "multikicker_target_spell_version"])?;
    if str_field(map, "source") != Some("$source")
        || as_u16(&map["multikicker_target_spell_version"]) != Some(1)
        || !has_all_caps(
            ctx,
            &[
                "casting.multikicker.fixed_mana",
                "target.cardinality.multikicker_distinct",
            ],
        )
    {
        return Err(err(
            "multikicker damage lacks its authored X and distinct target cohort",
        ));
    }
    let schema = ability
        .target_schema
        .as_ref()
        .ok_or_else(|| err("multikicker damage requires a target schema"))?
        .as_object()
        .ok_or_else(|| err("multikicker damage target schema must be an object"))?;
    let cost = schema
        .get("multikicker_target_cost")
        .and_then(Value::as_object)
        .ok_or_else(|| err("multikicker damage requires multikicker_target_cost"))?;
    require_exact_keys(cost, &["instance_id", "requirements", "schema_version"])?;
    let instance_id = req_str(cost, "instance_id")?;
    if instance_id.is_empty() || as_u16(&cost["schema_version"]) != Some(1) {
        return Err(err(
            "multikicker target cost has invalid identity or version",
        ));
    }
    let reqs = cost["requirements"]
        .as_object()
        .ok_or_else(|| err("multikicker requirements must be an object"))?;
    let price = parse_mana_cost_map(reqs)?;
    if price.generic != 1 || price.colored != [0; 6] {
        return Err(err("multikicker target cost must be {GENERIC: 1}"));
    }
    if !ctx
        .record
        .mana_cost
        .as_deref()
        .is_some_and(|m| m.starts_with("{X}"))
    {
        return Err(err("multikicker damage requires an {X} printed mana cost"));
    }
    let slot = crate::lowering::costs::multikicker::resolve_multikicker_addon_slot(
        ctx,
        ability,
        instance_id,
    )?;
    Ok(Operation::AllocatedDamage {
        allocation: AllocatedDamage::MultiKickerEach {
            group: TargetGroupId(0),
            kicker_slot: CostSlotId(slot),
            amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
        },
    })
}

fn subtype_only_selection_v6(predicate: &ObjectPredicate) -> bool {
    predicate.types_all.is_empty()
        && predicate.types_any.is_empty()
        && !predicate.types_none.contains(&CardType::Creature)
        && ((!predicate.subtypes_all.is_empty() || !predicate.subtypes_any.is_empty())
            || (!predicate.any_of.is_empty()
                && predicate.any_of.iter().all(subtype_only_selection_v6)))
}

fn is_v6_battlefield_creature_or_subtype(predicate: &ObjectPredicate) -> bool {
    predicate.zones.as_slice() == [Zone::Battlefield]
        && (predicate.types_all.contains(&CardType::Creature)
            || predicate.types_any.as_slice() == [CardType::Creature]
            || subtype_only_selection_v6(predicate))
}

fn is_v6_creature_target_req(req: &TargetRequirement) -> bool {
    matches!(req, TargetRequirement::Creature)
        || matches!(
            req,
            TargetRequirement::Object { predicate }
                if is_v6_battlefield_creature_or_subtype(predicate)
        )
}

fn is_v6_damageable_target_req(req: &TargetRequirement) -> bool {
    is_v6_creature_target_req(req)
        || matches!(
            req,
            TargetRequirement::Planeswalker
                | TargetRequirement::Battle
                | TargetRequirement::CreatureOrPlaneswalker
                | TargetRequirement::AnyTarget
                | TargetRequirement::Player
                | TargetRequirement::OpponentPlayer
                | TargetRequirement::PlayerOrPlaneswalker
                | TargetRequirement::OpponentPlayerOrPlaneswalker
        )
        || matches!(
            req,
            TargetRequirement::Object { predicate }
                if predicate.zones.as_slice() == [Zone::Battlefield]
                    && !predicate.types_any.is_empty()
                    && predicate.types_any.iter().all(|t| matches!(
                        t,
                        CardType::Creature | CardType::Planeswalker | CardType::Battle
                    ))
        )
}

pub(super) fn lower_creature_power_damage(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 4 {
        return Err(err(
            "creature_power_damage requires a V4+ resolving spell with two target roles",
        ));
    }
    if ctx.schema_version >= 6 {
        require_resolving_source(ctx, true, true)?;
    } else if !is_spell_source(ctx) {
        return Err(err(
            "creature_power_damage requires a V4+ resolving spell with two target roles",
        ));
    }
    let kind = req_str(map, "kind")?;
    if targets.len() == 1 {
        if ctx.schema_version >= 6
            && str_field(map, "source") == Some("$source")
            && str_field(map, "target") == Some("$target.0")
        {
            return creature_power::lower_creature_power_damage_solo(
                ctx,
                map,
                targets,
                _derivatives,
            );
        }
        if ctx.schema_version >= 6 && kind == "bite" {
            require_exact_keys(
                map,
                &[
                    "op",
                    "kind",
                    "source",
                    "source_lki",
                    "target",
                    "target_must_be_creature",
                ],
            )?;
            if str_field(map, "source") == Some("$target.0")
                && map["source_lki"].is_null()
                && str_field(map, "target") == Some("$target.0")
                && map["target_must_be_creature"].as_bool() == Some(true)
                && is_v6_creature_target_req(&targets[0])
            {
                return Ok(Operation::CreaturePowerDamage {
                    source: 0,
                    recipient: 0,
                    mode: CreatureDamageMode::OneSided,
                });
            }
            return Err(err("bite creature_power_damage has invalid operands"));
        }
        return Err(err(
            "creature_power_damage requires a V4+ resolving spell with two target roles",
        ));
    }
    if targets.len() != 2 {
        return Err(err(
            "creature_power_damage requires a V4+ resolving spell with two target roles",
        ));
    }
    let mode = match kind {
        "bite" => {
            require_exact_keys(
                map,
                &[
                    "op",
                    "kind",
                    "source",
                    "source_lki",
                    "target",
                    "target_must_be_creature",
                ],
            )?;
            let source_ok = ctx.schema_version < 6 || is_v6_creature_target_req(&targets[0]);
            let target_flag_ok = match map["target_must_be_creature"].as_bool() {
                Some(false) => ctx.schema_version < 6 || is_v6_damageable_target_req(&targets[1]),
                Some(true) => {
                    if ctx.schema_version >= 6 {
                        is_v6_creature_target_req(&targets[1])
                    } else {
                        is_creature_target_list(std::slice::from_ref(&targets[1]))
                    }
                }
                None => false,
            };
            if !source_ok
                || str_field(map, "source") != Some("$target.0")
                || !map["source_lki"].is_null()
                || str_field(map, "target") != Some("$target.1")
                || !target_flag_ok
            {
                return Err(err("bite creature_power_damage has invalid operands"));
            }
            CreatureDamageMode::OneSided
        }
        "fight" => {
            require_exact_keys(
                map,
                &[
                    "op",
                    "kind",
                    "source",
                    "source_lki",
                    "target",
                    "target_must_be_creature",
                ],
            )?;
            let roles_ok = ctx.schema_version < 6
                || (is_v6_creature_target_req(&targets[0])
                    && is_v6_creature_target_req(&targets[1]));
            if !roles_ok
                || str_field(map, "source") != Some("$target.0")
                || !map["source_lki"].is_null()
                || str_field(map, "target") != Some("$target.1")
                || map["target_must_be_creature"].as_bool() != Some(true)
                || !has_all_caps(
                    ctx,
                    &[
                        "damage.creature_power.fixed_interaction",
                        "target.revalidate_resolution",
                    ],
                )
            {
                return Err(err(
                    "fight creature_power_damage lacks exact roles or capabilities",
                ));
            }
            CreatureDamageMode::Fight
        }
        "target_creature_power_trample_excess" => {
            let trample_roles_ok = ctx.schema_version < 6
                || matches!(
                    (&targets[0], &targets[1]),
                    (
                        TargetRequirement::Object { predicate: from },
                        TargetRequirement::Object { predicate: to },
                    ) if is_v6_battlefield_creature_or_subtype(from)
                        && from.controller == ControllerRelation::ContextController
                        && to.zones.as_slice() == [Zone::Battlefield]
                        && to.controller == ControllerRelation::Opponent
                        && is_v6_battlefield_creature_or_subtype(to)
                );
            if !trample_roles_ok
                || str_field(map, "source") != Some("$target.0")
                || str_field(map, "target") != Some("$target.1")
                || !has_all_caps(
                    ctx,
                    &[
                        "damage.creature_power.fixed_interaction",
                        "target.revalidate_resolution",
                    ],
                )
            {
                return Err(err(
                    "trample-excess damage lacks exact roles or capabilities",
                ));
            }
            CreatureDamageMode::TrampleExcess
        }
        other => {
            return Err(err(format!(
                "unsupported creature_power_damage kind `{other}`"
            )));
        }
    };
    Ok(Operation::CreaturePowerDamage {
        source: 0,
        recipient: 1,
        mode,
    })
}

pub(super) fn lower_life(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if str_field(map, "player") == Some("$target.0") {
        return lower_life_base(ctx, map, targets, derivatives);
    }
    match lower_life_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => {
            life_changes::lower_life_w9(ctx, map, targets, derivatives)
                .or_else(|_| crate::lowering::instructions::damage_life::life_changes_life::lower_life_op_w8(ctx, map, targets, derivatives))
                .or_else(|_| {
                    match crate::lowering::instructions::damage_life::life_changes_mill_draw_life::lower_life_gain_w8(
                        ctx.schema_version,
                        map,
                        targets,
                    ) {
                        Ok(crate::lowering::instructions::library_hand::mill_mill_draw_life::MillDrawLifeOutcome::Lowered(op)) => {
                            Ok(op)
                        }
                        _ => Err(err("w8 life gain fallback did not lower")),
                    }
                })
                .map_err(|_| existing_err)
        }
    }
}

fn is_valid_library_position(val: &Value) -> bool {
    match val {
        Value::String(s) => matches!(s.as_str(), "top" | "bottom"),
        Value::Number(n) => n.as_u64().is_some_and(|p| p >= 1),
        _ => false,
    }
}

fn is_target_controller_preceding_departure_v6(
    ctx: &LoweringContext<'_>,
    effect: &Value,
) -> bool {
    let Some(e0) = effect.as_object() else {
        return false;
    };
    if str_field(e0, "card") != Some("$target.0") {
        return false;
    }
    match str_field(e0, "op") {
        Some("exile_permanent") => {
            exact_keys(e0, &["op", "card"]) && ctx.has_capability("permanent.exile.effect")
        }
        Some("destroy") => {
            exact_keys(e0, &["op", "card"]) && ctx.has_capability("permanent.destroy.effect")
        }
        Some("move") => {
            exact_keys(e0, &["op", "card", "destination", "position"])
                && str_field(e0, "destination") == Some("library")
                && e0.get("position").is_some_and(is_valid_library_position)
                && ctx.has_capability("zone.single_owner_move.fixed_destination")
        }
        _ => false,
    }
}

fn lower_target_controller_stat_delta(
    ctx: &LoweringContext<'_>,
    delta: &Map<String, Value>,
) -> Option<EffectiveStat> {
    if !ctx.has_capability("quantity_expression.scalar_effect_amount")
        || str_field(delta, "kind") != Some("scalar_effect_amount")
        || str_field(delta, "origin") != Some("target_characteristic")
        || delta.get("coefficient").and_then(as_u16) != Some(1)
        || delta.get("schema_version").and_then(as_u16) != Some(1)
    {
        return None;
    }
    for key in delta.keys() {
        match key.as_str() {
            "kind" | "origin" | "characteristic" | "coefficient" | "schema_version" => {}
            "binding_id" | "history_fact" => {
                if !delta[key].is_null() {
                    return None;
                }
            }
            _ => return None,
        }
    }
    match str_field(delta, "characteristic") {
        Some("power") => Some(EffectiveStat::Power),
        Some("toughness") => Some(EffectiveStat::Toughness),
        _ => None,
    }
}

fn lower_life_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    // Retained target-owner fixed life gain following destroy on $target.0 (V6+, e.g., Misfortune's Gain / Path of Peace).
    if let Some(player_obj) = map.get("player").and_then(Value::as_object)
        && ctx.schema_version >= 6
        && is_spell_source(ctx)
        && is_creature_target_list(targets)
        && ctx.current_instruction_index == Some(1)
        && is_target_info_ref(player_obj, "target_owner_information")
        && has_all_caps(
            ctx,
            &[
                "permanent.destroy.effect",
                "life.change.effect",
                "resolution.target_owner_information",
                "target.revalidate_resolution",
            ],
        )
        && require_ability(ctx).is_ok_and(|ab| {
            ab.effects.len() == 2
                && ab.effects[0].as_object().is_some_and(|e0| {
                    e0.len() == 2
                        && str_field(e0, "op") == Some("destroy")
                        && str_field(e0, "card") == Some("$target.0")
                })
        })
        && let Some(delta) = map.get("delta").and_then(Value::as_u64)
        && let Ok(amount) = i32::try_from(delta)
        && amount > 0
        && map.len() == 3
    {
        return Ok(Operation::GainLifeAmount {
            amount: AmountExpr::Fixed(amount),
            recipient: RecipientRef::TargetOwner { slot: 0 },
        });
    }
    // Retained target-controller life gain following exile/destroy/library-move on $target.0 (V6+).
    if let Some(player_obj) = map.get("player").and_then(Value::as_object)
        && ctx.schema_version >= 6
        && (is_spell_source(ctx)
            || ctx
                .current_ability
                .is_some_and(|ab| ab.event == "activate" && ab.active_zone == "battlefield"))
        && is_permanent_target_list(targets)
        && ctx.current_instruction_index == Some(1)
        && map.len() == 3
        && is_target_info_ref(player_obj, "target_controller_information")
        && has_all_caps(
            ctx,
            &[
                "life.change.effect",
                "resolution.target_controller_information",
                "target.revalidate_resolution",
            ],
        )
        && require_ability(ctx).is_ok_and(|ab| {
            ab.effects.len() == 2
                && is_target_controller_preceding_departure_v6(ctx, &ab.effects[0])
        })
        && let Some(amount) = map.get("delta").and_then(|delta| {
            if let Some(delta_num) = delta.as_u64() {
                i32::try_from(delta_num)
                    .ok()
                    .filter(|&n| n > 0)
                    .map(AmountExpr::Fixed)
            } else if let Some(delta_obj) = delta.as_object() {
                lower_target_controller_stat_delta(ctx, delta_obj).map(|characteristic| {
                    AmountExpr::Captured(BoundAmountRef::PriorZoneTargetStat {
                        slot: 0,
                        characteristic,
                    })
                })
            } else {
                None
            }
        })
    {
        return Ok(Operation::GainLifeAmount {
            amount,
            recipient: RecipientRef::TargetController { slot: 0 },
        });
    }
    // Retained target-controller life gain following exile (V4+).
    if let Some(player_obj) = map.get("player").and_then(Value::as_object) {
        if ctx.schema_version < 4
            || !is_spell_source(ctx)
            || !is_creature_target_list(targets)
            || ctx.current_instruction_index != Some(1)
            || !is_target_info_ref(player_obj, "target_controller_information")
            || !has_all_caps(
                ctx,
                &[
                    "permanent.exile.effect",
                    "life.change.effect",
                    "resolution.target_controller_information",
                    "quantity_expression.scalar_effect_amount",
                    "target.revalidate_resolution",
                ],
            )
        {
            return Err(err(
                "target-controller life needs the exact preceding exile and power",
            ));
        }
        let ability = require_ability(ctx)?;
        if ability.effects.len() != 2 || !is_exile_permanent_target0(&ability.effects[0]) {
            return Err(err(
                "target-controller life requires preceding exile_permanent on $target.0",
            ));
        }
        let delta = map
            .get("delta")
            .and_then(Value::as_object)
            .ok_or_else(|| err("target-controller life delta must be an object"))?;
        if str_field(delta, "kind") != Some("scalar_effect_amount")
            || str_field(delta, "origin") != Some("target_characteristic")
            || str_field(delta, "characteristic") != Some("power")
            || as_u16(&delta["coefficient"]) != Some(1)
            || as_u16(&delta["schema_version"]) != Some(1)
        {
            return Err(err(
                "target-controller life requires scalar target power characteristic",
            ));
        }
        return Ok(Operation::GainLifeAmount {
            amount: AmountExpr::Captured(BoundAmountRef::PriorZoneTargetStat {
                slot: 0,
                characteristic: EffectiveStat::Power,
            }),
            recipient: RecipientRef::TargetController { slot: 0 },
        });
    }

    require_exact_keys(map, &["op", "player", "delta"])?;
    if str_field(map, "player") == Some("$target.0") {
        if ctx.schema_version < 6 {
            return Err(err(
                "targeted life gain (`player: \"$target.0\"`) requires schema version 6+",
            ));
        }
        if !matches!(
            targets,
            [TargetRequirement::Player] | [TargetRequirement::OpponentPlayer]
        ) {
            return Err(err(
                "targeted life gain (`player: \"$target.0\"`) requires one announced player or opponent target",
            ));
        }
        return life_changes::lower_life_w9(ctx, map, targets, _derivatives);
    }
    let bounded = if ctx.schema_version == 1 {
        targets.is_empty()
    } else {
        targets.len() <= 1
    };
    if str_field(map, "player") != Some("$controller") || !bounded {
        return Err(err(
            "life gain requires `$controller` and bounded target scope",
        ));
    }
    let delta = req_field(map, "delta")?;
    if delta.is_object() {
        if ctx.schema_version < 6 {
            return Err(err("dynamic life gain requires schema version 6+"));
        }
        let amount = lower_unbound_positive_amount(ctx, delta, "life gain")?;
        return Ok(Operation::GainLifeAmount {
            amount,
            recipient: RecipientRef::Controller,
        });
    }
    let amount = req_positive_u32(map, "delta")?;
    Ok(Operation::GainLife { amount })
}

pub(super) fn lower_lose_life(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match lower_lose_life_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => {
            life_changes::lower_lose_life_w9(ctx, map, targets, derivatives)
                .or_else(|_| {
                    crate::lowering::instructions::damage_life::life_changes_life::lower_lose_life_w7(ctx, map, targets, derivatives)
                })
                .map_err(|_| existing_err)
        }
    }
}

fn lower_lose_life_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("lose_life requires schema version 6+"));
    }
    let ability = require_ability(ctx)?;

    // Each-opponent scope.
    if map.contains_key("scope") {
        require_exact_keys(map, &["op", "scope", "amount"])?;
        if str_field(map, "scope") != Some("each_opponent") || !targets.is_empty() {
            return Err(err(
                "each-opponent lose_life cannot bind additional targets",
            ));
        }
        require_resolving_source(ctx, true, true)?;
        let amount = lower_batch_amount(ctx, req_field(map, "amount")?, "amount")?;
        return Ok(Operation::LifeBatch {
            batch: LifeBatch {
                amount,
                losers: RecipientRef::Opponents,
                gain: CompanionGain::None,
            },
        });
    }

    require_exact_keys(map, &["op", "player", "amount"])?;
    let amount = lower_life_amount(ctx, req_field(map, "amount")?)?;
    let losers = match req_str(map, "player")? {
        "$controller" => {
            if targets.len() > 1 {
                return Err(err(
                    "controller lose_life supports at most one parent target slot",
                ));
            }
            RecipientRef::Controller
        }
        "$target.0" => {
            if !matches!(
                targets,
                [TargetRequirement::Player] | [TargetRequirement::OpponentPlayer]
            ) {
                return Err(err(
                    "targeted lose_life requires one announced player target",
                ));
            }
            RecipientRef::AnnouncedTarget { slot: 0 }
        }
        "$context.player" => {
            if !targets.is_empty() {
                return Err(err("context player lose_life requires no targets"));
            }
            if !matches!(
                ability.event.as_str(),
                "step.begin" | "spell.cast" | "card.drawn"
            ) || ability.active_zone != "battlefield"
            {
                return Err(err(
                    "context player lose_life requires a battlefield step/spell/draw trigger",
                ));
            }
            RecipientRef::ContextPlayer
        }
        "$context.target" => {
            if !targets.is_empty() {
                return Err(err("context target lose_life requires no targets"));
            }
            if !matches!(ability.event.as_str(), "damage.dealt" | "damage.dealt.self")
                || ability.active_zone != "battlefield"
            {
                return Err(err(
                    "context target lose_life requires a battlefield damage trigger",
                ));
            }
            RecipientRef::ContextPlayer
        }
        "$context.defending_player" => {
            if !targets.is_empty() {
                return Err(err("defending-player lose_life requires no targets"));
            }
            if !matches!(
                ability.event.as_str(),
                "creature.attacks"
                    | "trigger.attack"
                    | "self.attacks"
                    | "creature.becomes_blocked"
            ) || ability.active_zone != "battlefield"
            {
                return Err(err(
                    "defending-player lose_life requires a battlefield attack or becomes-blocked trigger",
                ));
            }
            RecipientRef::DeclaredAttack
        }
        other => {
            return Err(err(format!(
                "lose_life requires `$controller`, `$target.0`, `$context.player`, `$context.target`, or `$context.defending_player`, got `{other}`"
            )));
        }
    };
    Ok(Operation::LifeBatch {
        batch: LifeBatch {
            amount,
            losers,
            gain: CompanionGain::None,
        },
    })
}

pub(super) fn lower_life_batch(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match lower_life_batch_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) if str_field(map, "op") == Some("drain_each_opponent") => {
            life_changes::lower_drain_each_opponent_w9(
                ctx,
                map,
                targets,
                derivatives,
            )
            .or_else(|_| crate::lowering::instructions::damage_life::life_changes_life::lower_life_batch_w7(ctx, map, targets, derivatives))
            .map_err(|_| existing_err)
        }
        Err(existing_err) => {
            crate::lowering::instructions::damage_life::life_changes_life::lower_life_batch_w7(ctx, map, targets, derivatives)
                .map_err(|_| existing_err)
        }
    }
}

fn lower_life_batch_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 3 {
        return Err(err("opponents life batch requires schema version 3+"));
    }
    require_resolving_source(ctx, ctx.schema_version >= 6, ctx.schema_version >= 6)?;
    if !targets.is_empty() {
        return Err(err("opponents life batch cannot bind additional targets"));
    }
    let op = req_str(map, "op")?;
    let gain = match op {
        "life_loss_then_gain_actual" => {
            require_exact_keys(map, &["op", "player", "amount", "schema_version"])?;
            if str_field(map, "player") != Some("$controller")
                || as_u16(&map["schema_version"]) != Some(1)
            {
                return Err(err(
                    "actual-loss gain requires checked controller and version 1",
                ));
            }
            CompanionGain::CommittedLoss {
                recipient: RecipientRef::Controller,
            }
        }
        "lose_life_each_opponent" => {
            require_exact_keys(map, &["op", "amount"])?;
            CompanionGain::None
        }
        "drain_each_opponent" => {
            require_exact_keys(map, &["op", "amount"])?;
            let fixed = req_positive_u32(map, "amount")? as i32;
            CompanionGain::Simultaneous {
                amount: AmountExpr::Fixed(fixed),
                recipient: RecipientRef::Controller,
            }
        }
        _ => return Err(err("unexpected life batch opcode")),
    };
    let amount = lower_batch_amount(ctx, req_field(map, "amount")?, "amount")?;
    Ok(Operation::LifeBatch {
        batch: LifeBatch {
            amount,
            losers: RecipientRef::Opponents,
            gain,
        },
    })
}

pub(super) fn lower_drain_opponent(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match lower_drain_opponent_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => {
            if !map.get("amount").is_some_and(Value::is_object) {
                return Err(existing_err);
            }
            require_resolving_source(ctx, true, true)?;
            life_changes::lower_drain_opponent_w9(ctx, map, targets, derivatives)
                .map_err(|_| existing_err)
        }
    }
}

fn lower_drain_opponent_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("drain_opponent requires schema version 6+"));
    }
    require_resolving_source(ctx, true, true)?;
    require_exact_keys(map, &["op", "target", "amount"])?;
    if str_field(map, "target") != Some("$target.0") {
        return Err(err("drain_opponent requires `target: \"$target.0\"`"));
    }
    if !matches!(
        targets,
        [TargetRequirement::Player] | [TargetRequirement::OpponentPlayer]
    ) {
        return Err(err(
            "drain_opponent requires one announced player or opponent target",
        ));
    }
    let fixed = req_positive_u32(map, "amount")? as i32;
    Ok(Operation::LifeBatch {
        batch: LifeBatch {
            amount: AmountExpr::Fixed(fixed),
            losers: RecipientRef::AnnouncedTarget { slot: 0 },
            gain: CompanionGain::Simultaneous {
                amount: AmountExpr::Fixed(fixed),
                recipient: RecipientRef::Controller,
            },
        },
    })
}

pub(super) fn lower_draw(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match lower_draw_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => {
            super::library_hand::draw::lower_draw_w9(ctx, map, targets, derivatives)
                .map_err(|_| existing_err)
        }
    }
}

fn lower_draw_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let has_private = map.contains_key("private");
    if has_private {
        require_exact_keys(map, &["op", "player", "count", "private"])?;
        if map["private"].as_bool() != Some(true) {
            return Err(err("draw instruction requires `private: true`"));
        }
    } else if ctx.schema_version >= 6 {
        require_exact_keys(map, &["op", "player", "count"])?;
    } else {
        return Err(err("draw instruction requires `private: true`"));
    }

    // Target-controller draw following nonland permanent exile (V5+).
    if let Some(player_obj) = map.get("player").and_then(Value::as_object) {
        if ctx.schema_version < 5
            || !is_spell_source(ctx)
            || !is_target_info_ref(player_obj, "target_controller_information")
            || req_positive_u32(map, "count")? != 1
            || targets.len() != 1
            || ctx.current_instruction_index != Some(1)
            || !has_all_caps(
                ctx,
                &[
                    "permanent.exile.effect",
                    "resolution.target_controller_information",
                    "target.revalidate_resolution",
                    "zone.draw.library_to_hand",
                ],
            )
        {
            return Err(err(
                "target-controller draw lacks its exact preceding nonland exile",
            ));
        }
        let ability = require_ability(ctx)?;
        if ability.effects.len() != 2 || !is_exile_permanent_target0(&ability.effects[0]) {
            return Err(err(
                "target-controller draw requires preceding exile_permanent on $target.0",
            ));
        }
        return Ok(Operation::DrawFor {
            amount: 1,
            recipient: RecipientRef::TargetController { slot: 0 },
        });
    }

    // Targeted draw ($target.<slot>) on V6+ resolving abilities (supports multi-slot composed spells).
    if ctx.schema_version >= 6
        && let Some(player_str) = str_field(map, "player")
        && let Some(slot) = parse_target_slot_ref(player_str)
    {
        require_resolving_source(ctx, true, true)?;
        let target_req = targets.get(usize::from(slot)).ok_or_else(|| {
            err("targeted draw requires `$target.<slot>` within declared target slots")
        })?;
        if !matches!(
            target_req,
            TargetRequirement::Player | TargetRequirement::OpponentPlayer
        ) {
            return Err(err(
                "targeted draw requires a player or opponent target slot",
            ));
        }
        let count = req_field(map, "count")?;
        if count.is_object() {
            return Err(err(
                "dynamic targeted draw requires Operation::DrawForAmount",
            ));
        }
        let amount = req_positive_u32(map, "count")?;
        return Ok(Operation::DrawFor {
            amount,
            recipient: RecipientRef::AnnouncedTarget { slot },
        });
    }

    // Context-player draw ($context.player) on V6+ resolving abilities.
    if ctx.schema_version >= 6 && str_field(map, "player") == Some("$context.player") {
        if !targets.is_empty() {
            return Err(err("context player draw requires no targets"));
        }
        let amount = req_positive_u32(map, "count")?;
        return Ok(Operation::DrawFor {
            amount,
            recipient: RecipientRef::ContextPlayer,
        });
    }

    let bounded = if ctx.schema_version == 1 {
        targets.is_empty()
    } else if ctx.schema_version >= 6 {
        true
    } else {
        targets.len() <= 1
    };
    if str_field(map, "player") != Some("$controller") || !bounded {
        return Err(err("draw requires `$controller` and bounded target scope"));
    }
    let count = req_field(map, "count")?;
    if count.is_object() {
        if ctx.schema_version < 6 {
            return Err(err("dynamic draw count requires schema version 6+"));
        }
        let amount = lower_unbound_positive_amount(ctx, count, "draw")?;
        return Ok(Operation::DrawAmount { amount });
    }
    let amount = req_positive_u32(map, "count")?;
    Ok(Operation::Draw { amount })
}

pub(super) fn lower_draw_each_player(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    match lower_draw_each_player_base(ctx, map, targets, derivatives) {
        Ok(op) => Ok(op),
        Err(existing_err) => {
            super::library_hand::draw::lower_draw_each_player_w9(ctx, map, targets, derivatives)
                .map_err(|_| existing_err)
        }
    }
}

fn lower_draw_each_player_base(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("draw_each_player requires schema version 6+"));
    }
    let _ = require_ability(ctx)?;
    let raw_count = req_field(map, "count")?;
    if raw_count.is_object() {
        if !exact_keys(map, &["op", "count"]) || !targets.is_empty() {
            return Err(err(
                "dynamic draw_each_player requires untargeted all-player scope",
            ));
        }
        let amount = lower_unbound_positive_amount(ctx, raw_count, "draw_each_player")?;
        return Ok(Operation::DrawEachPlayerAmount { amount });
    }
    let count = req_positive_u32(map, "count")?;

    // All-player symmetrical draw.
    if map.len() == 2 && targets.is_empty() {
        return Ok(Operation::DrawEachPlayer { amount: count });
    }

    // Two-player draw (controller + announced opponent player, e.g. Loran ab3).
    if exact_keys(map, &["op", "players", "count"])
        && targets == [TargetRequirement::OpponentPlayer]
    {
        let players = req_array(map, "players")?;
        if players.len() == 2
            && players[0].as_str() == Some("$controller")
            && players[1].as_str() == Some("$target.0")
        {
            return Ok(Operation::Sequence {
                body: vec![
                    Operation::Draw { amount: count },
                    Operation::DrawFor {
                        amount: count,
                        recipient: RecipientRef::AnnouncedTarget { slot: 0 },
                    },
                ],
            });
        }
    }
    Err(err(
        "draw_each_player uses an unrepresented player scope or target binding",
    ))
}

pub(super) fn lower_choose_damage_source(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let spec = parse_choose_damage_source_v6(ctx.schema_version, map)?;
    let source_predicate = match spec.source_predicate {
        DamageSourcePredicateSpec::EntryDesignation(entry) => {
            ChooseDamageSourcePredicate::SourceEntryDesignation {
                designation: entry.designation,
            }
        }
        DamageSourcePredicateSpec::FilterObject(filter) => ChooseDamageSourcePredicate::Object {
            predicate: lower_damage_source_filter_predicate(filter)?,
        },
    };
    let outcome = match spec.outcome {
        ChooseDamageSourceOutcomeSpec::Shield(shield) => {
            if shield.subject_binding_version.is_some() {
                return Err(err(
                    "choose_damage_source shield with `subject_binding_version` is not supported",
                ));
            }
            if shield.aftermath.is_some() {
                return Err(err(
                    "choose_damage_source shield with `aftermath` is not supported",
                ));
            }
            if shield.triggered_ability.is_some() {
                return Err(err(
                    "choose_damage_source shield with `triggered_ability` is not supported",
                ));
            }
            let subject_str = shield.subject.as_str().ok_or_else(|| {
                err("choose_damage_source shield `subject` must be a string binding")
            })?;
            let subject = parse_choose_damage_source_recipient(subject_str, targets, "subject")?;
            let mode = match shield.mode {
                DamageShieldModeSpec::All => DamagePreventionMode::All,
                DamageShieldModeSpec::NextInstance => DamagePreventionMode::NextInstance,
                DamageShieldModeSpec::Amount(amount) => {
                    if subject == DamagePreventionSubject::Any {
                        return Err(err(
                            "finite choose_damage_source prevention shield requires a single recipient",
                        ));
                    }
                    let amount = i32::try_from(amount).map_err(|_| {
                        err("choose_damage_source shield amount exceeds i32::MAX")
                    })?;
                    DamagePreventionMode::Amount {
                        amount: AmountExpr::Fixed(amount),
                    }
                }
            };
            let duration = parse_choose_damage_source_duration(&shield.duration)?;
            ChooseDamageSourceOutcome::Shield {
                subject,
                mode,
                duration: Some(duration),
            }
        }
        ChooseDamageSourceOutcomeSpec::Redirection(redir) => {
            let subject =
                parse_choose_damage_source_recipient(&redir.subject, targets, "subject")?;
            let destination = parse_choose_damage_source_recipient(
                &redir.destination,
                targets,
                "destination",
            )?;
            if destination == DamagePreventionSubject::Any {
                return Err(err(
                    "choose_damage_source redirection destination must be a single recipient",
                ));
            }
            let duration = parse_choose_damage_source_duration(&redir.duration)?;
            ChooseDamageSourceOutcome::Redirection {
                subject,
                destination,
                duration: Some(duration),
                chosen_source_redirection_version: Some(redir.chosen_source_redirection_version),
            }
        }
    };
    let op = Operation::ChooseDamageSource {
        prompt: spec.prompt,
        source_predicate,
        outcome,
    };
    op.validate().map_err(|e| err(e.to_string()))?;
    Ok(op)
}

fn lower_damage_source_filter_predicate(
    filter: DamageSourceFilterPredicateSpec,
) -> LoweringResult<ObjectPredicate> {
    let zones = filter
        .zones
        .iter()
        .map(|z| parse_zone(z))
        .collect::<LoweringResult<Vec<_>>>()?;
    let controller = match filter.controller.as_deref() {
        None => ControllerRelation::Any,
        Some(raw) => match raw.trim().to_ascii_lowercase().as_str() {
            "$controller" | "$source.controller" | "you" => ControllerRelation::ContextController,
            "$opponent" | "$opponents" | "opponent" | "opponents" => ControllerRelation::Opponent,
            _ => {
                return Err(err(format!(
                    "unsupported choose_damage_source source_predicate.controller `{raw}`"
                )));
            }
        },
    };
    let owner = match filter.owner.as_deref() {
        None => None,
        Some(raw) => Some(parse_seat_relation(raw, "source_predicate.owner")?),
    };
    let exclude_source = match filter.exclude_ref.as_deref() {
        None => false,
        Some("$source") => true,
        Some(other) => {
            return Err(err(format!(
                "unsupported choose_damage_source source_predicate.exclude_ref `{other}`"
            )));
        }
    };
    let types_all = filter
        .types_all
        .iter()
        .map(|t| parse_card_type(t))
        .collect::<LoweringResult<Vec<_>>>()?;
    let types_any = filter
        .types_any
        .iter()
        .map(|t| parse_card_type(t))
        .collect::<LoweringResult<Vec<_>>>()?;
    let types_none = filter
        .excluded_types
        .iter()
        .map(|t| parse_card_type(t))
        .collect::<LoweringResult<Vec<_>>>()?;
    let colors_all = filter
        .colors_all
        .iter()
        .map(|c| parse_color(c))
        .collect::<LoweringResult<Vec<_>>>()?;
    let colors_any = filter
        .colors_any
        .iter()
        .map(|c| parse_color(c))
        .collect::<LoweringResult<Vec<_>>>()?;
    let keywords_all = filter
        .keywords_all
        .iter()
        .map(|k| parse_keyword(k))
        .collect::<LoweringResult<Vec<_>>>()?;
    let subtypes_all = filter
        .subtypes_all
        .into_iter()
        .map(|s| s.trim().to_ascii_lowercase())
        .collect::<Vec<_>>();
    let supertypes_all = filter
        .supertypes_all
        .into_iter()
        .map(|s| s.trim().to_ascii_lowercase())
        .collect::<Vec<_>>();
    let predicate = ObjectPredicate {
        zones,
        controller,
        owner,
        types_all,
        types_any,
        types_none,
        token: filter.token,
        tapped: filter.tapped,
        include_phased_out: filter.include_phased_out,
        known_to_actor: Some(filter.known_to_actor),
        subtypes_all,
        supertypes_all,
        colors_all,
        colors_any,
        keywords_all,
        exclude_source,
        ..ObjectPredicate::default()
    };
    predicate.validate().map_err(|e| err(e.to_string()))?;
    Ok(predicate)
}

fn parse_choose_damage_source_recipient(
    raw: &str,
    targets: &[TargetRequirement],
    field: &str,
) -> LoweringResult<DamagePreventionSubject> {
    match raw {
        "*" => Ok(DamagePreventionSubject::Any),
        "$controller" => Ok(DamagePreventionSubject::Controller),
        "$source" => Ok(DamagePreventionSubject::Source),
        other => match parse_target_slot_ref(other) {
            Some(slot) if usize::from(slot) < targets.len() => {
                Ok(DamagePreventionSubject::Target { slot })
            }
            _ => Err(err(format!(
                "unsupported choose_damage_source `{field}` recipient `{other}`"
            ))),
        },
    }
}

fn parse_choose_damage_source_duration(raw: &str) -> LoweringResult<Duration> {
    match raw {
        "until_end_of_turn" => Ok(Duration::UntilEndOfTurn),
        other => Err(err(format!(
            "unsupported choose_damage_source duration `{other}`"
        ))),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    fn life_ctx_data(mana_cost: Option<&str>, event: &str, active_zone: &str) -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: format!("card-life:{event}:front:n1"),
            ability_id: format!("card-life:{event}:front:n1"),
            face_id: Some("front".to_string()),
            event: event.to_string(),
            active_zone: active_zone.to_string(),
            destination: (event == "resolve").then(|| "graveyard".to_string()),
            trust_level: "trusted".to_string(),
            coverage: vec!["generated_oracle_ir".to_string()],
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "card-life".to_string(),
            name: "Test Life Card".to_string(),
            layout: "normal".to_string(),
            type_line: if event == "resolve" {
                "Sorcery"
            } else {
                "Creature"
            }
            .to_string(),
            mana_cost: mana_cost.map(str::to_string),
            commander_legal: true,
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: "card-life".to_string(),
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

    fn obj(v: Value) -> Map<String, Value> {
        v.as_object().cloned().expect("expected object")
    }

    #[test]
    fn targeted_life_gain_routes_fixed_x_and_public_query_via_w9() {
        let mut derivs = Vec::new();

        // Fixed integer delta for Player and OpponentPlayer targets.
        let (rec_fixed, prog_fixed) = life_ctx_data(Some("{W}"), "resolve", "stack");
        let base_fixed = LoweringContext::new(&rec_fixed, &prog_fixed, 6);
        let ctx_fixed = base_fixed.for_ability(&prog_fixed.abilities[0]).unwrap();
        for target in [TargetRequirement::Player, TargetRequirement::OpponentPlayer] {
            let op = lower_life(
                &ctx_fixed,
                &obj(json!({ "op": "life", "player": "$target.0", "delta": 3 })),
                &[target],
                &mut derivs,
            )
            .unwrap();
            assert_eq!(
                op,
                Operation::GainLifeAmount {
                    amount: AmountExpr::Fixed(3),
                    recipient: RecipientRef::AnnouncedTarget { slot: 0 },
                }
            );
        }

        // Dynamic cast_x_effect_amount on resolving {X} spell.
        let (rec_x, prog_x) = life_ctx_data(Some("{X}{W}"), "resolve", "stack");
        let base_x = LoweringContext::new(&rec_x, &prog_x, 6);
        let ctx_x = base_x.for_ability(&prog_x.abilities[0]).unwrap();
        let op_x = lower_life(
            &ctx_x,
            &obj(json!({
                "op": "life",
                "player": "$target.0",
                "delta": { "kind": "cast_x_effect_amount", "coefficient": 1, "schema_version": 1 }
            })),
            &[TargetRequirement::Player],
            &mut derivs,
        )
        .unwrap();
        assert_eq!(
            op_x,
            Operation::GainLifeAmount {
                amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
                recipient: RecipientRef::AnnouncedTarget { slot: 0 },
            }
        );

        // Dynamic public_query_effect_amount.
        let op_pq = lower_life(
            &ctx_fixed,
            &obj(json!({
                "op": "life",
                "player": "$target.0",
                "delta": {
                    "coefficient": 1,
                    "kind": "public_query_effect_amount",
                    "quantity": {
                        "counter_name": null,
                        "exclude_attached_object": false,
                        "exclude_source": false,
                        "query": {
                            "colors_all": [],
                            "colors_any": [],
                            "controller": null,
                            "exclude_ref": null,
                            "excluded_types": [],
                            "include_phased_out": false,
                            "keywords_all": [],
                            "known_to_actor": null,
                            "owner": null,
                            "subtypes_all": ["zombie"],
                            "supertypes_all": [],
                            "tapped": null,
                            "token": null,
                            "types_all": [],
                            "types_any": [],
                            "zones": ["battlefield"]
                        },
                        "schema_version": 1,
                        "scope": "all_zones"
                    },
                    "schema_version": 1
                }
            })),
            &[TargetRequirement::Player],
            &mut derivs,
        )
        .unwrap();
        assert!(matches!(
            op_pq,
            Operation::GainLifeAmount {
                amount: AmountExpr::PublicQuery { .. },
                recipient: RecipientRef::AnnouncedTarget { slot: 0 },
            }
        ));
    }

    #[test]
    fn targeted_life_gain_rejects_bad_schema_targets_and_unadmitted_x() {
        let mut derivs = Vec::new();
        let (rec, prog) = life_ctx_data(Some("{1}{W}"), "resolve", "stack");
        let fixed_map = obj(json!({ "op": "life", "player": "$target.0", "delta": 3 }));

        // Schema version < 6.
        let base_v5 = LoweringContext::new(&rec, &prog, 5);
        let ctx_v5 = base_v5.for_ability(&prog.abilities[0]).unwrap();
        assert!(lower_life(&ctx_v5, &fixed_map, &[TargetRequirement::Player], &mut derivs).is_err());

        // Non-player, empty, and multi-target lists.
        let base_v6 = LoweringContext::new(&rec, &prog, 6);
        let ctx_v6 = base_v6.for_ability(&prog.abilities[0]).unwrap();
        assert!(lower_life(&ctx_v6, &fixed_map, &[TargetRequirement::Creature], &mut derivs).is_err());
        assert!(lower_life(&ctx_v6, &fixed_map, &[], &mut derivs).is_err());
        assert!(
            lower_life(
                &ctx_v6,
                &fixed_map,
                &[TargetRequirement::Player, TargetRequirement::OpponentPlayer],
                &mut derivs,
            )
            .is_err()
        );

        // cast_x_effect_amount on non-{X} spell.
        let x_map = obj(json!({
            "op": "life",
            "player": "$target.0",
            "delta": { "kind": "cast_x_effect_amount", "coefficient": 1, "schema_version": 1 }
        }));
        assert!(lower_life(&ctx_v6, &x_map, &[TargetRequirement::Player], &mut derivs).is_err());

        // Extra key.
        let extra_key_map = obj(json!({
            "op": "life",
            "player": "$target.0",
            "delta": 3,
            "public_life_gain_version": 1
        }));
        assert!(lower_life(&ctx_v6, &extra_key_map, &[TargetRequirement::Player], &mut derivs).is_err());
    }

    #[test]
    fn draw_omitting_private_accepted_on_v6() {
        let mut derivs = Vec::new();
        let (rec, prog) = life_ctx_data(Some("{1}{U}"), "resolve", "stack");
        let base_v6 = LoweringContext::new(&rec, &prog, 6);
        let ctx_v6 = base_v6.for_ability(&prog.abilities[0]).unwrap();

        let map_two = obj(json!({ "op": "draw", "player": "$controller", "count": 2 }));
        let op_two = lower_draw(&ctx_v6, &map_two, &[], &mut derivs).unwrap();
        assert!(matches!(op_two, Operation::Draw { amount: 2 }));

        let map_one = obj(json!({ "op": "draw", "player": "$controller", "count": 1 }));
        let op_one = lower_draw(&ctx_v6, &map_one, &[], &mut derivs).unwrap();
        assert!(matches!(op_one, Operation::Draw { amount: 1 }));
    }

    #[test]
    fn draw_omitting_private_rejected_on_v5_and_false_or_extra_key() {
        let mut derivs = Vec::new();
        let (rec, prog) = life_ctx_data(Some("{1}{U}"), "resolve", "stack");
        let map_no_priv = obj(json!({ "op": "draw", "player": "$controller", "count": 2 }));

        let base_v5 = LoweringContext::new(&rec, &prog, 5);
        let ctx_v5 = base_v5.for_ability(&prog.abilities[0]).unwrap();
        assert!(lower_draw(&ctx_v5, &map_no_priv, &[], &mut derivs).is_err());

        let base_v6 = LoweringContext::new(&rec, &prog, 6);
        let ctx_v6 = base_v6.for_ability(&prog.abilities[0]).unwrap();
        let map_false = obj(json!({
            "op": "draw",
            "player": "$controller",
            "count": 2,
            "private": false
        }));
        assert!(lower_draw(&ctx_v6, &map_false, &[], &mut derivs).is_err());

        let map_extra = obj(json!({
            "op": "draw",
            "player": "$controller",
            "count": 2,
            "extra": true
        }));
        assert!(lower_draw(&ctx_v6, &map_extra, &[], &mut derivs).is_err());
    }

    #[test]
    fn choose_damage_source_lowers_shield_and_redirection_on_v6() {
        let mut derivs = Vec::new();
        let (rec, prog) = life_ctx_data(Some("{W}"), "resolve", "stack");
        let base_v6 = LoweringContext::new(&rec, &prog, 6);
        let ctx_v6 = base_v6.for_ability(&prog.abilities[0]).unwrap();

        let shield = obj(json!({
            "op": "choose_damage_source",
            "prompt": "Choose the source whose damage will be prevented.",
            "shield": {
                "duration": "until_end_of_turn",
                "mode": "next_instance",
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": "$controller"
            },
            "source_predicate": {
                "designation": "color",
                "kind": "source_entry_designation_predicate",
                "schema_version": 1
            }
        }));
        let op = lower_choose_damage_source(&ctx_v6, &shield, &[], &mut derivs).unwrap();
        assert_eq!(
            op,
            Operation::ChooseDamageSource {
                prompt: "Choose the source whose damage will be prevented.".to_string(),
                source_predicate:
                    _np_rules_native::game::artifacts::instruction::ChooseDamageSourcePredicate::SourceEntryDesignation {
                        designation: "color".to_string(),
                    },
                outcome:
                    _np_rules_native::game::artifacts::instruction::ChooseDamageSourceOutcome::Shield {
                        subject: DamagePreventionSubject::Controller,
                        mode: DamagePreventionMode::NextInstance,
                        duration: Some(Duration::UntilEndOfTurn),
                    },
            }
        );

        let amount_shield = obj(json!({
            "op": "choose_damage_source",
            "prompt": "Choose a source.",
            "shield": {
                "amount": 3,
                "duration": "until_end_of_turn",
                "mode": "amount",
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": "$target.0"
            },
            "source_predicate": {
                "colors_all": ["R"],
                "colors_any": [],
                "controller": "$opponent",
                "exclude_ref": "$source",
                "excluded_types": ["Land"],
                "include_phased_out": false,
                "keywords_all": [],
                "known_to_actor": true,
                "owner": null,
                "subtypes_all": ["Goblin"],
                "supertypes_all": [],
                "tapped": null,
                "token": null,
                "types_all": ["Creature"],
                "types_any": [],
                "zones": ["battlefield"]
            }
        }));
        let amt_op = lower_choose_damage_source(
            &ctx_v6,
            &amount_shield,
            &[TargetRequirement::Creature],
            &mut derivs,
        )
        .unwrap();
        assert!(matches!(
            amt_op,
            Operation::ChooseDamageSource {
                outcome:
                    _np_rules_native::game::artifacts::instruction::ChooseDamageSourceOutcome::Shield {
                        subject: DamagePreventionSubject::Target { slot: 0 },
                        mode: DamagePreventionMode::Amount {
                            amount: AmountExpr::Fixed(3),
                        },
                        duration: Some(Duration::UntilEndOfTurn),
                    },
                ..
            }
        ));

        let redir = obj(json!({
            "op": "choose_damage_source",
            "prompt": "Choose the source whose damage will be redirected.",
            "redirection": {
                "chosen_source_redirection_version": 2,
                "destination": "$target.0",
                "duration": "until_end_of_turn",
                "op": "create_damage_redirection",
                "source": "$source",
                "subject": "$controller"
            },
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
        }));
        let rd_op = lower_choose_damage_source(
            &ctx_v6,
            &redir,
            &[TargetRequirement::Creature],
            &mut derivs,
        )
        .unwrap();
        assert!(matches!(
            rd_op,
            Operation::ChooseDamageSource {
                outcome:
                    _np_rules_native::game::artifacts::instruction::ChooseDamageSourceOutcome::Redirection {
                        subject: DamagePreventionSubject::Controller,
                        destination: DamagePreventionSubject::Target { slot: 0 },
                        duration: Some(Duration::UntilEndOfTurn),
                        chosen_source_redirection_version: Some(2),
                    },
                ..
            }
        ));
    }

    #[test]
    fn choose_damage_source_fails_closed_on_v5_and_unsupported_shapes() {
        let mut derivs = Vec::new();
        let (rec, prog) = life_ctx_data(Some("{W}"), "resolve", "stack");
        let base_v5 = LoweringContext::new(&rec, &prog, 5);
        let ctx_v5 = base_v5.for_ability(&prog.abilities[0]).unwrap();
        let base_v6 = LoweringContext::new(&rec, &prog, 6);
        let ctx_v6 = base_v6.for_ability(&prog.abilities[0]).unwrap();

        let base_shield = json!({
            "op": "choose_damage_source",
            "prompt": "Choose a source.",
            "shield": {
                "duration": "until_end_of_turn",
                "mode": "next_instance",
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": "$controller"
            },
            "source_predicate": {
                "designation": "color",
                "kind": "source_entry_designation_predicate",
                "schema_version": 1
            }
        });
        assert!(lower_choose_damage_source(&ctx_v5, &obj(base_shield), &[], &mut derivs).is_err());

        // Shield with unsupported aftermath rider.
        let aftermath = obj(json!({
            "op": "choose_damage_source",
            "prompt": "Choose a source.",
            "shield": {
                "aftermath": [{ "op": "draw", "player": "$controller", "count": 1 }],
                "duration": "until_end_of_turn",
                "mode": "next_instance",
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": "$controller"
            },
            "source_predicate": {
                "designation": "color",
                "kind": "source_entry_designation_predicate",
                "schema_version": 1
            }
        }));
        assert!(lower_choose_damage_source(&ctx_v6, &aftermath, &[], &mut derivs).is_err());

        // Shield with unsupported subject_binding_version rider.
        let sbv = obj(json!({
            "op": "choose_damage_source",
            "prompt": "Choose a source.",
            "shield": {
                "duration": "until_end_of_turn",
                "mode": "next_instance",
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": "$controller",
                "subject_binding_version": 1
            },
            "source_predicate": {
                "designation": "color",
                "kind": "source_entry_designation_predicate",
                "schema_version": 1
            }
        }));
        assert!(lower_choose_damage_source(&ctx_v6, &sbv, &[], &mut derivs).is_err());

        // Finite amount shield with wildcard subject `*`.
        let any_amount = obj(json!({
            "op": "choose_damage_source",
            "prompt": "Choose a source.",
            "shield": {
                "amount": 2,
                "duration": "until_end_of_turn",
                "mode": "amount",
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": "*"
            },
            "source_predicate": {
                "designation": "color",
                "kind": "source_entry_designation_predicate",
                "schema_version": 1
            }
        }));
        assert!(lower_choose_damage_source(&ctx_v6, &any_amount, &[], &mut derivs).is_err());

        // Redirection with missing target slot for `$target.0`.
        let bad_target = obj(json!({
            "op": "choose_damage_source",
            "prompt": "Choose a source.",
            "redirection": {
                "chosen_source_redirection_version": 1,
                "destination": "$target.0",
                "duration": "until_end_of_turn",
                "op": "create_damage_redirection",
                "source": "$source",
                "subject": "$controller"
            },
            "source_predicate": {
                "designation": "color",
                "kind": "source_entry_designation_predicate",
                "schema_version": 1
            }
        }));
        assert!(lower_choose_damage_source(&ctx_v6, &bad_target, &[], &mut derivs).is_err());

        // Redirection with wildcard destination `*`.
        let bad_dest = obj(json!({
            "op": "choose_damage_source",
            "prompt": "Choose a source.",
            "redirection": {
                "chosen_source_redirection_version": 1,
                "destination": "*",
                "duration": "until_end_of_turn",
                "op": "create_damage_redirection",
                "source": "$source",
                "subject": "$controller"
            },
            "source_predicate": {
                "designation": "color",
                "kind": "source_entry_designation_predicate",
                "schema_version": 1
            }
        }));
        assert!(lower_choose_damage_source(&ctx_v6, &bad_dest, &[], &mut derivs).is_err());

        // Unsupported `exclude_ref`.
        let bad_exclude = obj(json!({
            "op": "choose_damage_source",
            "prompt": "Choose a source.",
            "shield": {
                "duration": "until_end_of_turn",
                "mode": "all",
                "op": "create_damage_prevention_shield",
                "source": "$source",
                "subject": "$controller"
            },
            "source_predicate": {
                "colors_all": [],
                "colors_any": [],
                "controller": null,
                "exclude_ref": "$target.0",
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
        }));
        assert!(lower_choose_damage_source(&ctx_v6, &bad_exclude, &[], &mut derivs).is_err());
    }

    #[test]
    fn lower_draw_context_player_v6() {
        let (rec, prog) = life_ctx_data(Some("{1}{U}"), "resolve", "stack");
        let base_v6 = LoweringContext::new(&rec, &prog, 6);
        let ctx_v6 = base_v6.for_ability(&prog.abilities[0]).unwrap();
        let base_v5 = LoweringContext::new(&rec, &prog, 5);
        let ctx_v5 = base_v5.for_ability(&prog.abilities[0]).unwrap();
        let mut derivs = Vec::new();
        let draw_ctx = obj(json!({
            "op": "draw",
            "player": "$context.player",
            "count": 2
        }));
        assert_eq!(
            lower_draw_base(&ctx_v6, &draw_ctx, &[], &mut derivs).unwrap(),
            Operation::DrawFor {
                amount: 2,
                recipient: RecipientRef::ContextPlayer,
            }
        );
        assert!(
            lower_draw_base(&ctx_v6, &draw_ctx, &[TargetRequirement::Player], &mut derivs).is_err()
        );
        assert!(lower_draw_base(&ctx_v5, &draw_ctx, &[], &mut derivs).is_err());
        let zero_count = obj(json!({
            "op": "draw",
            "player": "$context.player",
            "count": 0
        }));
        assert!(lower_draw_base(&ctx_v6, &zero_count, &[], &mut derivs).is_err());
    }

    #[test]
    fn lower_lose_life_context_player_v6_accepts_step_spell_and_draw() {
        let mut derivs = Vec::new();
        let instr = obj(json!({
            "op": "lose_life",
            "player": "$context.player",
            "amount": 2
        }));
        for event in ["step.begin", "spell.cast", "card.drawn"] {
            let (rec, prog) = life_ctx_data(Some("{2}{B}"), event, "battlefield");
            let base_v6 = LoweringContext::new(&rec, &prog, 6);
            let ctx_v6 = base_v6.for_ability(&prog.abilities[0]).unwrap();
            assert_eq!(
                lower_lose_life(&ctx_v6, &instr, &[], &mut derivs).unwrap(),
                Operation::LifeBatch {
                    batch: LifeBatch {
                        amount: AmountExpr::Fixed(2),
                        losers: RecipientRef::ContextPlayer,
                        gain: CompanionGain::None,
                    },
                },
                "event {event} should lower $context.player lose_life"
            );
        }
    }

    #[test]
    fn lower_lose_life_half_quantity_covers_all_player_bindings() {
        use _np_rules_native::game::artifacts::quantity::RoundingMode;
        let mut derivs = Vec::new();
        let half_up = json!({
            "kind": "half_quantity",
            "divisor": 2,
            "rounding": "up",
            "schema_version": 1
        });
        let half_down = json!({
            "kind": "half_quantity",
            "divisor": 2,
            "rounding": "down",
            "schema_version": 1
        });

        for event in ["damage.dealt", "damage.dealt.self"] {
            let (rec, prog) = life_ctx_data(Some("{3}"), event, "battlefield");
            let base = LoweringContext::new(&rec, &prog, 6);
            let ctx = base.for_ability(&prog.abilities[0]).unwrap();
            let instr = obj(json!({
                "op": "lose_life",
                "player": "$context.target",
                "amount": half_up
            }));
            assert_eq!(
                lower_lose_life(&ctx, &instr, &[], &mut derivs).unwrap(),
                Operation::LifeBatch {
                    batch: LifeBatch {
                        amount: AmountExpr::FractionOfSubject {
                            divisor: 2,
                            rounding: RoundingMode::Up,
                        },
                        losers: RecipientRef::ContextPlayer,
                        gain: CompanionGain::None,
                    },
                }
            );
        }

        let (rec, prog) = life_ctx_data(Some("{4}{B}"), "damage.dealt.self", "battlefield");
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap();
        let raving = obj(json!({
            "op": "lose_life",
            "player": "$context.target",
            "amount": half_down
        }));
        assert_eq!(
            lower_lose_life(&ctx, &raving, &[], &mut derivs).unwrap(),
            Operation::LifeBatch {
                batch: LifeBatch {
                    amount: AmountExpr::FractionOfSubject {
                        divisor: 2,
                        rounding: RoundingMode::Down,
                    },
                    losers: RecipientRef::ContextPlayer,
                    gain: CompanionGain::None,
                },
            }
        );

        let (rec, prog) = life_ctx_data(Some("{B}{B}{B}"), "resolve", "stack");
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap();
        assert_eq!(
            lower_lose_life(
                &ctx,
                &obj(json!({ "op": "lose_life", "player": "$controller", "amount": half_up })),
                &[],
                &mut derivs
            )
            .unwrap(),
            Operation::LifeBatch {
                batch: LifeBatch {
                    amount: AmountExpr::FractionOfSubject {
                        divisor: 2,
                        rounding: RoundingMode::Up,
                    },
                    losers: RecipientRef::Controller,
                    gain: CompanionGain::None,
                },
            }
        );
        assert_eq!(
            lower_lose_life(
                &ctx,
                &obj(json!({ "op": "lose_life", "player": "$target.0", "amount": half_up })),
                &[TargetRequirement::OpponentPlayer],
                &mut derivs
            )
            .unwrap(),
            Operation::LifeBatch {
                batch: LifeBatch {
                    amount: AmountExpr::FractionOfSubject {
                        divisor: 2,
                        rounding: RoundingMode::Up,
                    },
                    losers: RecipientRef::AnnouncedTarget { slot: 0 },
                    gain: CompanionGain::None,
                },
            }
        );

        let (rec, prog) = life_ctx_data(Some("{4}{B}{B}"), "step.begin", "battlefield");
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap();
        assert!(
            lower_lose_life(
                &ctx,
                &obj(json!({ "op": "lose_life", "player": "$context.player", "amount": half_up })),
                &[],
                &mut derivs
            )
            .is_ok()
        );
        assert!(
            lower_lose_life_base(
                &ctx,
                &obj(json!({ "op": "lose_life", "player": "$context.target", "amount": half_up })),
                &[],
                &mut derivs
            )
            .is_err()
        );

        let (rec, prog) = life_ctx_data(Some("{3}{B}"), "creature.attacks", "battlefield");
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap();
        assert_eq!(
            lower_lose_life(
                &ctx,
                &obj(json!({ "op": "lose_life", "player": "$context.defending_player", "amount": half_up })),
                &[],
                &mut derivs
            )
            .unwrap(),
            Operation::LifeBatch {
                batch: LifeBatch {
                    amount: AmountExpr::FractionOfSubject {
                        divisor: 2,
                        rounding: RoundingMode::Up,
                    },
                    losers: RecipientRef::DeclaredAttack,
                    gain: CompanionGain::None,
                },
            }
        );
    }

    #[test]
    fn lower_lose_life_context_player_rejects_adjacent_and_v5() {
        let mut derivs = Vec::new();
        let instr = obj(json!({
            "op": "lose_life",
            "player": "$context.player",
            "amount": 2
        }));

        // Schema version < 6 rejected.
        let (rec, prog) = life_ctx_data(Some("{2}{B}"), "step.begin", "battlefield");
        let base_v5 = LoweringContext::new(&rec, &prog, 5);
        let ctx_v5 = base_v5.for_ability(&prog.abilities[0]).unwrap();
        assert!(lower_lose_life_base(&ctx_v5, &instr, &[], &mut derivs).is_err());

        // Non-empty target list rejected.
        let base_v6 = LoweringContext::new(&rec, &prog, 6);
        let ctx_v6 = base_v6.for_ability(&prog.abilities[0]).unwrap();
        assert!(
            lower_lose_life_base(&ctx_v6, &instr, &[TargetRequirement::Player], &mut derivs)
                .is_err()
        );

        // Unrelated event rejected.
        for bad_event in ["resolve", "permanent.tap", "permanent.enter"] {
            let zone = if bad_event == "resolve" {
                "stack"
            } else {
                "battlefield"
            };
            let (bad_rec, bad_prog) = life_ctx_data(Some("{2}{B}"), bad_event, zone);
            let bad_base = LoweringContext::new(&bad_rec, &bad_prog, 6);
            let bad_ctx = bad_base.for_ability(&bad_prog.abilities[0]).unwrap();
            assert!(
                lower_lose_life_base(&bad_ctx, &instr, &[], &mut derivs).is_err(),
                "event {bad_event} must not admit $context.player lose_life"
            );
        }

        // Wrong active zone rejected.
        let (gy_rec, gy_prog) = life_ctx_data(Some("{2}{B}"), "step.begin", "graveyard");
        let gy_base = LoweringContext::new(&gy_rec, &gy_prog, 6);
        let gy_ctx = gy_base.for_ability(&gy_prog.abilities[0]).unwrap();
        assert!(lower_lose_life_base(&gy_ctx, &instr, &[], &mut derivs).is_err());

        // Malformed / extra key rejected.
        let extra = obj(json!({
            "op": "lose_life",
            "player": "$context.player",
            "amount": 2,
            "extra": true
        }));
        assert!(lower_lose_life_base(&ctx_v6, &extra, &[], &mut derivs).is_err());

        // Zero amount rejected.
        let zero = obj(json!({
            "op": "lose_life",
            "player": "$context.player",
            "amount": 0
        }));
        assert!(lower_lose_life_base(&ctx_v6, &zero, &[], &mut derivs).is_err());

        // Unknown player ref rejected.
        let unknown = obj(json!({
            "op": "lose_life",
            "player": "$opponent",
            "amount": 2
        }));
        assert!(lower_lose_life_base(&ctx_v6, &unknown, &[], &mut derivs).is_err());
    }

    fn damage_ctx_data(
        target_schema: Option<Value>,
        event: &str,
        active_zone: &str,
    ) -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: format!("card-dmg:{event}:front:n1"),
            ability_id: format!("card-dmg:{event}:front:n1"),
            face_id: Some("front".to_string()),
            event: event.to_string(),
            active_zone: active_zone.to_string(),
            destination: (event == "resolve").then(|| "graveyard".to_string()),
            target_schema,
            trust_level: "trusted".to_string(),
            coverage: vec!["generated_oracle_ir".to_string()],
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "card-dmg".to_string(),
            name: "Test Damage Card".to_string(),
            layout: "normal".to_string(),
            type_line: if event == "resolve" {
                "Sorcery"
            } else {
                "Creature"
            }
            .to_string(),
            mana_cost: Some("{3}{R}{R}".to_string()),
            commander_legal: true,
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: "card-dmg".to_string(),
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
    fn lower_damage_surfaces_fallback_errors_instead_of_swallowing() {
        let mut derivs = Vec::new();
        let (rec, prog) = damage_ctx_data(None, "creature.dies", "battlefield");
        let base_v6 = LoweringContext::new(&rec, &prog, 6);
        let ctx_v6 = base_v6.for_ability(&prog.abilities[0]).unwrap();

        let prev_ctrl = obj(json!({
            "op": "damage",
            "source": "$source",
            "target": "$context.previous_controller",
            "amount": 1
        }));
        let prev_err = lower_damage(&ctx_v6, &prev_ctrl, &[], &mut derivs)
            .expect_err("previous_controller damage should fail closed");
        assert!(
            prev_err.message.contains("previous-controller RecipientRef"),
            "fallback w9 error must not be swallowed, got: {}",
            prev_err.message
        );
        assert!(
            prev_err.message.contains("w9:"),
            "combined error should identify w9 source, got: {}",
            prev_err.message
        );

        let def_player = obj(json!({
            "op": "damage",
            "source": "$source",
            "target": "$context.defending_player",
            "amount": 1
        }));
        let def_err = lower_damage(&ctx_v6, &def_player, &[], &mut derivs)
            .expect_err("defending_player damage should fail closed");
        assert!(
            def_err
                .message
                .contains("declared_attacker_recipient_damage"),
            "fallback w9 error for defending_player must not be swallowed, got: {}",
            def_err.message
        );
    }

    #[test]
    fn lower_damage_resolves_target_group_slots_v6_in_declared_order() {
        let mut derivs = Vec::new();
        let schema = json!({
            "groups": [
                { "id": "clause_0", "min": 1, "max": 1, "categories": ["permanent"], "types_any": ["land"], "zones": ["battlefield"] },
                { "id": "clause_1", "min": 1, "max": 1, "categories": ["permanent"], "types_any": ["creature"], "zones": ["battlefield"] }
            ]
        });
        let (rec, prog) = damage_ctx_data(Some(schema), "resolve", "stack");
        let base_v6 = LoweringContext::new(&rec, &prog, 6);
        let ctx_v6 = base_v6.for_ability(&prog.abilities[0]).unwrap();
        let targets = [TargetRequirement::Creature, TargetRequirement::Creature];

        let op_slot0 = lower_damage(
            &ctx_v6,
            &obj(json!({
                "op": "damage",
                "source": "$source",
                "target": "$target_group.clause_0.0",
                "amount": 4
            })),
            &targets,
            &mut derivs,
        )
        .unwrap();
        assert_eq!(op_slot0, Operation::Damage { amount: 4, target: 0 });

        let op_slot1 = lower_damage(
            &ctx_v6,
            &obj(json!({
                "op": "damage",
                "source": "$source",
                "target": "$target_group.clause_1.0",
                "amount": 13
            })),
            &targets,
            &mut derivs,
        )
        .unwrap();
        assert_eq!(op_slot1, Operation::Damage { amount: 13, target: 1 });

        // Multi-member fixed group preserves flat offset without compacting.
        let multi_schema = json!({
            "groups": [
                { "id": "first", "min": 2, "max": 2 },
                { "id": "second", "min": 1, "max": 1 }
            ]
        });
        let (mrec, mprog) = damage_ctx_data(Some(multi_schema), "resolve", "stack");
        let mbase = LoweringContext::new(&mrec, &mprog, 6);
        let mctx = mbase.for_ability(&mprog.abilities[0]).unwrap();
        let mtargets = [
            TargetRequirement::Creature,
            TargetRequirement::Creature,
            TargetRequirement::Player,
        ];
        assert_eq!(
            lower_damage(
                &mctx,
                &obj(json!({ "op": "damage", "source": "$source", "target": "$target_group.first.1", "amount": 2 })),
                &mtargets,
                &mut derivs,
            )
            .unwrap(),
            Operation::Damage { amount: 2, target: 1 }
        );
        assert_eq!(
            lower_damage(
                &mctx,
                &obj(json!({ "op": "damage", "source": "$source", "target": "$target_group.second.0", "amount": 3 })),
                &mtargets,
                &mut derivs,
            )
            .unwrap(),
            Operation::Damage { amount: 3, target: 2 }
        );
    }

    #[test]
    fn lower_damage_rejects_bad_target_group_refs_without_compacting() {
        let mut derivs = Vec::new();
        let targets = [TargetRequirement::Creature, TargetRequirement::Creature];

        // Schema v5 rejected.
        let schema = json!({
            "groups": [
                { "id": "clause_0", "min": 1, "max": 1 },
                { "id": "clause_1", "min": 1, "max": 1 }
            ]
        });
        let (rec, prog) = damage_ctx_data(Some(schema), "resolve", "stack");
        let base_v5 = LoweringContext::new(&rec, &prog, 5);
        let ctx_v5 = base_v5.for_ability(&prog.abilities[0]).unwrap();
        assert!(
            lower_damage_base(
                &ctx_v5,
                &obj(json!({ "op": "damage", "source": "$source", "target": "$target_group.clause_1.0", "amount": 13 })),
                &targets,
                &mut derivs,
            )
            .is_err()
        );

        let base_v6 = LoweringContext::new(&rec, &prog, 6);
        let ctx_v6 = base_v6.for_ability(&prog.abilities[0]).unwrap();

        // Missing group id rejected.
        let missing_err = lower_damage_base(
            &ctx_v6,
            &obj(json!({ "op": "damage", "source": "$source", "target": "$target_group.missing.0", "amount": 13 })),
            &targets,
            &mut derivs,
        )
        .unwrap_err();
        assert!(missing_err.message.contains("absent from `target_schema.groups`"));

        // Out-of-range member index rejected.
        assert!(
            lower_damage_base(
                &ctx_v6,
                &obj(json!({ "op": "damage", "source": "$source", "target": "$target_group.clause_0.1", "amount": 4 })),
                &targets,
                &mut derivs,
            )
            .is_err()
        );

        // Leading zero member index rejected.
        assert!(
            lower_damage_base(
                &ctx_v6,
                &obj(json!({ "op": "damage", "source": "$source", "target": "$target_group.clause_0.00", "amount": 4 })),
                &targets,
                &mut derivs,
            )
            .is_err()
        );

        // Slot exceeding declared targets.len() rejected.
        assert!(
            lower_damage_base(
                &ctx_v6,
                &obj(json!({ "op": "damage", "source": "$source", "target": "$target_group.clause_1.0", "amount": 13 })),
                &[TargetRequirement::Creature],
                &mut derivs,
            )
            .is_err()
        );

        // Duplicate group id rejected.
        let dup_schema = json!({
            "groups": [
                { "id": "clause_0", "min": 1, "max": 1 },
                { "id": "clause_0", "min": 1, "max": 1 }
            ]
        });
        let (drec, dprog) = damage_ctx_data(Some(dup_schema), "resolve", "stack");
        let dbase = LoweringContext::new(&drec, &dprog, 6);
        let dctx = dbase.for_ability(&dprog.abilities[0]).unwrap();
        let dup_err = lower_damage_base(
            &dctx,
            &obj(json!({ "op": "damage", "source": "$source", "target": "$target_group.clause_0.0", "amount": 4 })),
            &targets,
            &mut derivs,
        )
        .unwrap_err();
        assert!(dup_err.message.contains("duplicate group id"));

        // Variable-cardinality preceding group rejected (never compact clause_1 to slot 0).
        let var_schema = json!({
            "groups": [
                { "id": "clause_0", "min": 0, "max": 1 },
                { "id": "clause_1", "min": 1, "max": 1 }
            ]
        });
        let (vrec, vprog) = damage_ctx_data(Some(var_schema), "resolve", "stack");
        let vbase = LoweringContext::new(&vrec, &vprog, 6);
        let vctx = vbase.for_ability(&vprog.abilities[0]).unwrap();
        let var_err = lower_damage_base(
            &vctx,
            &obj(json!({ "op": "damage", "source": "$source", "target": "$target_group.clause_1.0", "amount": 4 })),
            &targets,
            &mut derivs,
        )
        .unwrap_err();
        assert!(var_err.message.contains("refusing to compact"));

        // Missing target_schema rejected.
        let (nrec, nprog) = damage_ctx_data(None, "resolve", "stack");
        let nbase = LoweringContext::new(&nrec, &nprog, 6);
        let nctx = nbase.for_ability(&nprog.abilities[0]).unwrap();
        assert!(
            lower_damage_base(
                &nctx,
                &obj(json!({ "op": "damage", "source": "$source", "target": "$target_group.clause_0.0", "amount": 4 })),
                &targets,
                &mut derivs,
            )
            .is_err()
        );
    }

    #[test]
    fn allocated_damage_relaxes_max_lt_total_and_preserves_w7_diagnostics() {
        let mut derivs = Vec::new();
        let eff = json!({
            "op": "damage_fixed_set",
            "source": "$source",
            "amount": 5,
            "announced_allocation": true
        });
        let boulderfall_schema = json!({
            "damage_allocation": { "schema_version": 1, "total": 5 },
            "groups": [{
                "predicate": "damageable",
                "categories": ["player", "permanent"],
                "zones": ["player", "battlefield"],
                "min": 1,
                "max": 2
            }]
        });
        let (rec, mut prog) = damage_ctx_data(Some(boulderfall_schema), "resolve", "stack");
        prog.abilities[0].effects = vec![eff.clone()];
        prog.abilities[0].capability_dependencies =
            vec!["damage.batch.announced_allocation".to_string()];
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base.for_ability(&prog.abilities[0]).unwrap();
        let op = lower_damage_fixed_set(&ctx, &obj(eff.clone()), &[], &mut derivs).unwrap();
        assert_eq!(
            op,
            Operation::AllocatedDamage {
                allocation: AllocatedDamage::Split {
                    group: TargetGroupId(0),
                    total: 5,
                }
            }
        );

        // Preserve w7 diagnostic when both base and w7 reject with distinct reasons.
        let bad_schema = json!({
            "damage_allocation": { "schema_version": 1, "total": 5 },
            "groups": [{
                "categories": ["permanent"],
                "zones": ["battlefield"],
                "types_any": ["artifact"],
                "min": 1,
                "max": 2
            }]
        });
        let (brec, mut bprog) = damage_ctx_data(Some(bad_schema), "resolve", "stack");
        bprog.abilities[0].effects = vec![eff.clone()];
        bprog.abilities[0].capability_dependencies =
            vec!["damage.batch.announced_allocation".to_string()];
        let bbase = LoweringContext::new(&brec, &bprog, 6);
        let bctx = bbase.for_ability(&bprog.abilities[0]).unwrap();
        let err = lower_damage_fixed_set(&bctx, &obj(eff), &[], &mut derivs).unwrap_err();
        assert!(
            err.message.contains("; w7: "),
            "expected preserved w7 diagnostic, got: {}",
            err.message
        );
    }
}
