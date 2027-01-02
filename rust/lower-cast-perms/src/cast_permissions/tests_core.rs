//! Core unit tests for flash, flashback, payment keywords, lifecycles, cascade, overload, evoke, and graveyard casts.

use serde_json::json;

use super::*;
use np_lowering_input::input::{CardProgram, CardRecord, FaceIR};

pub(super) fn lower_cast_permission(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    super::lower_cast_permission(ctx, ability, &|_, _| Ok(None))
}

pub(super) const MORPH_CAPABILITY: &str = "casting.morph.fixed_mana";
pub(super) const MEGAMORPH_CAPABILITY: &str = "casting.megamorph.fixed_mana";
pub(super) const DISGUISE_CAPABILITY: &str = "casting.disguise.fixed_mana";
pub(super) const CLOAK_CAPABILITY: &str = "casting.cloak.fixed_mana";

pub(super) fn base_record(oracle_id: &str, oracle_text: &str) -> CardRecord {
    CardRecord {
        oracle_id: oracle_id.to_string(),
        name: "Test Card".to_string(),
        layout: "normal".to_string(),
        type_line: "Instant".to_string(),
        mana_cost: Some("{1}{U}".to_string()),
        oracle_text: oracle_text.to_string(),
        ..CardRecord::default()
    }
}

pub(super) fn base_program(oracle_id: &str, oracle_text: &str, abilities: Vec<AbilityIR>) -> CardProgram {
    CardProgram {
        oracle_id: oracle_id.to_string(),
        faces: vec![FaceIR {
            face_id: "front".to_string(),
            name: "Test Card".to_string(),
            type_line: "Instant".to_string(),
            mana_cost: Some("{1}{U}".to_string()),
            oracle_text: oracle_text.to_string(),
            ..FaceIR::default()
        }],
        abilities,
        ..CardProgram::default()
    }
}

pub(super) fn mana_json(generic: u16, w: u16, u: u16, b: u16, r: u16, g: u16, c: u16) -> Value {
    json!({
        "GENERIC": generic,
        "W": w,
        "U": u,
        "B": b,
        "R": r,
        "G": g,
        "C": c
    })
}

pub(super) fn static_ability(
    ability_id: &str,
    event: &str,
    active_zone: &str,
    template_id: Option<&str>,
    line: u64,
    start: u64,
    end: u64,
    caps: &[&str],
    handler: Value,
) -> AbilityIR {
    let mut prov = Map::new();
    prov.insert(
        "source_span".to_string(),
        json!({ "start": start, "end": end, "line": line }),
    );
    if let Some(tpl) = template_id {
        prov.insert("template_id".to_string(), json!(tpl));
    }
    AbilityIR {
        key: format!("oid:{ability_id}"),
        ability_id: ability_id.to_string(),
        face_id: Some("front".to_string()),
        event: event.to_string(),
        active_zone: active_zone.to_string(),
        trust_level: "trusted".to_string(),
        capability_dependencies: caps.iter().map(|s| s.to_string()).collect(),
        handlers: vec![handler],
        provenance: Value::Object(prov),
        ..AbilityIR::default()
    }
}

#[test]
fn reminder_stripping_handles_nested_parens() {
    assert_eq!(
        without_parenthetical_reminder("Flash (You may cast this spell (any time).)"),
        "Flash"
    );
    assert_eq!(
        without_parenthetical_reminder("This spell can't be countered. (Really.)"),
        "This spell can't be countered."
    );
}

#[test]
fn conditional_public_casts_preserve_all_thresholds_and_reject_adjacent_carriers() {
    let controller_count = |zone: &str, minimum, extra: Value| {
        let mut query = json!({
            "zones": [zone], "types_all": [], "types_any": [], "excluded_types": [],
            "subtypes_all": [], "supertypes_all": [], "colors_all": [], "colors_any": [],
            "keywords_all": [], "token": null, "tapped": null, "owner": null,
            "controller": null, "exclude_ref": null, "known_to_actor": null,
            "include_phased_out": false
        });
        query.as_object_mut().unwrap().extend(extra.as_object().unwrap().clone());
        let mut quantity = json!({
            "counter_name": null, "exclude_attached_object": false, "exclude_source": false,
            "query": query, "schema_version": 1, "scope": "controller_zone"
        });
        if zone == "graveyard" {
            quantity["schema_version"] = json!(2);
            quantity["reduction"] = json!("object_count");
            quantity["mana_colors"] = json!([]);
            quantity["multiplier"] = json!(1);
            quantity["offset"] = json!(0);
        }
        json!({"amount": minimum, "counter_name": null, "kind": "query_count_at_least",
            "predicate": null, "quantity": quantity, "schema_version": 2})
    };
    let life = json!({"amount": 1, "counter_name": null, "fact": "controller_life_gained_this_turn",
        "fact_parameter": null, "kind": "public_fact_at_least", "predicate": null,
        "quantity": null, "schema_version": 4});
    let death = json!({
        "amount": 1, "counter_name": null, "kind": "history_count_at_least", "schema_version": 8,
        "history_query": {
            "creature_subtype": null, "event": "permanent_died", "excluded_name": "Test Card",
            "excluded_subtype": null, "excluded_types": [], "reduction": "count",
            "relation": "any_player", "schema_version": 5, "token": null,
            "types_all": ["creature"], "types_any": []
        }
    });
    for (flash, line, condition) in [
        (true, "As long as you control a green or blue permanent, you may cast this spell as though it had flash.",
            controller_count("battlefield", 1, json!({"colors_any":["G","U"]}))),
        (true, "You may cast this spell as though it had flash if you control a Faerie.",
            controller_count("battlefield", 1, json!({"subtypes_all":["faerie"]}))),
        (true, "If there are two or more instant and/or sorcery cards in your graveyard, you may cast this spell as though it had flash.",
            controller_count("graveyard", 2, json!({"types_any":["instant","sorcery"], "token":false}))),
        (true, "If there are three or more Lesson cards in your graveyard, you may cast this spell as though it had flash.",
            controller_count("graveyard", 3, json!({"subtypes_all":["lesson"], "token":false}))),
        (false, "You may cast this card from your graveyard as long as you control a black or green permanent.",
            controller_count("battlefield", 1, json!({"colors_any":["B","G"]}))),
        (false, "You may cast this card from your graveyard as long as you control three or more tapped Pirates and/or Vehicles.",
            controller_count("battlefield", 3, json!({"subtypes_any":["pirate","vehicle"],
                "excluded_subtypes":[], "colorless":null, "state_predicate":{
                    "entered_this_turn":false, "tapped":true, "counter_name":null, "minimum_counter_count":null
                }}))),
        (false, "You may cast this card from your graveyard if you gained life this turn.", life),
        (false, "You may cast this card from your graveyard if a creature not named Test Card died this turn.", death),
    ] {
        let record = base_record("oid", line);
        let program = base_program("oid", line, vec![]);
        let ctx = LoweringContext::new(&record, &program, 6);
        let mut caps = vec!["continuous.characteristics.fixed_public_state"];
        let (event, zone, template, handler) = if flash {
            caps.extend([CONDITIONAL_FLASH_CAPABILITY, "timing.cast.printed_flash"]);
            ("cast.permission", "playable", "conditional-self-flash-v1", json!({
                "handler_id": CONDITIONAL_FLASH_PERMISSION_HANDLER_ID,
                "event": "cast.permission", "schema_version": 1, "source_condition": condition
            }))
        } else {
            caps.push("casting.zone.self_graveyard.controlled_subtype");
            if condition.get("history_query").is_some() {
                caps.extend(["condition.history.fixed_public_query", "condition.history.qualified_death_exclusion",
                    "zone.turn_history.permanent_death"]);
            }
            (SELF_PUBLIC_ZONE_CAST_EVENT, "graveyard", "self-graveyard-cast-public-state-v1", json!({
                "handler_id": SELF_ZONE_PUBLIC_STATE_HANDLER_ID, "source_zone":"graveyard",
                "event": SELF_PUBLIC_ZONE_CAST_EVENT, "schema_version": 2, "source_condition": condition
            }))
        };
        let mut ab = static_ability("static:front:n1",event,zone,Some(template),1,0,line.chars().count() as u64,&caps,handler);
        let Some(AbilityKind::CastPermission { permission }) = lower_cast_permission(&ctx, &ab).unwrap() else {
            panic!("no permission for {line}");
        };
        assert_eq!(matches!(permission, CastPermission::FlashIf { .. }), flash);
        assert_eq!(permission.is_graveyard_permission(), !flash);
        assert!(!permission.grants_flash_timing());
        assert!(permission.requires_v6());
        let encoded = serde_json::to_vec(&permission).unwrap();
        assert_eq!(serde_json::from_slice::<CastPermission>(&encoded).unwrap(), permission);
        assert_eq!(lower_cast_permission(&LoweringContext::new(&record,&program,5), &ab).unwrap(), None);
        let mut drift = ab.clone();
        drift.handlers[0]["source_condition"]["extra"] = json!(true);
        assert!(lower_cast_permission(&ctx, &drift).is_err());
        let mut drift = ab.clone();
        drift.handlers[0]["source_condition"]["amount"] = json!(0);
        assert!(lower_cast_permission(&ctx, &drift).is_err());
        let mut drift = ab.clone();
        drift.active_zone = "battlefield".into();
        assert!(lower_cast_permission(&ctx, &drift).is_err());
        ab.capability_dependencies.pop();
        assert!(lower_cast_permission(&ctx, &ab).is_err());
    }
}

