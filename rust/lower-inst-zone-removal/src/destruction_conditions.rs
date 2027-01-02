//! Lower destruction with a kicker, shared name or targeted player condition.

use np_card_program::artifacts::action_targets::TargetRequirement;
use np_card_program::artifacts::instruction::{Operation, RecipientRef};
use np_card_program::artifacts::recipient::DestructionBatch;
use np_game_types::object::Zone;
use np_lower_inst_helpers::helpers::*;
use np_lower_queries::predicates::lower_object_predicate;
use np_lowering_input::context::{
    LoweringContext, LoweringResult, as_u16, err, is_spell_source, str_field,
};
use serde_json::{Map, Value};

pub fn lower_kicked_entry_destruction(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    parse_regeneration: crate::ParseRegenerationFn<'_>,
) -> LoweringResult<Operation> {
    use np_card_program::artifacts::ControllerRelation;
    let fail = || err("kicked destruction requires its own untargeted entry trigger");
    require_exact_keys(map, &["op", "set", "source", "kicked_entry_destruction"])?;
    let ability = require_ability(ctx)?;
    if ctx.schema_version < 6
        || ctx.instruction_child_depth != 0
        || !is_event_zone(ctx, "permanent.enter.self", "battlefield")
        || ability
            .event_condition
            .as_ref()
            .is_some_and(|condition| !condition.is_null())
        || !targets.is_empty()
        || ability.effects.len() != 1
        || str_field(map, "op") != Some("destroy_all")
        || str_field(map, "source") != Some("$source.zone_object")
        || as_u16(&map["kicked_entry_destruction"]) != Some(1)
        || !has_all_caps(
            ctx,
            &[
                "permanent.destroy.fixed_set",
                "trigger.effect.fixed_event",
                "trigger.entry.fixed_kicked_result",
                "trigger.placement.apnap",
            ],
        )
    {
        return Err(fail());
    }
    let mut set = map["set"].clone();
    if set.get("controller_relation").and_then(Value::as_str) != Some("actor") {
        return Err(fail());
    }
    set["controller_relation"] = Value::String("you".into());
    let RecipientRef::Battlefield { predicate } =
        lower_battlefield_group(&set, true, ctx.schema_version)?
    else {
        return Err(fail());
    };
    if predicate.controller != ControllerRelation::ContextController
        || predicate.controller_seat.is_some()
    {
        return Err(fail());
    }
    Ok(Operation::DestructionBatch {
        batch: DestructionBatch {
            recipients: RecipientRef::BattlefieldExpandIfKicked { predicate },
            regeneration: parse_regeneration(map)?,
        },
    })
}

pub fn lower_destroy_same_name(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    set: &Map<String, Value>,
    targets: &[TargetRequirement],
    parse_regeneration: crate::ParseRegenerationFn<'_>,
) -> LoweringResult<Operation> {
    let fail = || err("same-name destruction requires a matching target and battlefield cohort");
    require_exact_keys(map, &["op", "set", "source"])?;
    if ctx.schema_version < 6
        || !is_spell_source(ctx)
        || ctx.instruction_child_depth != 0
        || require_ability(ctx)?.effects.len() != 1
        || !has_all_caps(
            ctx,
            &[
                "permanent.destroy.fixed_set",
                "permanent.destroy.same_name_anchored_set",
                "target.revalidate_resolution",
            ],
        )
        || str_field(map, "op") != Some("destroy_all")
        || str_field(map, "source") != Some("$source")
        || str_field(set, "stack_ref") != Some("$stack")
        || str_field(set, "target_ref") != Some("$target.0")
    {
        return Err(fail());
    }
    let permanent_type = match as_u16(&set["schema_version"]) {
        Some(1) => {
            require_exact_keys(
                set,
                &[
                    "selection_kind",
                    "schema_version",
                    "stack_ref",
                    "target_ref",
                ],
            )?;
            None
        }
        Some(2) => {
            require_exact_keys(
                set,
                &[
                    "selection_kind",
                    "schema_version",
                    "stack_ref",
                    "target_ref",
                    "permanent_type",
                ],
            )?;
            Some(np_lower_queries::predicates::parse_card_type(req_str(
                set,
                "permanent_type",
            )?)?)
        }
        _ => return Err(fail()),
    };
    if !matches!(targets, [target] if DestructionBatch::matches_same_name_anchor(permanent_type, target))
    {
        return Err(fail());
    }
    Ok(Operation::DestructionBatch {
        batch: DestructionBatch {
            recipients: RecipientRef::BattlefieldSameName {
                slot: 0,
                permanent_type,
            },
            regeneration: parse_regeneration(map)?,
        },
    })
}

