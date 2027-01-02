use super::*;
use super::layouts_extra::*;
use np_card_program::artifacts::*;
use serde_json::{Value, json};

const CAP_SHARED_TYPE_DOORS: &str = "permanent.shared_type_doors.lifecycle";
const CAP_ROOM_UNLOCK_EVENT: &str = "trigger.event.room_unlock";
const SHARED_TYPE_FORM_NAME: &str = "shared_type_split_permanent";

fn two_face_record(
    layout: &str,
    left: FaceIR,
    right: FaceIR,
    keywords: Vec<&str>,
) -> (CardRecord, CardProgram) {
    let full_name = format!("{} // {}", left.name, right.name);
    let record = CardRecord {
        oracle_id: "oracle-2".to_string(),
        name: full_name,
        layout: layout.to_string(),
        keywords: keywords.into_iter().map(str::to_string).collect(),
        faces: vec![left.clone(), right.clone()],
        ..CardRecord::default()
    };
    let program = CardProgram {
        oracle_id: "oracle-2".to_string(),
        faces: vec![left, right],
        ..CardProgram::default()
    };
    (record, program)
}


    #[test]
    fn room_manifest_keyword_requires_matching_door_source_and_counter_count() {
        for (line, count) in [
            ("When you unlock this door, manifest dread.", None),
            ("When you unlock this door, manifest dread, then put a +1/+1 counter on that creature.", Some(1)),
            ("When you unlock this door, manifest dread, then put three +1/+1 counters on that creature.", Some(3)),
        ] {
            let face = |name: &str, text: &str| FaceIR {
                face_id: name.into(), name: name.into(), oracle_text: text.into(),
                type_line: "Enchantment — Room".into(), mana_cost: Some("{2}{U}".into()),
                ..Default::default()
            };
            let (record, mut program) =
                two_face_record("split", face("Left Door", ""), face("Right Door", line), vec![]);
            let mut effect = json!({"op":"manifest_card","mode":"dread","player":"$controller"});
            let operation = if let Some(count) = count {
                effect["manifest_result_counters"] = json!({"schema_version":1,"count":count});
                Operation::ManifestDreadWithCounters { count }
            } else {
                Operation::ManifestDread
            };
            let source = AbilityIR {
                key: format!("{}:trigger:Right Door:n1", record.oracle_id),
                ability_id: "trigger:Right Door:n1".into(),
                face_id: Some("Right Door".into()),
                active_zone: "battlefield".into(), event: EVENT_ROOM_DOOR_UNLOCKED.into(),
                trust_level: "trusted".into(),
                provenance: json!({"source_span":{"line":1}}),
                event_condition: Some(json!({"all":[
                    {"field":"card","op":"eq","value":"$source.ref"},
                    {"field":"actor","op":"eq","value":"$source.controller"},
                    {"field":"door","op":"eq","value":"Right Door"}
                ]})),
                effects: vec![effect],
                capability_dependencies: [
                    CAP_SHARED_TYPE_DOORS, CAP_ROOM_UNLOCK_EVENT, "trigger.effect.fixed_event",
                    "keyword_action.manifest.card", "keyword_action.manifest_dread",
                    "keyword_action.manifest.result_counters",
                ].into_iter().map(str::to_owned).collect(),
                ..Default::default()
            };
            let lowered = crate::lowering::make_ability(
                source.key.clone(),
                AbilityKind::Triggered { event: TriggerEvent::SelfRoomUnlocked {
                    door: Some(np_game_types::object::RoomDoor::Right),
                }},
                vec![], vec![operation], None, vec![], None,
            );
            program.abilities = vec![source];
            let expected = BTreeSet::from(["manifest".into(), "manifest dread".into()]);
            let check = |program: &CardProgram, rule: &_, face: &str, expected: &BTreeSet<String>| {
                let mut actual = BTreeSet::new();
                crate::lowering::keyword_dispatch::reconcile(
                    &record, program, "Left Door", face, std::slice::from_ref(rule),
                    &[], expected, &mut actual, &crate::lowering::keyword_dispatch_hooks(),
                );
                actual
            };
            assert_eq!(check(&program, &lowered, "Right Door", &expected), expected);
            assert!(check(&program, &lowered, "Left Door", &expected).is_empty());
            assert!(check(&program, &lowered, "Right Door", &BTreeSet::from(["manifest".into()])).is_empty());

            let mut wrong_count = lowered.clone();
            wrong_count.instructions = vec![Operation::ManifestDreadWithCounters { count: 2 }];
            assert!(check(&program, &wrong_count, "Right Door", &expected).is_empty());
            program.abilities[0].event_condition.as_mut().unwrap()["all"][2]["value"] = json!("Left Door");
            assert!(check(&program, &lowered, "Right Door", &expected).is_empty());
        }
    }

    fn room_test_face(name: &str) -> FaceIR {
        FaceIR {
            face_id: name.into(), name: name.into(), colors: vec!["R".into()],
            type_line: "Enchantment — Room".into(), mana_cost: Some("{2}{R}".into()),
            ..Default::default()
        }
    }

    fn room_test_discount(record: &CardRecord) -> AbilityIR {
        AbilityIR {
            key: format!("{}:static:Second Door:n1", record.oracle_id),
            ability_id: "static:Second Door:n1".into(),
            face_id: Some("Second Door".into()), active_zone: "battlefield".into(),
            event: "cast.cost".into(), trust_level: "trusted".into(),
            capability_dependencies: vec!["casting.alternative_cost.turn_limited_battlefield_grant".into()],
            handlers: vec![json!({
                "handler_id":"casting.alternative-cost.fixed-battlefield-grant.v1",
                "event":"cast.cost","schema_version":1,"requires_complete_card_program":true,
                "grant":{
                    "mana":{"W":0,"U":0,"B":0,"R":0,"G":0,"C":0,"GENERIC":0},
                    "origin":"exile","without_mana_cost":true,"schema_version":2,
                    "turn_limited_scope":"exiled_spell",
                    "predicate":{"colors_all":[],"colors_any":[],"controller":null,"exclude_ref":null,
                        "excluded_types":[],"include_phased_out":false,"keywords_all":[],"known_to_actor":null,
                        "owner":null,"subtypes_all":[],"supertypes_all":[],"tapped":null,"token":null,
                        "types_all":[],"types_any":[],"zones":[]}
                }
            })],
            ..Default::default()
        }
    }

    #[test]
    fn room_exile_discount_requires_an_executable_cast_carrier() {
        let (record, program) = two_face_record("split",
            room_test_face("First Door"), room_test_face("Second Door"), vec![]);
        let mut ability = room_test_discount(&record);
        let ctx = LoweringContext::new(&record, &program, 6);
        let lower = |source: &crate::lowering::AbilityIR| crate::lowering::cast_permissions::lower_cast_permission(&ctx, source);
        assert!(lower(&ability).unwrap_err().message.contains("committed per-source turn use"));
        ability.handlers[0]["grant"]["schema_version"] = json!(9);
        assert!(lower(&ability).unwrap_err().message.contains("outside 1/2"));
    }

    #[test]
    fn blocked_room_discount_preserves_marker_and_independent_door_finding() {
        use crate::lowering::context::CardStatus;

        for (origin, scope, diagnostic, event, operation) in [
            ("exile", "exiled_spell", "zero-mana exile casting", "step.begin", "library"),
            ("hand", "own_turn_hand_life", "own-turn hand casting for life equal to mana value",
                EVENT_ROOM_DOOR_UNLOCKED, "targeted_damage_with_excess_life_gain"),
        ] {
            let (mut record, mut program) = two_face_record("split",
                room_test_face("First Door"), room_test_face("Second Door"), vec![]);
            record.color_identity = vec!["R".into()];
            record.commander_legal = true;
            program.trust_level = "trusted".into();

            let mut discount = room_test_discount(&record);
            discount.handlers[0]["grant"]["origin"] = json!(origin);
            discount.handlers[0]["grant"]["turn_limited_scope"] = json!(scope);
            let descriptor = json!({
                "kind":SHARED_TYPE_FORM_NAME, "schema_version":1, "faces":["First Door","Second Door"]
            });
            let marker = AbilityIR {
                key: format!("{}:static:First Door:shared-type-doors", record.oracle_id),
                ability_id: "static:First Door:shared-type-doors".into(),
                face_id: Some("First Door".into()), event: "intrinsic_ability".into(),
                active_zone: "all".into(), trust_level: "trusted".into(),
                capability_dependencies: vec![CAP_SHARED_TYPE_DOORS.into()],
                event_condition: Some(json!({"card_form_rule":descriptor})),
                provenance: json!({
                    "template_id":SHARED_TYPE_FORM_NAME,"source_kind":"type_line",
                    "source_span":{"line":1},"card_form_descriptor":descriptor
                }),
                ..Default::default()
            };
            let mut independent = AbilityIR {
                key: format!("{}:trigger:First Door:n1", record.oracle_id),
                ability_id: "trigger:First Door:n1".into(), face_id: Some("First Door".into()),
                event: event.into(), active_zone: "battlefield".into(), trust_level: "trusted".into(),
                provenance: json!({"source_span":{"line":1}}),
                capability_dependencies: vec!["trigger.effect.fixed_event".into(), "trigger.placement.apnap".into()],
                coverage: vec!["generated_oracle_ir".into(), "triggered_ability".into(),
                    "current_ability_fragment_required".into(), "fixed-typed-event-effect-trigger".into()],
                ..Default::default()
            };
            if event == EVENT_ROOM_DOOR_UNLOCKED {
                independent.event_condition = Some(json!({"all":[
                    {"field":"card","op":"eq","value":"$source.ref"},
                    {"field":"actor","op":"eq","value":"$source.controller"},
                    {"field":"door","op":"eq","value":"First Door"}
                ]}));
                independent.provenance["template_id"] = json!("fixed-typed-effect-public-room-door-trigger-v1");
                independent.capability_dependencies.extend([
                    CAP_ROOM_UNLOCK_EVENT, CAP_SHARED_TYPE_DOORS, "damage.amount.positive",
                    "damage.result.committed_excess_life", "damage.result.multitype_permanent",
                    "damage.source.stack_current_or_lki", "life.change.effect", "target.revalidate_resolution",
                ].into_iter().map(str::to_owned));
                independent.target_schema = Some(json!({
                    "categories":["permanent"],"controller_relation":"opponent","count":1,
                    "types_any":["creature"],"zones":["battlefield"]
                }));
                independent.effects = vec![json!({"op":"damage","source":"$source","target":"$target.0",
                    "amount":6,"committed_excess_life_version":1})];
            } else {
                independent.event_condition = Some(json!({"all":[
                    {"field":"player","op":"eq","value":"$source.controller"},
                    {"field":"step","op":"eq","value":"upkeep"}
                ]}));
                independent.provenance["template_id"] = json!("fixed-typed-effect-step-trigger-v1");
                independent.capability_dependencies.push("zone.impulse_access.fixed".into());
                independent.effects = vec![json!({"op":"fixed_impulse_access","player":"$controller",
                    "count":1,"duration":"until_end_of_turn"})];
            }
            // Process the unsupported component first to catch premature termination.
            program.abilities = vec![discount, marker, independent];
            let output = crate::lowering::lower_card_record(&record, &program, 6);
            assert_eq!(output.status, CardStatus::BlockedNative);
            assert!(output.card.is_none() && output.derivatives.is_empty());
            assert!(output.card_issue.as_deref().is_some_and(|reason| reason.contains(diagnostic)));
            let [bad, shared, supported] = output.findings.as_slice() else {
                panic!("expected all three source findings: {:?}", output.findings);
            };
            assert_eq!(bad.status, CardStatus::BlockedNative);
            assert!(bad.native_kind.is_none() && bad.native_ops.is_empty());
            assert_eq!(shared.status, CardStatus::Lowered);
            assert_eq!(supported.status, CardStatus::Lowered);
            assert_eq!(supported.native_ops, [operation]);
        }
    }

    #[test]
    fn checked_room_sources_authorize_private_effects_on_the_printed_door() {
        use np_card_program::artifacts::LibraryInstruction;
        let door = |name: &str, cost: &str| FaceIR {
            face_id: name.into(),
            name: name.into(),
            type_line: "Enchantment — Room".into(),
            mana_cost: Some(cost.into()),
            ..Default::default()
        };
        let (record, program) =
            two_face_record("split", door("First Door", "{1}{U}"), door("Second Door", "{3}{U}"), vec![]);
        let mut ability = AbilityIR {
            key: format!("{}:trigger:Second Door:n1", record.oracle_id),
            ability_id: "trigger:Second Door:n1".into(),
            face_id: Some("Second Door".into()),
            event: EVENT_ROOM_DOOR_UNLOCKED.into(),
            active_zone: "battlefield".into(),
            trust_level: "trusted".into(),
            provenance: json!({"source_span":{"line":1}}),
            event_condition: Some(json!({"all":[
                {"field":"card","op":"eq","value":"$source.ref"},
                {"field":"actor","op":"eq","value":"$source.controller"},
                {"field":"door","op":"eq","value":"Second Door"}
            ]})),
            capability_dependencies: [
                CAP_SHARED_TYPE_DOORS, CAP_ROOM_UNLOCK_EVENT, "trigger.effect.fixed_event",
                "library.surveil.fixed_controller", "keyword_action.manifest.card",
                "keyword_action.manifest_dread", "keyword_action.manifest.result_counters",
                "library.search.fixed_to_battlefield",
            ].into_iter().map(str::to_owned).collect(),
            ..Default::default()
        };
        let run = |current: &AbilityIR, effect: &Value| {
            let ctx = LoweringContext::new(&record, &program, 6)
                .for_ability(current).unwrap().for_instruction(0);
            crate::lowering::instructions::lower_instruction(&ctx, effect, &[])
        };
        let surveil = json!({"op":"surveil","player":"$controller","count":2});
        ability.effects = vec![surveil.clone()];
        assert_eq!(run(&ability, &surveil).unwrap(), Operation::Library {
            instruction: LibraryInstruction::Surveil {count:2},
        });
        let search = json!({"op":"search","zone":"library","count":{"minimum":1,"maximum":1},
            "selector":{"types":["land"],"supertypes":["basic"]},"destination":"battlefield",
            "enters_tapped_override":true,"shuffle_after":true});
        ability.effects = vec![search.clone()];
        assert!(matches!(run(&ability, &search).unwrap(), Operation::Library { .. }));
        let manifest = json!({"op":"manifest_card","player":"$controller","mode":"dread",
            "manifest_result_counters":{"schema_version":1,"count":3}});
        ability.effects = vec![manifest.clone()];
        assert_eq!(run(&ability, &manifest).unwrap(), Operation::ManifestDreadWithCounters {count:3});
        let mut zero = manifest.clone();
        zero["manifest_result_counters"]["count"] = json!(0);
        assert!(run(&ability, &zero).is_err());

        let target = json!({"categories":["permanent"],"zones":["battlefield"],
            "types_any":["creature"],"up_to":2});
        let counters = json!({"op":"place_counters_on_targets","source":"$source","cards":"$targets",
            "amount":1,"maximum_targets":2,"counter":"+1/+1"});
        let mut counter_ability = ability.clone();
        counter_ability.effects = vec![counters.clone()];
        counter_ability.target_schema = Some(target.clone());
        counter_ability.capability_dependencies = [
            CAP_SHARED_TYPE_DOORS, CAP_ROOM_UNLOCK_EVENT, "target.revalidate_resolution",
            "counter.producer.fixed_event_trigger", "counter.producer.fixed_permanent_target_set_effect",
        ].into_iter().map(str::to_owned).collect();
        let counter_ctx = LoweringContext::new(&record, &program, 6)
            .for_ability(&counter_ability).unwrap().for_instruction(0);
        let groups = crate::lowering::targets::lower_target_groups(&counter_ctx, &target).unwrap();
        assert!(matches!(crate::lowering::instructions::lower_instruction_with_groups(
            &counter_ctx, &counters, &[], &groups, &mut vec![]).unwrap(),
            Operation::AddCountersToTargets { up_to: Some(2), .. }));
        assert!(crate::lowering::instructions::lower_instruction_with_groups(
            &counter_ctx, &counters, &[], &[], &mut vec![]).is_err());
        ability.event_condition.as_mut().unwrap()["all"][2]["value"] = json!("First Door");
        assert!(run(&ability, &manifest).is_err());
        ability.effects = vec![surveil.clone()];
        assert!(run(&ability, &surveil).is_err());
    }
