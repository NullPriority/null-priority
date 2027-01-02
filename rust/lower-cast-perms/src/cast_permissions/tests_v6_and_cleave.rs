//! Unit tests for v6 flashback life payment, filtered library-top actions, W6M4 parsers, nonmana buyback, and cleave.

use serde_json::json;

use super::tests_core::*;
use super::tests_core::lower_cast_permission;
use super::*;

#[test]
fn flashback_life_payment_lowers_v6_and_gates_prev6() {
    let fb_line = "Flashback\u{2014}{1}{U}, Pay 3 life. (You may cast this card from your graveyard for its flashback cost. Then exile it.)";
    let text = format!("Target player draws two cards.\n{fb_line}");
    let rec = base_record("deep-analysis", &text);
    let prog = base_program("deep-analysis", &text, vec![]);
    let make_fb = |line: &str, life: Value, caps: &[&str]| {
        let start = "Target player draws two cards.\n".len() as u64;
        static_ability(
            "static:front:n2",
            "cast.cost",
            "all",
            Some(FLASHBACK_TEMPLATE_ID),
            2,
            start,
            start + line.len() as u64,
            caps,
            json!({
                "event": "cast.cost",
                "handler_id": FLASHBACK_HANDLER_ID,
                "schema_version": 1,
                "requires_complete_card_program": true,
                "flashback": {
                    "schema_version": 1,
                    "ability_id": "ab2",
                    "line_index": 1,
                    "oracle_line": line,
                    "cost_text": "{1}{U}",
                    "mana_cost": mana_json(1, 0, 1, 0, 0, 0, 0),
                    "life_payment": life
                }
            }),
        )
    };
    let both_caps = [FLASHBACK_CAPABILITY, FIXED_LIFE_PAYMENT_CAPABILITY];
    let ab = make_fb(fb_line, json!(3), &both_caps);

    // Positive (v6): lowers mana and life_payment
    assert_eq!(
        lower_cast_permission(&LoweringContext::new(&rec, &prog, 6), &ab).unwrap(),
        Some(AbilityKind::CastPermission {
            permission: CastPermission::Flashback {
                mana: ManaCost {
                    generic: 1,
                    colored: [0, 1, 0, 0, 0, 0],
                },
                life_payment: 3,
            }
        })
    );

    // Pre-v6 gate: rejects life_payment > 0 on schema v5
    assert!(lower_cast_permission(&LoweringContext::new(&rec, &prog, 5), &ab).is_err());

    // Adjacent rejects: missing capability, zero life_payment, mismatched oracle line
    let missing_cap = make_fb(fb_line, json!(3), &[FLASHBACK_CAPABILITY]);
    assert!(
        lower_cast_permission(&LoweringContext::new(&rec, &prog, 6), &missing_cap).is_err()
    );
    let zero_life = make_fb(fb_line, json!(0), &both_caps);
    assert!(lower_cast_permission(&LoweringContext::new(&rec, &prog, 6), &zero_life).is_err());
    let wrong_amount = make_fb(fb_line, json!(2), &both_caps);
    assert!(
        lower_cast_permission(&LoweringContext::new(&rec, &prog, 6), &wrong_amount).is_err()
    );
}