pub fn lower_destroy_target_players_permanents(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    set: &Map<String, Value>,
    targets: &[TargetRequirement],
    parse_regeneration: crate::ParseRegenerationFn<'_>,
    lower_activation: crate::LowerAbilityFn<'_>,
) -> LoweringResult<Operation> {
    use np_card_program::artifacts::{AbilityKind, ActivationAccess, ActivationResult,
        ActivationTiming, CardType, ObjectPredicate};
    let followup = map.get("followup");
    let ability = require_ability(ctx)?;
    let loyalty = ctx.schema_version >= 6
        && followup.is_none()
        && is_event_zone(ctx, "activate", "battlefield")
        && matches!(
            lower_activation(ctx, ability)?,
            Some(AbilityKind::Activated { activation })
                if activation.access == ActivationAccess::BattlefieldController
                    && activation.timing == ActivationTiming::Sorcery
                    && activation.result == ActivationResult::Stack
                    && activation.cost.loyalty_delta.is_some_and(|delta| delta < 0)
        );
    if followup.is_some() {
        require_exact_keys(map, &["op", "set", "source", "followup"])?;
    } else {
        require_exact_keys(map, &["op", "set", "source"])?;
    }
    require_exact_keys(
        set,
        &[
            "controller_relation",
            "target_controller",
            "query",
            "exclude_source",
        ],
    )?;
    if ctx.schema_version < 6
        || (!is_spell_source(ctx) && !loyalty)
        || ctx.instruction_child_depth != 0
        || ability.effects.len() != 1
        || str_field(map, "op") != Some("destroy_all")
        || str_field(map, "source") != Some("$source")
        || str_field(set, "target_controller") != Some("$target.0")
        || !has_all_caps(
            ctx,
            &[
                "permanent.destroy.fixed_set",
                "target.revalidate_resolution",
            ],
        )
        || !matches!(
            targets,
            [TargetRequirement::Player | TargetRequirement::OpponentPlayer]
        )
    {
        return Err(err(
            "target-controlled destruction requires one announced player",
        ));
    }
    let predicate = lower_object_predicate(
        &set["query"],
        &[Zone::Battlefield],
        parse_controller_relation("any")?,
        req_bool(set, "exclude_source")?,
        ctx.schema_version,
        false,
        false,
    )?;
    if loyalty && (targets != [TargetRequirement::Player] || predicate != (ObjectPredicate {
        zones: vec![Zone::Battlefield], types_all: vec![CardType::Land], ..Default::default()
    })) {
        return Err(err("loyalty destruction requires all lands controlled by one target player"));
    }
    let batch = DestructionBatch {
        recipients: RecipientRef::BattlefieldControlledByTarget {
            slot: 0,
            predicate: predicate.clone(),
        },
        regeneration: parse_regeneration(map)?,
    };
    if let Some(followup) = followup {
        use np_card_program::artifacts::instruction::DestroyAllFollowup;
        let fail = || {
            err("targeted destruction result requires the same opponent cohort and actor life loss")
        };
        let followup = followup.as_object().ok_or_else(fail)?;
        require_exact_keys(followup, &["schema_version", "scope", "effect"])?;
        let effect = followup["effect"].as_object().ok_or_else(fail)?;
        require_exact_keys(effect, &["op", "player", "amount"])?;
        let multiplier = effect["amount"]
            .as_u64()
            .and_then(|count| u32::try_from(count).ok())
            .filter(|count| *count > 0)
            .ok_or_else(fail)?;
        if targets != [TargetRequirement::OpponentPlayer]
            || as_u16(&followup["schema_version"]) != Some(1)
            || str_field(effect, "op") != Some("lose_life")
            || str_field(effect, "player") != Some("$controller")
            || !has_all_caps(
                ctx,
                &["life.change.effect", "permanent.destroy.result_quantity"],
            )
            || lower_battlefield_group(&followup["scope"], true, ctx.schema_version)?
                != (RecipientRef::Battlefield {
                    predicate: predicate.clone(),
                })
        {
            return Err(fail());
        }
        return Ok(Operation::DestroyAllWithFollowup {
            batch,
            scope: predicate,
            followup: DestroyAllFollowup::LoseLifePerDestroyed { multiplier },
        });
    }
    Ok(Operation::DestructionBatch { batch })
}
