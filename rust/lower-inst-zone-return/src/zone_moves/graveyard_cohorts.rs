//! Lower graveyard returns bound by a paid amount, power, or a live count.

use np_card_program::OperationValidateExt;
use np_lower_inst_helpers::helpers::*;
use super::{
    CardType, LoweringContext, LoweringResult, Map, ObjectPredicate, Operation,
    PublicZoneSelection, RecipientRef, TargetRequirement, Value, Zone, as_u16, err,
    is_spell_source, lower_object_predicate, str_field,
};

pub(super) fn lower_own_artifact_return_with_haste(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use np_lower_queries::quantities::public_count::{
        BattlefieldControllerMode, PublicZoneDestination, SeatRelationMode,
        parse_public_zone_battlefield_set_v6,
    };
    use np_card_program::artifacts::instruction::{
        PublicZoneFollowup, PublicZoneFollowupAction, PublicZoneRelationAxis, PublicZoneSeatScope,
    };
    let bad =
        || err("artifact return with haste requires its exact own-graveyard battlefield spell");
    require_exact_keys(map, &["op", "source", "set"])?;
    if ctx.schema_version < 6
        || !is_spell_source(ctx)
        || ctx.instruction_child_depth != 0
        || ctx.current_instruction_index != Some(0)
        || !targets.is_empty()
        || require_ability(ctx)?.effects.len() != 1
        || str_field(map, "op") != Some("move_public_zone_set")
        || str_field(map, "source") != Some("$source")
        || !has_all_caps(
            ctx,
            &[
                "attachment.aura.typed_restriction",
                "continuous.resolution.fixed_characteristics_until_end_of_turn",
                "zone.change.destination_replacement",
                "zone.move.fixed_public_set",
                "zone.return.own_artifact_batch_haste",
            ],
        )
    {
        return Err(bad());
    }
    let set = map["set"].as_object().ok_or_else(bad)?;
    let parsed = parse_public_zone_battlefield_set_v6(ctx.schema_version, set)?;
    if parsed.destination != PublicZoneDestination::Battlefield
        || parsed.seat_relation != SeatRelationMode::Actor
        || parsed.battlefield_controller != Some(BattlefieldControllerMode::Actor)
        || parsed.battlefield_tapped
    {
        return Err(bad());
    }
    let predicate = lower_object_predicate(
        &set["query"],
        &[Zone::Graveyard],
        parse_controller_relation("any")?,
        false,
        ctx.schema_version,
        false,
        false,
    )?;
    let operation = Operation::MovePublicZoneSetWithFollowup {
        selection: PublicZoneSelection::Filtered {
            origin: Zone::Graveyard,
            destination: Zone::Battlefield,
            axis: PublicZoneRelationAxis::Owner,
            scope: PublicZoneSeatScope::Actor,
            exclude_source: false,
            predicate,
            battlefield_controller: Some(RecipientRef::Controller),
            battlefield_tapped: false,
        },
        followup: PublicZoneFollowup {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..Default::default()
            },
            action: PublicZoneFollowupAction::GrantHasteToArrivals,
        },
    };
    operation.validate().map_err(|error| err(error.detail))?;
    Ok(operation)
}