#[test]
fn library_top_action_lowers_filtered_shapes_and_rejects_adjacent() {
    let text = "You may look at the top card of your library any time.";
    let rec = base_record("top-filtered", text);
    let prog = base_program("top-filtered", text, vec![]);
    let ctx_v6 = LoweringContext::new(&rec, &prog, 6);
    let ctx_v5 = LoweringContext::new(&rec, &prog, 5);

    let q = |types_all: Vec<&str>,
             types_any: Vec<&str>,
             subtypes_all: Vec<&str>,
             supertypes_all: Vec<&str>,
             keywords_all: Vec<&str>,
             excluded_types: Vec<&str>| {
        json!({
            "colors_all": [],
            "colors_any": [],
            "controller": null,
            "exclude_ref": null,
            "excluded_types": excluded_types,
            "include_phased_out": false,
            "keywords_all": keywords_all,
            "known_to_actor": null,
            "owner": null,
            "subtypes_all": subtypes_all,
            "supertypes_all": supertypes_all,
            "tapped": null,
            "token": null,
            "types_all": types_all,
            "types_any": types_any,
            "zones": []
        })
    };
    let make_top = |lands: Vec<Value>, spells: Vec<Value>| {
        static_ability(
            "static:front:n1",
            "action.permission",
            "battlefield",
            Some("cast-library-top-public-query-v1"),
            1,
            0,
            text.len() as u64,
            &[LIBRARY_TOP_ACTION_CAPABILITY],
            json!({
                "event": "action.permission",
                "handler_id": LIBRARY_TOP_ACTION_HANDLER_ID,
                "land_queries": lands,
                "schema_version": 1,
                "spell_queries": spells
            }),
        )
    };

    // Errant and Giada: keywords_any [Flash, Flying]
    let errant = make_top(
        vec![],
        vec![
            q(vec![], vec![], vec![], vec![], vec!["flash"], vec!["land"]),
            q(vec![], vec![], vec![], vec![], vec!["flying"], vec!["land"]),
        ],
    );
    let mut expected = empty_filtered_top_of_library();
    if let TopOfLibraryFilter::Filtered {
        keywords_any,
        exclude_lands,
        ..
    } = &mut expected
    {
        *keywords_any = vec![Keyword::Flash, Keyword::Flying];
        *exclude_lands = true;
    }
    assert_eq!(
        lower_cast_permission(&ctx_v6, &errant).unwrap(),
        Some(AbilityKind::CastPermission {
            permission: CastPermission::PlayFromTopOfLibrary { filter: expected }
        })
    );
    // Pre-v6 gate
    assert_eq!(lower_cast_permission(&ctx_v5, &errant).unwrap(), None);

    // Nalia de'Arnise: subtypes_any [cleric, rogue, warrior, wizard]
    let nalia = make_top(
        vec![],
        vec![
            q(vec![], vec![], vec!["cleric"], vec![], vec![], vec!["land"]),
            q(vec![], vec![], vec!["rogue"], vec![], vec![], vec!["land"]),
            q(
                vec![],
                vec![],
                vec!["warrior"],
                vec![],
                vec![],
                vec!["land"],
            ),
            q(vec![], vec![], vec!["wizard"], vec![], vec![], vec!["land"]),
        ],
    );
    let mut expected = empty_filtered_top_of_library();
    if let TopOfLibraryFilter::Filtered {
        subtypes_any,
        exclude_lands,
        ..
    } = &mut expected
    {
        *subtypes_any = vec![
            "cleric".to_string(),
            "rogue".to_string(),
            "warrior".to_string(),
            "wizard".to_string(),
        ];
        *exclude_lands = true;
    }
    assert_eq!(
        lower_cast_permission(&ctx_v6, &nalia).unwrap(),
        Some(AbilityKind::CastPermission {
            permission: CastPermission::PlayFromTopOfLibrary { filter: expected }
        })
    );

    // Isu the Abominable: snow lands + snow spells
    let isu = make_top(
        vec![q(
            vec!["land"],
            vec![],
            vec![],
            vec!["snow"],
            vec![],
            vec![],
        )],
        vec![q(
            vec![],
            vec![],
            vec![],
            vec!["snow"],
            vec![],
            vec!["land"],
        )],
    );
    let mut expected = empty_filtered_top_of_library();
    if let TopOfLibraryFilter::Filtered {
        supertypes_all,
        allow_lands,
        ..
    } = &mut expected
    {
        *supertypes_all = vec!["snow".to_string()];
        *allow_lands = true;
    }
    assert_eq!(
        lower_cast_permission(&ctx_v6, &isu).unwrap(),
        Some(AbilityKind::CastPermission {
            permission: CastPermission::PlayFromTopOfLibrary { filter: expected }
        })
    );

    // Crystal Skull, Isu Spyglass: historic lands + historic spells
    let skull = make_top(
        vec![
            q(
                vec!["artifact", "land"],
                vec![],
                vec![],
                vec![],
                vec![],
                vec![],
            ),
            q(
                vec!["land"],
                vec![],
                vec![],
                vec!["legendary"],
                vec![],
                vec![],
            ),
            q(vec!["land"], vec![], vec!["saga"], vec![], vec![], vec![]),
        ],
        vec![
            q(
                vec!["artifact"],
                vec![],
                vec![],
                vec![],
                vec![],
                vec!["land"],
            ),
            q(
                vec![],
                vec![],
                vec![],
                vec!["legendary"],
                vec![],
                vec!["land"],
            ),
            q(vec![], vec![], vec!["saga"], vec![], vec![], vec!["land"]),
        ],
    );
    let mut expected = empty_filtered_top_of_library();
    if let TopOfLibraryFilter::Filtered {
        allow_lands,
        historic,
        ..
    } = &mut expected
    {
        *allow_lands = true;
        *historic = true;
    }
    assert_eq!(
        lower_cast_permission(&ctx_v6, &skull).unwrap(),
        Some(AbilityKind::CastPermission {
            permission: CastPermission::PlayFromTopOfLibrary { filter: expected }
        })
    );

    // Melek / Precognition Field: types_any [Instant, Sorcery]
    let melek = make_top(
        vec![],
        vec![q(
            vec![],
            vec!["instant", "sorcery"],
            vec![],
            vec![],
            vec![],
            vec!["land"],
        )],
    );
    let mut expected = empty_filtered_top_of_library();
    if let TopOfLibraryFilter::Filtered {
        types_any,
        exclude_lands,
        ..
    } = &mut expected
    {
        *types_any = vec![CardType::Instant, CardType::Sorcery];
        *exclude_lands = true;
    }
    assert_eq!(
        lower_cast_permission(&ctx_v6, &melek).unwrap(),
        Some(AbilityKind::CastPermission {
            permission: CastPermission::PlayFromTopOfLibrary { filter: expected }
        })
    );

    // Traveling Chocobo: lands + Bird spells
    let chocobo = make_top(
        vec![q(vec!["land"], vec![], vec![], vec![], vec![], vec![])],
        vec![q(
            vec![],
            vec![],
            vec!["bird"],
            vec![],
            vec![],
            vec!["land"],
        )],
    );
    let mut expected = empty_filtered_top_of_library();
    if let TopOfLibraryFilter::Filtered {
        subtypes_all,
        allow_lands,
        ..
    } = &mut expected
    {
        *subtypes_all = vec!["bird".to_string()];
        *allow_lands = true;
    }
    assert_eq!(
        lower_cast_permission(&ctx_v6, &chocobo).unwrap(),
        Some(AbilityKind::CastPermission {
            permission: CastPermission::PlayFromTopOfLibrary { filter: expected }
        })
    );

    // Madame Web, Clairvoyant's captured Spider and noncreature spell queries.
    let madame_web = make_top(
        vec![],
        vec![
            q(vec![], vec![], vec!["spider"], vec![], vec![], vec!["land"]),
            q(
                vec![],
                vec![],
                vec![],
                vec![],
                vec![],
                vec!["creature", "land"],
            ),
        ],
    );
    assert_eq!(
        lower_cast_permission(&ctx_v6, &madame_web).unwrap(),
        Some(AbilityKind::CastPermission {
            permission: CastPermission::PlayFromTopOfLibrary {
                filter: TopOfLibraryFilter::NoncreatureOrSpider,
            },
        })
    );
    let mut wrong_subtype = madame_web;
    wrong_subtype.handlers[0]["spell_queries"][0]["subtypes_all"] = json!(["insect"]);
    assert!(lower_cast_permission(&ctx_v6, &wrong_subtype).is_err());

    let dup_subtype = make_top(
        vec![],
        vec![
            q(vec![], vec![], vec!["goblin"], vec![], vec![], vec!["land"]),
            q(vec![], vec![], vec!["goblin"], vec![], vec![], vec!["land"]),
        ],
    );
    assert!(lower_cast_permission(&ctx_v6, &dup_subtype).is_err());

    let mixed = make_top(
        vec![],
        vec![
            q(vec![], vec![], vec!["goblin"], vec![], vec![], vec!["land"]),
            q(vec![], vec![], vec![], vec![], vec!["flying"], vec!["land"]),
        ],
    );
    assert!(lower_cast_permission(&ctx_v6, &mixed).is_err());

    let incomplete_historic = make_top(
        vec![
            q(
                vec!["artifact", "land"],
                vec![],
                vec![],
                vec![],
                vec![],
                vec![],
            ),
            q(
                vec!["land"],
                vec![],
                vec![],
                vec!["legendary"],
                vec![],
                vec![],
            ),
        ],
        vec![
            q(
                vec!["artifact"],
                vec![],
                vec![],
                vec![],
                vec![],
                vec!["land"],
            ),
            q(
                vec![],
                vec![],
                vec![],
                vec!["legendary"],
                vec![],
                vec!["land"],
            ),
        ],
    );
    assert!(lower_cast_permission(&ctx_v6, &incomplete_historic).is_err());
}