#[test]
fn controlled_subtype_graveyard_cast_binds_source_and_subtype() {
    let printed = "You may cast this card from your graveyard as long as you control a Zombie.";
    let record = base_record("00000000-0000-0000-0000-000000000001", printed);
    let program = base_program(&record.oracle_id, printed, vec![]);
    let mut ability = static_ability(
        "static:front:n1", SELF_PUBLIC_ZONE_CAST_EVENT, "graveyard",
        Some("self-graveyard-cast-controlled-subtype-v1"), 1, 0,
        printed.chars().count() as u64, &["casting.zone.self_graveyard.controlled_subtype"],
        json!({
            "handler_id": SELF_ZONE_CONTROLLED_SUBTYPE_HANDLER_ID,
            "schema_version":1, "event":SELF_PUBLIC_ZONE_CAST_EVENT,
            "source_zone":"graveyard", "controlled_subtypes_any":["zombie"]
        }),
    );
    let ctx = LoweringContext::new(&record, &program, 6);
    assert!(matches!(lower_cast_permission(&ctx, &ability).unwrap(), Some(
        AbilityKind::CastPermission { permission: CastPermission::GraveyardIf { .. } }
    )));
    for variant in [json!(["skeleton"]), json!(["zombie", "skeleton"]), json!([" Zombie "])] {
        ability.handlers[0]["controlled_subtypes_any"] = variant;
        assert!(lower_cast_permission(&ctx, &ability).is_err());
    }
}

#[test]
fn lowers_flash_and_conditional_flash() {
    let text = "Flash (Cast any time.)";
    let ab = static_ability(
        "static:front:n1:flash",
        "cast.permission",
        "playable",
        Some(FLASH_TEMPLATE_ID),
        1,
        0,
        text.chars().count() as u64,
        &[FLASH_CAPABILITY],
        json!({
            "event": "cast.permission",
            "handler_id": FLASH_CAST_PERMISSION_HANDLER_ID,
            "schema_version": 1,
            "permission": { "schema_version": 1, "scope": "this_face", "timing": "instant" }
        }),
    );
    let rec = base_record("oid", text);
    let prog = base_program("oid", text, vec![ab.clone()]);
    let ctx = LoweringContext::new(&rec, &prog, 5);
    assert_eq!(
        lower_cast_permission(&ctx, &ab).unwrap(),
        Some(AbilityKind::CastPermission {
            permission: CastPermission::PrintedFlash
        })
    );

    let convoke_text = "Flash; convoke (Your creatures can help cast this spell.)\nFlying";
    let convoke_line = "Flash; convoke (Your creatures can help cast this spell.)";
    let convoke_ab = static_ability(
        "static:front:n1:flash",
        "cast.permission",
        "playable",
        Some(FLASH_TEMPLATE_ID),
        1,
        0,
        convoke_line.chars().count() as u64,
        &[FLASH_CAPABILITY],
        json!({
            "event": "cast.permission",
            "handler_id": FLASH_CAST_PERMISSION_HANDLER_ID,
            "schema_version": 1,
            "permission": { "schema_version": 1, "scope": "this_face", "timing": "instant" }
        }),
    );
    let convoke_rec = base_record("oid", convoke_text);
    let convoke_prog = base_program("oid", convoke_text, vec![convoke_ab.clone()]);
    let convoke_ctx = LoweringContext::new(&convoke_rec, &convoke_prog, 5);
    assert_eq!(
        lower_cast_permission(&convoke_ctx, &convoke_ab).unwrap(),
        Some(AbilityKind::CastPermission {
            permission: CastPermission::PrintedFlash
        })
    );

    for rejected in [
        "Flash if you control a creature",
        "Flash; only on your turn",
        "Flash. When this enters, draw a card.",
    ] {
        let bad_ab = static_ability(
            "static:front:n1:flash",
            "cast.permission",
            "playable",
            Some(FLASH_TEMPLATE_ID),
            1,
            0,
            rejected.chars().count() as u64,
            &[FLASH_CAPABILITY],
            json!({
                "event": "cast.permission",
                "handler_id": FLASH_CAST_PERMISSION_HANDLER_ID,
                "schema_version": 1,
                "permission": { "schema_version": 1, "scope": "this_face", "timing": "instant" }
            }),
        );
        let bad_rec = base_record("oid", rejected);
        let bad_prog = base_program("oid", rejected, vec![bad_ab.clone()]);
        let bad_ctx = LoweringContext::new(&bad_rec, &bad_prog, 5);
        assert!(
            lower_cast_permission(&bad_ctx, &bad_ab).is_err(),
            "must reject non-keyword Flash line: {rejected:?}"
        );
    }

    let cond_ab = static_ability(
        "static:front:n1:flash",
        "cast.permission",
        "playable",
        None,
        1,
        0,
        text.chars().count() as u64,
        &[FLASH_CAPABILITY],
        json!({
            "event": "cast.permission",
            "handler_id": FLASH_CAST_PERMISSION_HANDLER_ID,
            "schema_version": 1,
            "permission": {
                "schema_version": 1,
                "scope": "this_face",
                "timing": "instant",
                "condition": "opponent_turn"
            }
        }),
    );
    let ctx_v5 = LoweringContext::new(&rec, &prog, 5);
    assert!(lower_cast_permission(&ctx_v5, &cond_ab).is_err());
    let ctx_v6 = LoweringContext::new(&rec, &prog, 6);
    assert_eq!(
        lower_cast_permission(&ctx_v6, &cond_ab).unwrap(),
        Some(AbilityKind::CastPermission {
            permission: CastPermission::FlashWithCondition {
                condition: FlashCondition::OpponentTurn
            }
        })
    );

    let public_cond_ab = static_ability(
        "static:front:n1:flash",
        "cast.permission",
        "playable",
        None,
        1,
        0,
        text.chars().count() as u64,
        &[CONDITIONAL_FLASH_CAPABILITY],
        json!({
            "handler_id": CONDITIONAL_FLASH_PERMISSION_HANDLER_ID,
            "schema_version": 1,
            "event": "cast.permission",
            "source_condition": {
                "schema_version": 1,
                "kind": "other_turn",
                "amount": 0,
                "counter_name": null
            }
        }),
    );
    assert_eq!(
        lower_cast_permission(&ctx_v6, &public_cond_ab).unwrap(),
        Some(AbilityKind::CastPermission {
            permission: CastPermission::FlashWithCondition {
                condition: FlashCondition::NotYourTurn
            }
        })
    );
}