pub(super) fn lower_own_graveyard_return_by_paid_x(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    inst_helpers: &np_lower_inst_helpers::InstHelperHooks,
) -> LoweringResult<Operation> {
    let bad = || {
        err(
            "paid X graveyard return requires the exact untargeted creature and planeswalker return",
        )
    };
    require_exact_keys(map, &["op", "source", "set"])?;
    let ability = require_ability(ctx)?;
    if ctx.schema_version < 6
        || !is_spell_source(ctx)
        || ctx.instruction_child_depth != 0
        || ctx.current_instruction_index != Some(0)
        || !targets.is_empty()
        || ability.effects.len() != 1
        || ability.destination.as_deref() != Some("exile")
        || str_field(map, "op") != Some("move_public_zone_set")
        || str_field(map, "source") != Some("$source")
        || !has_all_caps(
            ctx,
            &[
                "attachment.aura.typed_restriction",
                "quantity_expression.declared_effect_amount",
                "zone.exile.resolving_spell",
                "zone.move.announced_owned_graveyard_return",
                "zone.move.fixed_public_set",
            ],
        )
    {
        return Err(bad());
    }
    require_announced_x(ctx, inst_helpers)?;
    let set = map["set"].as_object().ok_or_else(bad)?;
    require_exact_keys(
        set,
        &[
            "announced_mana_value_max",
            "battlefield_controller",
            "battlefield_tapped",
            "destination",
            "exclude_source",
            "origin",
            "query",
            "relation_axis",
            "schema_version",
            "seat_relation",
            "target_seat",
        ],
    )?;
    if str_field(set, "battlefield_controller") != Some("owner")
        || set["battlefield_tapped"].as_bool() != Some(false)
        || str_field(set, "destination") != Some("battlefield")
        || set["exclude_source"].as_bool() != Some(false)
        || str_field(set, "origin") != Some("graveyard")
        || str_field(set, "relation_axis") != Some("owner")
        || as_u16(&set["schema_version"]) != Some(5)
        || str_field(set, "seat_relation") != Some("actor")
        || !set["target_seat"].is_null()
        || set["announced_mana_value_max"]
            != serde_json::json!({
                "kind":"cast_x_effect_amount","schema_version":1,"coefficient":1,
            })
    {
        return Err(bad());
    }
    let predicate = lower_object_predicate(
        &set["query"],
        &[Zone::Graveyard],
        parse_controller_relation("any")?,
        false,
        ctx.schema_version,
        false,
        false,
    )?;
    if predicate
        != (ObjectPredicate {
            zones: vec![Zone::Graveyard],
            types_any: vec![CardType::Creature, CardType::Planeswalker],
            token: Some(false),
            ..Default::default()
        })
    {
        return Err(bad());
    }
    Ok(Operation::MovePublicZoneSet {
        selection: PublicZoneSelection::OwnGraveyardCreaturesAndPlaneswalkersByAnnouncedX,
    })
}

pub(super) fn lower_own_graveyard_creatures_by_power(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use np_card_program::artifacts::instruction::{
        PublicZoneRelationAxis, PublicZoneSeatScope,
    };
    use np_card_program::artifacts::object_predicate::PowerBound;

    let fail = || err("graveyard power return requires one untargeted owner-scoped move");
    require_exact_keys(map, &["op", "source", "set"])?;
    if ctx.schema_version < 6
        || ctx.instruction_child_depth != 0
        || ctx.current_instruction_index != Some(0)
        || require_ability(ctx)?.effects.len() != 1
        || !targets.is_empty()
        || !is_spell_source(ctx)
        || str_field(map, "op") != Some("move_public_zone_set")
        || str_field(map, "source") != Some("$source")
        || !has_all_caps(
            ctx,
            &[
                "zone.move.fixed_public_set",
                "zone.return.own_graveyard_creature_power_set",
            ],
        )
    {
        return Err(fail());
    }
    let set = map["set"].as_object().ok_or_else(fail)?;
    require_exact_keys(
        set,
        &[
            "battlefield_controller",
            "battlefield_tapped",
            "destination",
            "exclude_source",
            "graveyard_power",
            "origin",
            "query",
            "relation_axis",
            "schema_version",
            "seat_relation",
            "target_seat",
        ],
    )?;
    if str_field(set, "origin") != Some("graveyard")
        || str_field(set, "destination") != Some("hand")
        || str_field(set, "relation_axis") != Some("owner")
        || str_field(set, "seat_relation") != Some("actor")
        || as_u16(&set["schema_version"]) != Some(4)
        || !set["target_seat"].is_null()
        || !set["battlefield_controller"].is_null()
        || set["exclude_source"].as_bool() != Some(false)
        || set["battlefield_tapped"].as_bool() != Some(false)
    {
        return Err(fail());
    }
    let mut predicate = lower_object_predicate(
        &set["query"],
        &[Zone::Graveyard],
        parse_controller_relation("any")?,
        false,
        ctx.schema_version,
        false,
        false,
    )?;
    if predicate
        != (ObjectPredicate {
            zones: vec![Zone::Graveyard],
            types_all: vec![CardType::Creature],
            token: Some(false),
            ..Default::default()
        })
    {
        return Err(fail());
    }
    let power = np_lower_queries::predicates::lower_power_bound(&set["graveyard_power"])?;
    if !matches!(power, PowerBound::AtMost(_)) {
        return Err(fail());
    }
    predicate.power = Some(power);
    Ok(Operation::MovePublicZoneSet {
        selection: PublicZoneSelection::Filtered {
            origin: Zone::Graveyard,
            destination: Zone::Hand,
            axis: PublicZoneRelationAxis::Owner,
            scope: PublicZoneSeatScope::Actor,
            exclude_source: false,
            predicate,
            battlefield_controller: None,
            battlefield_tapped: false,
        },
    })
}