#[test]
fn lowers_beam_me_up_harmonize_and_offering_with_v6_gate_and_closed_keys() {
    let record = base_record("oid", "Beam me up {2}{U}");
    let program = base_program("oid", "Beam me up {2}{U}", vec![]);
    let ctx_v5 = LoweringContext::new(&record, &program, 5);
    let ctx_v6 = LoweringContext::new(&record, &program, 6);

    let beam_spec = json!({
        "schema_version": 1,
        "cost_text": "{2}{U}",
        "generic": 2,
        "colored": [["U", 1]]
    });
    let mut beam_canonical = String::new();
    write_canonical_json(&beam_spec, &mut beam_canonical).unwrap();
    let mut beam_fp = String::with_capacity(64);
    for byte in sha256(beam_canonical.as_bytes()).as_ref() {
        let _ = write!(&mut beam_fp, "{byte:02x}");
    }
    let beam_ability = static_ability(
        "static:front:n1",
        "cast.cost",
        "graveyard",
        Some(BEAM_ME_UP_HANDLER_ID),
        1,
        0,
        18,
        &[BEAM_ME_UP_CAPABILITY],
        json!({
            "handler_id": BEAM_ME_UP_HANDLER_ID,
            "schema_version": 1,
            "event": "cast.cost",
            "spec": beam_spec,
            "fingerprint": beam_fp
        }),
    );
    assert_eq!(lower_cast_permission(&ctx_v5, &beam_ability).unwrap(), None);
    assert_eq!(
        lower_cast_permission(&ctx_v6, &beam_ability).unwrap(),
        Some(AbilityKind::CastPermission {
            permission: CastPermission::BeamMeUp {
                mana: ManaCost {
                    generic: 2,
                    colored: [0, 1, 0, 0, 0, 0],
                }
            }
        })
    );
    let bad_beam_fp = static_ability(
        "static:front:n1",
        "cast.cost",
        "graveyard",
        Some(BEAM_ME_UP_HANDLER_ID),
        1,
        0,
        18,
        &[BEAM_ME_UP_CAPABILITY],
        json!({
            "handler_id": BEAM_ME_UP_HANDLER_ID,
            "schema_version": 1,
            "event": "cast.cost",
            "spec": beam_spec,
            "fingerprint": "0".repeat(64)
        }),
    );
    assert!(lower_cast_permission(&ctx_v6, &bad_beam_fp).is_err());

    let fixed_record = base_record("oid", "Harmonize {3}{G}");
    let fixed_program = base_program("oid", "Harmonize {3}{G}", vec![]);
    let fixed_ctx = LoweringContext::new(&fixed_record, &fixed_program, 6);
    let harmonize_fixed = static_ability(
        "static:front:n1",
        "cast.cost",
        "all",
        Some("fixed-mana-harmonize-v1"),
        1,
        0,
        16,
        &[
            HARMONIZE_FIXED_MANA_CAPABILITY,
            FIXED_TAP_ADDITIONAL_COST_CAPABILITY,
            HARMONIZE_ZONE_CHANGE_REPLACEMENT_CAPABILITY,
        ],
        json!({
            "handler_id": HARMONIZE_FIXED_MANA_HANDLER_ID,
            "schema_version": 1,
            "event": "cast.cost",
            "requires_complete_card_program": true,
            "harmonize": {
                "schema_version": 2,
                "mana": mana_json(3, 0, 0, 0, 0, 1, 0)
            }
        }),
    );
    assert_eq!(
        lower_cast_permission(&ctx_v5, &harmonize_fixed).unwrap(),
        None
    );
    assert_eq!(
        lower_cast_permission(&fixed_ctx, &harmonize_fixed).unwrap(),
        Some(AbilityKind::CastPermission {
            permission: CastPermission::Harmonize {
                mana: ManaCost {
                    generic: 3,
                    colored: [0, 0, 0, 0, 1, 0],
                },
                announced_x: false,
            }
        })
    );

    let x_record = base_record("oid", "Harmonize {X}{G}{G}");
    let mut x_program = base_program("oid", "Harmonize {X}{G}{G}", vec![]);
    x_program.faces[0].mana_cost = Some("{X}{G}".into());
    let x_ctx = LoweringContext::new(&x_record, &x_program, 6);
    let harmonize_x = static_ability(
        "static:front:n1",
        "cast.cost",
        "all",
        Some("fixed-announced-x-harmonize-v1"),
        1,
        0,
        19,
        &[
            HARMONIZE_ANNOUNCED_X_CAPABILITY,
            FIXED_TAP_ADDITIONAL_COST_CAPABILITY,
            HARMONIZE_DECLARED_EFFECT_AMOUNT_CAPABILITY,
            HARMONIZE_ZONE_CHANGE_REPLACEMENT_CAPABILITY,
        ],
        json!({
            "handler_id": HARMONIZE_ANNOUNCED_X_HANDLER_ID,
            "schema_version": 1,
            "event": "cast.cost",
            "requires_complete_card_program": true,
            "harmonize": {
                "schema_version": 1,
                "mana": mana_json(0, 0, 0, 0, 0, 2, 0)
            }
        }),
    );
    assert_eq!(
        lower_cast_permission(&x_ctx, &harmonize_x).unwrap(),
        Some(AbilityKind::CastPermission {
            permission: CastPermission::Harmonize {
                mana: ManaCost {
                    generic: 0,
                    colored: [0, 0, 0, 0, 2, 0],
                },
                announced_x: true,
            }
        })
    );

    let mut mismatched_x = harmonize_x.clone();
    mismatched_x.handlers[0]["harmonize"]["mana"]["G"] = json!(1);
    assert!(lower_cast_permission(&x_ctx, &mismatched_x).is_err());
    assert!(lower_cast_permission(&fixed_ctx, &harmonize_x).is_err());

    let offering = static_ability(
        "static:front:n1",
        "cast.cost",
        "all",
        None,
        1,
        0,
        15,
        &[OFFERING_CAPABILITY],
        json!({
            "handler_id": OFFERING_HANDLER_ID,
            "schema_version": 1,
            "event": "cast.cost",
            "requires_complete_card_program": true,
            "offering": {
                "schema_version": 1,
                "subtype": "goblin"
            }
        }),
    );
    assert_eq!(lower_cast_permission(&ctx_v5, &offering).unwrap(), None);
    let offering_program = base_program(&record.oracle_id, "Goblin offering", vec![offering.clone()]);
    let offering_context = LoweringContext::new(&record, &offering_program, 6)
        .with_face(&offering_program.faces[0]);
    assert!(lower_cast_permission(&ctx_v6, &offering).is_err());
    assert_eq!(
        lower_cast_permission(&offering_context, &offering).unwrap(),
        Some(AbilityKind::CastPermission {
            permission: CastPermission::Offering {
                subtype: "goblin".to_string(),
            }
        })
    );
    let bad_offering = static_ability(
        "static:front:n1",
        "cast.cost",
        "all",
        None,
        1,
        0,
        15,
        &[OFFERING_CAPABILITY],
        json!({
            "handler_id": OFFERING_HANDLER_ID,
            "schema_version": 1,
            "event": "cast.cost",
            "requires_complete_card_program": true,
            "offering": {
                "schema_version": 1,
                "subtype": "Goblin"
            }
        }),
    );
    assert!(lower_cast_permission(&ctx_v6, &bad_offering).is_err());
}