#[test]
fn lowers_flash_envelope_families_and_rejects_drift() {
    let text = "You may cast this spell as though it had flash.";
    let rec = base_record("oid", text);
    let prog = base_program("oid", text, vec![]);
    let ctx_v5 = LoweringContext::new(&rec, &prog, 5);
    let ctx_v6 = LoweringContext::new(&rec, &prog, 6);

    let classic = static_ability(
        "static:front:n1",
        "cast.permission",
        "playable",
        None,
        1,
        0,
        text.chars().count() as u64,
        &[CLASSIC_FLASH_CLEANUP_CAPABILITY],
        json!({
            "event": "cast.permission",
            "handler_id": CLASSIC_FLASH_CLEANUP_HANDLER_ID,
            "permission": {
                "schema_version": 1,
                "scope": "this_face",
                "timing": "instant"
            },
            "schema_version": 1
        }),
    );
    assert_eq!(lower_cast_permission(&ctx_v5, &classic).unwrap(), None);
    assert_eq!(
        lower_cast_permission(&ctx_v6, &classic).unwrap(),
        Some(AbilityKind::CastPermission {
            permission: CastPermission::ClassicFlashCleanup
        })
    );

    let surcharge = static_ability(
        "static:front:n1",
        "cast.permission",
        "playable",
        None,
        1,
        0,
        text.chars().count() as u64,
        &[MANA_SURCHARGE_FLASH_CAPABILITY],
        json!({
            "event": "cast.permission",
            "handler_id": MANA_SURCHARGE_FLASH_HANDLER_ID,
            "schema_version": 1,
            "surcharge": {
                "generic": 2,
                "schema_version": 1
            }
        }),
    );
    assert_eq!(
        lower_cast_permission(&ctx_v6, &surcharge).unwrap(),
        Some(AbilityKind::CastPermission {
            permission: CastPermission::ManaSurchargeFlash {
                mana: ManaCost {
                    generic: 2,
                    colored: [0; 6]
                }
            }
        })
    );

    let zero_surcharge = static_ability(
        "static:front:n1",
        "cast.permission",
        "playable",
        None,
        1,
        0,
        text.chars().count() as u64,
        &[MANA_SURCHARGE_FLASH_CAPABILITY],
        json!({
            "event": "cast.permission",
            "handler_id": MANA_SURCHARGE_FLASH_HANDLER_ID,
            "schema_version": 1,
            "surcharge": {
                "generic": 0,
                "schema_version": 1
            }
        }),
    );
    assert!(lower_cast_permission(&ctx_v6, &zero_surcharge).is_err());

    let tap_flash = static_ability(
        "static:front:n1",
        "cast.permission",
        "playable",
        None,
        1,
        0,
        text.chars().count() as u64,
        &[
            FIXED_TAP_ADDITIONAL_COST_CAPABILITY,
            FLASH_CAPABILITY,
            TAP_PERMANENTS_FLASH_CAPABILITY,
        ],
        json!({
            "event": "cast.permission",
            "handler_id": TAP_PERMANENTS_FLASH_HANDLER_ID,
            "schema_version": 1,
            "tap_cost": {
                "count": 3,
                "keywords_all": ["flying"],
                "permanent_types": ["creature"],
                "schema_version": 1
            }
        }),
    );
    assert_eq!(
        lower_cast_permission(&ctx_v6, &tap_flash).unwrap(),
        Some(AbilityKind::CastPermission {
            permission: CastPermission::TapPermanentsFlash {
                count: 3,
                permanent_types: vec![CardType::Creature],
                keywords_all: vec![Keyword::Flying]
            }
        })
    );

    let commander_flash = static_ability(
        "static:front:n1",
        "cast.permission",
        "playable",
        None,
        1,
        0,
        text.chars().count() as u64,
        &[COMMANDER_TARGET_FLASH_CAPABILITY],
        json!({
            "event": "cast.permission",
            "handler_id": COMMANDER_TARGET_FLASH_HANDLER_ID,
            "permission": {
                "schema_version": 2,
                "scope": "commander_target_this_face",
                "timing": "instant"
            },
            "schema_version": 1
        }),
    );
    assert_eq!(
        lower_cast_permission(&ctx_v6, &commander_flash).unwrap(),
        Some(AbilityKind::CastPermission {
            permission: CastPermission::CommanderTargetFlash
        })
    );

    let bad_scope = static_ability(
        "static:front:n1",
        "cast.permission",
        "playable",
        None,
        1,
        0,
        text.chars().count() as u64,
        &[COMMANDER_TARGET_FLASH_CAPABILITY],
        json!({
            "event": "cast.permission",
            "handler_id": COMMANDER_TARGET_FLASH_HANDLER_ID,
            "permission": {
                "schema_version": 2,
                "scope": "this_face",
                "timing": "instant"
            },
            "schema_version": 1
        }),
    );
    assert!(lower_cast_permission(&ctx_v6, &bad_scope).is_err());
}

#[test]
fn lowers_payment_keywords_and_affinity() {
    let text = "Convoke";
    let rec = base_record("oid", text);
    let prog = base_program("oid", text, vec![]);
    let ctx = LoweringContext::new(&rec, &prog, 6);

    for (handler_id, cap, tpl, kind, expected) in [
        (
            CONVOKE_HANDLER_ID,
            CONVOKE_CAPABILITY,
            CONVOKE_TEMPLATE_ID,
            "convoke",
            CastPermission::Convoke,
        ),
        (
            DELVE_HANDLER_ID,
            DELVE_CAPABILITY,
            DELVE_TEMPLATE_ID,
            "delve",
            CastPermission::Delve,
        ),
        (
            IMPROVISE_HANDLER_ID,
            IMPROVISE_CAPABILITY,
            IMPROVISE_TEMPLATE_ID,
            "improvise",
            CastPermission::Improvise,
        ),
        (
            ASSIST_HANDLER_ID,
            ASSIST_CAPABILITY,
            ASSIST_TEMPLATE_ID,
            "assist",
            CastPermission::Assist,
        ),
    ] {
        let ab = static_ability(
            "static:front:n1",
            "cast.cost",
            "stack",
            Some(tpl),
            1,
            0,
            text.len() as u64,
            &[cap],
            json!({
                "handler_id": handler_id,
                "schema_version": 1,
                "event": "cast.cost",
                "payment": { "schema_version": 1, "kind": kind }
            }),
        );
        assert_eq!(
            lower_cast_permission(&ctx, &ab).unwrap(),
            Some(AbilityKind::CastPermission {
                permission: expected
            })
        );
    }

    let aff_v1 = static_ability(
        "static:front:n1",
        "cast.cost",
        "stack",
        None,
        1,
        0,
        text.len() as u64,
        &[AFFINITY_V1_CAPABILITY],
        json!({
            "handler_id": AFFINITY_V1_HANDLER_ID,
            "schema_version": 1,
            "event": "cast.cost",
            "payment": { "schema_version": 1, "kind": "affinity", "card_type": "artifact" }
        }),
    );
    assert!(matches!(
        lower_cast_permission(&ctx, &aff_v1).unwrap(),
        Some(AbilityKind::CastPermission {
            permission: CastPermission::Affinity { quality, .. }
        }) if quality == "artifacts"
    ));

    let empty_q = || {
        json!({
            "colors_all": [],
            "colors_any": [],
            "controller": null,
            "exclude_ref": null,
            "excluded_types": [],
            "include_phased_out": false,
            "keywords_all": [],
            "known_to_actor": null,
            "owner": null,
            "subtypes_all": [],
            "supertypes_all": [],
            "tapped": null,
            "token": null,
            "types_all": [],
            "types_any": [],
            "zones": []
        })
    };
    let mut q_artifact = empty_q();
    q_artifact["types_all"] = json!(["artifact"]);
    let mut q_legendary = empty_q();
    q_legendary["supertypes_all"] = json!(["legendary"]);
    let mut q_saga = empty_q();
    q_saga["subtypes_all"] = json!(["saga"]);
    let aff_v2_multi = static_ability(
        "static:front:n1:affinity",
        "cast.cost",
        "stack",
        Some(AFFINITY_V2_TEMPLATE_ID),
        1,
        0,
        text.len() as u64,
        &[AFFINITY_V2_CAPABILITY],
        json!({
            "handler_id": AFFINITY_V2_HANDLER_ID,
            "schema_version": 2,
            "event": "cast.cost",
            "payment": {
                "schema_version": 2,
                "quality": "historic permanents",
                "queries_any": [q_artifact, q_legendary, q_saga]
            }
        }),
    );
    let Some(AbilityKind::CastPermission {
        permission: CastPermission::Affinity { quality, predicate },
    }) = lower_cast_permission(&ctx, &aff_v2_multi).unwrap()
    else {
        panic!("expected Affinity for multi-query typed Affinity v2");
    };
    assert_eq!(quality, "historic permanents");
    assert_eq!(predicate.zones, vec![Zone::Battlefield]);
    assert_eq!(predicate.controller, ControllerRelation::ContextController);
    assert_eq!(predicate.any_of.len(), 3);
    assert_eq!(predicate.any_of[0].types_all, vec![CardType::Artifact]);
    assert_eq!(predicate.any_of[1].legendary, Some(true));
    assert_eq!(predicate.any_of[2].subtypes_any, vec!["saga".to_string()]);

    let aff_v2_empty = static_ability(
        "static:front:n1:affinity",
        "cast.cost",
        "stack",
        Some(AFFINITY_V2_TEMPLATE_ID),
        1,
        0,
        text.len() as u64,
        &[AFFINITY_V2_CAPABILITY],
        json!({
            "handler_id": AFFINITY_V2_HANDLER_ID,
            "schema_version": 2,
            "event": "cast.cost",
            "payment": {
                "schema_version": 2,
                "quality": "historic permanents",
                "queries_any": []
            }
        }),
    );
    assert!(lower_cast_permission(&ctx, &aff_v2_empty).is_err());

    let aff_v2_overflow = static_ability(
        "static:front:n1:affinity",
        "cast.cost",
        "stack",
        Some(AFFINITY_V2_TEMPLATE_ID),
        1,
        0,
        text.len() as u64,
        &[AFFINITY_V2_CAPABILITY],
        json!({
            "handler_id": AFFINITY_V2_HANDLER_ID,
            "schema_version": 2,
            "event": "cast.cost",
            "payment": {
                "schema_version": 2,
                "quality": "too many",
                "queries_any": vec![empty_q(); MAX_ANY_OF_BRANCHES + 1]
            }
        }),
    );
    assert!(lower_cast_permission(&ctx, &aff_v2_overflow).is_err());
}

