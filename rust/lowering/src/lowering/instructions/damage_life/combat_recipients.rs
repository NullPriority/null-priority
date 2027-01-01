//! Lower damage to a defending player, a damaged creature’s controller, or a declared cohort.

use super::super::helpers::*;
use super::{
    AmountExpr, BoundAmountRef, CardType, ControllerRelation, DamageBatch, LoweringContext,
    LoweringResult, Map, ObjectPredicate, Operation, RecipientRef, TargetRequirement, Value, Zone,
    as_u16, err, is_spell_source, req_field, str_field,
};

pub(super) fn lower_damage_to_defending_player(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use _np_rules_native::game::artifacts::object_predicate::ObjectStatePredicate;
    use _np_rules_native::game::artifacts::quantity::{
        ObjectRead, QueryDomain, QueryQuantity, QueryReduction,
    };

    let ab = require_ability(ctx)?;
    if ctx.schema_version < 6
        || !targets.is_empty()
        || ab.target_schema.is_some()
        || ab.effects.len() != 1
        || ab.effects[0].as_object() != Some(map)
        || ab.event_condition.as_ref()
            != Some(&serde_json::json!({
                "field":"card","op":"eq","value":"$source.ref"
            }))
        || str_field(map, "op") != Some("damage")
        || str_field(map, "source") != Some("$source")
        || !has_all_caps(
            ctx,
            &[
                "damage.amount.positive",
                "damage.result.player_life",
                "damage.source.stack_current_or_lki",
                "trigger.effect.fixed_event",
            ],
        )
    {
        return Err(err(
            "defending player damage needs a single untargeted self-attack",
        ));
    }

    let amount = if map.contains_key("defending_player_equipped_damage_version") {
        require_exact_keys(
            map,
            &[
                "op",
                "source",
                "target",
                "defending_player_equipped_damage_version",
            ],
        )?;
        if as_u16(&map["defending_player_equipped_damage_version"]) != Some(1)
            || !has_all_caps(
                ctx,
                &[
                    "damage.amount.controlled_equipped_creatures",
                    "state_query.permanent.public_state_predicate",
                ],
            )
        {
            return Err(err(
                "defending player damage needs the live equipped-creature count",
            ));
        }
        AmountExpr::PublicQuery {
            quantity: QueryQuantity {
                domain: QueryDomain::Battlefield,
                reduction: QueryReduction::Count,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: ControllerRelation::ContextController,
                    types_all: vec![CardType::Creature],
                    state_predicate: Some(ObjectStatePredicate {
                        equipped: Some(true),
                        ..Default::default()
                    }),
                    ..Default::default()
                },
            },
            read: ObjectRead::Current,
        }
    } else {
        require_exact_keys(map, &["op", "source", "target", "amount"])?;
        if !has_all_caps(
            ctx,
            &[
                "resolution.event_player.fixed_damage",
                "resolution.event_player.fixed_result",
            ],
        ) {
            return Err(err(
                "fixed defending player damage lacks its exact player result",
            ));
        }
        AmountExpr::Fixed(
            i32::try_from(req_positive_u32(map, "amount")?)
                .map_err(|_| err("defending player damage exceeds i32"))?,
        )
    };
    Ok(Operation::DamageToAmount {
        amount,
        recipient: RecipientRef::DeclaredAttack,
    })
}

pub(super) fn lower_target_player_and_creatures_damage(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    let ability = require_ability(ctx)?;
    require_exact_keys(map, &["op","source","amount","creature_amount","target_and_controlled_creatures_version"])?;
    if ctx.schema_version < 6 || !is_spell_source(ctx) || ctx.current_mode.is_some()
        || ctx.has_instruction_children() || targets != [TargetRequirement::Player]
        || !matches!(ability.effects.as_slice(), [only] if only.as_object() == Some(map))
        || str_field(map,"op") != Some("damage_fixed_set") || str_field(map,"source") != Some("$source")
        || as_u16(&map["target_and_controlled_creatures_version"]) != Some(2)
        || !has_all_caps(ctx, &["damage.amount.positive","damage.batch.fixed_set",
            "damage.result.multitype_permanent","damage.result.player_life","damage.source.stack_current_or_lki",
            "target.revalidate_resolution"])
    {
        return Err(err("split doses require a checked target player and that player's current creatures"));
    }
    Ok(Operation::DamagePlayerAndCreatures {
        target: 0, player_damage: req_positive_u32(map,"amount")?,
        creature_damage: req_positive_u32(map,"creature_amount")?,
    })
}