#[test]
fn w6m4_disturb_parser_accepts_closed_v1_and_rejects_malformed() {
    let ab = static_ability(
        "static:Lunarch Veteran:n2",
        "cast.cost",
        "all",
        None,
        2,
        0,
        20,
        &[DISTURB_CAPABILITY_ID],
        json!({
            "handler_id": DISTURB_HANDLER_ID,
            "schema_version": 1,
            "event": "cast.cost",
            "requires_complete_card_program": true,
            "disturb": {
                "schema_version": 1,
                "front_face": "Lunarch Veteran",
                "back_face": "Luminous Phantom",
                "instance_id": "front:disturb:line:2",
                "requirements": mana_json(1, 1, 0, 0, 0, 0, 0)
            }
        }),
    );
    let parsed = parse_disturb_spec(&ab).unwrap();
    assert_eq!(parsed.front_face, "Lunarch Veteran");
    assert_eq!(parsed.back_face, "Luminous Phantom");
    assert_eq!(parsed.instance_id, "front:disturb:line:2");
    assert_eq!(parsed.mana.generic, 1);
    assert_eq!(parsed.mana.colored, [1, 0, 0, 0, 0, 0]);

    let bad = static_ability(
        "static:Lunarch Veteran:n2",
        "cast.cost",
        "all",
        None,
        2,
        0,
        20,
        &[DISTURB_CAPABILITY_ID],
        json!({
            "handler_id": DISTURB_HANDLER_ID,
            "schema_version": 1,
            "event": "cast.cost",
            "requires_complete_card_program": true,
            "disturb": {
                "schema_version": 1,
                "front_face": "Lunarch Veteran",
                "back_face": "Lunarch Veteran",
                "instance_id": "front:disturb:line:2",
                "requirements": mana_json(1, 1, 0, 0, 0, 0, 0)
            }
        }),
    );
    assert!(parse_disturb_spec(&bad).is_err());

    let record = base_record("0761a0e7-d443-4bab-bb15-307c83d4a6a1", "");
    let program = base_program("0761a0e7-d443-4bab-bb15-307c83d4a6a1", "", vec![]);
    let ctx_v5 = LoweringContext::new(&record, &program, 5);
    let ctx_v6 = LoweringContext::new(&record, &program, 6);
    assert!(lower_cast_permission(&ctx_v5, &ab).unwrap().is_none());
    assert_eq!(
        lower_cast_permission(&ctx_v6, &ab).unwrap(),
        Some(AbilityKind::CastPermission {
            permission: CastPermission::Disturb {
                mana: ManaCost {
                    generic: 1,
                    colored: [1, 0, 0, 0, 0, 0],
                },
                front_face: "Lunarch Veteran".to_string(),
                back_face: "Luminous Phantom".to_string(),
                instance_id: "front:disturb:line:2".to_string(),
            },
        })
    );
}

#[test]
fn w6m4_impending_parser_accepts_closed_v1_and_rejects_zero_counters() {
    let ab = static_ability(
        "static:front:n1:impending-price",
        "cast.cost",
        "stack",
        None,
        1,
        0,
        25,
        &[IMPENDING_CAPABILITY_ID],
        json!({
            "handler_id": IMPENDING_HANDLER_ID,
            "schema_version": 1,
            "event": "cast.cost",
            "requires_complete_card_program": true,
            "impending": {
                "schema_version": 1,
                "mana_cost": "{1}{U}{U}",
                "time_counters": 4
            }
        }),
    );
    let parsed = parse_impending_spec(&ab).unwrap();
    assert_eq!(parsed.time_counters, 4);
    assert_eq!(parsed.mana.generic, 1);
    assert_eq!(parsed.mana.colored, [0, 2, 0, 0, 0, 0]);

    let zero = static_ability(
        "static:front:n1:impending-price",
        "cast.cost",
        "stack",
        None,
        1,
        0,
        25,
        &[IMPENDING_CAPABILITY_ID],
        json!({
            "handler_id": IMPENDING_HANDLER_ID,
            "schema_version": 1,
            "event": "cast.cost",
            "requires_complete_card_program": true,
            "impending": {
                "schema_version": 1,
                "mana_cost": "{1}{U}{U}",
                "time_counters": 0
            }
        }),
    );
    assert!(parse_impending_spec(&zero).is_err());

    let record = base_record("31196f0b-33ee-4981-ac97-24226e8b405f", "");
    let program = base_program("31196f0b-33ee-4981-ac97-24226e8b405f", "", vec![]);
    let ctx_v5 = LoweringContext::new(&record, &program, 5);
    let ctx_v6 = LoweringContext::new(&record, &program, 6);
    assert!(lower_cast_permission(&ctx_v5, &ab).unwrap().is_none());
    assert_eq!(
        lower_cast_permission(&ctx_v6, &ab).unwrap(),
        Some(AbilityKind::CastPermission {
            permission: CastPermission::Impending {
                mana: ManaCost {
                    generic: 1,
                    colored: [0, 2, 0, 0, 0, 0],
                },
                time_counters: 4,
            },
        })
    );
}

