//! Printed Haunt requires its actual exile link and matched entry/death programs.

use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord};
use np_card_program::artifacts::{AbilityDefinition, AbilityKind, Operation, TriggerEvent};
use np_card_program::event_spec::{
    Cardinality, SourceRoster, SubjectRelation, Timing, ZoneTiming,
};
use serde_json::json;

pub fn proves_printed_haunt(
    record: &CardRecord,
    program: &CardProgram,
    face_id: &str,
    native: &[AbilityDefinition],
    heading_face_oracle_text: for<'a> fn(&'a CardRecord, &str, &str) -> Option<&'a str>,
) -> bool {
    if record.layout != "normal" || face_id != "front" {
        return false;
    }
    let Some(text) = heading_face_oracle_text(record, face_id, face_id) else {
        return false;
    };
    let owns = |source: &AbilityIR| {
        source.resolved_face_id() == Some(face_id)
            && source.key == format!("{}:{}", record.oracle_id, source.ability_id)
    };
    let unique_native = |source: &AbilityIR| {
        let mut candidates = native.iter().filter(|candidate| candidate.id == source.key);
        let first = candidates.next()?;
        candidates.next().is_none().then_some(first)
    };
    let lines = |line: u32| {
        line.checked_sub(1)
            .and_then(|index| text.lines().nth(index as usize))
    };
    let mut setup_sources = program.abilities.iter().filter(|source| {
        owns(source)
            && source.event == "permanent.graveyard.self"
            && source.active_zone == "battlefield"
            && source.has_coverage("haunt")
            && source.has_capability("trigger.keyword.haunt")
            && source.effects.as_slice()
                == [json!({
                    "op":"move_if_in_zone", "card":"$target.0", "permanent_haunt_version":1
                })]
    });
    let Some(source) = setup_sources.next() else {
        return false;
    };
    let Some(setup_line) = source.source_line() else {
        return false;
    };
    if setup_sources.next().is_some()
        || !lines(setup_line).is_some_and(|line| {
            line.trim() == "Haunt"
                || line.trim().strip_prefix("Haunt (").is_some_and(|reminder| {
                    reminder.ends_with(')')
                        && reminder.starts_with(
                            "When this creature dies, exile it haunting target creature.",
                        )
                })
        }) || !unique_native(source).is_some_and(|setup| {
        matches!(
            setup.instructions.as_slice(),
            [Operation::Haunt { target: 0 }]
        ) && matches!(&setup.kind, AbilityKind::Triggered { event: TriggerEvent::Subscription(sub) }
        if sub.source == SourceRoster::Battlefield && sub.cardinality == Cardinality::EachMember
            && sub.limit.is_none() && sub.intervening.is_none()
            && matches!(sub.timing, Timing::Zone {
                transition: ZoneTiming::PutIntoGraveyard, subject: SubjectRelation::Source, ..
            }))
    }) {
        return false;
    }
    let mut linked_sources = program.abilities.iter().filter(|source| {
        owns(source)
            && source.event == "permanent.graveyard"
            && source.active_zone == "exile"
            && source.has_coverage("identity_pinned_exiled_haunt_link")
            && source.event_condition.as_ref()
                == Some(&json!({
                    "field":"haunted_permanent_departure", "op":"eq", "value":true
                }))
    });
    let Some(linked_source) = linked_sources.next() else {
        return false;
    };
    let Some(line) = linked_source.source_line() else {
        return false;
    };
    let Some(linked) = unique_native(linked_source) else {
        return false;
    };
    if linked_sources.next().is_some()
        || line == setup_line
        || !lines(line).is_some_and(|line| {
            line.to_ascii_lowercase()
                .contains(" or the creature it haunts dies,")
        })
        || linked.kind
            != (AbilityKind::Triggered {
                event: TriggerEvent::HauntedPermanentDied,
            })
    {
        return false;
    }
    let mut entries = program.abilities.iter().filter(|source| {
        owns(source)
            && source.source_line() == Some(line)
            && source.event == "permanent.enter.self"
            && source.active_zone == "battlefield"
            && source.effects == linked_source.effects
            && source.modes == linked_source.modes
            && source.target_schema == linked_source.target_schema
    });
    let Some(entry) = entries.next().and_then(unique_native) else {
        return false;
    };
    entries.next().is_none()
        && entry.kind
            == (AbilityKind::Triggered {
                event: TriggerEvent::SelfEnteredBattlefield,
            })
        && entry.targets == linked.targets
        && entry.target_groups == linked.target_groups
        && (entry.instructions == linked.instructions
            || matches!(
                (entry.instructions.as_slice(), linked.instructions.as_slice()),
                ([Operation::CreateToken { count: left, recipient: None, tapped: false, attacking: false, cleanup: None, .. }],
                 [Operation::CreateToken { count: right, recipient: None, tapped: false, attacking: false, cleanup: None, .. }])
                    if *left > 0 && left == right
            ))
        && entry.modes == linked.modes
        && entry.mode_count == linked.mode_count
        && entry.min_modes == linked.min_modes
        && entry.max_modes == linked.max_modes
        && entry.allow_repeat_modes == linked.allow_repeat_modes
}