#[test]
fn lowers_extended_lifecycles_and_face_down() {
    let suspend_line = "Suspend 3—{R}";
    let rec = base_record("oid", suspend_line);
    let prog = base_program("oid", suspend_line, vec![]);
    let ctx = LoweringContext::new(&rec, &prog, 6);
    let suspend_ab = static_ability(
        "static:front:n1",
        "cast.cost",
        "all",
        Some("fixed-public-cast-lifecycle-v1"),
        1,
        0,
        suspend_line.chars().count() as u64,
        &[FIXED_CAST_LIFECYCLE_CAPABILITY_ID],
        json!({
            "handler_id": FIXED_CAST_LIFECYCLE_HANDLER_ID,
            "schema_version": 1,
            "event": "cast.cost",
            "requires_complete_card_program": true,
            "lifecycle": {
                "schema_version": 2,
                "ability_id": "ab1",
                "line_index": 0,
                "oracle_line": suspend_line,
                "kind": "suspend",
                "cost_text": "{R}",
                "mana_cost": mana_json(0, 0, 0, 0, 1, 0, 0),
                "counter_count": 3
            }
        }),
    );
    assert_eq!(
        lower_cast_permission(&ctx, &suspend_ab).unwrap(),
        Some(AbilityKind::CastPermission {
            permission: CastPermission::Suspend {
                mana: ManaCost {
                    generic: 0,
                    colored: [0, 0, 0, 1, 0, 0],
                },
                time_counters: 3,
            }
        })
    );

    let disguise_ab = static_ability(
        "static:front:n1",
        "disguise.action",
        "all",
        None,
        1,
        0,
        12,
        &[DISGUISE_CAPABILITY],
        json!({
            "handler_id": DISGUISE_HANDLER_ID,
            "schema_version": 1,
            "event": "disguise.action",
            "requires_complete_card_program": true,
            "face_down_method": {
                "schema_version": 1,
                "method": "disguise",
                "requirements": mana_json(1, 0, 1, 0, 0, 0, 0)
            }
        }),
    );
    assert_eq!(
        lower_cast_permission(&ctx, &disguise_ab).unwrap(),
        Some(AbilityKind::CastPermission {
            permission: CastPermission::Disguise {
                mana: ManaCost {
                    generic: 1,
                    colored: [0, 1, 0, 0, 0, 0],
                },
                extended_mana: None,
            }
        })
    );

    let hybrid_warp = static_ability(
        "static:front:n1",
        "cast.cost",
        "all",
        None,
        1,
        0,
        10,
        &[FIXED_CAST_LIFECYCLE_CAPABILITY_ID],
        json!({
            "handler_id": FIXED_CAST_LIFECYCLE_HANDLER_ID,
            "schema_version": 1,
            "event": "cast.cost",
            "requires_complete_card_program": true,
            "lifecycle": {
                "schema_version": 8,
                "kind": "warp"
            }
        }),
    );
    assert!(
        lower_cast_permission(&ctx, &hybrid_warp)
            .unwrap_err()
            .message
            .contains("ExtendedManaCost")
    );

    let cmd_fb = static_ability(
        "static:front:n1",
        "cast.cost",
        "all",
        None,
        1,
        0,
        10,
        &["casting.flashback.owned_commander_reduction"],
        json!({
            "handler_id": COMMANDER_FLASHBACK_HANDLER_ID,
            "schema_version": 1,
            "event": "cast.cost"
        }),
    );
    assert!(
        lower_cast_permission(&ctx, &cmd_fb)
            .unwrap_err()
            .message
            .contains("Flashback")
    );
}

#[test]
fn commander_flashback_checks_exact_clause_cost_and_owner_scope() {
    let text = "Flashback {8}{G}{G}. This spell costs {X} less to cast this way, where X is the greatest mana value of a commander you own on the battlefield or in the command zone.";
    let record = base_record("oid", text);
    let program = base_program("oid", text, vec![]);
    let ctx = LoweringContext::new(&record, &program, 6);
    let mut ability = static_ability(
        "static:front:n1","cast.cost","all",Some("owned-commander-reduced-flashback-v1"),
        1,0,text.len() as u64,&["casting.flashback.owned_commander_reduction"],
        json!({
            "event":"cast.cost","handler_id":COMMANDER_FLASHBACK_HANDLER_ID,"schema_version":1,
            "requires_complete_card_program":true,
            "flashback":{"ability_id":"ab1","line_index":0,"oracle_line":text,
                "cost_text":"{8}{G}{G}","mana_cost":mana_json(8,0,0,0,0,2,0),
                "life_payment":null,"owned_commander_reduction":true,"schema_version":1},
        }),
    );
    assert!(matches!(lower_cast_permission(&ctx,&ability).unwrap(),
        Some(AbilityKind::CastPermission { permission: CastPermission::CommanderFlashback {
            mana: ManaCost { generic: 8, colored:[0,0,0,0,2,0] },
        }})));
    ability.handlers[0]["flashback"]["owned_commander_reduction"] = json!(false);
    assert!(lower_cast_permission(&ctx,&ability).is_err());
}

// Full-orchestration test `captured_spell_grant_predicates_accept_only_neutral_subtype_defaults`
// (calls `crate::lowering::project::decode_capture_value`) stays in `np-lowering`.

#[test]
fn cascade_colorless_hand_accepts_compact_carrier_and_rejects_missing_origin() {
    let text = r#"Colorless spells you cast from your hand with mana value 7 or greater have "Cascade, cascade." (Then do it again.)"#;
    let record = base_record("oid", text);
    let mut program = base_program("oid", text, vec![]);
    let digest = crate::sha256::sha256( text.as_bytes());
    let pin = digest.as_ref().iter().map(|byte| format!("{byte:02x}")).collect::<String>();
    program.oracle_source_hash = pin.clone();
    program.faces[0].oracle_text_hash = Some(pin);
    program.faces[0].oracle_text.clear();
    let ctx = LoweringContext::new(&record, &program, 6);
    let mut ability = static_ability(
        "static:front:n1","spell.cast.keyword.grant","battlefield",None,1,0,text.len() as u64,
        &["continuous.ability.battlefield_cascade_grant","trigger.keyword.cascade"],
        json!({
            "event":"spell.cast.keyword.grant","handler_id":"rule.spell.cascade.battlefield-grant.v1",
            "schema_version":1,"requires_complete_card_program":true,
            "grant":{"instances":2,"minimum_mana_value":7,"origin":"hand",
                "predicate":{"colorless":true,"colors_all":[],"colors_any":[],"controller":null,
                    "exclude_ref":null,"excluded_subtypes":[],"excluded_types":[],"include_phased_out":false,
                    "keywords_all":[],"known_to_actor":null,"owner":null,"state_predicate":null,
                    "subtypes_all":[],"supertypes_all":[],"tapped":null,"token":null,
                    "types_all":[],"types_any":[],"zones":[]}},
        }),
    );
    assert!(matches!(cascade_grants::lower(&ctx, &ability).unwrap(),
        Some(AbilityKind::CascadeGrant { rule: np_card_program::artifacts::cast_permissions::CascadeGrant::ColorlessHand {
            minimum: 7, instances:2,
        }})));
    let mut bad = record.clone();
    bad.oracle_text.push(' ');
    let bad_ctx = LoweringContext::new(&bad, &program, 6);
    assert!(cascade_grants::lower(&bad_ctx, &ability).is_err());
    ability.handlers[0]["grant"]["origin"] = Value::Null;
    assert!(cascade_grants::lower(&ctx, &ability).is_err());
}

#[test]
fn cascade_grant_binds_first_exile_cast_to_its_exact_source() {
    let text = "The first spell you cast from exile each turn has cascade.";
    let record = base_record("oid",text);
    let program = base_program("oid",text,vec![]);
    let ctx = LoweringContext::new(&record,&program,6);
    let mut ability = static_ability(
        "static:front:n1","spell.cast.keyword.grant","battlefield",None,1,0,text.len() as u64,
        &["continuous.ability.battlefield_cascade_grant","trigger.keyword.cascade"],
        json!({
            "event":"spell.cast.keyword.grant","handler_id":"rule.spell.cascade.battlefield-grant.v1",
            "schema_version":1,"requires_complete_card_program":true,
            "grant":{"first_exile_cast":true,"instances":1,"minimum_mana_value":null,"origin":"exile",
                "predicate":{"colors_all":[],"colors_any":[],"controller":null,"exclude_ref":null,
                    "excluded_types":[],"include_phased_out":false,"keywords_all":[],"known_to_actor":null,
                    "owner":null,"subtypes_all":[],"supertypes_all":[],"tapped":null,"token":null,
                    "types_all":[],"types_any":[],"zones":[]}},
        }),
    );
    assert!(matches!(cascade_grants::lower(&ctx,&ability).unwrap(),
        Some(AbilityKind::CascadeGrant { rule: np_card_program::artifacts::cast_permissions::CascadeGrant::FirstFromExile })));
    ability.handlers[0]["grant"]["origin"] = json!("hand");
    assert!(cascade_grants::lower(&ctx,&ability).is_err());
}