#[test]
fn w6m4_evoke_hand_exile_parser_accepts_closed_v1_and_rejects_bad_hash() {
    let ab = static_ability(
        "static:front:n3",
        "cast.cost",
        "stack",
        None,
        3,
        0,
        30,
        &[
            ESCAPE_EXILE_CAPABILITY,
            EVOKE_HAND_EXILE_CAPABILITY_ID,
            EVOKE_CAPABILITY_ID,
        ],
        json!({
            "handler_id": EVOKE_HAND_EXILE_HANDLER_ID,
            "schema_version": 1,
            "event": "cast.cost",
            "requires_complete_card_program": true,
            "evoke": {
                "schema_version": 1,
                "ability_id": "ab3",
                "line_index": 2,
                "color": "B",
                "source_line_hash": "190c253b5d786986ed6f2418680d1fa193bfca9e0f88b286fac0095819694163"
            }
        }),
    );
    let parsed = parse_evoke_hand_exile_spec(&ab).unwrap();
    assert_eq!(parsed.ability_id, "ab3");
    assert_eq!(parsed.line_index, 2);
    assert_eq!(parsed.color, ManaColor::Black);

    let bad_hash = static_ability(
        "static:front:n3",
        "cast.cost",
        "stack",
        None,
        3,
        0,
        30,
        &[
            ESCAPE_EXILE_CAPABILITY,
            EVOKE_HAND_EXILE_CAPABILITY_ID,
            EVOKE_CAPABILITY_ID,
        ],
        json!({
            "handler_id": EVOKE_HAND_EXILE_HANDLER_ID,
            "schema_version": 1,
            "event": "cast.cost",
            "requires_complete_card_program": true,
            "evoke": {
                "schema_version": 1,
                "ability_id": "ab3",
                "line_index": 2,
                "color": "B",
                "source_line_hash": "not-a-sha256"
            }
        }),
    );
    assert!(parse_evoke_hand_exile_spec(&bad_hash).is_err());

    let bad_color = static_ability(
        "static:front:n3",
        "cast.cost",
        "stack",
        None,
        3,
        0,
        30,
        &[
            ESCAPE_EXILE_CAPABILITY,
            EVOKE_HAND_EXILE_CAPABILITY_ID,
            EVOKE_CAPABILITY_ID,
        ],
        json!({
            "handler_id": EVOKE_HAND_EXILE_HANDLER_ID,
            "schema_version": 1,
            "event": "cast.cost",
            "requires_complete_card_program": true,
            "evoke": {
                "schema_version": 1,
                "ability_id": "ab3",
                "line_index": 2,
                "color": "C",
                "source_line_hash": "190c253b5d786986ed6f2418680d1fa193bfca9e0f88b286fac0095819694163"
            }
        }),
    );
    assert!(parse_evoke_hand_exile_spec(&bad_color).is_err());

    let id = "22222222-2222-4222-8222-222222222222";
    let oracle = "Flying\nHaste\nEvoke—Exile a black card from your hand.";
    let record = base_record(id, oracle);
    let program = base_program(id, oracle, vec![ab.clone()]);
    let ctx_v5 = LoweringContext::new(&record, &program, 5).with_face(&program.faces[0]);
    let ctx_v6 = LoweringContext::new(&record, &program, 6).with_face(&program.faces[0]);
    let forged = ParsedEvokeHandExileSpec { color: ManaColor::Red, ..parsed };
    assert!(verify_evoke_hand_exile_source(&ctx_v6, &ab, &forged).is_err());
    assert!(lower_cast_permission(&ctx_v5, &ab).unwrap().is_none());
    assert_eq!(
        lower_cast_permission(&ctx_v6, &ab).unwrap(),
        Some(AbilityKind::CastPermission {
            permission: CastPermission::EvokeHandExile {
                mana: ZERO_MANA,
                exile_hand_color: ManaColor::Black,
            },
        })
    );
}

#[test]
fn w6m4_source_once_own_turn_parser_accepts_closed_v1_and_rejects_dup_origin() {
    let record = base_record("06bb4272-25d1-46db-8585-15f919267e1e", "");
    let program = base_program("06bb4272-25d1-46db-8585-15f919267e1e", "", vec![]);
    let ctx_v6 = LoweringContext::new(&record, &program, 6);
    let ab = static_ability(
        "static:front:n3",
        "cast.cost",
        "battlefield",
        None,
        3,
        0,
        40,
        &[SOURCE_ONCE_PER_TURN_CAPABILITY_ID],
        json!({
            "handler_id": SOURCE_ONCE_OWN_TURN_HANDLER_ID,
            "schema_version": 1,
            "event": "cast.cost",
            "requires_complete_card_program": true,
            "grant": {
                "schema_version": 1,
                "origins": ["hand", "library_top"],
                "predicates_any": [{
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
                }],
                "without_mana_cost": true
            }
        }),
    );
    let parsed = parse_source_once_own_turn_spec(&ctx_v6, &ab).unwrap();
    assert_eq!(
        parsed.origins,
        vec![SourceCastOrigin::Hand, SourceCastOrigin::LibraryTop]
    );
    assert_eq!(parsed.predicates_any.len(), 1);
    assert!(parsed.without_mana_cost);

    let dup = static_ability(
        "static:front:n3",
        "cast.cost",
        "battlefield",
        None,
        3,
        0,
        40,
        &[SOURCE_ONCE_PER_TURN_CAPABILITY_ID],
        json!({
            "handler_id": SOURCE_ONCE_OWN_TURN_HANDLER_ID,
            "schema_version": 1,
            "event": "cast.cost",
            "requires_complete_card_program": true,
            "grant": {
                "schema_version": 1,
                "origins": ["hand", "hand"],
                "predicates_any": [],
                "without_mana_cost": true
            }
        }),
    );
    assert!(parse_source_once_own_turn_spec(&ctx_v6, &dup).is_err());

    let ctx_v5 = LoweringContext::new(&record, &program, 5);
    assert!(lower_cast_permission(&ctx_v5, &ab).unwrap().is_none());
    assert_eq!(
        lower_cast_permission(&ctx_v6, &ab).unwrap(),
        Some(AbilityKind::CastPermission {
            permission: CastPermission::SourceOnceOwnTurn {
                origins: vec![SourceCastOrigin::Hand, SourceCastOrigin::LibraryTop],
                predicates_any: parsed.predicates_any,
                without_mana_cost: true,
            },
        })
    );
}

