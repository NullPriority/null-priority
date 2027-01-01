#![cfg(feature = "native-game")]

use std::path::Path;

use _np_rules_native::game::artifacts::quantity::{
    ConditionSubject, PublicCondition, QueryDomain, QueryQuantity, QueryReduction, TurnMetric,
    ZoneScope,
};
use _np_rules_native::game::artifacts::{
    AbilityKind, CardType, CastPermission, ControllerRelation, Keyword, ObjectPredicate,
};
use _np_rules_native::game::state::Zone;
use np_lowering::lowering::{
    AbilityIR, CardProgram, CardRecord, CardStatus, FaceIR, lower_card_record,
    project::{ProjectionInput, decode_capture_value},
};
use serde_json::{Value, json};

#[derive(Clone, Copy)]
enum FlashCase {
    Crime,
    DistinctManaValues,
    ControlledSubtype { subtype: &'static str, land: bool },
}

const CASES: [(&str, FlashCase); 5] = [
    ("Take for a Ride", FlashCase::Crime),
    ("Graveyard Shift", FlashCase::DistinctManaValues),
    (
        "Crashing Tide",
        FlashCase::ControlledSubtype {
            subtype: "merfolk",
            land: false,
        },
    ),
    (
        "Colossal Rattlewurm",
        FlashCase::ControlledSubtype {
            subtype: "desert",
            land: true,
        },
    ),
    (
        "Supernatural Rescue",
        FlashCase::ControlledSubtype {
            subtype: "spirit",
            land: false,
        },
    ),
];

#[test]
fn captured_conditional_flash_requires_three_matching_scopes() {
    for (_, case) in CASES {
        assert_three_scopes(synthetic_card(case), case);
    }
}

#[test]
#[ignore = "requires the five original compiler captures in NP_CONDITIONAL_FLASH_CAPTURES"]
fn original_conditional_flash_captures_when_supplied() {
    let path = std::env::var_os("NP_CONDITIONAL_FLASH_CAPTURES").expect("external Flash captures");
    let path = Path::new(&path);
    let contents = std::fs::read_to_string(path).expect("read external conditional Flash captures");
    let mut remaining = CASES.to_vec();
    for (row, text) in contents.lines().enumerate() {
        let input =
            decode_capture_value(serde_json::from_str(text).unwrap(), path, row + 1).unwrap();
        let index = remaining
            .iter()
            .position(|(name, _)| *name == input.record.name)
            .unwrap_or_else(|| {
                panic!(
                    "unexpected or duplicate conditional Flash capture {}",
                    input.record.name
                )
            });
        let (_, case) = remaining.remove(index);
        assert_three_scopes(input, case);
    }
    assert!(remaining.is_empty(), "missing conditional Flash captures");
}

fn public_fact(fact: &str, amount: u8) -> Value {
    json!({
        "schema_version": 4, "kind": "public_fact_at_least", "amount": amount,
        "fact": fact, "fact_parameter": null, "counter_name": null,
        "predicate": null, "quantity": null,
    })
}

fn controlled_subtype(subtype: &str, land: bool) -> Value {
    let required_types: Vec<&str> = land.then_some("land").into_iter().collect();
    json!({
        "schema_version": 2, "kind": "query_count_at_least", "amount": 1,
        "counter_name": null, "predicate": null, "quantity": {
            "schema_version": 1, "scope": "controller_zone", "counter_name": null,
            "exclude_attached_object": false, "exclude_source": false, "query": {
                "zones": ["battlefield"], "types_all": required_types, "types_any": [],
                "excluded_types": [], "subtypes_all": [subtype], "supertypes_all": [],
                "colors_all": [], "colors_any": [], "keywords_all": [], "token": null,
                "tapped": null, "owner": null, "controller": null, "exclude_ref": null,
                "known_to_actor": null, "include_phased_out": false,
            },
        },
    })
}

fn synthetic_card(case: FlashCase) -> ProjectionInput {
    const ID: &str = "6a09e667-f3bc-4708-a84c-a5e51f12f606";
    const NAME: &str = "Flash Fixture";
    const TEMPLATE: &str = "conditional-self-flash-v1";
    let (oracle_text, condition) = match case {
        FlashCase::Crime => (
            format!("{NAME} has flash as long as you've committed a crime this turn. (This condition counts committed actions.)"),
            public_fact("controller_committed_crime_this_turn", 1),
        ),
        FlashCase::DistinctManaValues => (
            "This spell has flash as long as there are five or more mana values among cards in your graveyard.".into(),
            public_fact("controller_graveyard_distinct_mana_values", 5),
        ),
        FlashCase::ControlledSubtype { subtype, land } => (
            format!("This spell has flash as long as you control a {subtype}."),
            controlled_subtype(subtype, land),
        ),
    };
    let mut capabilities = vec![
        "continuous.characteristics.fixed_public_state".into(),
        "timing.cast.conditional_self_flash".into(),
        "timing.cast.printed_flash".into(),
    ];
    if matches!(case, FlashCase::Crime) {
        capabilities.push("player.action.crime".into());
    }
    let ability = |suffix: &str, event: &str, zone: &str, handler: &str| {
        let ability_id = format!("static:front:n1{suffix}");
        let mut coverage = vec![
            "generated_oracle_ir".into(),
            "runtime_static_handler".into(),
        ];
        if !suffix.is_empty() {
            coverage.push("current_ability_fragment_required".into());
        }
        AbilityIR {
            key: format!("{ID}:{ability_id}"),
            ability_id,
            face_id: Some("front".into()),
            event: event.into(),
            active_zone: zone.into(),
            trust_level: "trusted".into(),
            capability_dependencies: capabilities.clone(),
            coverage,
            handlers: vec![json!({
                "handler_id": handler, "event": event, "schema_version": 1,
                "source_condition": condition,
            })],
            provenance: json!({
                "template_id": TEMPLATE,
                "source_span": { "start": 0, "end": oracle_text.chars().count(), "line": 1 },
            }),
            ..AbilityIR::default()
        }
    };
    let abilities = vec![
        ability(
            "",
            "cast.permission",
            "playable",
            "ability.static.conditional-flash.v1",
        ),
        ability(
            ":flash-keyword",
            "characteristics.evaluate",
            "battlefield",
            "continuous.ability.conditional-flash.v1",
        ),
        ability(
            ":flash-stack",
            "characteristics.evaluate",
            "stack",
            "continuous.ability.conditional-flash.v1",
        ),
    ];
    let record = CardRecord {
        oracle_id: ID.into(),
        name: NAME.into(),
        layout: "normal".into(),
        type_line: "Creature".into(),
        mana_cost: Some("{2}".into()),
        power: Some("2".into()),
        toughness: Some("2".into()),
        commander_legal: true,
        oracle_text,
        ..CardRecord::default()
    };
    let program = CardProgram {
        oracle_id: ID.into(),
        compiler_version: "oracle-ir-v2".into(),
        trust_level: "trusted".into(),
        oracle_source_hash: "a".repeat(64),
        rulings_source_hash: "b".repeat(64),
        fingerprint: "c".repeat(64),
        faces: vec![FaceIR {
            face_id: "front".into(),
            name: record.name.clone(),
            type_line: record.type_line.clone(),
            mana_cost: record.mana_cost.clone(),
            power: record.power.clone(),
            toughness: record.toughness.clone(),
            oracle_text: record.oracle_text.clone(),
            ..FaceIR::default()
        }],
        abilities,
        ..CardProgram::default()
    };
    ProjectionInput { record, program }
}

fn assert_three_scopes(input: ProjectionInput, case: FlashCase) {
    let projection = lower_card_record(&input.record, &input.program, 6);
    assert_eq!(
        projection.status,
        CardStatus::Lowered,
        "{}: {:?} {:?}",
        projection.name,
        projection.card_issue,
        projection.findings
    );
    let card = projection.card.unwrap();
    assert!(!card.keywords.contains(&Keyword::Flash));
    let condition = card
        .abilities
        .iter()
        .find_map(|ability| match &ability.kind {
            AbilityKind::CastPermission {
                permission: CastPermission::FlashIf { condition },
            } => Some(condition),
            _ => None,
        })
        .unwrap();
    assert_eq!(
        condition.as_ref(),
        &expected_condition(case),
        "{}",
        input.record.name
    );
    for scope in [Zone::Battlefield, Zone::Stack] {
        assert_eq!(
            card.abilities
                .iter()
                .filter(|ability| matches!(&ability.kind,
            AbilityKind::ConditionalFlashKeyword { scope: actual, condition: other }
                if *actual == scope && other == condition))
                .count(),
            1
        );
    }

    for drift in ["amount", "scope", "missing"] {
        let mut invalid = input.program.clone();
        let stack = invalid
            .abilities
            .iter()
            .position(|ability| ability.ability_id.ends_with(":flash-stack"))
            .unwrap();
        match drift {
            "amount" => {
                invalid.abilities[stack].handlers[0]["source_condition"]["amount"] = 9.into()
            }
            "scope" => invalid.abilities[stack].active_zone = "graveyard".into(),
            "missing" => {
                invalid.abilities.remove(stack);
            }
            _ => unreachable!(),
        }
        assert_eq!(
            lower_card_record(&input.record, &invalid, 6).status,
            CardStatus::BlockedNative,
            "{} accepted a changed {drift}",
            input.record.name
        );
    }

    if matches!(case, FlashCase::ControlledSubtype { land: true, .. }) {
        // Changing all three carriers together cannot erase or swap the Land term.
        for types in [serde_json::json!([]), serde_json::json!(["creature"])] {
            let mut invalid = input.program.clone();
            for ability in &mut invalid.abilities {
                if ability.template_id() == Some("conditional-self-flash-v1") {
                    ability.handlers[0]["source_condition"]["quantity"]["query"]["types_all"] =
                        types.clone();
                }
            }
            assert_eq!(
                lower_card_record(&input.record, &invalid, 6).status,
                CardStatus::BlockedNative,
                "Desert condition accepted types {types}",
            );
        }
    }
}

fn expected_condition(case: FlashCase) -> PublicCondition {
    let battlefield = |subtype: &str, types_all| ObjectPredicate {
        zones: vec![Zone::Battlefield],
        controller: ControllerRelation::ContextController,
        types_all,
        subtypes_all: vec![subtype.into()],
        ..ObjectPredicate::default()
    };
    let (domain, predicate, reduction, minimum) = match case {
        FlashCase::Crime => (
            QueryDomain::TurnHistory(TurnMetric::CommittedCrime {
                scope: ZoneScope::Controller,
            }),
            ObjectPredicate::default(),
            QueryReduction::Count,
            1,
        ),
        FlashCase::DistinctManaValues => (
            QueryDomain::Graveyard {
                scope: ZoneScope::Controller,
            },
            ObjectPredicate {
                zones: vec![Zone::Graveyard],
                token: Some(false),
                ..ObjectPredicate::default()
            },
            QueryReduction::DistinctManaValues,
            5,
        ),
        FlashCase::ControlledSubtype { subtype, land } => (
            QueryDomain::Battlefield,
            battlefield(
                subtype,
                land.then_some(CardType::Land).into_iter().collect(),
            ),
            QueryReduction::Count,
            1,
        ),
    };
    PublicCondition::QuantityAtLeast {
        subject: ConditionSubject::Source,
        quantity: QueryQuantity {
            domain,
            predicate,
            reduction,
        },
        minimum,
    }
}