#[test]
fn overload_rejects_mismatched_sha256_fingerprint() {
    let normal_effects = vec![json!({"op": "deal_damage", "amount": 2})];
    let alt_effects = vec![json!({"op": "deal_damage_each", "amount": 2})];
    let normal_target = json!({"kind": "creature"});
    let normal_fp = overload_body_fingerprint(&normal_effects, Some(&normal_target)).unwrap();
    let alt_fp = overload_body_fingerprint(&alt_effects, None).unwrap();

    let schema = json!({
        "overload": {
            "schema_version": 1,
            "instance_id": "ov:1",
            "requirements": mana_json(2, 0, 0, 0, 2, 0, 0),
            "normal_fingerprint": normal_fp,
            "overloaded_fingerprint": alt_fp
        }
    });
    let normal = AbilityIR {
        key: "oid:spell:front".to_string(),
        ability_id: "spell:front".to_string(),
        face_id: Some("front".to_string()),
        event: "resolve".to_string(),
        active_zone: "stack".to_string(),
        destination: Some("graveyard".to_string()),
        trust_level: "trusted".to_string(),
        capability_dependencies: vec![OVERLOAD_CAPABILITY.to_string()],
        effects: normal_effects,
        target_schema: Some(normal_target),
        cost_schema: Some(schema.clone()),
        ..AbilityIR::default()
    };
    let alternate = AbilityIR {
        key: "oid:spell:front:overload".to_string(),
        ability_id: "spell:front:overload".to_string(),
        face_id: Some("front".to_string()),
        event: "resolve".to_string(),
        active_zone: "stack".to_string(),
        destination: Some("graveyard".to_string()),
        trust_level: "trusted".to_string(),
        capability_dependencies: vec![OVERLOAD_CAPABILITY.to_string()],
        effects: alt_effects,
        target_schema: None,
        cost_schema: Some(schema),
        ..AbilityIR::default()
    };
    let rec = base_record("oid", "Deal 2 damage.");
    let prog = base_program("oid", "Deal 2 damage.", vec![normal, alternate.clone()]);
    let ctx = LoweringContext::new(&rec, &prog, 5);
    assert_eq!(
        overload_mana(&ctx, &alternate).unwrap(),
        Some(ManaCost {
            generic: 2,
            colored: [0, 0, 0, 2, 0, 0],
        })
    );

    let mut tampered_alt = alternate.clone();
    tampered_alt.effects = vec![json!({"op": "deal_damage_each", "amount": 99})];
    let tampered_prog = base_program(
        "oid",
        "Deal 2 damage.",
        vec![prog.abilities[0].clone(), tampered_alt.clone()],
    );
    let tampered_ctx = LoweringContext::new(&rec, &tampered_prog, 5);
    assert!(overload_mana(&tampered_ctx, &tampered_alt).is_err());
}

#[test]
fn lowers_declare_attackers_and_opponent_upkeep_cast_restrictions() {
    let text = "Cast this spell only during the declare attackers step.";
    let rec = base_record("oid", text);
    let prog = base_program("oid", text, vec![]);
    let ctx = LoweringContext::new(&rec, &prog, 6);

    for require_attacked in [true, false] {
        let ab = static_ability(
            "static:front:n1",
            "cast.restriction",
            "playable",
            Some("declare-attackers-cast-restriction-v1"),
            1,
            0,
            text.len() as u64,
            &[DECLARE_ATTACKERS_RESTRICTION_CAPABILITY],
            json!({
                "event": "cast.restriction",
                "handler_id": DECLARE_ATTACKERS_RESTRICTION_HANDLER_ID,
                "schema_version": 1,
                "restriction": {
                    "require_attacked": require_attacked,
                    "schema_version": 1
                }
            }),
        );
        assert_eq!(
            lower_cast_permission(&ctx, &ab).unwrap(),
            Some(AbilityKind::CastPermission {
                permission: CastPermission::RestrictedWindow {
                    window: CastRestriction::DeclareAttackers { require_attacked }
                }
            })
        );
    }

    let bad_zone = static_ability(
        "static:front:n1",
        "cast.restriction",
        "battlefield",
        Some("declare-attackers-cast-restriction-v1"),
        1,
        0,
        text.len() as u64,
        &[DECLARE_ATTACKERS_RESTRICTION_CAPABILITY],
        json!({
            "event": "cast.restriction",
            "handler_id": DECLARE_ATTACKERS_RESTRICTION_HANDLER_ID,
            "schema_version": 1,
            "restriction": { "require_attacked": true, "schema_version": 1 }
        }),
    );
    assert!(lower_cast_permission(&ctx, &bad_zone).is_err());

    for (window_str, expected) in [
        ("entire_turn", CastRestriction::OpponentTurn),
        ("during_upkeep", CastRestriction::DuringOpponentUpkeep),
        ("after_upkeep", CastRestriction::AfterOpponentUpkeep),
    ] {
        let ab = static_ability(
            "static:front:n1",
            "cast.restriction",
            "playable",
            Some("fixed-self-cast-opponent-upkeep-v4"),
            1,
            0,
            text.len() as u64,
            &[SELF_CAST_RESTRICTION_CAPABILITY],
            json!({
                "event": "cast.restriction",
                "handler_id": SELF_CAST_RESTRICTION_HANDLER_ID,
                "intrinsic_condition_version": 4,
                "schema_version": 1,
                "source_condition": {
                    "kind": "opponent_upkeep_window",
                    "schema_version": 1,
                    "window": window_str
                }
            }),
        );
        assert_eq!(
            lower_cast_permission(&ctx, &ab).unwrap(),
            Some(AbilityKind::CastPermission {
                permission: CastPermission::RestrictedWindow { window: expected }
            })
        );
    }

    let unsupported_cond = static_ability(
        "static:front:n1",
        "cast.restriction",
        "playable",
        Some("fixed-self-cast-own-turn-v3"),
        1,
        0,
        text.len() as u64,
        &[SELF_CAST_RESTRICTION_CAPABILITY],
        json!({
            "event": "cast.restriction",
            "handler_id": SELF_CAST_RESTRICTION_HANDLER_ID,
            "intrinsic_condition_version": 3,
            "schema_version": 1,
            "source_condition": {
                "kind": "controller_turn",
                "schema_version": 1
            }
        }),
    );
    assert!(lower_cast_permission(&ctx, &unsupported_cond).is_err());
}

#[test]
fn lowers_unqualified_land_only_library_top_action() {
    let text = "You may play lands from the top of your library.";
    let rec = base_record("oid", text);
    let prog = base_program("oid", text, vec![]);
    let ctx = LoweringContext::new(&rec, &prog, 6);

    let land_query = json!({
        "colors_all": [],
        "colors_any": [],
        "controller": null,
        "exclude_ref": null,
        "excluded_types": [],
        "include_phased_out": false,
        "keywords_all": [],
        "known_to_actor": null,
        "owner": null,
        "subtypes_all": [],
        "supertypes_all": [],
        "tapped": null,
        "token": null,
        "types_all": ["land"],
        "types_any": [],
        "zones": []
    });
    let ab = static_ability(
        "static:front:n1",
        "action.permission",
        "battlefield",
        Some("play-land-library-top-v1"),
        1,
        0,
        text.len() as u64,
        &[LIBRARY_TOP_ACTION_CAPABILITY],
        json!({
            "event": "action.permission",
            "handler_id": LIBRARY_TOP_ACTION_HANDLER_ID,
            "land_queries": [land_query.clone()],
            "schema_version": 1,
            "spell_queries": []
        }),
    );
    assert_eq!(
        lower_cast_permission(&ctx, &ab).unwrap(),
        Some(AbilityKind::CastPermission {
            permission: CastPermission::PlayFromTopOfLibrary {
                filter: TopOfLibraryFilter::Lands
            }
        })
    );

    let with_spell_query = static_ability(
        "static:front:n1",
        "action.permission",
        "battlefield",
        Some("play-and-cast-library-top-v1"),
        1,
        0,
        text.len() as u64,
        &[LIBRARY_TOP_ACTION_CAPABILITY],
        json!({
            "event": "action.permission",
            "handler_id": LIBRARY_TOP_ACTION_HANDLER_ID,
            "land_queries": [land_query.clone()],
            "schema_version": 1,
            "spell_queries": [land_query]
        }),
    );
    assert!(lower_cast_permission(&ctx, &with_spell_query).is_err());

    let qualified_land = static_ability(
        "static:front:n1",
        "action.permission",
        "battlefield",
        Some("qualified-library-top-action-v2"),
        1,
        0,
        text.len() as u64,
        &[LIBRARY_TOP_ACTION_CAPABILITY],
        json!({
            "event": "action.permission",
            "handler_id": LIBRARY_TOP_ACTION_HANDLER_ID,
            "land_queries": [{
                "colors_all": [],
                "colors_any": [],
                "controller": null,
                "exclude_ref": null,
                "excluded_types": [],
                "include_phased_out": false,
                "keywords_all": [],
                "known_to_actor": null,
                "owner": null,
                "subtypes_all": ["forest"],
                "supertypes_all": [],
                "tapped": null,
                "token": null,
                "types_all": ["land"],
                "types_any": [],
                "zones": []
            }],
            "schema_version": 1,
            "spell_queries": []
        }),
    );
    assert!(lower_cast_permission(&ctx, &qualified_land).is_err());
}