#[test]
fn w6m4_fixed_battlefield_grant_parser_accepts_v1_and_v2_and_rejects_malformed() {
    let record = base_record("0b4a9a8b-5c8b-4e92-a3e8-1d0b5a4d9f11", "");
    let program = base_program("0b4a9a8b-5c8b-4e92-a3e8-1d0b5a4d9f11", "", vec![]);
    let ctx_v5 = LoweringContext::new(&record, &program, 5);
    let ctx_v6 = LoweringContext::new(&record, &program, 6);

    let empty_pred = json!({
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
    });

    let v1_wubrg = static_ability(
        "static:front:n1",
        "cast.cost",
        "battlefield",
        None,
        1,
        0,
        40,
        &[FIXED_BATTLEFIELD_GRANT_CAPABILITY_ID],
        json!({
            "handler_id": FIXED_BATTLEFIELD_GRANT_HANDLER_ID,
            "schema_version": 1,
            "event": "cast.cost",
            "requires_complete_card_program": true,
            "grant": {
                "schema_version": 1,
                "origin": "any",
                "mana": mana_json(0, 1, 1, 1, 1, 1, 0),
                "predicate": empty_pred,
                "without_mana_cost": false
            }
        }),
    );
    let parsed_v1 = parse_fixed_battlefield_grant_spec(&ctx_v6, &v1_wubrg).unwrap();
    assert_eq!(parsed_v1.origin, BattlefieldGrantOrigin::Any);
    assert_eq!(parsed_v1.mana.generic, 0);
    assert_eq!(parsed_v1.mana.colored, [1, 1, 1, 1, 1, 0]);
    assert!(!parsed_v1.without_mana_cost);
    assert_eq!(parsed_v1.turn_limited_scope, None);

    assert!(lower_cast_permission(&ctx_v5, &v1_wubrg).unwrap().is_none());
    assert_eq!(
        lower_cast_permission(&ctx_v6, &v1_wubrg).unwrap(),
        Some(AbilityKind::CastPermission {
            permission: CastPermission::BattlefieldAltCostGrant {
                mana: ManaCost {
                    generic: 0,
                    colored: [1, 1, 1, 1, 1, 0],
                },
                origin: BattlefieldGrantOrigin::Any,
                predicate: parsed_v1.predicate,
                without_mana_cost: false,
                turn_limited_scope: None,
            },
        })
    );

    let v2_exile = static_ability(
        "static:Tlincalli Hunter:n2",
        "cast.cost",
        "battlefield",
        None,
        2,
        0,
        40,
        &[TURN_LIMITED_BATTLEFIELD_GRANT_CAPABILITY_ID],
        json!({
            "handler_id": FIXED_BATTLEFIELD_GRANT_HANDLER_ID,
            "schema_version": 1,
            "event": "cast.cost",
            "requires_complete_card_program": true,
            "grant": {
                "schema_version": 2,
                "origin": "exile",
                "mana": mana_json(0, 0, 0, 0, 0, 0, 0),
                "predicate": {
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
                    "types_all": ["creature"],
                    "types_any": [],
                    "zones": []
                },
                "without_mana_cost": true,
                "turn_limited_scope": "exiled_creature"
            }
        }),
    );
    let parsed_v2 = parse_fixed_battlefield_grant_spec(&ctx_v6, &v2_exile).unwrap();
    assert_eq!(parsed_v2.origin, BattlefieldGrantOrigin::Exile);
    assert!(parsed_v2.without_mana_cost);
    assert_eq!(
        parsed_v2.turn_limited_scope,
        Some(BattlefieldGrantTurnLimitedScope::ExiledCreature)
    );
    assert_eq!(
        lower_cast_permission(&ctx_v6, &v2_exile).unwrap(),
        Some(AbilityKind::CastPermission {
            permission: CastPermission::BattlefieldAltCostGrant {
                mana: ZERO_MANA,
                origin: BattlefieldGrantOrigin::Exile,
                predicate: parsed_v2.predicate,
                without_mana_cost: true,
                turn_limited_scope: Some(BattlefieldGrantTurnLimitedScope::ExiledCreature),
            },
        })
    );

    let bad_cap = static_ability(
        "static:front:n1",
        "cast.cost",
        "battlefield",
        None,
        1,
        0,
        40,
        &[FIXED_BATTLEFIELD_GRANT_CAPABILITY_ID],
        json!({
            "handler_id": FIXED_BATTLEFIELD_GRANT_HANDLER_ID,
            "schema_version": 1,
            "event": "cast.cost",
            "requires_complete_card_program": true,
            "grant": {
                "schema_version": 2,
                "origin": "exile",
                "mana": mana_json(0, 0, 0, 0, 0, 0, 0),
                "predicate": empty_pred,
                "without_mana_cost": true,
                "turn_limited_scope": "exiled_spell"
            }
        }),
    );
    assert!(parse_fixed_battlefield_grant_spec(&ctx_v6, &bad_cap).is_err());

    let bad_free_nonzero = static_ability(
        "static:front:n1",
        "cast.cost",
        "battlefield",
        None,
        1,
        0,
        40,
        &[FIXED_BATTLEFIELD_GRANT_CAPABILITY_ID],
        json!({
            "handler_id": FIXED_BATTLEFIELD_GRANT_HANDLER_ID,
            "schema_version": 1,
            "event": "cast.cost",
            "requires_complete_card_program": true,
            "grant": {
                "schema_version": 1,
                "origin": "hand",
                "mana": mana_json(1, 0, 0, 0, 0, 0, 0),
                "predicate": empty_pred,
                "without_mana_cost": true
            }
        }),
    );
    assert!(parse_fixed_battlefield_grant_spec(&ctx_v6, &bad_free_nonzero).is_err());

    let bad_scope = static_ability(
        "static:front:n1",
        "cast.cost",
        "battlefield",
        None,
        1,
        0,
        40,
        &[TURN_LIMITED_BATTLEFIELD_GRANT_CAPABILITY_ID],
        json!({
            "handler_id": FIXED_BATTLEFIELD_GRANT_HANDLER_ID,
            "schema_version": 1,
            "event": "cast.cost",
            "requires_complete_card_program": true,
            "grant": {
                "schema_version": 2,
                "origin": "any",
                "mana": mana_json(0, 0, 0, 0, 0, 0, 0),
                "predicate": empty_pred,
                "without_mana_cost": true,
                "turn_limited_scope": "unknown_scope"
            }
        }),
    );
    assert!(parse_fixed_battlefield_grant_spec(&ctx_v6, &bad_scope).is_err());
}