pub(super) fn lower_damage_controller_cohort(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use _np_rules_native::game::artifacts::object_predicate::ControllerSeatBinding;

    if ctx.schema_version < 6
        || !is_spell_source(ctx)
        || str_field(map, "op") != Some("damage_fixed_set")
        || str_field(map, "source") != Some("$source")
        || !has_all_caps(
            ctx,
            &[
                "damage.batch.fixed_set",
                "damage.source.stack_current_or_lki",
                "damage.amount.positive",
                "damage.result.multitype_permanent",
                "target.revalidate_resolution",
            ],
        )
    {
        return Err(err(
            "announced controller cohort requires a checked spell source",
        ));
    }
    if ctx.current_mode.is_some() {
        return Err(err(
            "modal damage cohort needs the selected mode's committed target slot; flat slot zero is not a mode binding",
        ));
    }
    let (also_damage_target, predicate) = if map
        .contains_key("target_and_controlled_creatures_version")
    {
        require_exact_keys(
            map,
            &[
                "op",
                "source",
                "amount",
                "target_and_controlled_creatures_version",
            ],
        )?;
        if targets != [TargetRequirement::PlayerOrPlaneswalker]
            || as_u16(&map["target_and_controlled_creatures_version"]) != Some(1)
            || !ctx.has_capability("damage.result.player_life")
            || map["amount"]
                != serde_json::json!({"kind":"cast_x_effect_amount","schema_version":1,"coefficient":1})
        {
            return Err(err(
                "shared X damage must bind a player or planeswalker and that controller's creatures",
            ));
        }
        (
            true,
            ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                ..Default::default()
            },
        )
    } else {
        require_exact_keys(map, &["op", "source", "amount", "groups"])?;
        let groups = req_array(map, "groups")?;
        let (also_damage_target, group) = match groups.as_slice() {
            [group]
                if matches!(
                    targets,
                    [TargetRequirement::Player | TargetRequirement::OpponentPlayer]
                ) =>
            {
                (false, group)
            }
            [target, group]
                if targets == [TargetRequirement::Player]
                    && *target
                        == serde_json::json!({"kind":"target_player","schema_version":1,"target":"$target.0"})
                    && ctx.has_capability("damage.result.player_life") =>
            {
                (true, group)
            }
            _ => return Err(err("unexpected announced controller group shape")),
        };
        let mut group = group
            .as_object()
            .ok_or_else(|| err("expected a controlled permanent group"))?
            .clone();
        require_exact_keys(
            &group,
            &["kind", "controller_relation", "target_controller", "query"],
        )?;
        if str_field(&group, "controller_relation") != Some("target_player")
            || str_field(&group, "target_controller") != Some("$target.0")
        {
            return Err(err("controlled damage group must reference slot zero"));
        }
        group.insert("controller_relation".into(), Value::String("any".into()));
        group.insert("target_controller".into(), Value::Null);
        let RecipientRef::Battlefield { predicate } =
            lower_battlefield_group(&Value::Object(group), false, ctx.schema_version)?
        else {
            return Err(err("expected a battlefield damage cohort"));
        };
        (also_damage_target, predicate)
    };
    let predicate = ObjectPredicate {
        controller_seat: Some(ControllerSeatBinding::TargetPlayer),
        ..predicate
    };
    let mut recipients = Vec::with_capacity(2);
    if also_damage_target {
        recipients.push(RecipientRef::AnnouncedTarget { slot: 0 });
    }
    recipients.push(RecipientRef::Battlefield { predicate });
    let amount = lower_batch_amount(ctx, req_field(map, "amount")?, "amount")?;
    let batch = DamageBatch { amount, recipients };
    if !batch.binds_announced_controller() {
        return Err(err(
            "announced controller damage cohort is outside the admitted shape",
        ));
    }
    Ok(Operation::DamageBatch { batch })
}

