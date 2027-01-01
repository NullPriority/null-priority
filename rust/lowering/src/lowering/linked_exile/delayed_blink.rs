//! Linked public blink cohorts consumed by a one-shot next-end-step trigger.

use _np_rules_native::game::artifacts::action_targets::TargetGroup;
use _np_rules_native::game::artifacts::instruction::{
    LinkedBlinkSubject, LinkedExileSubject, Operation,
};
use _np_rules_native::game::artifacts::{
    AbilityDefinition, AbilityKind, ObjectPredicate, TargetRequirement, TriggerEvent,
};
use _np_rules_native::game::state::{ExileLinkLifetime, Zone};
use serde_json::{Value, json};

use crate::lowering::{
    context::{LoweringContext, LoweringResult, err},
    input::AbilityIR,
};

pub(in crate::lowering) fn parse(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<LinkedBlinkSubject>> {
    let Some(spec) = ability.effects.first().and_then(|node| node.get("spec")) else {
        return Ok(None);
    };
    let timing = spec.get("timing").and_then(Value::as_str);
    let version = spec["schema_version"].as_u64();
    let combat = (timing, version) == (Some("next_combat"), Some(10));
    if timing != Some("next_end_step") && !combat {
        return Ok(None);
    }
    let scope = spec.get("public_end_step_scope").and_then(Value::as_str);
    let fish_gift = (timing, version) == (Some("next_end_step"), Some(1))
        && ability.has_capability("casting.additional_cost.gift_fish_counter_return")
        && ability.cost_schema.as_ref().is_some_and(|cost|
            cost.get("gift_a_tapped_fish").is_some_and(|fish|
                fish["schema_version"] == 2
                    && ability.target_schema.as_ref() == fish.get("promised")
                    && ability.target_schema.as_ref() == fish.get("unpromised")));
    if !combat && !fish_gift && scope.is_none() && !matches!(version, Some(12 | 13 | 14)) {
        return Ok(None);
    }
    let invalid = || err("delayed linked blink differs from its source, target, or return clause");
    if ctx.schema_version != 6
        || !ability.modes.is_empty()
        || !ability.has_capability("zone.linked_exile_return.fixed")
    {
        return Err(invalid());
    }
    let [move_node, return_node] = ability.effects.as_slice() else {
        return Err(invalid());
    };
    let binding_id = move_node
        .get("binding_id")
        .and_then(Value::as_str)
        .filter(|binding| !binding.is_empty())
        .ok_or_else(invalid)?;
    let (selection, cards, expected_targets) = match (
        version,
        scope,
        ability.event.as_str(),
        ability.active_zone.as_str(),
    ) {
        (Some(10), None, "activate", "battlefield")
            if combat
                && ability.has_capability("activation.source_zone_change.fixed")
                && ability.has_capability("combat.attack.haste")
                && ability
                    .cost_schema
                    .as_ref()
                    .is_some_and(|cost| cost["exile_source"] == true) =>
        {
            (
                LinkedBlinkSubject::ControlledCreaturesNextCombat,
                "$controller",
                None,
            )
        }
        (Some(14), Some("all_creatures"), "activate", "battlefield")
            if ability.has_capability("activation.source_zone_change.fixed")
                && ability
                    .cost_schema
                    .as_ref()
                    .is_some_and(|cost| cost["exile_source"] == true) =>
        {
            (LinkedBlinkSubject::AllCreatures, "$controller", None)
        }
        (Some(9), Some("controlled_creatures"), "resolve", "stack") => {
            (LinkedBlinkSubject::ControlledCreatures, "$controller", None)
        }
        (Some(9), Some("target_player_nonlands"), "resolve", "stack") => (
            LinkedBlinkSubject::PlayerNonlands,
            "$target.0",
            Some(json!({
                "categories":["player"],"count":1,"player_relation":"any","zones":["player"]
            })),
        ),
        (Some(1), None, "resolve", "stack") if fish_gift => (
            LinkedBlinkSubject::AnnouncedNontokenCreature,
            "$targets",
            Some(json!({
                "categories":["permanent"],"count":1,"token":false,
                "types_any":["creature"],"zones":["battlefield"]
            })),
        ),
        (Some(13), None, "resolve", "stack") => (
            LinkedBlinkSubject::ControlledPermanent,
            "$targets",
            Some(json!({
                "categories":["permanent"],"controller_relation":"you","count":1,"zones":["battlefield"]
            })),
        ),
        (Some(12), None, "resolve", "stack")
            if ability.has_capability("target.cardinality.any_number") =>
        {
            (
                LinkedBlinkSubject::AnnouncedControlledCreaturesOrPlaneswalkers,
                "$targets",
                Some(json!({
                    "categories":["permanent"],"controller_relation":"you","types_any":["creature","planeswalker"],
                    "up_to":999,"zones":["battlefield"]
                })),
            )
        }
        _ => return Err(invalid()),
    };
    let mut expected = json!({
        "controller":"owner","entry_counters":[],"keywords":[],
        "schema_version":version,"tapped":false,"timing":timing
    });
    if combat {
        expected["keywords"] = json!(["Haste"]);
    } else if fish_gift {
        expected["entry_counters"] = json!([["+1/+1",1]]);
    }
    if let Some(scope) = scope {
        expected["public_end_step_scope"] = json!(scope);
    }
    if ability.target_schema != expected_targets
        || (expected_targets.is_some() && !ability.has_capability("target.revalidate_resolution"))
        || (matches!(version, Some(12 | 13))
            && ![
                "counter.placement.quantity_replacement",
                "counter.producer.effect_entry",
                "zone.linked_exile_return.prospective_entry_counters",
            ]
            .iter()
            .all(|capability| ability.has_capability(capability)))
        || *move_node
            != json!({"binding_id":binding_id,"cards":cards,"op":"linked_exile_return","phase":"exile","spec":expected})
        || *return_node
            != json!({"binding_id":binding_id,"op":"linked_exile_return","phase":"return","spec":expected})
    {
        return Err(invalid());
    }
    Ok(Some(selection))
}

pub(in crate::lowering) fn targets(
    selection: LinkedBlinkSubject,
) -> (Vec<TargetRequirement>, Vec<TargetGroup>) {
    use _np_rules_native::game::artifacts::ControllerRelation;
    let targets = match selection {
        LinkedBlinkSubject::PlayerNonlands => vec![TargetRequirement::Player],
        LinkedBlinkSubject::AnnouncedNontokenCreature => vec![TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield], types_any: vec![_np_rules_native::game::artifacts::CardType::Creature],
                token: Some(false), ..Default::default()
            },
        }],
        LinkedBlinkSubject::ControlledPermanent => vec![TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                ..Default::default()
            },
        }],
        _ => vec![],
    };
    (targets, selection.target_group().into_iter().collect())
}

pub(in crate::lowering) fn lower(
    parent: &str,
    selection: LinkedBlinkSubject,
) -> (Vec<Operation>, AbilityDefinition) {
    let id = format!("{parent}:delayed:1");
    (
        vec![
            Operation::LinkedExileSetup {
                lifetime: ExileLinkLifetime::LinkedSourceEffect,
                subject: LinkedExileSubject::DelayedBlinkSet { selection },
            },
            Operation::ScheduleDelayedTrigger {
                timing: selection.timing(),
                ability_id: id.clone(),
                bind_source: true,
                object_binding: None,
            },
        ],
        AbilityDefinition {
            id,
            kind: AbilityKind::Triggered {
                event: TriggerEvent::DelayedBoundary,
            },
            targets: vec![],
            target_groups: vec![],
            costs: None,
            modes: vec![],
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            instructions: vec![Operation::ReturnDelayedLinkedCohort {
                arrival: selection.arrival(),
            }],
        },
    )
}