#[test]
fn lowers_nonmana_buyback_schema_v5_all_cost_kinds() {
    let sac_line = "Buyback—Sacrifice three Islands. (You may sacrifice three Islands in addition to any other costs as you cast this spell. If you do, put this card into your hand as it resolves.)";
    let mut rec = base_record("0ec36301-6282-49d4-85ea-6a46708e2f60", sac_line);
    rec.name = "Walk the Aeons".to_string();
    let prog = base_program("0ec36301-6282-49d4-85ea-6a46708e2f60", sac_line, vec![]);
    let ctx = LoweringContext::new(&rec, &prog, 6);
    let sac_handler = json!({
        "handler_id": FIXED_CAST_LIFECYCLE_HANDLER_ID,
        "schema_version": 1,
        "event": "cast.cost",
        "requires_complete_card_program": true,
        "lifecycle": {
            "schema_version": 5,
            "ability_id": "ab1",
            "line_index": 0,
            "oracle_line": sac_line,
            "kind": "buyback",
            "cost_text": "Sacrifice three Islands",
            "mana_cost": mana_json(0, 0, 0, 0, 0, 0, 0),
            "counter_count": null,
            "exile_count": null,
            "additional_costs": [{
                "schema_version": 1,
                "kind": "zone_change",
                "operation": "sacrifice_one",
                "choice_field": "sacrifice_cards",
                "count": 3,
                "predicate": {
                    "colors_all": [],
                    "colors_any": [],
                    "controller": "$actor",
                    "exclude_ref": null,
                    "excluded_types": [],
                    "include_phased_out": false,
                    "keywords_all": [],
                    "known_to_actor": true,
                    "owner": null,
                    "subtypes_all": ["island"],
                    "supertypes_all": [],
                    "tapped": null,
                    "token": null,
                    "types_all": ["land"],
                    "types_any": [],
                    "zones": ["battlefield"]
                }
            }]
        }
    });
    let sac_ab = static_ability(
        "static:front:n1",
        "cast.cost",
        "all",
        Some("fixed-public-cast-lifecycle-v1"),
        1,
        0,
        sac_line.chars().count() as u64,
        &[
            BUYBACK_SACRIFICE_CAPABILITY,
            BUYBACK_NONMANA_CAPABILITY,
            FIXED_CAST_LIFECYCLE_CAPABILITY_ID,
            FIXED_ZONE_CAST_LIFECYCLE_CAPABILITY_ID,
        ],
        sac_handler.clone(),
    );
    let lowered = lower_cast_permission(&ctx, &sac_ab)
        .expect("Walk the Aeons buyback lowers")
        .expect("returns CastPermission");
    assert!(matches!(
        lowered,
        AbilityKind::CastPermission {
            permission: CastPermission::Buyback { mana, additional_costs }
        } if mana == ManaCost { generic: 0, colored: [0; 6] }
            && additional_costs.len() == 1
            && matches!(
                &additional_costs[0],
                BuybackAdditionalCost::Selected { term }
                if term.operation == SelectedOperation::Sacrifice && term.count == 3
            )
    ));

    let missing_cap_ab = static_ability(
        "static:front:n1",
        "cast.cost",
        "all",
        Some("fixed-public-cast-lifecycle-v1"),
        1,
        0,
        sac_line.chars().count() as u64,
        &[
            BUYBACK_NONMANA_CAPABILITY,
            FIXED_CAST_LIFECYCLE_CAPABILITY_ID,
            FIXED_ZONE_CAST_LIFECYCLE_CAPABILITY_ID,
        ],
        sac_handler,
    );
    assert!(lower_cast_permission(&ctx, &missing_cap_ab).is_err());

    // Flowstone Flood shape: life payment + random discard
    let flood_line = "Buyback—Pay 3 life, Discard a card at random.";
    let mut flood_rec = base_record("7f77de5d-1088-42d0-8f68-5633aeab0d74", flood_line);
    flood_rec.name = "Flowstone Flood".to_string();
    let flood_prog = base_program("7f77de5d-1088-42d0-8f68-5633aeab0d74", flood_line, vec![]);
    let flood_ctx = LoweringContext::new(&flood_rec, &flood_prog, 6);
    let flood_ab = static_ability(
        "static:front:n1",
        "cast.cost",
        "all",
        Some("fixed-public-cast-lifecycle-v1"),
        1,
        0,
        flood_line.chars().count() as u64,
        &[
            FIXED_LIFE_PAYMENT_CAPABILITY,
            BUYBACK_RANDOM_DISCARD_CAPABILITY,
            RETRACE_DISCARD_CAPABILITY,
            BUYBACK_NONMANA_CAPABILITY,
            FIXED_CAST_LIFECYCLE_CAPABILITY_ID,
            FIXED_ZONE_CAST_LIFECYCLE_CAPABILITY_ID,
        ],
        json!({
            "handler_id": FIXED_CAST_LIFECYCLE_HANDLER_ID,
            "schema_version": 1,
            "event": "cast.cost",
            "requires_complete_card_program": true,
            "lifecycle": {
                "schema_version": 5,
                "ability_id": "ab1",
                "line_index": 0,
                "oracle_line": flood_line,
                "kind": "buyback",
                "cost_text": "Pay 3 life, Discard a card at random",
                "mana_cost": mana_json(0, 0, 0, 0, 0, 0, 0),
                "counter_count": null,
                "exile_count": null,
                "additional_costs": [
                    { "schema_version": 1, "kind": "fixed_life_payment", "amount": 3 },
                    { "schema_version": 1, "kind": "random_discard", "count": 1 }
                ]
            }
        }),
    );
    let flood_lowered = lower_cast_permission(&flood_ctx, &flood_ab)
        .expect("Flowstone Flood buyback lowers")
        .expect("returns CastPermission");
    assert!(matches!(
        flood_lowered,
        AbilityKind::CastPermission {
            permission: CastPermission::Buyback { additional_costs, .. }
        } if additional_costs == vec![
            BuybackAdditionalCost::LifePayment { amount: 3 },
            BuybackAdditionalCost::RandomDiscard { count: 1 },
        ]
    ));
}