pub(super) fn lower_damaged_creature_controller(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    include_ability_controller: bool,
) -> LoweringResult<Operation> {
    let ab = require_ability(ctx)?;
    let target_kind = serde_json::json!({"field":"target_kind","op":"eq","value":"permanent"});
    let target_types =
        serde_json::json!({"field":"target_types","op":"contains_any","value":["creature"]});
    let condition = if include_ability_controller {
        serde_json::json!({"all":[{"all":[
            {"field":"source","op":"eq","value":"$source.ref"},
            {"field":"source_logical_object_id","op":"eq","value":"$source.logical_object_id"}
        ]},target_kind,target_types]})
    } else {
        serde_json::json!({"all":[target_kind,target_types]})
    };
    if ctx.schema_version < 6
        || ab.active_zone != "battlefield"
        || ab.effects.len() != 1
        || ab.effects[0].as_object() != Some(map)
        || ab.target_schema.is_some()
        || !targets.is_empty()
        || ab.has_coverage("one_or_more_event_batch")
        || str_field(map, "source") != Some("$source")
        || ab.event_condition.as_ref() != Some(&condition)
        || !has_all_caps(
            ctx,
            &[
                "damage.amount.positive",
                "damage.result.player_life",
                "damage.source.stack_current_or_lki",
                "trigger.effect.fixed_event",
                "trigger.event.normalized_damage",
            ],
        )
    {
        return Err(err(
            "damaged creature controller requires an individually committed creature hit",
        ));
    }
    let amount = if include_ability_controller {
        if str_field(map, "op") != Some("damage_fixed_set")
            || !has_all_caps(
                ctx,
                &[
                    "damage.batch.fixed_set",
                    "damage.batch.fixed_target_and_controller",
                    "trigger.event.damage_permanent_recipient",
                ],
            )
        {
            return Err(err(
                "two-role damage requires the checked original damage source",
            ));
        }
        let rider = map["fixed_target_controller_damage"]
            .as_object()
            .ok_or_else(|| err("missing damaged creature controller rider"))?;
        require_exact_keys(
            rider,
            &[
                "controller_amount",
                "target_amount",
                "recipient",
                "damaged_object",
                "schema_version",
            ],
        )?;
        let one = req_positive_u32(rider, "target_amount")?;
        if str_field(rider, "recipient") != Some("damaged_creature_controller")
            || str_field(rider, "damaged_object") != Some("$event.damaged_permanent")
            || one != req_positive_u32(rider, "controller_amount")?
            || one.checked_mul(2) != Some(req_positive_u32(map, "amount")?)
        {
            return Err(err(
                "two-role damage requires equal shares and the exact damaged creature",
            ));
        }
        AmountExpr::Fixed(i32::try_from(one).map_err(|_| err("two-role damage exceeds i32"))?)
    } else {
        if str_field(map, "op") != Some("damage")
            || !has_all_caps(
                ctx,
                &[
                    "resolution.event_player.fixed_damage",
                    "resolution.target_controller_information",
                    "quantity_expression.scalar_effect_amount",
                    "trigger.event.normalized_received_damage",
                ],
            )
            || map["amount"]
                != serde_json::json!({
                    "binding_id":null,"characteristic":null,"coefficient":1,"history_fact":null,
                    "kind":"scalar_effect_amount","origin":"committed_event_amount","schema_version":1
                })
        {
            return Err(err(
                "damaged creature controller needs the committed damage amount",
            ));
        }
        AmountExpr::Captured(BoundAmountRef::CommittedEventAmount)
    };
    Ok(Operation::DamageToDamagedCreatureController {
        amount,
        include_ability_controller,
    })
}

pub(super) fn lower_combat_victim_creature_damage(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use _np_rules_native::game::artifacts::ControllerSeatBinding;

    require_exact_keys(map, &["op", "amount", "source", "groups"])?;
    let ability = require_ability(ctx)?;
    if ctx.schema_version < 6
        || !is_event_zone(ctx, "damage.dealt.self", "battlefield")
        || !targets.is_empty()
        || ability.target_schema.is_some()
        || ability.effects.len() != 1
        || ability.effects[0].as_object() != Some(map)
        || str_field(map, "op") != Some("damage_fixed_set")
        || str_field(map, "source") != Some("$source")
        || ability.has_coverage("one_or_more_event_batch")
        || map["groups"]
            != serde_json::json!([{
                "kind":"damaged_player_creatures","player":"$context.target","schema_version":1
            }])
        || ability.event_condition.as_ref()
            != Some(&serde_json::json!({"all":[
                {"field":"target_kind","op":"eq","value":"player"},
                {"field":"combat","op":"truthy","value":true},
                {"field":"source_logical_object_id","op":"eq","value":"$source.logical_object_id"}
            ]}))
        || !has_all_caps(
            ctx,
            &[
                "damage.amount.positive",
                "damage.batch.combat_player_creatures",
                "damage.batch.fixed_set",
                "damage.result.multitype_permanent",
                "damage.source.stack_current_or_lki",
                "trigger.effect.fixed_event",
                "trigger.event.normalized_damage",
            ],
        )
    {
        return Err(err(
            "combat victim cohort requires one committed combat hit from this source",
        ));
    }
    let amount = if str_field(map, "amount") == Some("$context.amount") {
        AmountExpr::Captured(BoundAmountRef::CommittedEventAmount)
    } else {
        let amount = i32::try_from(req_positive_u32(map, "amount")?)
            .map_err(|_| err("combat victim cohort damage exceeds i32"))?;
        AmountExpr::Fixed(amount)
    };
    Ok(Operation::DamageBatch {
        batch: DamageBatch {
            amount,
            recipients: vec![RecipientRef::Battlefield {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller_seat: Some(ControllerSeatBinding::ContextPlayer),
                    types_all: vec![CardType::Creature],
                    ..Default::default()
                },
            }],
        },
    })
}
