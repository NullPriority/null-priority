//! Closed single-card graveyard returns with a printed post-movement rider.
use np_lowering_input::context::{LoweringContext, LoweringResult, err};
use np_card_program::artifacts::action_targets::TargetRequirement;
use np_card_program::artifacts::instruction::{Operation, ReanimateCreatureRider};
use serde_json::{Map, Value, json};

pub fn lower_suspected_return(
    ctx: &LoweringContext<'_>,
    targets: &[TargetRequirement],
    groups: &[np_card_program::artifacts::action_targets::TargetGroup],
    kind: &np_card_program::artifacts::AbilityKind,
    lower_targets: fn(&LoweringContext<'_>, &Value) -> LoweringResult<Vec<TargetRequirement>>,
) -> LoweringResult<Option<Operation>> {
    use np_card_program::artifacts::AbilityKind;

    let Some(source) = ctx.current_ability else {
        return Ok(None);
    };
    if source.template_id() != Some("reanimate-and-suspect-v1") {
        return Ok(None);
    }
    let schema = json!({"categories": ["card"], "count": 1, "owner_relation": "you",
        "types_any": ["creature"], "zones": ["graveyard"]});
    let exact_body = [
        json!({"op": "reanimate", "card": "$target.0", "controller": "$controller", "tapped": false}),
        json!({"op": "suspect_permanent", "card": "$target.0"}),
    ];
    if ctx.schema_version != 6
        || *kind != AbilityKind::Spell
        || !ctx.is_current_face(source)
        || !ctx.face.is_some_and(|face| {
            face.oracle_text
                == concat!(
                    "Return target creature card from your graveyard to the battlefield. ",
                    "Suspect it. (It has menace and can't block.)",
                )
        })
        || source.event != "resolve"
        || source.active_zone != "stack"
        || !source.modes.is_empty()
        || !groups.is_empty()
        || source.target_schema.as_ref() != Some(&schema)
        || lower_targets(ctx, &schema)?.as_slice() != targets
        || source.effects != exact_body
        || ![
            "keyword_action.suspect",
            "target.revalidate_resolution",
            "zone.reanimate.fixed_target",
        ]
        .into_iter()
        .all(|capability| source.has_capability(capability))
    {
        return Err(err(
            "suspected return requires its exact spell, graveyard target, and ordered result",
        ));
    }
    Ok(Some(Operation::ReanimateOwnCreatureWithRider {
        rider: ReanimateCreatureRider::Suspect,
    }))
}

pub fn lower(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    lower_targets: fn(&LoweringContext<'_>, &Value) -> LoweringResult<Vec<TargetRequirement>>,
) -> LoweringResult<Operation> {
    let bad =
        || err("reanimation rider requires its exact own creature target and printed resolution");
    let (Some(source), Some(face)) = (ctx.current_ability, ctx.face) else {
        return Err(bad());
    };
    let Some(index) = source.source_line().and_then(|line| line.checked_sub(1)) else {
        return Err(bad());
    };
    let line = face
        .oracle_text
        .lines()
        .nth(index as usize)
        .ok_or_else(bad)?;
    let schema = json!({"categories":["card"],"count":1,"owner_relation":"you",
        "types_any":["creature"],"zones":["graveyard"]});
    if ctx.schema_version != 6
        || ctx.record.is_multiface()
        || face.oracle_text != ctx.record.oracle_text
        || !ctx.is_current_face(source)
        || source.key != format!("{}:{}", ctx.record.oracle_id, source.ability_id)
        || ctx.current_instruction_index != Some(0)
        || ctx.has_instruction_children()
        || ctx.current_mode.is_some()
        || source.target_schema.as_ref() != Some(&schema)
        || lower_targets(ctx, &schema)?.as_slice() != targets
        || source.effects.as_slice() != [Value::Object(map.clone())]
        || ![
            "target.revalidate_resolution",
            "zone.change.destination_replacement",
            "zone.reanimate.fixed_target",
        ]
        .into_iter()
        .all(|cap| source.has_capability(cap))
    {
        return Err(bad());
    }
    let rider = if map.contains_key("own_graveyard_experience_threshold") {
        if source.event != "step.begin" || source.active_zone != "battlefield"
            || source.ability_id != format!("trigger:front:n{}",index+1)
            || line != concat!("At the beginning of your end step, choose target creature card in your graveyard. ",
                "If that card's mana value is less than or equal to the number of experience counters you have, ",
                "return it to the battlefield. Otherwise, put it into your hand.")
            || source.event_condition.as_ref() != Some(&json!({"all":[
                {"field":"player","op":"eq","value":"$source.controller"},
                {"field":"step","op":"eq","value":"end_step"},
            ]}))
            || !["card.return.own_graveyard_to_owner_hand","zone.return.own_graveyard_experience_threshold",
                "trigger.effect.fixed_event","trigger.placement.apnap"].into_iter().all(|cap| source.has_capability(cap))
            || Some(map) != json!({"op":"reanimate","card":"$target.0","controller":"$controller","tapped":false,
                "own_graveyard_experience_threshold":{"kind":"controller_experience_counter_count","schema_version":1}
            }).as_object()
        {
            return Err(bad());
        }
        ReanimateCreatureRider::ExperienceThreshold
    } else {
        const PREFIX: &str = "Return target creature card from your graveyard to the battlefield. ";
        let (rider, subtype) = match line.strip_prefix(PREFIX) {
            Some("If it's an Angel, put two +1/+1 counters on it.") => {
                (ReanimateCreatureRider::AngelCounters, "angel")
            }
            Some("If it's a Dragon, put two +1/+1 counters on it.") => {
                (ReanimateCreatureRider::DragonCounters, "dragon")
            }
            _ => return Err(bad()),
        };
        if source.event != "resolve" || source.active_zone != "stack" || source.ability_id != "spell:front"
            || !source.has_capability("counter.producer.fixed_effect")
            || Some(map) != json!({"op":"reanimate","card":"$target.0","controller":"$controller","tapped":false,
                "schema_version":113,"reanimation_subtype_counters":{
                    "schema_version":1,"subtype":subtype,"counter":"+1/+1","amount":2
                }
            }).as_object()
        {
            return Err(bad());
        }
        rider
    };
    Ok(Operation::ReanimateOwnCreatureWithRider { rider })
}

pub(super) fn lower_legendary_keyword_choice(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use np_card_program::artifacts::{CardType, ObjectPredicate};
    use np_game_types::object::Zone;
    let expected = serde_json::json!({
        "op":"reanimate","schema_version":122,"source":"$stack",
        "card":"$target.0","controller":"$controller","tapped":false,
        "keyword_counter_choice":{"schema_version":1,"amount":1,
            "counter_names":["first strike","vigilance","lifelink"]}
    });
    if ctx.schema_version < 6 || ctx.current_mode.is_some() || ctx.has_instruction_children()
        || ctx.current_instruction_index != Some(0) || expected.as_object() != Some(map)
        || !ctx.current_ability.is_some_and(|ability| {
            ability.event == "saga.chapter.2" && ability.active_zone == "battlefield"
                && ability.effects == [expected.clone()]
                && ["counter.characteristic.keyword","counter.placement.quantity_replacement",
                    "counter.producer.fixed_effect","zone.reanimate.fixed_target",
                    "zone.reanimate.keyword_counter_choice"]
                    .into_iter().all(|capability| ability.has_capability(capability))
        })
        || targets != [TargetRequirement::OwnGraveyard {
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard], types_any: vec![CardType::Creature],
                legendary: Some(true), ..Default::default()
            },
            maximum_mana_value: None,
        }]
    {
        return Err(err("keyword counter choice needs an exact chapter and legendary creature return"));
    }
    Ok(Operation::ReanimateOwnCreatureWithRider { rider: ReanimateCreatureRider::LegendaryKeywordChoice })
}

pub fn is_chosen_type_finality(ctx: &LoweringContext<'_>) -> bool {
    ctx.current_ability.is_some_and(|ability| {
        ability.active_zone == "battlefield" && ability.event == "step.begin"
            && ability.event_condition.as_ref() == Some(&json!({"all":[
                {"field":"player","op":"eq","value":"$source.controller"},
                {"field":"step","op":"eq","value":"end_step"}
            ]}))
            && ability.effects == [json!({
                "op":"reanimate","schema_version":3,"source":"$stack","card":"$target.0",
                "controller":"$controller","tapped":false,"entry_counter":{"amount":1,"counter_name":"finality"}
            })]
            && ["counter.producer.effect_entry","counter.rule.finality",
                "target.public.source_chosen_creature_type","target.revalidate_resolution",
                "trigger.effect.fixed_event","trigger.placement.apnap","zone.entry.public_designation",
                "zone.reanimate.entry_counters","zone.reanimate.fixed_target"]
                .into_iter().all(|capability| ability.has_capability(capability))
    })
}