#[test]
fn cleave_price_accepts_targeted_and_untargeted_pairs_and_rejects_mismatches() {
    let oid = "83094dd2-b8e9-4753-a8a0-657b446def60";
    let normal_effects = vec![json!({ "op": "destroy", "card": "$target.0" })];
    let normal_target = Some(json!({
        "categories": ["permanent"],
        "combat_state": "attacking",
        "count": 1,
        "types_any": ["creature"],
        "zones": ["battlefield"],
    }));
    let cleaved_target = Some(json!({
        "categories": ["permanent"],
        "count": 1,
        "types_any": ["creature"],
        "zones": ["battlefield"],
    }));
    let normal_fp = overload_body_fingerprint(&normal_effects, normal_target.as_ref()).unwrap();
    let cleaved_fp =
        overload_body_fingerprint(&normal_effects, cleaved_target.as_ref()).unwrap();
    let cost_schema = Some(json!({
        "cleave": {
            "schema_version": 1,
            "instance_id": "front:cleave:line:1",
            "requirements": mana_json(5, 1, 0, 0, 0, 0, 0),
            "normal_fingerprint": normal_fp,
            "cleaved_fingerprint": cleaved_fp,
        }
    }));
    let make_spell = |id: &str, effects: Vec<Value>, target_schema: Option<Value>, cs: Option<Value>| {
        AbilityIR {
            key: format!("{oid}:{id}"),
            ability_id: id.to_string(),
            face_id: Some("front".to_string()),
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            destination: Some("graveyard".to_string()),
            trust_level: "trusted".to_string(),
            requires_arbiter: false,
            coverage: vec![],
            capability_dependencies: vec![CLEAVE_CAPABILITY.to_string()],
            effects,
            modes: vec![],
            handlers: vec![],
            target_schema,
            cost_schema: cs,
            event_condition: None,
            trigger_limit: None,
            provenance: json!({}),
        }
    };
    let n_ab = make_spell("spell:front", normal_effects.clone(), normal_target, cost_schema.clone());
    let c_ab = make_spell("spell:front:cleave", normal_effects.clone(), cleaved_target, cost_schema);
    let rec = base_record(oid, "Cleave {5}{W}");
    let prog = base_program(oid, "Cleave {5}{W}", vec![n_ab.clone(), c_ab.clone()]);
    let face = prog.faces[0].clone();
    let ctx = LoweringContext::new(&rec, &prog, 6).with_face(&face);
    let expected = ManaCost { generic: 5, colored: [1, 0, 0, 0, 0, 0] };
    assert_eq!(cleave_price(&ctx, &n_ab).unwrap(), Some(expected));
    assert_eq!(cleave_mana(&ctx, &n_ab).unwrap(), None);
    assert_eq!(cleave_mana(&ctx, &c_ab).unwrap(), Some(expected));

    // Reject pre-v6 schema.
    let v5_ctx = LoweringContext::new(&rec, &prog, 5).with_face(&face);
    assert_eq!(cleave_price(&v5_ctx, &n_ab).unwrap(), None);

    // Reject mismatched targetedness.
    let bad_c_ab = make_spell(
        "spell:front:cleave",
        normal_effects,
        None,
        c_ab.cost_schema.clone(),
    );
    let bad_prog = base_program(oid, "Cleave {5}{W}", vec![n_ab.clone(), bad_c_ab]);
    let bad_face = bad_prog.faces[0].clone();
    let bad_ctx = LoweringContext::new(&rec, &bad_prog, 6).with_face(&bad_face);
    assert!(cleave_price(&bad_ctx, &n_ab).is_err());

    // Accept untargeted pair (Path of Peril / Winged Portent / Dig Up shape).
    let u_normal = vec![json!({ "op": "draw", "count": 1, "player": "$controller" })];
    let u_cleaved = vec![json!({ "op": "draw", "count": 2, "player": "$controller" })];
    let u_nfp = overload_body_fingerprint(&u_normal, None).unwrap();
    let u_cfp = overload_body_fingerprint(&u_cleaved, None).unwrap();
    let u_cs = Some(json!({
        "cleave": {
            "schema_version": 1,
            "instance_id": "front:cleave:line:1",
            "requirements": mana_json(4, 0, 1, 0, 0, 1, 0),
            "normal_fingerprint": u_nfp,
            "cleaved_fingerprint": u_cfp,
        }
    }));
    let u_n = make_spell("spell:front", u_normal, None, u_cs.clone());
    let u_c = make_spell("spell:front:cleave", u_cleaved, None, u_cs);
    let u_prog = base_program(oid, "Cleave {4}{G}{U}", vec![u_n.clone(), u_c.clone()]);
    let u_face = u_prog.faces[0].clone();
    let u_ctx = LoweringContext::new(&rec, &u_prog, 6).with_face(&u_face);
    assert_eq!(
        cleave_mana(&u_ctx, &u_c).unwrap(),
        Some(ManaCost { generic: 4, colored: [0, 1, 0, 0, 1, 0] })
    );
}
