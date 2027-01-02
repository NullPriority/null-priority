//! Return another controlled permanent sharing the committed entrant's permanent type.
#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
use super::*;

pub(super) fn lower_shared_entry_return(
    ctx: &LoweringContext<'_>,
    operand: &Value,
    hooks: &ChooseOptionHooks,
) -> LoweringResult<Option<Operation>> {
    use np_card_program::artifacts::{AbilityKind, CardType, ObjectPredicate, TriggerEvent};
    use np_card_program::event_spec::{SourceRoster, SubjectRelation, Timing, ZoneTiming};
    let Some(ability) = ctx.current_ability else {
        return Ok(None);
    };
    if !ability.has_capability("resolution.event_object.shared_permanent_type_return") {
        return Ok(None);
    }
    let fail = || {
        err("shared entry return requires its exact nonartifact entry and optional controlled set")
    };
    if ctx.schema_version < 6
        || ability.event != "permanent.enter"
        || ability.active_zone != "battlefield"
        || !ability.modes.is_empty()
        || ability.target_schema.is_some()
        || ![
            "choice.controller.bounded_return_owner_hand",
            "trigger.effect.fixed_event",
            "trigger.event.normalized_zone_change",
            "trigger.event.qualified_zone_change",
            "trigger.placement.apnap",
        ]
        .iter()
        .all(|cap| ability.has_capability(cap))
        || operand
            != &serde_json::json!({
                "maximum":1,"minimum":0,"schema_version":2,
                "predicate":{
                    "colors_all":[],"colors_any":[],"controller":"$controller","exclude_ref":null,
                    "excluded_types":[],"include_phased_out":false,"keywords_all":[],"known_to_actor":true,
                    "owner":null,"subtypes_all":[],"supertypes_all":[],"tapped":null,"token":null,
                    "types_all":[],"types_any":[],"zones":["battlefield"]
                }
            })
    {
        return Err(fail());
    }
    let exact_entry = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        controller: ControllerRelation::ContextController,
        types_none: vec![CardType::Artifact],
        ..Default::default()
    };
    if !matches!((hooks.lower_trigger)(ctx, ability)?,
        Some(AbilityKind::Triggered { event: TriggerEvent::Subscription(sub) })
            if sub.source == SourceRoster::Battlefield && sub.limit.is_none()
                && sub.intervening.is_none() && matches!(&sub.timing,
                    Timing::Zone { transition: ZoneTiming::Enter, subject: SubjectRelation::Any,
                        predicate, token: None, mana_value_at_most: None, equipped: None }
                    | Timing::ZoneFiltered { transition: ZoneTiming::Enter, subject: SubjectRelation::Any,
                        predicate, .. } if predicate == &exact_entry))
    {
        return Err(fail());
    }
    let selection = ApnapSelection {
        players: RecipientRef::Controller,
        zone: ApnapZone::Battlefield,
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::ContextController,
            ..Default::default()
        },
        count: 1,
        count_expr: None,
        minimum: Some(0),
        alternative_discard: None,
        hidden: false,
        action: ApnapAction::ReturnSharedEntryType,
    };
    selection
        .validate()
        .map_err(|error| err(error.to_string()))?;
    Ok(Some(Operation::ChooseCardsApnap { selection }))
}