#[test]
fn face_down_method_accepts_megamorph_and_legacy_morph_and_rejects_mismatch() {
    let text = "Megamorph {1}{U}";
    let rec = base_record("oid", text);
    let prog = base_program("oid", text, vec![]);
    let ctx = LoweringContext::new(&rec, &prog, 6);

    let megamorph = static_ability(
        "static:front:n1",
        "megamorph.action",
        "all",
        None,
        1,
        0,
        text.len() as u64,
        &[MEGAMORPH_CAPABILITY],
        json!({
            "handler_id": MEGAMORPH_HANDLER_ID,
            "schema_version": 1,
            "event": "megamorph.action",
            "requires_complete_card_program": true,
            "face_down_method": {
                "schema_version": 1,
                "method": "megamorph",
                "requirements": mana_json(1, 0, 1, 0, 0, 0, 0)
            }
        }),
    );
    assert_eq!(
        lower_cast_permission(&ctx, &megamorph).unwrap(),
        Some(AbilityKind::CastPermission {
            permission: CastPermission::Megamorph {
                mana: ManaCost {
                    generic: 1,
                    colored: [0, 1, 0, 0, 0, 0],
                }
            }
        })
    );

    let legacy_morph = static_ability(
        "static:front:n1",
        "morph.action",
        "all",
        None,
        1,
        0,
        text.len() as u64,
        &[MORPH_CAPABILITY],
        json!({
            "handler_id": MORPH_HANDLER_ID,
            "schema_version": 1,
            "event": "morph.action",
            "requires_complete_card_program": true,
            "morph": {
                "schema_version": 1,
                "requirements": mana_json(1, 0, 0, 0, 0, 0, 1)
            }
        }),
    );
    assert_eq!(
        lower_cast_permission(&ctx, &legacy_morph).unwrap(),
        Some(AbilityKind::CastPermission {
            permission: CastPermission::Morph {
                mana: ManaCost {
                    generic: 1,
                    colored: [0, 0, 0, 0, 0, 1],
                },
                additional_costs: Vec::new(),
            }
        })
    );

    let mismatched = static_ability(
        "static:front:n1",
        "disguise.action",
        "all",
        None,
        1,
        0,
        text.len() as u64,
        &[DISGUISE_CAPABILITY],
        json!({
            "handler_id": DISGUISE_HANDLER_ID,
            "schema_version": 1,
            "event": "disguise.action",
            "requires_complete_card_program": true,
            "face_down_method": {
                "schema_version": 1,
                "method": "megamorph",
                "requirements": mana_json(1, 0, 1, 0, 0, 0, 0)
            }
        }),
    );
    assert!(lower_cast_permission(&ctx, &mismatched).is_err());

    let missing_inner_method = static_ability(
        "static:front:n1",
        "disguise.action",
        "all",
        None,
        1,
        0,
        text.len() as u64,
        &[DISGUISE_CAPABILITY],
        json!({
            "handler_id": DISGUISE_HANDLER_ID,
            "schema_version": 1,
            "event": "disguise.action",
            "requires_complete_card_program": true,
            "face_down_method": {
                "schema_version": 1,
                "requirements": mana_json(1, 0, 1, 0, 0, 0, 0)
            }
        }),
    );
    assert!(lower_cast_permission(&ctx, &missing_inner_method).is_err());

    let both_keys = static_ability(
        "static:front:n1",
        "disguise.action",
        "all",
        None,
        1,
        0,
        text.len() as u64,
        &[DISGUISE_CAPABILITY],
        json!({
            "handler_id": DISGUISE_HANDLER_ID,
            "schema_version": 1,
            "event": "disguise.action",
            "requires_complete_card_program": true,
            "disguise": {
                "schema_version": 1,
                "requirements": mana_json(1, 0, 1, 0, 0, 0, 0)
            },
            "face_down_method": {
                "schema_version": 1,
                "method": "disguise",
                "requirements": mana_json(1, 0, 1, 0, 0, 0, 0)
            }
        }),
    );
    assert!(lower_cast_permission(&ctx, &both_keys).is_err());

    let v2_disguise = static_ability(
        "static:front:n1",
        "disguise.action",
        "all",
        None,
        1,
        0,
        text.len() as u64,
        &[DISGUISE_CAPABILITY],
        json!({
            "handler_id": DISGUISE_HANDLER_ID,
            "schema_version": 1,
            "event": "disguise.action",
            "requires_complete_card_program": true,
            "face_down_method": {
                "schema_version": 2,
                "method": "disguise",
                "requirements": mana_json(2, 0, 0, 0, 0, 0, 0),
                "hybrid_symbols": ["B/R", "B/R"]
            }
        }),
    );
    assert_eq!(
        lower_cast_permission(&ctx, &v2_disguise).unwrap(),
        Some(AbilityKind::CastPermission {
            permission: CastPermission::Disguise {
                mana: ManaCost {
                    generic: 2,
                    colored: [0; 6],
                },
                extended_mana: Some(ExtendedManaCost {
                    symbols: vec![
                        SpecialManaSymbol::Hybrid {
                            left: ManaColor::Black,
                            right: ManaColor::Red,
                        },
                        SpecialManaSymbol::Hybrid {
                            left: ManaColor::Black,
                            right: ManaColor::Red,
                        },
                    ],
                    x_count: 0,
                }),
            }
        })
    );

    let cloak = static_ability(
        "static:front:n1",
        "cloak.action",
        "all",
        None,
        1,
        0,
        text.len() as u64,
        &[CLOAK_CAPABILITY],
        json!({
            "handler_id": CLOAK_HANDLER_ID,
            "schema_version": 1,
            "event": "cloak.action",
            "requires_complete_card_program": true,
            "face_down_method": {
                "schema_version": 1,
                "method": "cloak",
                "requirements": mana_json(2, 0, 1, 0, 0, 0, 0)
            }
        }),
    );
    assert_eq!(
        lower_cast_permission(&ctx, &cloak).unwrap(),
        Some(AbilityKind::CastPermission {
            permission: CastPermission::Cloak {
                mana: ManaCost {
                    generic: 2,
                    colored: [0, 1, 0, 0, 0, 0],
                }
            }
        })
    );
}

