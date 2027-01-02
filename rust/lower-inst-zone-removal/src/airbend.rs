//! Bind Airbend from an exact printed target role and the emitted closed leaf.
use np_lowering_input::context::{LoweringContext, LoweringResult, err};
use np_lower_targets::targets::lower_target_groups;
use np_card_program::artifacts::action_targets::{TargetGroup, TargetRequirement};
use np_card_program::artifacts::instruction::{AirbendSubjects, Operation};
use serde_json::{Value, json};

const SINGULAR: &str =
    " (Exile it. While it's exiled, its owner may cast it for {2} rather than its mana cost.)";
const PLURAL: &str = " (Exile them. While each one is exiled, its owner may cast it for {2} rather than its mana cost.)";

pub fn lower(
    ctx: &LoweringContext<'_>,
    effect: &Value,
    targets: &[TargetRequirement],
    groups: &[TargetGroup],
    lower_targets: crate::LowerTargetsFn<'_>,
) -> LoweringResult<Operation> {
    let failure =
        || err("airbend requires the exact printed source, target shape and owner permission");
    let (Some(ability), Some(face)) = (ctx.current_ability, ctx.face) else {
        return Err(failure());
    };
    if ctx.schema_version != 6
        || !ctx.is_current_face(ability)
        || ctx.record.is_multiface()
        || face.oracle_text != ctx.record.oracle_text
        || ctx.has_instruction_children()
        || ctx.current_instruction_index != Some(0)
        || ![
            "casting.lifecycle.airbend_exile_incarnation",
            "target.revalidate_resolution",
            "zone.change.destination_replacement",
            "zone.move.fixed_public_set",
        ]
        .into_iter()
        .all(|cap| ability.has_capability(cap))
    {
        return Err(failure());
    }
    let version = effect
        .get("airbend_selected_permanents")
        .and_then(Value::as_u64)
        .ok_or_else(failure)?;
    if effect != &json!({"op":"exile_all","cards":"$targets","airbend_selected_permanents":version})
    {
        return Err(failure());
    }
    let line = ability
        .source_line()
        .and_then(|line| line.checked_sub(1))
        .ok_or_else(failure)?;
    let printed = face
        .oracle_text
        .lines()
        .nth(line as usize)
        .ok_or_else(failure)?;
    let key = format!("{}:{}", ctx.record.oracle_id, ability.ability_id);
    if ability.key != key {
        return Err(failure());
    }
    let entry = ability.event == "permanent.enter.self"
        && ability.active_zone == "battlefield"
        && ability.event_condition.is_none()
        && ability.trigger_limit.is_none()
        && ability.ability_id == format!("trigger:front:n{}", line + 1)
        && ability.effects.as_slice() == std::slice::from_ref(effect)
        && ctx.current_mode.is_none()
        && ability.has_capability("trigger.event.normalized_zone_change");
    let spell = ability.event == "resolve"
        && ability.active_zone == "stack"
        && ability.ability_id == "spell:front"
        && ability.event_condition.is_none();
    let (subjects, target_schema, cap) = match version {
        1 if entry => {
            let following =
                " enters, airbend any number of other target nonland permanents you control.";
            let printed = printed.strip_suffix(PLURAL).unwrap_or(printed);
            let subject = printed
                .strip_prefix("When ")
                .and_then(|text| text.strip_suffix(following));
            let short_name = face.name.split_once(',').map(|(short, _)| short);
            if subject != Some(face.name.as_str()) && (subject.is_none() || subject != short_name) {
                return Err(failure());
            }
            (
                AirbendSubjects::OtherControlledNonlands,
                json!({
                    "categories":["permanent"],"controller_relation":"you","source_exclusion":true,
                    "count_parameter":{"parameter":"any_number","schema_version":2,"selection":"up_to"},
                    "types_none":["land"],"zones":["battlefield"],
                }),
                "keyword_action.airbend_targeted_permanent_set",
            )
        }
        2 if entry
            && matches!(
                printed.strip_suffix(SINGULAR).unwrap_or(printed),
                "When this Equipment enters, airbend up to one target creature."
                    | "When this enchantment enters, airbend up to one target creature."
            ) =>
        {
            (
                AirbendSubjects::OptionalCreature,
                json!({
                    "categories":["permanent"],"types_any":["creature"],"up_to":1,"zones":["battlefield"],
                }),
                "keyword_action.airbend_optional_creature_entry",
            )
        }
        3 if entry => {
            let following = " enters, airbend another target creature.";
            let printed = printed.strip_suffix(SINGULAR).unwrap_or(printed);
            let subject = printed
                .strip_prefix("When ")
                .and_then(|text| text.strip_suffix(following));
            let short_name = face.name.split_once(',').map(|(short, _)| short);
            if subject != Some(face.name.as_str()) && (subject.is_none() || subject != short_name) {
                return Err(failure());
            }
            (
                AirbendSubjects::OtherCreature,
                json!({
                    "categories":["permanent"],"types_any":["creature"],"source_exclusion":true,
                    "count":1,"zones":["battlefield"],
                }),
                "keyword_action.airbend_other_creature_entry",
            )
        }
        4 if spell
            && ctx.current_mode.is_none()
            && printed.strip_suffix(SINGULAR).unwrap_or(printed)
                == "Airbend target nonland permanent."
            && face.oracle_text.lines().nth(line as usize + 1) == Some("Draw a card.")
            && matches!(ability.effects.as_slice(), [first, draw] if first == effect
                && *draw == json!({"op":"draw","count":1,"player":"$controller","private":true})) =>
        {
            (
                AirbendSubjects::Nonland,
                json!({
                    "categories":["permanent"],"types_none":["land"],"count":1,"zones":["battlefield"],
                }),
                "keyword_action.airbend_targeted_permanent_set",
            )
        }
        5 if spell
            && ctx.current_mode == Some(1)
            && ability.has_capability("choice.modal.fixed_one")
            && printed == "Choose one —"
            && face.oracle_text.lines().nth(line as usize + 1)
                == Some("• Destroy target attacking creature.")
            && face
                .oracle_text
                .lines()
                .nth(line as usize + 2)
                .is_some_and(|text| {
                    text.strip_suffix(SINGULAR).unwrap_or(text)
                        == "• Airbend target creature you control."
                }) =>
        {
            (
                AirbendSubjects::ControlledCreature,
                json!({
                    "categories":["permanent"],"controller_relation":"you","types_any":["creature"],
                    "count":1,"zones":["battlefield"],
                }),
                "keyword_action.airbend_modal_controlled_creature",
            )
        }
        _ => return Err(failure()),
    };
    let declaration = if subjects == AirbendSubjects::ControlledCreature {
        ability
            .target_schema
            .as_ref()
            .and_then(|schema| schema.pointer("/modes/mode_2"))
    } else {
        ability.target_schema.as_ref()
    };
    let declaration = declaration.ok_or_else(failure)?;
    let expected_declaration = if subjects == AirbendSubjects::ControlledCreature {
        let mut expected = target_schema.clone();
        expected["effects"] = json!([effect]);
        expected["mechanics"] = json!(["cr-115-targets"]);
        expected
    } else {
        target_schema.clone()
    };
    if !ability.has_capability(cap) || declaration != &expected_declaration {
        return Err(failure());
    }
    match subjects {
        AirbendSubjects::OtherControlledNonlands | AirbendSubjects::OptionalCreature => {
            if !targets.is_empty() || lower_target_groups(ctx, &target_schema)?.as_slice() != groups
            {
                return Err(failure());
            }
        }
        _ if groups.is_empty() && lower_targets(ctx, &target_schema)?.as_slice() == targets => {}
        _ => return Err(failure()),
    }
    Ok(Operation::AirbendTargets { subjects })
}