#[cfg(test)]
mod tests {
    use super::*;
    use np_card_program::artifacts::{ObjectPredicate, TargetRequirement};
    use np_card_program::event_spec::Subscription;
    use np_game_types::object::Zone;

    #[test]
    fn printed_haunt_closure_requires_the_original_link_and_matching_body() {
        let record = CardRecord {
            oracle_id: "fixture".into(),
            layout: "normal".into(),
            oracle_text: "Haunt (When this creature dies, exile it haunting target creature.)
When this creature enters or the creature it haunts dies, draw a card."
                .into(),
            ..Default::default()
        };
        let raw = |id: &str, zone: &str, event: &str, line, effects| AbilityIR {
            key: format!("fixture:{id}"),
            ability_id: id.into(),
            face_id: Some("front".into()),
            active_zone: zone.into(),
            event: event.into(),
            effects,
            provenance: json!({"source_span": {"line": line}}),
            ..Default::default()
        };
        let mut setup = raw(
            "setup",
            "battlefield",
            "permanent.graveyard.self",
            1,
            vec![json!({"op":"move_if_in_zone","card":"$target.0","permanent_haunt_version":1})],
        );
        setup.coverage = vec!["haunt".into()];
        setup.capability_dependencies = vec!["trigger.keyword.haunt".into()];
        let body = vec![json!({"op":"draw","player":"$controller","count":1,"private":true})];
        let entry = raw(
            "entry",
            "battlefield",
            "permanent.enter.self",
            2,
            body.clone(),
        );
        let mut linked = raw("linked", "exile", "permanent.graveyard", 2, body);
        linked.coverage = vec!["identity_pinned_exiled_haunt_link".into()];
        linked.event_condition =
            Some(json!({"field":"haunted_permanent_departure","op":"eq","value":true}));
        let program = CardProgram {
            abilities: vec![setup, entry, linked],
            ..Default::default()
        };
        let lower = |id, event, targets, instructions| AbilityDefinition {
            id,
            kind: AbilityKind::Triggered { event },
            targets,
            instructions,
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        };
        let definitions = vec![
            lower(
                "fixture:setup".into(),
                TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    cardinality: Cardinality::EachMember,
                    timing: Timing::Zone {
                        transition: ZoneTiming::PutIntoGraveyard,
                        subject: SubjectRelation::Source,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            ..Default::default()
                        },
                        token: None,
                        mana_value_at_most: None,
                        equipped: None,
                    },
                    limit: None,
                    intervening: None,
                }),
                vec![TargetRequirement::Creature],
                vec![Operation::Haunt { target: 0 }],
            ),
            lower(
                "fixture:entry".into(),
                TriggerEvent::SelfEnteredBattlefield,
                Vec::new(),
                vec![Operation::Draw { amount: 1 }],
            ),
            lower(
                "fixture:linked".into(),
                TriggerEvent::HauntedPermanentDied,
                Vec::new(),
                vec![Operation::Draw { amount: 1 }],
            ),
        ];
        fn test_heading_text<'a>(record: &'a CardRecord, face_id: &str, primary: &str) -> Option<&'a str> {
            (record.faces.is_empty() && face_id == primary).then_some(record.oracle_text.as_str())
        }
        assert!(proves_printed_haunt(
            &record,
            &program,
            "front",
            &definitions,
            test_heading_text
        ));
        let mut wrong = definitions.clone();
        wrong[2].instructions = vec![Operation::Draw { amount: 2 }];
        assert!(!proves_printed_haunt(&record, &program, "front", &wrong, test_heading_text));
        let mut moved = program;
        moved.abilities[0].provenance["source_span"]["line"] = json!(2);
        assert!(!proves_printed_haunt(
            &record,
            &moved,
            "front",
            &definitions,
            test_heading_text
        ));
    }
}