#[test]
fn evoke_lowers_v2_single_variant_and_hybrid_and_rejects_bad_variants() {
    let single_line = "Evoke {2}{U}";
    let single_rec = base_record("oid", single_line);
    let single_prog = base_program("oid", single_line, vec![]);
    let single_ctx = LoweringContext::new(&single_rec, &single_prog, 6);
    let single_ab = static_ability(
        "static:front:n1",
        "cast.cost",
        "all",
        None,
        1,
        0,
        single_line.len() as u64,
        &[EVOKE_CAPABILITY_ID],
        json!({
            "handler_id": EVOKE_HANDLER_ID,
            "schema_version": 1,
            "event": "cast.cost",
            "evoke": {
                "schema_version": 2,
                "ability_id": "ab1",
                "line_index": 0,
                "oracle_line": single_line,
                "cost_text": "{2}{U}",
                "mana_variants": [mana_json(2, 0, 1, 0, 0, 0, 0)]
            }
        }),
    );
    assert_eq!(
        lower_cast_permission(&single_ctx, &single_ab).unwrap(),
        Some(AbilityKind::CastPermission {
            permission: CastPermission::Evoke {
                mana: ManaCost {
                    generic: 2,
                    colored: [0, 1, 0, 0, 0, 0],
                },
                extended_mana: None,
            }
        })
    );

    let hybrid_line = "Evoke {R/W}{R/W}";
    let hybrid_rec = base_record("oid", hybrid_line);
    let hybrid_prog = base_program("oid", hybrid_line, vec![]);
    let hybrid_ctx = LoweringContext::new(&hybrid_rec, &hybrid_prog, 6);
    let hybrid_ab = static_ability(
        "static:front:n1",
        "cast.cost",
        "all",
        None,
        1,
        0,
        hybrid_line.len() as u64,
        &[EVOKE_CAPABILITY_ID],
        json!({
            "handler_id": EVOKE_HANDLER_ID,
            "schema_version": 1,
            "event": "cast.cost",
            "evoke": {
                "schema_version": 2,
                "ability_id": "ab1",
                "line_index": 0,
                "oracle_line": hybrid_line,
                "cost_text": "{R/W}{R/W}",
                "mana_variants": [
                    mana_json(0, 0, 0, 0, 2, 0, 0),
                    mana_json(0, 1, 0, 0, 1, 0, 0),
                    mana_json(0, 2, 0, 0, 0, 0, 0)
                ]
            }
        }),
    );
    assert_eq!(
        lower_cast_permission(&hybrid_ctx, &hybrid_ab).unwrap(),
        Some(AbilityKind::CastPermission {
            permission: CastPermission::Evoke {
                mana: ZERO_MANA,
                extended_mana: Some(ExtendedManaCost {
                    symbols: vec![
                        SpecialManaSymbol::Hybrid {
                            left: ManaColor::Red,
                            right: ManaColor::White,
                        },
                        SpecialManaSymbol::Hybrid {
                            left: ManaColor::Red,
                            right: ManaColor::White,
                        },
                    ],
                    x_count: 0,
                }),
            }
        })
    );

    let dup_variants = static_ability(
        "static:front:n1",
        "cast.cost",
        "all",
        None,
        1,
        0,
        hybrid_line.len() as u64,
        &[EVOKE_CAPABILITY_ID],
        json!({
            "handler_id": EVOKE_HANDLER_ID,
            "schema_version": 1,
            "event": "cast.cost",
            "evoke": {
                "schema_version": 2,
                "ability_id": "ab1",
                "line_index": 0,
                "oracle_line": hybrid_line,
                "cost_text": "{R/W}{R/W}",
                "mana_variants": [
                    mana_json(0, 0, 0, 0, 2, 0, 0),
                    mana_json(0, 0, 0, 0, 2, 0, 0),
                    mana_json(0, 2, 0, 0, 0, 0, 0)
                ]
            }
        }),
    );
    assert!(lower_cast_permission(&hybrid_ctx, &dup_variants).is_err());

    let missing_variant = static_ability(
        "static:front:n1",
        "cast.cost",
        "all",
        None,
        1,
        0,
        hybrid_line.len() as u64,
        &[EVOKE_CAPABILITY_ID],
        json!({
            "handler_id": EVOKE_HANDLER_ID,
            "schema_version": 1,
            "event": "cast.cost",
            "evoke": {
                "schema_version": 2,
                "ability_id": "ab1",
                "line_index": 0,
                "oracle_line": hybrid_line,
                "cost_text": "{R/W}{R/W}",
                "mana_variants": [
                    mana_json(0, 0, 0, 0, 2, 0, 0),
                    mana_json(0, 2, 0, 0, 0, 0, 0)
                ]
            }
        }),
    );
    assert!(lower_cast_permission(&hybrid_ctx, &missing_variant).is_err());

    let twobrid_line = "Evoke {2/R}{2/R}";
    let twobrid_rec = base_record("oid", twobrid_line);
    let twobrid_prog = base_program("oid", twobrid_line, vec![]);
    let twobrid_ctx = LoweringContext::new(&twobrid_rec, &twobrid_prog, 6);
    let twobrid_ab = static_ability(
        "static:front:n1",
        "cast.cost",
        "all",
        None,
        1,
        0,
        twobrid_line.len() as u64,
        &[EVOKE_CAPABILITY_ID],
        json!({
            "handler_id": EVOKE_HANDLER_ID,
            "schema_version": 1,
            "event": "cast.cost",
            "evoke": {
                "schema_version": 2,
                "ability_id": "ab1",
                "line_index": 0,
                "oracle_line": twobrid_line,
                "cost_text": "{2/R}{2/R}",
                "mana_variants": [
                    mana_json(4, 0, 0, 0, 0, 0, 0),
                    mana_json(0, 0, 0, 0, 2, 0, 0)
                ]
            }
        }),
    );
    assert!(lower_cast_permission(&twobrid_ctx, &twobrid_ab).is_err());

    // Corpus shape: active_zone == "stack" and reminder text stripped in oracle_line.
    let evoked_oracle = "When this creature enters, destroy target artifact.\nEvoke {R} (You may cast this spell for its evoke cost. If you do, it's sacrificed when it enters.)";
    let evoked_rec = base_record("oid", evoked_oracle);
    let evoked_prog = base_program("oid", evoked_oracle, vec![]);
    let evoked_ctx = LoweringContext::new(&evoked_rec, &evoked_prog, 6);
    let evoked_ab = static_ability(
        "static:front:n2",
        "cast.cost",
        "stack",
        None,
        2,
        0,
        9,
        &[EVOKE_CAPABILITY_ID],
        json!({
            "handler_id": EVOKE_HANDLER_ID,
            "schema_version": 1,
            "event": "cast.cost",
            "evoke": {
                "schema_version": 2,
                "ability_id": "ab2",
                "line_index": 1,
                "oracle_line": "Evoke {R}",
                "cost_text": "{R}",
                "mana_variants": [mana_json(0, 0, 0, 0, 1, 0, 0)]
            }
        }),
    );
    assert_eq!(
        lower_cast_permission(&evoked_ctx, &evoked_ab).unwrap(),
        Some(AbilityKind::CastPermission {
            permission: CastPermission::Evoke {
                mana: ManaCost {
                    generic: 0,
                    colored: [0, 0, 0, 1, 0, 0],
                },
                extended_mana: None,
            }
        })
    );

    let hybrid_rem_oracle = "Evoke {R/G}{R/G} (You may cast this spell for its evoke cost. If you do, it's sacrificed when it enters.)";
    let hybrid_rem_rec = base_record("oid", hybrid_rem_oracle);
    let hybrid_rem_prog = base_program("oid", hybrid_rem_oracle, vec![]);
    let hybrid_rem_ctx = LoweringContext::new(&hybrid_rem_rec, &hybrid_rem_prog, 6);
    let hybrid_rem_ab = static_ability(
        "static:front:n1",
        "cast.cost",
        "stack",
        None,
        1,
        0,
        16,
        &[EVOKE_CAPABILITY_ID],
        json!({
            "handler_id": EVOKE_HANDLER_ID,
            "schema_version": 1,
            "event": "cast.cost",
            "evoke": {
                "schema_version": 2,
                "ability_id": "ab1",
                "line_index": 0,
                "oracle_line": "Evoke {R/G}{R/G}",
                "cost_text": "{R/G}{R/G}",
                "mana_variants": [
                    mana_json(0, 0, 0, 0, 2, 0, 0),
                    mana_json(0, 0, 0, 0, 1, 1, 0),
                    mana_json(0, 0, 0, 0, 0, 2, 0)
                ]
            }
        }),
    );
    assert_eq!(
        lower_cast_permission(&hybrid_rem_ctx, &hybrid_rem_ab).unwrap(),
        Some(AbilityKind::CastPermission {
            permission: CastPermission::Evoke {
                mana: ZERO_MANA,
                extended_mana: Some(ExtendedManaCost {
                    symbols: vec![
                        SpecialManaSymbol::Hybrid {
                            left: ManaColor::Red,
                            right: ManaColor::Green,
                        },
                        SpecialManaSymbol::Hybrid {
                            left: ManaColor::Red,
                            right: ManaColor::Green,
                        },
                    ],
                    x_count: 0,
                }),
            }
        })
    );

    let bad_evoke_zone = static_ability(
        "static:front:n2",
        "cast.cost",
        "battlefield",
        None,
        2,
        0,
        9,
        &[EVOKE_CAPABILITY_ID],
        json!({
            "handler_id": EVOKE_HANDLER_ID,
            "schema_version": 1,
            "event": "cast.cost",
            "evoke": {
                "schema_version": 2,
                "ability_id": "ab2",
                "line_index": 1,
                "oracle_line": "Evoke {R}",
                "cost_text": "{R}",
                "mana_variants": [mana_json(0, 0, 0, 0, 1, 0, 0)]
            }
        }),
    );
    assert!(lower_cast_permission(&evoked_ctx, &bad_evoke_zone).is_err());

    let bad_evoke_line = static_ability(
        "static:front:n2",
        "cast.cost",
        "stack",
        None,
        2,
        0,
        9,
        &[EVOKE_CAPABILITY_ID],
        json!({
            "handler_id": EVOKE_HANDLER_ID,
            "schema_version": 1,
            "event": "cast.cost",
            "evoke": {
                "schema_version": 2,
                "ability_id": "ab2",
                "line_index": 1,
                "oracle_line": "Evoke {U}",
                "cost_text": "{U}",
                "mana_variants": [mana_json(0, 1, 0, 0, 0, 0, 0)]
            }
        }),
    );
    assert!(lower_cast_permission(&evoked_ctx, &bad_evoke_line).is_err());
}