#[cfg(test)]
mod tests {
    use super::*;
    use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord, FaceIR};

    #[test]
    fn airbend_optional_entry_binds_only_its_printed_creature_group() {
        let effect = json!({"op":"exile_all","cards":"$targets","airbend_selected_permanents":2});
        let schema = json!({
            "categories":["permanent"],"types_any":["creature"],"up_to":1,"zones":["battlefield"],
        });
        let mut record = CardRecord {
            oracle_id: "00000000-0000-4000-8000-000000000001".into(),
            name: "Airbend Enchantment Fixture".into(),
            layout: "normal".into(),
            oracle_text: "When this enchantment enters, airbend up to one target creature.".into(),
            ..Default::default()
        };
        let ability = AbilityIR {
            ability_id: "trigger:front:n1".into(),
            key: format!("{}:trigger:front:n1", record.oracle_id),
            face_id: Some("front".into()),
            event: "permanent.enter.self".into(),
            active_zone: "battlefield".into(),
            provenance: json!({"source_span":{"line":1}}),
            effects: vec![effect.clone()],
            target_schema: Some(schema.clone()),
            capability_dependencies: [
                "casting.lifecycle.airbend_exile_incarnation",
                "target.revalidate_resolution",
                "zone.change.destination_replacement",
                "zone.move.fixed_public_set",
                "trigger.event.normalized_zone_change",
                "keyword_action.airbend_optional_creature_entry",
            ]
            .into_iter()
            .map(str::to_owned)
            .collect(),
            ..Default::default()
        };
        let mut program = CardProgram {
            faces: vec![FaceIR {
                face_id: "front".into(),
                name: record.name.clone(),
                oracle_text: record.oracle_text.clone(),
                ..Default::default()
            }],
            abilities: vec![ability],
            ..Default::default()
        };
        let check =
            |record: &CardRecord, program: &CardProgram, candidate: &Value, schema: &Value| {
                let ctx = LoweringContext::new(record, program, 6)
                    .for_ability(&program.abilities[0])
                    .unwrap()
                    .for_instruction(0);
                let groups = lower_target_groups(&ctx, schema).unwrap();
                lower(&ctx, candidate, &[], &groups, &|_, _| unreachable!("test uses groups"))
            };
        assert_eq!(
            check(&record, &program, &effect, &schema).unwrap(),
            Operation::AirbendTargets {
                subjects: AirbendSubjects::OptionalCreature
            }
        );
        let mut mandatory = schema.clone();
        mandatory.as_object_mut().unwrap().remove("up_to");
        mandatory["count"] = json!(1);
        assert!(check(&record, &program, &effect, &mandatory).is_err());
        let mut paid_owner = effect.clone();
        paid_owner["airbend_selected_permanents"] = json!(6);
        assert!(check(&record, &program, &paid_owner, &schema).is_err());
        record.oracle_text = record
            .oracle_text
            .replace("creature.", "nonland permanent.");
        program.faces[0].oracle_text = record.oracle_text.clone();
        assert!(check(&record, &program, &effect, &schema).is_err());
    }
}