pub(super) fn lower_opponent_creatures_by_island_count(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    let fail = || err("Island-count return requires the exact opponent creature set");
    require_exact_keys(
        map,
        &["op", "source", "set", "island_toughness_return_version"],
    )?;
    let trigger = is_event_zone(ctx, "permanent.enter.self", "battlefield")
        && has_all_caps(
            ctx,
            &[
                "trigger.event.normalized_zone_change",
                "trigger.placement.apnap",
            ],
        );
    if ctx.schema_version < 6
        || ctx.instruction_child_depth != 0
        || ctx.current_instruction_index != Some(0)
        || require_ability(ctx)?.effects.len() != 1
        || !targets.is_empty()
        || !(is_spell_source(ctx) || trigger)
        || str_field(map, "op") != Some("move_public_zone_set")
        || str_field(map, "source") != Some("$source")
        || as_u16(&map["island_toughness_return_version"]) != Some(1)
        || !has_all_caps(
            ctx,
            &[
                "quantity_expression.live_battlefield_count",
                "zone.change.destination_replacement",
                "zone.move.fixed_public_set",
                "zone.return.opponent_creatures_island_toughness",
            ],
        )
    {
        return Err(fail());
    }
    let set = map["set"].as_object().ok_or_else(fail)?;
    require_exact_keys(
        set,
        &[
            "destination",
            "exclude_source",
            "origin",
            "query",
            "relation_axis",
            "schema_version",
            "seat_relation",
            "target_seat",
        ],
    )?;
    if str_field(set, "origin") != Some("battlefield")
        || str_field(set, "destination") != Some("hand")
        || str_field(set, "relation_axis") != Some("controller")
        || str_field(set, "seat_relation") != Some("opponents")
        || as_u16(&set["schema_version"]) != Some(1)
        || !set["target_seat"].is_null()
        || set["exclude_source"].as_bool() != Some(false)
    {
        return Err(fail());
    }
    let predicate = lower_object_predicate(
        &set["query"],
        &[Zone::Battlefield],
        parse_controller_relation("any")?,
        false,
        ctx.schema_version,
        false,
        false,
    )?;
    if predicate
        != (ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Creature],
            ..Default::default()
        })
    {
        return Err(fail());
    }
    Ok(Operation::MovePublicZoneSet {
        selection: PublicZoneSelection::OpponentCreaturesByIslandCountToHand,
    })
}

pub fn lower_small_graveyard_creatures_then_counter(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    groups: &[np_card_program::artifacts::action_targets::TargetGroup],
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6
        || ctx.instruction_child_depth != 0
        || ctx.current_instruction_index != Some(0)
        || !targets.is_empty()
        || !is_event_zone(ctx, "step.begin", "battlefield")
        || require_ability(ctx)?.effects.len() != 1
        || !matches!(groups, [group] if group.is_up_to_two_own_small_graveyard_creatures())
        || !has_all_caps(
            ctx,
            &[
                "counter.placement.quantity_replacement",
                "counter.producer.fixed_permanent_target_set_effect",
                "resolution.effect.fixed_homogeneous_target_set",
                "target.revalidate_resolution",
                "trigger.effect.fixed_event",
                "trigger.placement.apnap",
                "zone.reanimate.fixed_target",
                "zone.reanimate.fixed_target_set",
                "zone.reanimate.returned_creature_counters",
            ],
        )
        || Some(map)
            != serde_json::json!({
                "op":"reanimate_targets","cards":"$targets","maximum_targets":2,
                "battlefield_controller":"actor","battlefield_tapped":false,"schema_version":3,
            })
            .as_object()
    {
        return Err(err(
            "upkeep reanimation requires up to two owned small creatures and their returned-object counters",
        ));
    }
    Ok(Operation::ReanimateSmallGraveyardCreaturesThenCounter)
}