#[test]
fn graveyard_fixed_payment_binds_pinned_terms_to_the_printed_source() {
    let witnesses: &[(&str, u64, u64, u64, &[&str], &str)] = &[
    (
        r#"Enchant creature
Enchanted creature gets +3/+1, has flying, and is a Demon in addition to its other types.
You may cast this card from your graveyard by paying 3 life and discarding a card in addition to paying its other costs."#, 3, 107, 227,
        &["casting.additional_cost.fixed_life_payment", "casting.additional_cost.fixed_life_zone", "casting.additional_cost.zone_change.fixed_discard", "casting.zone.self_graveyard.fixed_payment", "casting.zone.self_public_repeatable"],
        r#"{"event":"cast.zone.permission","handler_id":"permission.cast.self-graveyard-fixed-payment.v1","payment":{"additional_costs":[{"amount":3,"kind":"fixed_life_payment","schema_version":1},{"choice_field":"discard_cards","count":1,"kind":"zone_change","operation":"discard_one","predicate":{"colors_all":[],"colors_any":[],"controller":null,"exclude_ref":null,"excluded_types":[],"include_phased_out":false,"keywords_all":[],"known_to_actor":true,"owner":"$actor","subtypes_all":[],"supertypes_all":[],"tapped":null,"token":null,"types_all":[],"types_any":[],"zones":["hand"]},"schema_version":1}],"kind":"self_graveyard_fixed_payment","mana_cost":null,"schema_version":1},"requires_complete_card_program":true,"schema_version":1,"source_zone":"graveyard"}"#,
    ),
    (
        r#"Haste
Sarcophagus — You may cast this card from your graveyard by exiling another creature card from your graveyard in addition to paying its other costs."#, 2, 6, 154,
        &["casting.additional_cost.zone_change.fixed_exile", "casting.zone.self_graveyard.fixed_payment", "casting.zone.self_public_repeatable"],
        r#"{"event":"cast.zone.permission","handler_id":"permission.cast.self-graveyard-fixed-payment.v1","payment":{"additional_costs":[{"choice_field":"exile_cards","count":1,"kind":"zone_change","operation":"exile_one_from_graveyard","predicate":{"colors_all":[],"colors_any":[],"controller":null,"exclude_ref":null,"excluded_types":[],"include_phased_out":false,"keywords_all":[],"known_to_actor":true,"owner":"$actor","subtypes_all":[],"supertypes_all":[],"tapped":null,"token":null,"types_all":["creature"],"types_any":[],"zones":["graveyard"]},"schema_version":1}],"kind":"self_graveyard_fixed_payment","mana_cost":null,"schema_version":1},"requires_complete_card_program":true,"schema_version":1,"source_zone":"graveyard"}"#,
    ),
    (
        r#"Enchant creature
Enchanted creature gets +1/+1.
You may cast this card from your graveyard by paying {2}{W} rather than paying its mana cost."#, 3, 48, 141,
        &["casting.zone.self_graveyard.fixed_payment", "casting.zone.self_public_repeatable"],
        r#"{"event":"cast.zone.permission","handler_id":"permission.cast.self-graveyard-fixed-payment.v1","payment":{"additional_costs":[],"kind":"self_graveyard_fixed_payment","mana_cost":"{2}{W}","schema_version":1},"requires_complete_card_program":true,"schema_version":1,"source_zone":"graveyard"}"#,
    ),
    (
        r#"This creature can't block.
Other Zombie creatures you control get +1/+1.
You may cast this creature from your graveyard if you pay {1} more to cast it for each other creature card in your graveyard."#, 3, 73, 198,
        &["casting.zone.self_graveyard.creature_count_surcharge", "casting.zone.self_graveyard.fixed_payment", "casting.zone.self_public_repeatable"],
        r#"{"event":"cast.zone.permission","handler_id":"permission.cast.self-graveyard-fixed-payment.v1","payment":{"additional_costs":[],"generic_per_other_creature_card":1,"kind":"self_graveyard_fixed_payment","mana_cost":null,"schema_version":2},"requires_complete_card_program":true,"schema_version":1,"source_zone":"graveyard"}"#,
    ),
    (
        r#"Flying
You may cast this creature from your graveyard by paying {B}{B} and sacrificing two creatures rather than paying its mana cost."#, 2, 7, 134,
        &["casting.additional_cost.fixed_sacrifice", "casting.zone.self_graveyard.fixed_payment", "casting.zone.self_public_repeatable"],
        r#"{"event":"cast.zone.permission","handler_id":"permission.cast.self-graveyard-fixed-payment.v1","payment":{"additional_costs":[{"choice_field":"sacrifice_cards","count":2,"kind":"zone_change","operation":"sacrifice_one","predicate":{"colors_all":[],"colors_any":[],"controller":"$actor","exclude_ref":null,"excluded_types":[],"include_phased_out":false,"keywords_all":[],"known_to_actor":true,"owner":null,"subtypes_all":[],"supertypes_all":[],"tapped":null,"token":null,"types_all":["creature"],"types_any":[],"zones":["battlefield"]},"schema_version":1}],"kind":"self_graveyard_fixed_payment","mana_cost":"{B}{B}","schema_version":1},"requires_complete_card_program":true,"schema_version":1,"source_zone":"graveyard"}"#,
    ),
    (
        r#"You may cast this card from your graveyard by paying 2 life and sacrificing an artifact or creature in addition to paying its other costs."#, 1, 0, 138,
        &["casting.additional_cost.fixed_life_payment", "casting.additional_cost.fixed_life_zone", "casting.additional_cost.fixed_sacrifice", "casting.zone.self_graveyard.fixed_payment", "casting.zone.self_public_repeatable"],
        r#"{"event":"cast.zone.permission","handler_id":"permission.cast.self-graveyard-fixed-payment.v1","payment":{"additional_costs":[{"amount":2,"kind":"fixed_life_payment","schema_version":1},{"choice_field":"sacrifice_cards","count":1,"kind":"zone_change","operation":"sacrifice_one","predicate":{"colors_all":[],"colors_any":[],"controller":"$actor","exclude_ref":null,"excluded_types":[],"include_phased_out":false,"keywords_all":[],"known_to_actor":true,"owner":null,"subtypes_all":[],"supertypes_all":[],"tapped":null,"token":null,"types_all":[],"types_any":["artifact","creature"],"zones":["battlefield"]},"schema_version":1}],"kind":"self_graveyard_fixed_payment","mana_cost":null,"schema_version":1},"requires_complete_card_program":true,"schema_version":1,"source_zone":"graveyard"}"#,
    ),
    ];
    for &(text, line, start, end, caps, handler) in witnesses {
        let rec = base_record("oid", text);
        let prog = base_program("oid", text, vec![]);
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let mut ability = static_ability(
            &format!("static:front:n{line}"), SELF_PUBLIC_ZONE_CAST_EVENT, "all",
            Some("self-graveyard-fixed-payment-v1"), line, start, end, caps, serde_json::from_str(handler).unwrap(),
        );
        assert!(matches!(lower_cast_permission(&ctx, &ability).unwrap(),
            Some(AbilityKind::CastPermission { permission: CastPermission::GraveyardPaid { .. } })));
        let prior = ability.handlers[0].clone();
        ability.handlers[0]["source_zone"] = json!("exile");
        assert!(lower_cast_permission(&ctx, &ability).is_err());
        ability.handlers[0] = prior;
        ability.handlers[0]["payment"]["mana_cost"] = json!("{7}");
        assert!(lower_cast_permission(&ctx, &ability).is_err());
        ability.handlers[0] = serde_json::from_str(handler).unwrap();
        ability.provenance["source_span"]["end"] = json!(end - 1);
        assert!(lower_cast_permission(&ctx, &ability).is_err());
    }
}

#[test]
fn graveyard_discard_binds_printed_count_and_payment_schema() {
    for (count, quantity) in [(1u16, "a card"), (2, "two cards")] {
        let line = format!("You may cast this card from your graveyard by discarding {quantity} in addition to paying its other costs.");
        let rec = base_record("oid", &line);
        let prog = base_program("oid", &line, vec![]);
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let mut ab = static_ability(
            "static:front:n1", SELF_PUBLIC_ZONE_CAST_EVENT, "all",
            Some("self-graveyard-fixed-discard-v1"), 1, 0, line.chars().count() as u64,
            GRAVEYARD_DISCARD_CAPS,
            json!({
                "handler_id": GRAVEYARD_DISCARD_HANDLER, "event": SELF_PUBLIC_ZONE_CAST_EVENT,
                "schema_version": 1, "requires_complete_card_program": true,
                "source_zone": "graveyard",
                "payment": { "schema_version": 1, "discard_count": count }
            }),
        );
        assert_eq!(lower_cast_permission(&ctx, &ab).unwrap(), Some(AbilityKind::CastPermission {
            permission: CastPermission::GraveyardDiscard { count }
        }));
        ab.handlers[0]["payment"]["discard_count"] = json!(3 - count);
        assert!(lower_cast_permission(&ctx, &ab).is_err());
        ab.handlers[0]["payment"]["discard_count"] = json!(count);
        ab.handlers[0]["payment"]["extra"] = json!(true);
        assert!(lower_cast_permission(&ctx, &ab).is_err());
    }
}

