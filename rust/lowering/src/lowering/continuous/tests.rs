use serde_json::Value;

use super::super::context::LoweringContext;
use super::super::input::AbilityIR;

use _np_rules_native::game::artifacts::{AbilityKind, CardType, HandSizeScope, Keyword, ManaColor};
use _np_rules_native::game::artifacts::continuous::{
    AttachedFormChange, GrantedAbility, HexproofQuality, QualifiedContinuousModifier,
    RecipientBinding, RecipientQuantityKind,
};
use _np_rules_native::game::artifacts::entry::BasicLandType;
use _np_rules_native::game::artifacts::instruction::CounterKind;
use _np_rules_native::game::artifacts::object_predicate::{
    CombatStateFilter, ControllerRelation, ObjectPredicate, ObjectStatePredicate, PowerBound,
};
use _np_rules_native::game::artifacts::protection::ProtectionQuality;
use _np_rules_native::game::artifacts::quantity::{
    ConditionSubject, EffectiveStat, PublicCondition, QueryDomain, QueryReduction,
};
use _np_rules_native::game::combat::declaration_rules::DeclarationRestriction;
use _np_rules_native::game::state::Zone;

use super::{
    CAP_ATTACHED_FIXED, CAP_BASIC_LAND_TYPE_ADDITION, CAP_BASIC_LAND_TYPE_CREATURE_ADDITION,
    CAP_BATTLE_CRY, CAP_BLOCK_CAPACITY, CAP_BOUND_DECLARATION_RULES, CAP_BUSHIDO, CAP_CHANGELING,
    CAP_CHOSEN_DESIGNATION, CAP_COMMANDER_DESIGNATION, CAP_COMPOSITE_GRANT, CAP_CONDITIONAL,
    CAP_CONDITIONAL_GRANT, CAP_CONDITIONAL_TYPE_REMOVAL, CAP_DECLARATION_ALL_BLOCKERS,
    CAP_DECLARATION_TYPED, CAP_DEFENDER_PERMISSION, CAP_DETHRONE, CAP_EXALTED, CAP_FIXED_ANTHEM,
    CAP_FIXED_HAND_SIZE_ADJUSTMENT, CAP_FIXED_QUERY_GRANT, CAP_FIXED_SETTING, CAP_FLANKING,
    CAP_HEXPROOF_QUALIFIED, CAP_KEYWORD_GRANT, CAP_LEVELER_BANDS, CAP_MELEE, CAP_MENTOR,
    CAP_OPPONENT_KEYWORD_PROHIBITION, CAP_PROTECTION_DEBT, CAP_PT_DEF, CAP_QUANTIFIED_ANTHEM,
    CAP_QUERY_COUNT_MODIFIER, CAP_RAMPAGE, CAP_RECIPIENT_ANTHEM, CAP_SHARED_NAME_ANTHEM,
    CAP_SHARED_TYPE_ANTHEM, CAP_TOXIC, CAP_TRAINING, CAP_WARD_GENERIC, CAP_WARD_NONMANA,
    CAP_WARD_SACRIFICE, EVENT_CONTINUOUS, EVENT_EVALUATE, HANDLER_ANTHEM, HANDLER_ATTACHED,
    HANDLER_BASIC_LAND_TYPE_ADDITION, HANDLER_BLOCK_CAPACITY_PUBLIC_STATE,
    HANDLER_BLOCK_CAPACITY_STATIC, HANDLER_BOUND_DECLARATION_RULES, HANDLER_CHANGELING,
    HANDLER_CHOSEN_DESIGNATION, HANDLER_COMMANDER_KEYWORD_GRANT, HANDLER_COMPOSITE_GRANT,
    HANDLER_CONDITIONAL, HANDLER_CONDITIONAL_TYPE_REMOVAL, HANDLER_CONDITIONAL_V2,
    HANDLER_DECLARATION_COMPONENT, HANDLER_DECLARATION_REQ_COMPONENT,
    HANDLER_DEFENDER_PERMISSION_PUBLIC_STATE, HANDLER_FIXED_HAND_SIZE_ADJUSTMENT,
    HANDLER_FIXED_QUERY_ABILITY_GRANT, HANDLER_FIXED_QUERY_CHAR_GRANT,
    HANDLER_FIXED_QUERY_PROTECTION_GRANT, HANDLER_FIXED_SETTING_V1, HANDLER_KEYWORD_GRANT,
    HANDLER_LEVELER_BANDS, HANDLER_OPPONENT_KEYWORD_PROHIBITION, HANDLER_PRINTED_BATTLE_CRY,
    HANDLER_PRINTED_BUSHIDO, HANDLER_PRINTED_DETHRONE, HANDLER_PRINTED_EXALTED,
    HANDLER_PRINTED_FLANKING, HANDLER_PRINTED_MELEE, HANDLER_PRINTED_MENTOR,
    HANDLER_PRINTED_PROTECTION, HANDLER_PRINTED_RAMPAGE, HANDLER_PRINTED_TOXIC,
    HANDLER_PRINTED_TRAINING, HANDLER_PRINTED_WARD, HANDLER_PRINTED_WARD_NONMANA,
    HANDLER_PRINTED_WARD_SACRIFICE, HANDLER_PT_DEF, HANDLER_QUANTIFIED_ANTHEM,
    HANDLER_RECIPIENT_ANTHEM, HANDLER_SELF_QUERY_MODIFIER, HANDLER_SHARED_CREATURE_NAME_ANTHEM,
    HANDLER_SHARED_CREATURE_TYPE_ANTHEM, HANDLER_SOURCE_COUNTER_ANTHEM_V3, TEMPLATE_CHANGELING,
    TEMPLATE_PRINTED_KEYWORDS, lower_continuous, lower_power_toughness_definition,
    lower_printed_combat_keyword_triggers, lower_printed_keyword_handlers,
    lower_printed_protection,
};
use super::common::{bare_creature_predicate, enchanted_condition};
use super::grants::lower_granted_ability_fragment;
use super::attachment::lower_attached_grants;

#[test]
fn hexproof_grants_bind_the_spacecraft_and_the_counter_receiving_creature() {
    let (record, program) = test_record_and_program("Artifact — Spacecraft", "");
    let ctx = LoweringContext::new(&record, &program, 6);
    let mut ship = base_ability(EVENT_EVALUATE, "battlefield", "controller-turn", &[
        CAP_CONDITIONAL, CAP_KEYWORD_GRANT, "target.protection.hexproof_permanent",
    ]);
    let guard = json!({"kind":"controller_turn","schema_version":1,"amount":null,"counter_name":null});
    let modifier = json!({"add_abilities":["Hexproof"],"power":0,"toughness":0});
    ship.handlers = vec![json!({"handler_id":HANDLER_CONDITIONAL,"schema_version":1,"event":EVENT_EVALUATE,
       "modifier":modifier.clone(),"source_condition":guard.clone(),
       "target":{"kind":"source","predicate":null,"exclude_source":false,"target_controller":null,"types_all":[]}}),
       json!({"handler_id":HANDLER_CONDITIONAL,"schema_version":1,"event":EVENT_EVALUATE,
       "modifier":modifier,"source_condition":guard,
       "target":{"kind":"fixed_query","predicate":{"zones":["battlefield"],"types_all":["creature"]},
            "exclude_source":false,"target_controller":"source_controller","types_all":[]}})];
    let lowered = lower_continuous(&ctx,&ship).unwrap();
    assert!(matches!(lowered,Some(AbilityKind::QualifiedContinuousGroup { modifiers })
        if modifiers.iter().any(|modifier| matches!(&modifier.base.recipients,
            RecipientBinding::SourceObject { predicate } if predicate.types_all.is_empty()))));
    let (other_record,other_program) = test_record_and_program("Artifact", "");
    assert!(lower_continuous(&LoweringContext::new(&other_record,&other_program,6),&ship).is_err());

    let mut history = base_ability(EVENT_EVALUATE, "battlefield", "counter-placement", &[
        "condition.history.fixed_public_query", "condition.history.plus_one_counter_placement",
        "continuous.ability.fixed_query_keyword_grant", "target.protection.hexproof_permanent",
    ]);
    history.handlers = vec![json!({
        "handler_id":"continuous.ability.counter-placement-keyword-grant.v1","event":EVENT_EVALUATE,
        "schema_version":1,"modifier":{"add_abilities":["Hexproof"]},
        "condition":{"exclude_source":false,"target_controller":"source_controller",
            "predicate":{"types_all":["creature"],"zones":["battlefield"]}}
    })];
    assert!(matches!(lower_continuous(&ctx,&history),
        Ok(Some(AbilityKind::QualifiedContinuous { modifier })) if
            modifier.condition == Some(PublicCondition::ControllerPutPlusOneOnRecipientThisTurn)));
    history.handlers[0]["condition"]["target_controller"] = json!("source_opponents");
    assert!(lower_continuous(&ctx,&history).is_err());
}

#[test]
fn subtype_intersection_source_totals_and_opposing_base_toughness_use_typed_layers() {
    let (record, program) = test_record_and_program("Creature — Human", "");
    let ctx = LoweringContext::new(&record, &program, 6);
    let mut ability = base_ability(EVENT_EVALUATE, "battlefield", "fixed-anthem", &[CAP_FIXED_ANTHEM]);
    ability.handlers = vec![json!({
        "handler_id":HANDLER_ANTHEM, "event":EVENT_EVALUATE, "schema_version":2,
        "condition":{"exclude_source":false,"target_controller":"source_controller",
            "predicate":{"types_all":["creature"],"subtypes_all":["eldrazi","spawn"],"zones":["battlefield"]}},
        "modifier":{"power":2,"toughness":1},
    })];
    let Some(AbilityKind::Continuous { modifier } | AbilityKind::QualifiedContinuous {
        modifier: QualifiedContinuousModifier { base: modifier, .. },
    }) = lower_continuous(&ctx, &ability).unwrap() else { panic!("missing subtype anthem"); };
    assert!(matches!(modifier.recipients, RecipientBinding::Battlefield { predicate }
        if predicate.subtypes_all == ["eldrazi", "spawn"] && predicate.subtypes_any.is_empty()));
    ability.handlers[0]["condition"]["predicate"]["subtypes_any"] = json!(["elf"]);
    assert!(lower_continuous(&ctx, &ability).is_err());

    ability.capability_dependencies.push("quantity_expression.public_counter_total".into());
    ability.handlers = vec![json!({
        "handler_id":"continuous.anthem.source-counter-total-query.v4","event":EVENT_EVALUATE,"schema_version":4,
        "condition":{"exclude_source":true,"target_controller":"source_controller",
            "predicate":{"subtypes_all":["human"],"zones":["battlefield"]}},
        "modifier":{"source_counter_total":true,"power":1,"toughness":1},
    })];
    let Some(AbilityKind::QualifiedContinuous { modifier }) = lower_continuous(&ctx,&ability).unwrap()
        else { panic!("missing total-counter anthem"); };
    assert_eq!(modifier.quantity.unwrap().quantity.domain, QueryDomain::SourceTotalCounters);
    ability.handlers[0]["modifier"]["source_counter_total"] = json!(false);
    assert!(lower_continuous(&ctx,&ability).is_err());

    ability.capability_dependencies = vec![CAP_FIXED_SETTING.into(),
        "continuous.characteristics.fixed_opponent_base_toughness".into()];
    ability.handlers = vec![json!({
        "handler_id":"continuous.characteristics.fixed-opponent-base-toughness.v1",
        "event":EVENT_EVALUATE,"schema_version":1,"toughness":1,
        "predicate":{"types_all":["creature"],"zones":["battlefield"]},
    })];
    let Some(AbilityKind::QualifiedContinuous { modifier }) = lower_continuous(&ctx,&ability).unwrap()
        else { panic!("missing fixed toughness setting"); };
    assert!(matches!(modifier.base.recipients, RecipientBinding::Battlefield { predicate }
        if predicate.controller == ControllerRelation::Opponent));
    assert_eq!(modifier.form_changes, [
        AttachedFormChange::SetBaseToughness { base_toughness: 1 },
    ]);
    ability.handlers[0]["predicate"]["types_all"] = json!(["artifact"]);
    assert!(lower_continuous(&ctx,&ability).is_err());
}

use crate::lowering::input::{CardProgram, CardRecord, FaceIR};
use serde_json::json;

fn test_record_and_program(type_line: &str, oracle_text: &str) -> (CardRecord, CardProgram) {
    let record = CardRecord {
        oracle_id: "test-card".into(),
        name: "Test Card".into(),
        layout: "normal".into(),
        type_line: type_line.into(),
        oracle_text: oracle_text.into(),
        ..CardRecord::default()
    };
    let program = CardProgram {
        oracle_id: "test-card".into(),
        faces: vec![FaceIR {
            face_id: "front".into(),
            name: "Test Card".into(),
            type_line: type_line.into(),
            oracle_text: oracle_text.into(),
            ..FaceIR::default()
        }],
        ..CardProgram::default()
    };
    (record, program)
}

fn base_ability(event: &str, active_zone: &str, template_id: &str, caps: &[&str]) -> AbilityIR {
    AbilityIR {
        key: "ab1".into(),
        ability_id: "ab1".into(),
        event: event.into(),
        active_zone: active_zone.into(),
        capability_dependencies: caps.iter().map(|c| (*c).to_string()).collect(),
        provenance: json!({ "template_id": template_id }),
        ..AbilityIR::default()
    }
}

#[test]
fn combat_counterpart_lifelink_remains_bound_to_the_block_relation() {
    let (record, program) = test_record_and_program("Creature", "");
    let ctx = LoweringContext::new(&record, &program, 6);
    let mut ability = base_ability(EVENT_EVALUATE, "battlefield", "combat-counterpart-lifelink-v1",
        &["continuous.ability.combat_counterpart_lifelink", "damage.result.lifelink"]);
    ability.handlers = vec![json!({"event":EVENT_EVALUATE,
        "handler_id":"continuous.ability.combat-counterpart-lifelink.v1","schema_version":1})];
    let lowered = lower_continuous(&ctx, &ability).unwrap().unwrap();
    let base = match lowered {
        AbilityKind::Continuous { modifier } => modifier,
        AbilityKind::QualifiedContinuous { modifier } => modifier.base,
        _ => panic!("expected a combat counterpart modifier"),
    };
    assert!(matches!(base.recipients, RecipientBinding::SourceBlockCounterpartObject { .. }));
    assert_eq!(base.modifier.keywords, vec![Keyword::Lifelink]);
    let mut wrong = base.clone();
    wrong.modifier.keywords = vec![Keyword::Deathtouch];
    assert!(wrong.validate().is_err());
    ability.handlers[0]["target"] = json!("all_creatures");
    assert!(lower_continuous(&ctx, &ability).is_err());
}

#[test]
fn as_unblocked_permission_requires_attacking_source_and_controlled_receivers() {
    let (record, program) = test_record_and_program("Creature — Beast", "");
    let ctx = LoweringContext::new(&record, &program, 6);
    let mut ability = base_ability("characteristics.evaluate", "battlefield",
        "fixed-static-declaration-grant", &["combat.damage.assignment.as_unblocked", "continuous.characteristics.fixed_public_state"]);
    ability.handlers = vec![json!({
    "event": "characteristics.evaluate",
    "handler_id": "continuous.as-unblocked-assignment.public-state.v1",
    "modifier": {
        "add_abilities": [],
        "add_ability_fragments": [
            {
                "kind": "as_unblocked_assignment",
                "value": {
                    "schema_version": 1
                }
            }
        ],
        "power": 0,
        "toughness": 0
    },
    "schema_version": 4,
    "source_condition": {
        "amount": null,
        "counter_name": null,
        "kind": "source_matches_query",
        "predicate": {
            "colorless": null,
            "colors_all": [],
            "colors_any": [],
            "controller": null,
            "exclude_ref": null,
            "excluded_subtypes": [],
            "excluded_types": [],
            "include_phased_out": false,
            "keywords_all": [],
            "known_to_actor": null,
            "owner": null,
            "state_predicate": {
                "attacking": true,
                "blocking": null,
                "counter_name": null,
                "enchanted": null,
                "entered_this_turn": false,
                "equipped": null,
                "minimum_counter_count": null,
                "modified": null,
                "monstrous": null,
                "tapped": null
            },
            "subtypes_all": [],
            "subtypes_any": [],
            "supertypes_all": [],
            "tapped": null,
            "token": null,
            "types_all": [],
            "types_any": [],
            "zones": [
                "battlefield"
            ]
        },
        "quantity": null,
        "schema_version": 2
    },
    "target": {
        "exclude_source": false,
        "kind": "fixed_query",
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
            "types_all": [
                "creature"
            ],
            "types_any": [],
            "zones": [
                "battlefield"
            ]
        },
        "target_controller": "source_controller",
        "types_all": []
    }
})];
    let Some(AbilityKind::QualifiedContinuous { modifier }) = lower_continuous(&ctx, &ability).unwrap()
        else { panic!("expected a qualified as-unblocked grant"); };
    assert_eq!(modifier.granted_abilities, vec![GrantedAbility::AssignCombatDamageAsUnblocked]);
    ability.handlers[0]["target"]["target_controller"] = json!("opponent");
    assert!(lower_continuous(&ctx, &ability).is_err());
}

#[test]
fn aura_band_uses_the_same_source_attached_count_for_both_bounds() {
    let (record, program) = test_record_and_program("Artifact Creature — Knight", "");
    let ctx = LoweringContext::new(&record, &program, 6);
    let mut ability = base_ability("characteristics.evaluate", "battlefield",
        "fixed-public-setting-v1", &["continuous.characteristics.fixed_public_setting", "continuous.characteristics.fixed_public_state"]);
    ability.handlers = vec![json!({
    "event": "characteristics.evaluate",
    "handler_id": "continuous.characteristics.fixed-aura-count-setting.v3",
    "modifier": {
        "add_abilities": [],
        "add_ability_fragments": [],
        "add_rules_text": [],
        "base_power": 3,
        "base_toughness": 3,
        "color_operations": [],
        "power": 0,
        "quantity": null,
        "quantity_power": 0,
        "quantity_toughness": 0,
        "remove_abilities": [],
        "remove_all_abilities": false,
        "toughness": 0,
        "type_operations": []
    },
    "schema_version": 3,
    "source_condition": {
        "amount": null,
        "counter_name": null,
        "kind": "all",
        "schema_version": 6,
        "terms": [
            {
                "amount": 1,
                "counter_name": null,
                "kind": "query_count_at_least",
                "predicate": null,
                "quantity": {
                    "counter_name": null,
                    "exclude_attached_object": false,
                    "exclude_source": false,
                    "query": {
                        "colors_all": [],
                        "colors_any": [],
                        "controller": null,
                        "exclude_ref": null,
                        "excluded_types": [],
                        "include_phased_out": false,
                        "keywords_all": [],
                        "known_to_actor": null,
                        "owner": null,
                        "subtypes_all": [
                            "aura"
                        ],
                        "supertypes_all": [],
                        "tapped": null,
                        "token": null,
                        "types_all": [
                            "enchantment"
                        ],
                        "types_any": [],
                        "zones": [
                            "battlefield"
                        ]
                    },
                    "schema_version": 1,
                    "scope": "attached_to_source"
                },
                "schema_version": 2
            },
            {
                "amount": 1,
                "counter_name": null,
                "kind": "query_count_at_most",
                "predicate": null,
                "quantity": {
                    "counter_name": null,
                    "exclude_attached_object": false,
                    "exclude_source": false,
                    "query": {
                        "colors_all": [],
                        "colors_any": [],
                        "controller": null,
                        "exclude_ref": null,
                        "excluded_types": [],
                        "include_phased_out": false,
                        "keywords_all": [],
                        "known_to_actor": null,
                        "owner": null,
                        "subtypes_all": [
                            "aura"
                        ],
                        "supertypes_all": [],
                        "tapped": null,
                        "token": null,
                        "types_all": [
                            "enchantment"
                        ],
                        "types_any": [],
                        "zones": [
                            "battlefield"
                        ]
                    },
                    "schema_version": 1,
                    "scope": "attached_to_source"
                },
                "schema_version": 2
            }
        ]
    },
    "target": {
        "controller": null,
        "exclude_source": false,
        "kind": "source",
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
            "types_all": [],
            "types_any": [],
            "zones": [
                "battlefield"
            ]
        }
    }
})];
    let Some(AbilityKind::QualifiedContinuous { modifier }) = lower_continuous(&ctx, &ability).unwrap()
        else { panic!("expected a qualified source setting"); };
    assert!(matches!(modifier.base.recipients, RecipientBinding::SourceObject { .. }));
    assert!(modifier.condition.is_some());
    ability.handlers[0]["source_condition"]["terms"][1]["amount"] = json!(2);
    assert!(lower_continuous(&ctx, &ability).is_err());
}

#[test]
fn mount_haste_keeps_its_vehicle_receiver_before_animation() {
    let (record, program) = test_record_and_program("Artifact — Vehicle", "");
    let ctx = LoweringContext::new(&record, &program, 6);
    let mut ability = base_ability("continuous", "battlefield",
        "continuous-self-query-characteristics-v1", &["activation.tap_untap_cost.haste", "combat.attack.haste", "continuous.characteristics.query_count_modifier"]);
    ability.handlers = vec![json!({
    "event": "continuous",
    "fragment": {
        "kind": "query_characteristic_modifier",
        "value": {
            "add_abilities": [
                "Haste"
            ],
            "calculation": "fixed_if_threshold",
            "minimum_count": 1,
            "power": 0,
            "quantity": {
                "counter_name": null,
                "exclude_attached_object": false,
                "exclude_source": false,
                "query": {
                    "colors_all": [],
                    "colors_any": [],
                    "controller": null,
                    "exclude_ref": null,
                    "excluded_types": [],
                    "include_phased_out": false,
                    "keywords_all": [],
                    "known_to_actor": null,
                    "owner": null,
                    "subtypes_all": [
                        "mount"
                    ],
                    "supertypes_all": [],
                    "tapped": null,
                    "token": null,
                    "types_all": [],
                    "types_any": [],
                    "zones": [
                        "battlefield"
                    ]
                },
                "schema_version": 1,
                "scope": "controller_zone"
            },
            "schema_version": 1,
            "toughness": 0
        }
    },
    "handler_id": "ability.static.query-characteristic-modifier.v1",
    "schema_version": 1
})];
    let Some(AbilityKind::QualifiedContinuous { modifier }) = lower_continuous(&ctx, &ability).unwrap()
        else { panic!("expected a qualified source grant"); };
    assert!(matches!(modifier.base.recipients, RecipientBinding::SourceObject { predicate }
        if predicate.types_all.is_empty()));
    assert_eq!(modifier.base.modifier.keywords, vec![Keyword::Haste]);
    ability.handlers[0]["fragment"]["value"]["quantity"]["scope"] = json!("all_zones");
    assert!(lower_continuous(&ctx, &ability).is_err());
}

#[test]
fn named_creature_cda_rejects_a_foreign_literal_name() {
    let (record, program) = test_record_and_program("Creature — Rat", "");
    let ctx = LoweringContext::new(&record, &program, 6);
    let mut ability = base_ability("continuous", "all",
        "continuous-query-pt-definition-v1", &["continuous.characteristics.query_power_toughness_definition", "quantity_expression.public_named_count"]);
    ability.handlers = vec![json!({
    "event": "continuous",
    "fragment": {
        "kind": "query_power_toughness_definition",
        "value": {
            "define_power": true,
            "define_toughness": true,
            "quantity": {
                "counter_name": null,
                "exclude_attached_object": false,
                "exclude_source": false,
                "literal_name": "Test Card",
                "mana_colors": [],
                "multiplier": 1,
                "offset": 0,
                "query": {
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
                    "types_all": [
                        "creature"
                    ],
                    "types_any": [],
                    "zones": [
                        "battlefield"
                    ]
                },
                "reduction": "object_count",
                "schema_version": 7,
                "scope": "all_zones"
            },
            "schema_version": 1
        }
    },
    "handler_id": "ability.static.query-power-toughness-definition.v1",
    "schema_version": 1
})];
    let definitions = super::printed_keywords::lower_power_toughness_definition(&ctx, &ability).unwrap().unwrap();
    assert_eq!(definitions.len(), 2);
    assert!(definitions.iter().all(|(_, kind)| matches!(kind, AbilityKind::StatDefinition { .. })));
    ability.handlers[0]["fragment"]["value"]["quantity"]["literal_name"] = json!("Different Rat");
    assert!(super::printed_keywords::lower_power_toughness_definition(&ctx, &ability).is_err());
}

#[test]
fn as_unblocked_grant_uses_trample_filter_and_requires_capability() {
    let (record, program) = test_record_and_program("Creature", "");
    let ctx = LoweringContext::new(&record, &program, 6);
    let mut ability = base_ability(EVENT_EVALUATE, "battlefield", "fixed-query-grant-v1",
        &[CAP_FIXED_QUERY_GRANT, "combat.damage.assignment.as_unblocked"]);
    ability.handlers = vec![json!({"condition":{"exclude_source":false,"predicate":{"colors_all":[],"colors_any":[],"controller":null,"exclude_ref":null,"excluded_types":[],"include_phased_out":false,"keywords_all":["trample"],"known_to_actor":null,"owner":null,"subtypes_all":[],"supertypes_all":[],"tapped":null,"token":null,"types_all":["creature"],"types_any":[],"zones":["battlefield"]},"target_controller":"source_controller"},"event":"characteristics.evaluate","handler_id":"continuous.ability.fixed-query-grant.v1","modifier":{"add_abilities":[],"add_ability_fragments":[{"kind":"as_unblocked_assignment","value":{"schema_version":1}}]},"schema_version":1})];
    let lowered = lower_continuous(&ctx, &ability).unwrap().unwrap();
    let AbilityKind::QualifiedContinuous { modifier } = lowered else {
        panic!("expected qualified grant");
    };
    assert_eq!(modifier.granted_abilities, vec![GrantedAbility::AssignCombatDamageAsUnblocked]);
    assert_eq!(modifier.base.recipients.predicate().keywords_all, vec![Keyword::Trample]);
    ability.capability_dependencies.pop();
    assert!(lower_continuous(&ctx, &ability).is_err());
}

#[test]
fn attached_as_unblocked_grant_stays_on_its_recipient() {
    let (record,program) = test_record_and_program("Enchantment \u{2014} Aura","Enchant creature");
    let ctx = LoweringContext::new(&record,&program,6);
    let mut ability = base_ability(EVENT_EVALUATE,"battlefield","continuous-attached-fixed-characteristics-v1",
        &[CAP_ATTACHED_FIXED, "combat.damage.assignment.as_unblocked"]);
    ability.handlers = vec![json!({"condition":{"relation":"source_attached_object","types_all":["creature"]},"event":"characteristics.evaluate","handler_id":"continuous.attached.fixed-characteristics.v1","modifier":{"add_abilities":[],"add_ability_fragments":[{"kind":"as_unblocked_assignment","value":{"schema_version":1}}],"add_rules_text":[],"base_power":null,"base_toughness":null,"color_operations":[],"power":0,"quantity":null,"quantity_power":0,"quantity_toughness":0,"remove_abilities":[],"remove_all_abilities":false,"toughness":0,"type_operations":[]},"schema_version":1})];
    let AbilityKind::QualifiedContinuous { modifier } =
        lower_continuous(&ctx,&ability).unwrap().unwrap() else {
            panic!("expected a qualified attachment");
        };
    assert!(matches!(modifier.base.recipients, RecipientBinding::AttachedObject { .. }));
    assert_eq!(modifier.granted_abilities, vec![GrantedAbility::AssignCombatDamageAsUnblocked]);
    let old = LoweringContext::new(&record,&program,5);
    assert!(lower_continuous(&old,&ability).is_err());
}

#[test]
fn zero_cycling_alternatives_do_not_lower_as_unconditional_reductions() {
    let (record,program) = test_record_and_program("Enchantment","");
    let ctx = LoweringContext::new(&record,&program,6);
    for (condition, threshold) in [("first_cycle_each_turn",Value::Null),("hand_size_at_least",json!(7))] {
        let mut ability = base_ability(EVENT_EVALUATE, "battlefield","cycling",
            &["activation.cycling.hand","continuous.characteristics.fixed_public_state"]);
        ability.handlers = vec![json!({
            "handler_id":"activation.price.zero-cycling-alt-cost.v1","event":EVENT_EVALUATE,
            "schema_version":1,"condition":condition,"threshold":threshold
        })];
        assert!(!matches!(lower_continuous(&ctx,&ability),Ok(Some(_))));
    }
}

#[test]
fn current_attack_permissions_preserve_subject_and_reject_riders() {
    use _np_rules_native::game::combat::declaration_rules::DeclarationRestriction;
    let (rec, prog) = test_record_and_program("Creature", "");
    let ctx = LoweringContext::new(&rec, &prog, 6);
    let mut ability = base_ability("combat.attack.permission", "battlefield", "test",
        &["combat.attack.defender_permission.declaration_numeric"]);
    ability.coverage = vec!["runtime_static_handler".into(), "current_ability_fragment_required".into()];
    ability.handlers = vec![json!({
        "event": "combat.attack.permission",
        "handler_id": "permission.attack.defender-current-numeric.v1",
        "permission": "ignore_defender",
        "schema_version": 1,
        "source_condition": {
            "amount": null,
            "counter_name": null,
            "kind": "controller_creature_numeric_exists",
            "predicate": {
                "colorless": null,
                "colors_all": [],
                "colors_any": [],
                "commander": null,
                "controller": null,
                "exclude_ref": null,
                "excluded_controllers": [],
                "excluded_subtypes": [],
                "excluded_types": [],
                "include_phased_out": false,
                "keywords_all": [],
                "keywords_none": [],
                "known_to_actor": null,
                "minimum_color_count": null,
                "numeric_characteristic": {
                    "characteristic": "power",
                    "comparison": "at_least",
                    "value": 4
                },
                "owner": null,
                "state_predicate": null,
                "subtypes_all": [],
                "subtypes_any": [],
                "supertypes_all": [],
                "tapped": null,
                "token": null,
                "types_all": [
                    "creature"
                ],
                "types_any": [],
                "zones": [
                    "battlefield"
                ]
            },
            "quantity": null,
            "schema_version": 5
        }
    })];
    for controlled in [true, false] {
        if !controlled {
            ability.handlers[0]["source_condition"]["kind"] = json!("source_matches_query");
            ability.handlers[0]["source_condition"]["schema_version"] = json!(2);
        }
        let AbilityKind::QualifiedContinuous { modifier } =
            super::lower_attack_permission(&ctx, &ability).unwrap() else { panic!() };
        assert_eq!(modifier.declaration_rules, vec![
            DeclarationRestriction::CanAttackWithDefenderIfPower { minimum: 4, controlled }
        ]);
    }
    ability.handlers[0]["source_condition"]["predicate"]["token"] = json!(true);
    assert!(super::lower_attack_permission(&ctx, &ability).is_err());
    ability.handlers = vec![json!({
        "event":"combat.attack.permission","schema_version":1,
        "handler_id":"permission.attack.defender-current-attachment.v1",
        "permission":"ignore_defender","scope":"enchanted_or_equipped_source"
    })];
    ability.capability_dependencies = vec!["attachment.reference.current_or_lki".into(),
        "combat.attack.defender_permission".into()];
    assert!(super::lower_attack_permission(&ctx, &ability).is_ok());
    ability.handlers[0]["scope"] = json!("equipped_creature");
    assert!(super::lower_attack_permission(&ctx, &ability).is_err());
    let (equip, equip_prog) = test_record_and_program("Artifact - Equipment", "");
    assert!(super::lower_attack_permission(&LoweringContext::new(&equip, &equip_prog, 6), &ability).is_ok());
    let (aura, aura_prog) = test_record_and_program("Enchantment - Aura", "");
    let ctx = LoweringContext::new(&aura, &aura_prog, 6);
    ability.handlers = vec![json!({
        "event":"combat.attack.permission","schema_version":1,
        "handler_id":"permission.attack.enchanted-creature-as-haste.v1",
        "scope":"enchanted_creature"
    })];
    ability.capability_dependencies = vec!["combat.attack.permission.enchanted_creature_as_haste".into()];
    let AbilityKind::QualifiedContinuous { modifier } =
        super::lower_attack_permission(&ctx, &ability).unwrap() else { panic!() };
    assert_eq!(modifier.declaration_rules, vec![DeclarationRestriction::CanAttackAsThoughHaste]);
    ability.modes.push(json!({}));
    assert!(super::lower_attack_permission(&ctx, &ability).is_err());
}

#[test]
fn self_crew_and_saddle_bonus_is_payment_only_and_closed() {
    let (rec, prog) = test_record_and_program("Creature — Human Pilot", "");
    let ctx = LoweringContext::new(&rec, &prog, 6);
    let mut ab = base_ability(EVENT_EVALUATE, "battlefield", "static-crew-power-bonus-v1",
        &["activation.saddle.fixed_power_bonus"]);
    ab.handlers = vec![json!({
        "handler_id": "ability.static.crew-and-saddle-power-bonus.v1",
        "event": EVENT_EVALUATE, "schema_version": 1,
        "fragment": { "kind": "crew_power_bonus",
            "value": { "schema_version": 2, "amount": 2, "saddle_mounts": true } }
    })];
    let Some(AbilityKind::QualifiedContinuous { modifier }) = lower_continuous(&ctx, &ab).unwrap()
    else { panic!("expected a self payment bonus") };
    assert!(matches!(modifier.base.recipients, RecipientBinding::SourceObject { .. }));
    assert!(modifier.base.modifier.is_empty());
    assert_eq!(modifier.granted_abilities, vec![
        GrantedAbility::CrewPowerBonus { amount: 2, saddle_mounts: true }
    ]);
    assert!(lower_continuous(&LoweringContext::new(&rec, &prog, 5), &ab).is_err());
    for (key, value) in [("amount", json!(0)), ("saddle_mounts", json!(false)),
                         ("power", json!(2)), ("schema_version", json!(1))] {
        let mut bad = ab.clone();
        bad.handlers[0]["fragment"]["value"][key] = value;
        assert!(lower_continuous(&ctx, &bad).is_err());
    }
    ab.capability_dependencies.clear();
    assert!(lower_continuous(&ctx, &ab).is_err());
}

#[test]
fn lowers_changeling_cda() {
    let (rec, prog) = test_record_and_program("Creature — Shapeshifter", "Changeling");
    let ctx = LoweringContext::new(&rec, &prog, 6);
    let mut ab = base_ability(
        EVENT_CONTINUOUS,
        "all",
        TEMPLATE_CHANGELING,
        &[CAP_CHANGELING],
    );
    ab.handlers = vec![json!({
        "handler_id": HANDLER_CHANGELING,
        "schema_version": 1,
        "event": EVENT_CONTINUOUS,
        "fragment": {
            "kind": "all_creature_types_characteristic_definition",
            "value": { "schema_version": 1 }
        }
    })];
    let kind = lower_continuous(&ctx, &ab)
        .expect("lower ok")
        .expect("some");
    match kind {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert!(modifier.all_creature_types);
            assert!(matches!(
                modifier.base.recipients,
                RecipientBinding::SourceAllZones { .. }
            ));
        }
        other => panic!("unexpected kind: {other:?}"),
    }
}

#[test]
fn cross_zone_addition_requires_exact_scope_and_complete_authority() {
    let (rec, prog) = test_record_and_program("Enchantment", "");
    let ctx = LoweringContext::new(&rec, &prog, 6);
    let mut ab = base_ability(EVENT_EVALUATE, "battlefield", "cross-zone-type-addition-v1",
        &["continuous.characteristics.cross_zone_type_addition"]);
    ab.handlers = vec![json!({
        "handler_id":"continuous.characteristics.cross-zone-type-addition.v1",
        "event":EVENT_EVALUATE, "schema_version":1, "requires_complete_card_program":true,
        "addition":{"receiver":"creatures","added_type":"artifact","includes_owned_cards":true}
    })];
    assert!(matches!(lower_continuous(&ctx,&ab).unwrap(), Some(AbilityKind::QualifiedContinuous { .. })));
    assert!(lower_continuous(&LoweringContext::new(&rec,&prog,5),&ab).is_err());
    let mut all_types = ab.clone();
    all_types.capability_dependencies = vec!["continuous.characteristics.cross_zone_all_creature_types".into()];
    all_types.handlers[0]["addition"] = json!({"schema_version":2,"receiver":"creatures",
        "subtypes":"all_creature_types","includes_owned_cards":true});
    assert!(matches!(lower_continuous(&ctx, &all_types).unwrap(), Some(AbilityKind::QualifiedContinuous { .. })));
    all_types.handlers[0]["addition"]["schema_version"] = json!(1);
    assert!(lower_continuous(&ctx, &all_types).is_err());
    ab.handlers[0]["addition"]["includes_owned_cards"] = json!(false);
    assert!(lower_continuous(&ctx,&ab).is_err());
    ab.handlers = vec![json!({
        "handler_id":"continuous.characteristics.cross-zone-chosen-creature-type.v1",
        "schema_version":1, "event":EVENT_EVALUATE, "requires_complete_card_program":true,
        "subtype_or_nontoken_creature":"sliver"
    })];
    assert!(lower_continuous(&ctx,&ab).is_err());
    ab.capability_dependencies = vec!["continuous.characteristics.cross_zone_chosen_creature_type".into()];
    assert!(lower_continuous(&ctx,&ab).is_ok());
    ab.handlers[0]["subtype_or_nontoken_creature"] = json!("wizard");
    assert!(lower_continuous(&ctx,&ab).is_err());
}

#[test]
fn lowers_leveler_bands() {
    let (rec, prog) = test_record_and_program("Creature — Human", "Level up {1}");
    let ctx = LoweringContext::new(&rec, &prog, 6);
    let mut ab = base_ability(
        EVENT_EVALUATE,
        "battlefield",
        "leveler-bands-v1",
        &[CAP_LEVELER_BANDS],
    );
    ab.handlers = vec![json!({
        "handler_id": HANDLER_LEVELER_BANDS,
        "schema_version": 1,
        "event": EVENT_EVALUATE,
        "bands": [
            {
                "minimum_level": 1,
                "maximum_level": 2,
                "power": 3,
                "toughness": 3,
                "keywords": ["Flying"],
                "semantic_keys": ["k:a"]
            },
            {
                "minimum_level": 3,
                "maximum_level": null,
                "power": 5,
                "toughness": 5,
                "keywords": ["Flying", "Trample"],
                "semantic_keys": ["k:b"]
            }
        ]
    })];
    let kind = lower_continuous(&ctx, &ab)
        .expect("lower ok")
        .expect("some");
    match kind {
        AbilityKind::QualifiedContinuous { modifier } => {
            let bands = modifier.leveler_bands.expect("bands");
            assert_eq!(bands.active_band(1).map(|b| b.power), Some(3));
            assert_eq!(bands.active_band(3).map(|b| b.toughness), Some(5));
        }
        other => panic!("unexpected kind: {other:?}"),
    }
}

#[test]
fn lowers_recipient_quantity_anthem() {
    let (rec, prog) = test_record_and_program("Enchantment", "");
    let ctx = LoweringContext::new(&rec, &prog, 6);
    let mut ab = base_ability(
        EVENT_EVALUATE,
        "battlefield",
        "continuous-recipient-quantity-anthem-v1",
        &[CAP_FIXED_ANTHEM, CAP_RECIPIENT_ANTHEM],
    );
    ab.handlers = vec![json!({
        "handler_id": HANDLER_RECIPIENT_ANTHEM,
        "schema_version": 1,
        "event": EVENT_EVALUATE,
        "condition": {
            "target_controller": "source_controller",
            "predicate": {
                "zones": ["battlefield"],
                "types_all": ["creature"],
                "subtypes_all": ["elf"]
            },
            "exclude_source": false
        },
        "modifier": {
            "schema_version": 1,
            "quantity": {
                "schema_version": 1,
                "kind": "colors",
                "counter": null,
                "mana_color": null,
                "maximum": 5
            },
            "power": 1,
            "toughness": 1
        }
    })];
    let kind = lower_continuous(&ctx, &ab)
        .expect("lower ok")
        .expect("some");
    match kind {
        AbilityKind::QualifiedContinuous { modifier } => {
            let rq = modifier.recipient_quantity.as_ref().expect("recipient_quantity");
            assert_eq!(rq.kind, RecipientQuantityKind::Colors);
            assert_eq!(rq.maximum, Some(5));
        }
        other => panic!("unexpected kind: {other:?}"),
    }
}

#[test]
fn unique_and_attached_creature_conditions_keep_their_subjects() {
    let (rec, prog) = test_record_and_program("Enchantment — Aura", "Enchant creature");
    let ctx = LoweringContext::new(&rec, &prog, 6);
    let mut ab = base_ability(EVENT_EVALUATE, "battlefield", "continuous-fixed-public-state-v1",
        &[CAP_CONDITIONAL, CAP_ATTACHED_FIXED, CAP_KEYWORD_GRANT, CAP_FIXED_ANTHEM,
          "continuous.characteristics.conditional_recipients"]);
    let predicate = json!({"zones":["battlefield"],"types_all":["creature"]});
    let term = |kind: &str, amount, exclude| json!({
        "schema_version": 2, "kind": kind, "amount": amount, "counter_name": null,
        "predicate": null, "quantity": { "schema_version": 1, "counter_name": null,
            "scope":"controller_zone", "exclude_source":exclude, "exclude_attached_object":false,
            "query":predicate }
    });
    ab.handlers = vec![json!({
        "handler_id": HANDLER_CONDITIONAL, "schema_version":1, "event":EVENT_EVALUATE,
        "recipient":{"schema_version":1, "role":"unique_creature"},
        "target":{"kind":"fixed_query", "types_all":[], "target_controller":"source_controller",
            "predicate":predicate,"exclude_source":false},
        "source_condition":{"schema_version":6, "kind":"all", "counter_name":null, "amount":null,
            "terms":[term("query_count_at_least",1,false),term("query_count_at_most",1,false)]},
        "modifier":{"power":3,"toughness":1,"add_abilities":["Lifelink"]}
    })];
    assert!(matches!(lower_continuous(&ctx, &ab).unwrap(), Some(AbilityKind::QualifiedContinuous { .. })));
    ab.handlers[0]["source_condition"]["terms"][1]["amount"] = json!(2);
    assert!(lower_continuous(&ctx, &ab).is_err());
    for (kind, amount, required) in [("query_count_at_least", 1, true), ("query_count_at_most", 0, false)] {
        ab.handlers = vec![json!({
            "handler_id": HANDLER_CONDITIONAL, "schema_version":1, "event":EVENT_EVALUATE,
            "condition_subject":"attached_creature",
            "target":{"kind":"attached","types_all":["creature"],"predicate":null,
                "exclude_source":false,"target_controller":null},
            "source_condition":term(kind,amount,true),
            "modifier":{"power":0,"toughness":0,"add_abilities":["Shroud"]}
        })];
        let Some(AbilityKind::QualifiedContinuous { modifier }) = lower_continuous(&ctx, &ab).unwrap()
        else { panic!("expected attached guard") };
        assert_eq!(modifier.condition, Some(PublicCondition::AttachedControllerHasOtherCreature { required }));
        ab.handlers[0]["source_condition"]["quantity"]["exclude_source"] = json!(false);
        assert!(lower_continuous(&ctx, &ab).is_err());
    }
}

#[test]
fn lowers_public_query_anthem_with_opponent_scope() {
    let (rec, prog) = test_record_and_program("Creature — Spirit", "");
    let ctx = LoweringContext::new(&rec, &prog, 6);
    let mut ab = base_ability(
        EVENT_EVALUATE,
        "battlefield",
        "continuous-public-query-anthem-v1",
        &[CAP_FIXED_ANTHEM, CAP_QUANTIFIED_ANTHEM],
    );
    ab.handlers = vec![json!({
        "handler_id": HANDLER_QUANTIFIED_ANTHEM,
        "schema_version": 1,
        "event": EVENT_EVALUATE,
        "condition": {
            "target_controller": "source_controller",
            "predicate": {
                "zones": ["battlefield"],
                "types_all": ["creature"]
            },
            "exclude_source": false
        },
        "modifier": {
            "power": 1,
            "toughness": 0,
            "exclude_recipient": false,
            "quantity": {
                "schema_version": 1,
                "scope": "opponent_zones",
                "counter_name": null,
                "exclude_source": false,
                "exclude_attached_object": false,
                "query": {
                    "zones": ["battlefield"],
                    "types_all": ["artifact"]
                }
            }
        }
    })];
    let kind = lower_continuous(&ctx, &ab)
        .expect("lower ok")
        .expect("some");
    match kind {
        AbilityKind::QualifiedContinuous { modifier } => {
            let qty = modifier.quantity.expect("quantity");
            assert_eq!(
                qty.quantity.predicate.controller,
                ControllerRelation::Opponent
            );
            assert_eq!(qty.power_per, 1);
        }
        other => panic!("unexpected kind: {other:?}"),
    }
}

#[test]
fn attached_type_replacement_rejects_unbound_quoted_programs() {
    let (rec, prog) = test_record_and_program("Enchantment — Aura", "Enchant permanent");
    let ctx = LoweringContext::new(&rec, &prog, 6);
    let mut ab = base_ability(EVENT_EVALUATE, "battlefield", "continuous-type-replacement-grant-v2",
        &["continuous.ability.fixed_composite_grant", "continuous.ability.fixed_query_grant",
          "continuous.characteristics.fixed_public_setting", "continuous.characteristics.fixed_type_replacement",
          "mana.activated.fixed_output", "mana.activated.restricted_fixed_output"]);
    ab.ability_id = "static:front:n2".into();
    ab.handlers = vec![json!({
        "handler_id":"continuous.characteristics.type-replacement-grant.v2",
        "event":EVENT_EVALUATE,"schema_version":2,
        "target":{"kind":"attached","exclude_source":false,"controller":null,
            "predicate":{"zones":["battlefield"]}},
        "modifier":{
            "add_abilities":[], "add_ability_fragments":[], "add_rules_text":[],
            "base_power":null, "base_toughness":null, "color_operations":[],
            "power":0,"toughness":0,"quantity":null,"quantity_power":0,"quantity_toughness":0,
            "remove_abilities":[], "remove_all_abilities":false,
            "type_operations":[{"field":"card_types","op":"set_types","values":["Enchantment"]}]
        }
    })];
    assert!(matches!(lower_continuous(&ctx,&ab).unwrap(), Some(AbilityKind::QualifiedContinuous { .. })));
    assert!(lower_continuous(&LoweringContext::new(&rec,&prog,5),&ab).is_err());
    let m = &mut ab.handlers[0]["modifier"];
    m["type_operations"][0]["values"] = json!(["Land"]);
    m["remove_all_abilities"] = json!(true);
    m["color_operations"] = json!([{"op":"remove_all_colors"}]);
    m["add_ability_fragments"] = json!([{
        "kind":"granted_activated","value":{
            "ability_id":"ability:granted:front:n2:quote:1",
            "semantic_key":"test-card:ability:granted:front:n2:quote:1",
            "cost_text":"{T}","effect_text":"Add {C}.","fixed_mana_outputs":[{"C":1}],
            "mana":{},"mana_ability":true,"schema_version":1,"sorcery_speed":false,"tap_source":true
        }
    }]);
    assert!(matches!(lower_continuous(&ctx,&ab).unwrap(), Some(AbilityKind::QualifiedContinuous { .. })));
    for (key, value) in [("tap_source",json!(false)), ("semantic_key",json!("other")),
                         ("fixed_mana_outputs",json!([{"C":2}])), ("sacrifice_source",json!(true))] {
        let mut bad = ab.clone();
        bad.handlers[0]["modifier"]["add_ability_fragments"][0]["value"][key] = value;
        assert!(lower_continuous(&ctx,&bad).is_err());
    }
}

#[test]
fn lowers_noncreature_keyword_and_ward_grant() {
    let (rec, prog) = test_record_and_program("Artifact", "");
    let ctx = LoweringContext::new(&rec, &prog, 6);
    let mut ab = base_ability(
        EVENT_EVALUATE,
        "battlefield",
        "continuous-fixed-query-keyword-grant-v2",
        &[CAP_KEYWORD_GRANT],
    );
    ab.handlers = vec![json!({
        "handler_id": HANDLER_KEYWORD_GRANT,
        "schema_version": 1,
        "event": EVENT_EVALUATE,
        "condition": {
            "target_controller": "source_controller",
            "predicate": {
                "zones": ["battlefield"],
                "types_all": ["artifact"]
            },
            "exclude_source": false
        },
        "modifier": {
            "add_abilities": ["Indestructible", "Ward {2}"],
            "add_ability_fragments": [
                {
                    "kind": "ward",
                    "value": { "schema_version": 1, "generic_cost": 2 }
                }
            ]
        }
    })];
    let kind = lower_continuous(&ctx, &ab)
        .expect("lower ok")
        .expect("some");
    match kind {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert_eq!(
                modifier.base.modifier.keywords,
                vec![Keyword::Indestructible]
            );
            assert_eq!(
                modifier.granted_abilities,
                vec![GrantedAbility::WardGeneric { mana_cost: 2 }]
            );
        }
        other => panic!("unexpected kind: {other:?}"),
    }
}

#[test]
fn printed_hexproof_keeps_mixed_keywords_exact_reminders_and_each_color() {
    let lower = |text: &str, tags: &[&str], reach: bool| {
        let (rec, prog) = test_record_and_program("Creature", text);
        let ctx = LoweringContext::new(&rec, &prog, 6);
        let mut ab = base_ability(EVENT_CONTINUOUS, "battlefield", TEMPLATE_PRINTED_KEYWORDS,
            &[CAP_HEXPROOF_QUALIFIED]);
        if reach {
            ab.capability_dependencies.push("combat.block.reach".into());
        }
        ab.coverage = tags.iter().map(|s| s.to_string()).collect();
        ab.provenance["source_span"] = json!({"start":0, "end":text.chars().count()});
        lower_continuous(&ctx, &ab)
    };
    let reach = "Reach, hexproof from blue";
    let tags = ["reach", "hexproof from blue"];
    let Some(AbilityKind::QualifiedContinuous { modifier }) = lower(reach, &tags, true).unwrap()
        else { panic!("expected a qualified modifier") };
    assert_eq!(modifier.base.modifier.keywords, vec![Keyword::Reach]);
    assert_eq!(modifier.hexproof_from, vec![ManaColor::Blue]);
    assert!(lower(reach, &tags, false).is_err());
    assert!(lower(reach, &tags[1..], true).is_err());
    let all = ["hexproof from white", "hexproof from blue", "hexproof from black",
               "hexproof from red", "hexproof from green"];
    let Some(AbilityKind::QualifiedContinuous { modifier }) =
        lower("Hexproof from each color", &all, false).unwrap()
        else { panic!("expected a qualified modifier") };
    assert_eq!(modifier.hexproof_from, vec![ManaColor::White, ManaColor::Blue,
        ManaColor::Black, ManaColor::Red, ManaColor::Green]);
    assert!(modifier.base.modifier.keywords.is_empty());
    assert!(lower("Hexproof from each color", &all[..4], false).is_err());
    for color in ["black", "white"] {
        let tag = format!("hexproof from {color}");
        let line = format!("Hexproof from {color} (This creature can't be the target of {color} spells or abilities your opponents control.)");
        assert!(lower(&line, &[&tag], false).unwrap().is_some());
        assert!(lower(&line.replace("target of", "target of red or"), &[&tag], false).is_err());
        assert!(lower(&format!("{line} and flying"), &[&tag], false).is_err());
    }
}

#[test]
fn printed_hexproof_lowers_card_type_lists_and_retains_sibling_keywords() {
    let lower = |text: &str, coverage: &[&str], capabilities: &[&str]| {
        let (record, program) = test_record_and_program("Creature", text);
        let ctx = LoweringContext::new(&record, &program, 6);
        let mut ability = base_ability(EVENT_CONTINUOUS, "battlefield", TEMPLATE_PRINTED_KEYWORDS, capabilities);
        ability.capability_dependencies.push(CAP_HEXPROOF_QUALIFIED.into());
        ability.coverage = coverage.iter().map(|&tag| tag.to_owned()).collect();
        ability.provenance["source_span"] = json!({"start":0, "end":text.chars().count()});
        lower_continuous(&ctx, &ability)
    };
    let text = "Hexproof from artifacts, creatures, and enchantments";
    let coverage = ["hexproof from artifacts", "hexproof from creatures", "hexproof from enchantments"];
    let Some(AbilityKind::QualifiedContinuous { modifier }) = lower(text, &coverage, &[]).unwrap()
        else { panic!("expected qualified hexproof modifier") };
    assert_eq!(modifier.hexproof_from_qualities, [CardType::Artifact, CardType::Creature, CardType::Enchantment]
        .map(|card_type| HexproofQuality::CardType { card_type }));
    assert!(lower(text, &coverage[1..], &[]).is_err());
    assert!(lower("Hexproof from artifacts, creatures, and creatures", &coverage, &[]).is_err());

    let siblings = "Flying, lifelink, hexproof from planeswalkers";
    let coverage = ["flying", "lifelink", "hexproof from planeswalkers"];
    let capabilities = ["combat.block.flying", "damage.result.lifelink"];
    let Some(AbilityKind::QualifiedContinuous { modifier }) = lower(siblings, &coverage, &capabilities).unwrap()
        else { panic!("expected qualified hexproof modifier") };
    assert_eq!(modifier.base.modifier.keywords, [Keyword::Flying, Keyword::Lifelink]);
    assert_eq!(modifier.hexproof_from_qualities, [HexproofQuality::CardType { card_type: CardType::Planeswalker }]);
    assert!(lower(siblings, &coverage, &capabilities[1..]).is_err());
    assert!(lower(siblings, &coverage[1..], &capabilities).is_err());
}

#[test]
fn lowers_quality_and_compound_hexproof() {
    let (rec, prog) =
        test_record_and_program("Creature — Knight", "Hexproof from black and from red");
    let ctx = LoweringContext::new(&rec, &prog, 6);
    let mut ab = base_ability(
        EVENT_CONTINUOUS,
        "battlefield",
        TEMPLATE_PRINTED_KEYWORDS,
        &[CAP_HEXPROOF_QUALIFIED],
    );
    ab.coverage = vec!["hexproof from black and from red".into()];
    ab.provenance = json!({
        "template_id": TEMPLATE_PRINTED_KEYWORDS,
        "source_span": { "start": 0, "end": 32 }
    });
    let kind = lower_continuous(&ctx, &ab)
        .expect("lower ok")
        .expect("some");
    match kind {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert_eq!(
                modifier.hexproof_from,
                vec![ManaColor::Black, ManaColor::Red]
            );
        }
        other => panic!("unexpected kind: {other:?}"),
    }

    let (rec2, prog2) =
        test_record_and_program("Creature — Beast", "Hexproof from multicolored");
    let ctx2 = LoweringContext::new(&rec2, &prog2, 6);
    let mut ab2 = base_ability(
        EVENT_CONTINUOUS,
        "battlefield",
        TEMPLATE_PRINTED_KEYWORDS,
        &[CAP_HEXPROOF_QUALIFIED],
    );
    ab2.coverage = vec!["hexproof from multicolored".into()];
    ab2.provenance = json!({
        "template_id": TEMPLATE_PRINTED_KEYWORDS,
        "source_span": { "start": 0, "end": 26 }
    });
    let kind2 = lower_continuous(&ctx2, &ab2)
        .expect("lower ok")
        .expect("some");
    match kind2 {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert_eq!(
                modifier.hexproof_from_qualities,
                vec![HexproofQuality::Multicolored]
            );
        }
        other => panic!("unexpected kind: {other:?}"),
    }
}

#[test]
fn attachment_permissions_keep_the_exact_host() {
    let (rec, mut prog) = test_record_and_program("Enchantment — Aura", "");
    let mut enchant = base_ability(EVENT_CONTINUOUS, "battlefield", "printed-keyword-list-v1", &[]);
    enchant.handlers = vec![json!({
        "handler_id": "ability.static.enchant.typed.v2",
        "fragment": {"kind":"enchant_typed","value":{"subtypes_any":["wall"]}}
    })];
    enchant.target_schema = Some(json!({"characteristic_forms_any":[
        {"subtypes_any":[],"supertypes_any":[],"types_all":["creature"]},
        {"subtypes_any":["vehicle"],"supertypes_any":[],"types_all":[]}
    ]}));
    prog.abilities.push(enchant);
    let mut ab = base_ability(EVENT_EVALUATE, "battlefield", "static-fixed-characteristic-setting-v1",
        &[CAP_FIXED_SETTING, "combat.block.reach"]);
    ab.handlers = vec![json!({"event": "characteristics.evaluate", "handler_id": "continuous.characteristics.fixed-public-setting.v1", "modifier": {"add_abilities": ["Reach"], "add_ability_fragments": [], "add_rules_text": [], "base_power": null, "base_toughness": null, "color_operations": [], "power": 1, "quantity": null, "quantity_power": 0, "quantity_toughness": 0, "remove_abilities": [], "remove_all_abilities": false, "toughness": 2, "type_operations": []}, "schema_version": 1, "target": {"controller": null, "exclude_source": false, "kind": "attached", "predicate": {"colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "subtypes_all": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": [], "zones": ["battlefield"]}}})];
    let ctx = LoweringContext::new(&rec, &prog, 6).with_face(&prog.faces[0]);
    let Some(AbilityKind::QualifiedContinuousGroup { modifiers }) =
        lower_continuous(&ctx, &ab).unwrap() else { panic!("expected split attachment") };
    assert_eq!(modifiers.len(), 2);
    assert_eq!(modifiers[0].base.modifier.toughness, 2);
    assert_eq!(modifiers[0].base.recipients.predicate(), &bare_creature_predicate());
    assert_eq!(modifiers[1].base.modifier.keywords, [Keyword::Reach]);
    assert!(modifiers[1].base.recipients.predicate().types_all.is_empty());
    assert!(modifiers.iter().all(|m| matches!(m.base.recipients, RecipientBinding::AttachedObject { .. })));
    let mut permission = base_ability(EVENT_EVALUATE, "battlefield", "static-defender-permission-composition-v1",
        &[CAP_DEFENDER_PERMISSION, CAP_FIXED_QUERY_GRANT]);
    permission.handlers = vec![json!({"condition": {"exclude_source": false, "predicate": {"colorless": null, "colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null, "excluded_subtypes": [], "excluded_types": [], "include_phased_out": false, "keywords_all": [], "known_to_actor": null, "owner": null, "state_predicate": {"attacking": null, "blocking": null, "counter_name": null, "enchanted": true, "entered_this_turn": false, "equipped": null, "minimum_counter_count": null, "modified": null, "monstrous": null, "tapped": null}, "subtypes_all": ["wall"], "subtypes_any": [], "supertypes_all": [], "tapped": null, "token": null, "types_all": [], "types_any": [], "zones": ["battlefield"]}, "target_controller": "any"}, "event": "characteristics.evaluate", "handler_id": "continuous.ability.fixed-query-grant.v1", "modifier": {"add_abilities": [], "add_ability_fragments": [{"kind": "defender_attack_permission", "value": {"schema_version": 1}}]}, "schema_version": 1})];
    let Some(AbilityKind::QualifiedContinuous { modifier }) =
        lower_continuous(&ctx, &permission).unwrap() else { panic!("expected attached permission") };
    assert!(matches!(modifier.base.recipients, RecipientBinding::AttachedObject { .. }));
    assert_eq!(modifier.declaration_rules, [DeclarationRestriction::CanAttackWithDefender]);
    prog.abilities.clear();
    let missing = LoweringContext::new(&rec, &prog, 6).with_face(&prog.faces[0]);
    assert!(lower_continuous(&missing, &permission).is_err());
    assert!(lower_continuous(&missing, &ab).is_err());
}

#[test]
fn lowers_fixed_setting_and_opponent_keyword_prohibition() {
    let (rec, prog) = test_record_and_program("Enchantment", "");
    let ctx = LoweringContext::new(&rec, &prog, 6);
    let mut ab = base_ability(
        EVENT_EVALUATE,
        "battlefield",
        "opponent-keyword-prohibition-v1",
        &[CAP_OPPONENT_KEYWORD_PROHIBITION],
    );
    ab.handlers = vec![json!({
        "handler_id": HANDLER_OPPONENT_KEYWORD_PROHIBITION,
        "schema_version": 1,
        "event": EVENT_EVALUATE,
        "keyword": "hexproof"
    })];
    match lower_continuous(&ctx, &ab).expect("ok").expect("some") {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert_eq!(
                modifier.form_changes,
                vec![AttachedFormChange::RemoveKeywords {
                    keywords: vec![Keyword::Hexproof]
                }]
            );
        }
        other => panic!("unexpected kind: {other:?}"),
    }

    let mut setting_ab = base_ability(
        EVENT_EVALUATE,
        "battlefield",
        "fixed-public-setting-v1",
        &[CAP_FIXED_SETTING],
    );
    setting_ab.handlers = vec![json!({
        "handler_id": HANDLER_FIXED_SETTING_V1,
        "schema_version": 1,
        "event": EVENT_EVALUATE,
        "target": {
            "kind": "fixed_query",
            "controller": "any",
            "exclude_source": false,
            "predicate": {
                "zones": ["battlefield"],
                "types_all": ["creature"]
            }
        },
        "modifier": {
            "add_abilities": [],
            "add_ability_fragments": [],
            "add_rules_text": [],
            "base_power": 1,
            "base_toughness": 1,
            "color_operations": [{ "op": "remove_all_colors", "values": [] }],
            "power": 0,
            "quantity": null,
            "quantity_power": 0,
            "quantity_toughness": 0,
            "remove_abilities": [],
            "remove_all_abilities": true,
            "toughness": 0,
            "type_operations": [{ "field": "subtypes", "op": "add_all_creature_types", "values": [] }]
        }
    })];
    match lower_continuous(&ctx, &setting_ab)
        .expect("ok")
        .expect("some")
    {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert!(
                modifier
                    .form_changes
                    .contains(&AttachedFormChange::AllCreatureTypes)
            );
            assert!(
                modifier
                    .form_changes
                    .contains(&AttachedFormChange::SetColors { colors: vec![] })
            );
            assert!(
                modifier
                    .form_changes
                    .contains(&AttachedFormChange::RemoveAllAbilities)
            );
        }
        other => panic!("unexpected kind: {other:?}"),
    }
}

#[test]
fn enchanted_equipment_grant_binds_only_its_trusted_static_sibling() {
    let (record, mut program) = test_record_and_program(
        "Enchantment — Aura",
        concat!(
            "Enchant permanent\n",
            "When this Aura enters, draw a card.\n",
            "As long as enchanted permanent is a creature, it gets +1/+1 and has trample.\n",
            "As long as enchanted permanent is an Equipment, ",
            r#"it has "Equipped creature gets +1/+1 and has trample.""#,
        ),
    );
    let key = format!("{}:static:granted:front:n4", record.oracle_id);
    let mut parent = base_ability(EVENT_EVALUATE, "battlefield", "continuous-public-conditional-typed-grant-v1", &[
        "continuous.ability.fixed_public_state_grant", "continuous.ability.static_characteristic_grant",
        "continuous.attached.fixed_characteristics", "continuous.characteristics.fixed_public_state",
        "combat.damage.assignment.trample",
    ]);
    parent.ability_id = "static:front:n4".into();
    parent.key = format!("{}:{}", record.oracle_id, parent.ability_id);
    parent.face_id = Some("front".into());
    parent.trust_level = "trusted".into();
    parent.provenance["source_span"] = json!({"line":4});
    parent.handlers = vec![json!({
        "event":"characteristics.evaluate","handler_id":"continuous.characteristics.fixed-public-state.v2","schema_version":2,
        "modifier":{"add_abilities":[],"power":0,"toughness":0,"add_ability_fragments":[
            {"kind":"static_component","value":{"event":"characteristics.evaluate","grant_timestamp":null,
                "schema_version":3,"semantic_key":key}}
        ]},
        "source_condition":{"kind":"attached_matches_query","schema_version":2,"amount":null,
            "counter_name":null,"quantity":null,"predicate":{
                "colors_all":[],"colors_any":[],"controller":null,"exclude_ref":null,"excluded_types":[],
                "include_phased_out":false,"keywords_all":[],"known_to_actor":null,"owner":null,
                "subtypes_all":["equipment"],"supertypes_all":[],"tapped":null,"token":null,
                "types_all":["artifact"],"types_any":[],"zones":["battlefield"]
            }},
        "target":{"exclude_source":false,"kind":"attached","predicate":null,"target_controller":null,"types_all":[]}
    })];
    let mut child = base_ability(EVENT_EVALUATE, "battlefield", "continuous-attached-fixed-characteristics-v1", &[
        "continuous.ability.static_characteristic_grant", "continuous.attached.fixed_characteristics",
        "combat.damage.assignment.trample",
    ]);
    child.ability_id = "static:granted:front:n4".into();
    child.key = key;
    child.face_id = Some("front".into());
    child.trust_level = "trusted".into();
    child.provenance["source_span"] = json!({"line":4});
    child.provenance["granted_only"] = json!(true);
    child.handlers = vec![json!({
        "condition":{"relation":"source_attached_object","types_all":["creature"]},
        "event":"characteristics.evaluate","handler_id":"continuous.attached.fixed-characteristics.v1",
        "modifier":{"add_abilities":["Trample"],"add_ability_fragments":[],"add_rules_text":[],
            "base_power":null,"base_toughness":null,"color_operations":[],"power":1,"quantity":null,
            "quantity_power":0,"quantity_toughness":0,"remove_abilities":[],"remove_all_abilities":false,
            "toughness":1,"type_operations":[]},"schema_version":1
    })];
    program.abilities = vec![parent, child];
    let lower = |program: &CardProgram| {
        let ctx = LoweringContext::new(&record, program, 6).for_ability(&program.abilities[0]).unwrap();
        lower_continuous(&ctx, &program.abilities[0])
    };
    assert!(matches!(lower(&program).unwrap(), Some(AbilityKind::Continuous { modifier })
        if matches!(modifier.recipients, RecipientBinding::EnchantedEquipmentBearer { .. })
            && modifier.modifier.power == 1 && modifier.modifier.toughness == 1
            && modifier.modifier.keywords == [Keyword::Trample]));
    assert!(super::grants::enchanted_equipment::is_bound_child(
        &LoweringContext::new(&record, &program, 6), &program.abilities[1]
    ));

    let mut wrong_child = program.clone();
    wrong_child.abilities[1].provenance["source_span"]["line"] = json!(5);
    assert!(lower(&wrong_child).is_err());

    let mut untrusted = program.clone();
    untrusted.abilities[1].trust_level = "untrusted".into();
    assert!(lower(&untrusted).is_err());
    assert!(!super::grants::enchanted_equipment::is_bound_child(
        &LoweringContext::new(&record, &untrusted, 6), &untrusted.abilities[1]
    ));

    program.abilities[1].provenance["granted_only"] = json!(false);
    assert!(lower(&program).is_err());
}

#[test]
fn lowers_printed_ward_generic_with_sibling_keyword() {
    let (rec, prog) = test_record_and_program("Creature — Tyranid", "Flying, ward {4}");
    let ctx = LoweringContext::new(&rec, &prog, 6);
    let mut ab = base_ability(
        EVENT_CONTINUOUS,
        "battlefield",
        TEMPLATE_PRINTED_KEYWORDS,
        &["combat.block.flying", CAP_WARD_GENERIC],
    );
    ab.coverage = vec![
        "generated_oracle_ir".into(),
        "runtime_static_handler".into(),
        "flying".into(),
        "ward".into(),
    ];
    ab.handlers = vec![json!({
        "event": EVENT_CONTINUOUS,
        "handler_id": HANDLER_PRINTED_WARD,
        "schema_version": 1,
        "fragment": {
            "kind": "ward",
            "value": { "schema_version": 1, "generic_cost": 4 }
        }
    })];
    match lower_continuous(&ctx, &ab)
        .expect("lower ok")
        .expect("some")
    {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert!(matches!(
                modifier.base.recipients,
                RecipientBinding::SourceObject { .. }
            ));
            assert_eq!(modifier.base.modifier.keywords, vec![Keyword::Flying]);
            assert_eq!(
                modifier.granted_abilities,
                vec![GrantedAbility::WardGeneric { mana_cost: 4 }]
            );
        }
        other => panic!("unexpected kind: {other:?}"),
    }

    // Schema v5 does not admit V6 ward granted abilities.
    let ctx_v5 = LoweringContext::new(&rec, &prog, 5);
    assert!(lower_continuous(&ctx_v5, &ab).expect("ok").is_none());

    // Zero ward cost fails closed.
    let mut zero_ab = ab.clone();
    zero_ab.handlers = vec![json!({
        "event": EVENT_CONTINUOUS,
        "handler_id": HANDLER_PRINTED_WARD,
        "schema_version": 1,
        "fragment": {
            "kind": "ward",
            "value": { "schema_version": 1, "generic_cost": 0 }
        }
    })];
    assert!(lower_continuous(&ctx, &zero_ab).is_err());

    // The exact v13 shell grants a choice between discarding and paying mana.
    let mut compound_ab = ab.clone();
    compound_ab.capability_dependencies = vec![CAP_WARD_NONMANA.into()];
    compound_ab.handlers = vec![json!({
        "event": EVENT_CONTINUOUS,
        "handler_id": HANDLER_PRINTED_WARD,
        "schema_version": 1,
        "fragment": {
            "kind": "ward",
            "value": { "schema_version": 13, "generic_cost": 2, "discard_cards": 1 }
        }
    })];
    assert!(matches!(lower_continuous(&ctx, &compound_ab).unwrap(),
        Some(AbilityKind::QualifiedContinuous { modifier })
            if modifier.granted_abilities == [GrantedAbility::WardDiscardOrGeneric { generic: 2 }]
    ));
    compound_ab.handlers[0]["fragment"]["value"]["discard_cards"] = json!(2);
    assert!(lower_continuous(&ctx, &compound_ab).is_err());

    // Mismatched capability fails closed.
    let mut bad_cap = ab;
    bad_cap.capability_dependencies = vec![CAP_WARD_NONMANA.into()];
    assert!(lower_continuous(&ctx, &bad_cap).is_err());
}

#[test]
fn lowers_printed_ward_life_discard_and_sacrifice_with_exact_handler() {
    let (rec, prog) =
        test_record_and_program("Creature — Lizard Warlock", "Menace, ward—Pay 3 life.");
    let ctx = LoweringContext::new(&rec, &prog, 6);
    let mut ab = base_ability(
        EVENT_CONTINUOUS,
        "battlefield",
        TEMPLATE_PRINTED_KEYWORDS,
        &["combat.block.menace", CAP_WARD_NONMANA],
    );
    ab.coverage = vec![
        "generated_oracle_ir".into(),
        "runtime_static_handler".into(),
        "menace".into(),
        "ward".into(),
    ];
    ab.handlers = vec![json!({
        "event": EVENT_CONTINUOUS,
        "handler_id": HANDLER_PRINTED_WARD_NONMANA,
        "schema_version": 1,
        "fragment": {
            "kind": "ward",
            "value": {
                "schema_version": 2,
                "generic_cost": null,
                "life_payment": 3,
                "discard_cards": 0
            }
        }
    })];
    match lower_continuous(&ctx, &ab)
        .expect("lower ok")
        .expect("some")
    {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert_eq!(modifier.base.modifier.keywords, vec![Keyword::Menace]);
            assert_eq!(
                modifier.granted_abilities,
                vec![GrantedAbility::WardLife { life: 3 }]
            );
        }
        other => panic!("unexpected kind: {other:?}"),
    }

    // A chosen discard is a different typed payment from a life charge.
    let mut discard_ab = ab.clone();
    discard_ab.handlers = vec![json!({
        "event": EVENT_CONTINUOUS,
        "handler_id": HANDLER_PRINTED_WARD_NONMANA,
        "schema_version": 1,
        "fragment": {
            "kind": "ward",
            "value": {
                "schema_version": 2,
                "generic_cost": null,
                "life_payment": null,
                "discard_cards": 1
            }
        }
    })];
    let Some(AbilityKind::QualifiedContinuous { modifier }) =
        lower_continuous(&ctx, &discard_ab).unwrap()
    else { panic!("expected typed discard ward") };
    assert_eq!(modifier.granted_abilities, [GrantedAbility::WardDiscardOne]);
    discard_ab.handlers[0]["fragment"]["value"]["discard_random"] = json!(true);
    assert!(lower_continuous(&ctx, &discard_ab).is_err());

    // A missing authored sacrifice scope remains invalid.
    let mut sac_ab = base_ability(
        EVENT_CONTINUOUS,
        "battlefield",
        TEMPLATE_PRINTED_KEYWORDS,
        &[CAP_WARD_SACRIFICE],
    );
    sac_ab.coverage = vec!["generated_oracle_ir".into(), "ward".into()];
    sac_ab.handlers = vec![json!({
        "event": EVENT_CONTINUOUS,
        "handler_id": HANDLER_PRINTED_WARD_SACRIFICE,
        "schema_version": 1,
        "fragment": {
            "kind": "ward",
            "value": {
                "schema_version": 3,
                "sacrifice_scope": "permanent"
            }
        }
    })];
    match lower_continuous(&ctx, &sac_ab)
        .expect("lower ok")
        .expect("some")
    {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert_eq!(
                modifier.granted_abilities,
                vec![GrantedAbility::WardSacrificePermanent]
            );
        }
        other => panic!("unexpected kind: {other:?}"),
    }

    sac_ab.handlers = vec![json!({
        "event": EVENT_CONTINUOUS,
        "handler_id": HANDLER_PRINTED_WARD_SACRIFICE,
        "schema_version": 1,
        "fragment": {
            "kind": "ward",
            "value": {
                "schema_version": 3,
                "sacrifice_scope": "two_permanents"
            }
        }
    })];
    assert!(lower_continuous(&ctx, &sac_ab).is_err());
}

#[test]
fn lowers_printed_toxic_including_vehicle_and_rejects_invalid() {
    let (rec, prog) = test_record_and_program("Artifact — Vehicle", "Toxic 2");
    let ctx = LoweringContext::new(&rec, &prog, 6);
    let mut ab = base_ability(
        EVENT_CONTINUOUS,
        "battlefield",
        TEMPLATE_PRINTED_KEYWORDS,
        &[CAP_TOXIC],
    );
    ab.coverage = vec![
        "generated_oracle_ir".into(),
        "runtime_static_handler".into(),
        "toxic".into(),
    ];
    ab.handlers = vec![json!({
        "event": EVENT_CONTINUOUS,
        "handler_id": HANDLER_PRINTED_TOXIC,
        "schema_version": 1,
        "fragment": {
            "kind": "toxic",
            "value": { "schema_version": 1, "value": 2 }
        }
    })];
    match lower_continuous(&ctx, &ab)
        .expect("lower ok")
        .expect("some")
    {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert_eq!(
                modifier.granted_abilities,
                vec![GrantedAbility::Toxic { value: 2 }]
            );
        }
        other => panic!("unexpected kind: {other:?}"),
    }

    // Zero toxic value fails closed.
    let mut zero_ab = ab.clone();
    zero_ab.handlers = vec![json!({
        "event": EVENT_CONTINUOUS,
        "handler_id": HANDLER_PRINTED_TOXIC,
        "schema_version": 1,
        "fragment": {
            "kind": "toxic",
            "value": { "schema_version": 1, "value": 0 }
        }
    })];
    assert!(lower_continuous(&ctx, &zero_ab).is_err());

    // Missing matching coverage marker fails closed.
    let mut missing_cov = ab;
    missing_cov.coverage = vec!["generated_oracle_ir".into()];
    assert!(lower_continuous(&ctx, &missing_cov).is_err());
}

#[test]
fn lowers_printed_flanking_and_rejects_invalid_shapes() {
    let (rec, prog) = test_record_and_program("Creature — Human Knight", "Flying, flanking");
    let ctx = LoweringContext::new(&rec, &prog, 6);
    let mut ab = base_ability(
        EVENT_CONTINUOUS,
        "battlefield",
        TEMPLATE_PRINTED_KEYWORDS,
        &["combat.block.flying", CAP_FLANKING],
    );
    ab.coverage = vec![
        "generated_oracle_ir".into(),
        "runtime_static_handler".into(),
        "flying".into(),
        "flanking".into(),
    ];
    ab.handlers = vec![json!({
        "event": EVENT_CONTINUOUS,
        "handler_id": HANDLER_PRINTED_FLANKING,
        "schema_version": 1,
        "fragment": {
            "kind": "combat_keyword_trigger",
            "value": { "schema_version": 1, "kind": "flanking", "amount": 1 }
        }
    })];
    match lower_continuous(&ctx, &ab)
        .expect("lower ok")
        .expect("some")
    {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert_eq!(modifier.base.modifier.keywords, vec![Keyword::Flying]);
            assert_eq!(
                modifier.granted_abilities,
                vec![GrantedAbility::Keyword(Keyword::Flanking)]
            );
        }
        other => panic!("unexpected kind: {other:?}"),
    }

    // Non-creature source rejects flanking.
    let (art_rec, art_prog) = test_record_and_program("Artifact", "Flanking");
    let art_ctx = LoweringContext::new(&art_rec, &art_prog, 6);
    assert!(lower_continuous(&art_ctx, &ab).is_err());

    // Non-unit flanking amount fails closed.
    let mut bad_amount = ab.clone();
    bad_amount.handlers = vec![json!({
        "event": EVENT_CONTINUOUS,
        "handler_id": HANDLER_PRINTED_FLANKING,
        "schema_version": 1,
        "fragment": {
            "kind": "combat_keyword_trigger",
            "value": { "schema_version": 1, "kind": "flanking", "amount": 2 }
        }
    })];
    assert!(lower_continuous(&ctx, &bad_amount).is_err());

    // Unknown sibling handler fails closed.
    let mut mixed = ab.clone();
    mixed.handlers.push(json!({
        "event": EVENT_CONTINUOUS,
        "handler_id": "ability.trigger.bushido.v1",
        "schema_version": 1,
        "fragment": {
            "kind": "combat_keyword_trigger",
            "value": { "schema_version": 1, "kind": "bushido", "amount": 2 }
        }
    }));
    assert!(lower_continuous(&ctx, &mixed).is_err());
}

#[test]
fn lowers_state_predicate_tapped_and_any_counter_and_rejects_adjacent() {
    let (rec, prog) = test_record_and_program("Enchantment", "");
    let ctx = LoweringContext::new(&rec, &prog, 6);

    // `tapped: false` (e.g., Castle) lowers into top-level `ObjectPredicate.tapped`.
    let mut tapped_ab = base_ability(
        EVENT_EVALUATE,
        "battlefield",
        "continuous-fixed-query-anthem-v2",
        &[CAP_FIXED_ANTHEM],
    );
    tapped_ab.handlers = vec![json!({
        "handler_id": HANDLER_ANTHEM,
        "schema_version": 2,
        "event": EVENT_EVALUATE,
        "condition": {
            "target_controller": "source_controller",
            "exclude_source": false,
            "predicate": {
                "zones": ["battlefield"],
                "types_all": ["creature"],
                "tapped": null,
                "state_predicate": {
                    "counter_name": null,
                    "entered_this_turn": false,
                    "minimum_counter_count": null,
                    "tapped": false
                }
            }
        },
        "modifier": { "power": 0, "toughness": 2 }
    })];
    match lower_continuous(&ctx, &tapped_ab)
        .expect("ok")
        .expect("some")
    {
        AbilityKind::Continuous { modifier } => {
            assert_eq!(modifier.recipients.predicate().tapped, Some(false));
            assert!(modifier.recipients.predicate().state_predicate.is_none());
        }
        other => panic!("unexpected kind: {other:?}"),
    }

    // `minimum_total_counter_count: 1` (e.g., Dr. Joseph M'Benga) lowers into `has_any_counter: true`.
    let mut counter_ab = base_ability(
        EVENT_EVALUATE,
        "battlefield",
        "continuous-fixed-query-keyword-grant-v2",
        &[CAP_KEYWORD_GRANT],
    );
    counter_ab.handlers = vec![json!({
        "handler_id": HANDLER_KEYWORD_GRANT,
        "schema_version": 1,
        "event": EVENT_EVALUATE,
        "condition": {
            "target_controller": "source_controller",
            "exclude_source": true,
            "predicate": {
                "zones": ["battlefield"],
                "types_all": ["creature"],
                "state_predicate": {
                    "attacking": null,
                    "blocking": null,
                    "counter_name": null,
                    "enchanted": null,
                    "entered_this_turn": false,
                    "equipped": null,
                    "minimum_counter_count": null,
                    "minimum_total_counter_count": 1,
                    "modified": null,
                    "monstrous": null,
                    "tapped": null
                }
            }
        },
        "modifier": { "add_abilities": ["Hexproof"] }
    })];
    match lower_continuous(&ctx, &counter_ab)
        .expect("ok")
        .expect("some")
    {
        AbilityKind::Continuous { modifier } => {
            let sp = modifier
                .recipients
                .predicate()
                .state_predicate
                .as_ref()
                .expect("state_predicate");
            assert_eq!(sp.has_any_counter, Some(true));
        }
        other => panic!("unexpected kind: {other:?}"),
    }

    for key in ["modified", "blocking"] {
        let mut guarded = tapped_ab.clone();
        guarded.handlers[0]["condition"]["predicate"]["state_predicate"] =
            json!({ (key): true, "entered_this_turn": false });
        let Some(AbilityKind::QualifiedContinuous { modifier }) =
            lower_continuous(&ctx, &guarded).unwrap()
        else {
            panic!("expected qualified recipient");
        };
        assert!(matches!(
            modifier.condition,
            Some(PublicCondition::ObjectMatches { subject: ConditionSubject::Recipient, .. })
        ));
    }

    // Truly unrepresented recipient state flags stay rejected.
    for bad_state in [
        json!({ "modified": false, "entered_this_turn": false }),
        json!({ "minimum_total_counter_count": 2, "entered_this_turn": false }),
        json!({ "monstrous": true, "entered_this_turn": false }),
        json!({ "blocking": false, "entered_this_turn": false }),
        json!({ "enchanted": false, "entered_this_turn": false }),
        json!({ "equipped": false, "entered_this_turn": false }),
        json!({ "minimum_counter_count": 1, "entered_this_turn": false }),
    ] {
        let mut bad_ab = tapped_ab.clone();
        bad_ab.handlers[0]["condition"]["predicate"]["state_predicate"] = bad_state;
        assert!(lower_continuous(&ctx, &bad_ab).is_err());
    }
}

#[test]
fn lowers_recipient_state_predicates_with_exact_layer_semantics() {
    let (rec, prog) = test_record_and_program("Enchantment", "");
    let ctx = LoweringContext::new(&rec, &prog, 6);

    let make_anthem = |state_pred: Value, power: i32, toughness: i32| {
        let mut ab = base_ability(
            EVENT_EVALUATE,
            "battlefield",
            "continuous-fixed-query-anthem-v2",
            &[CAP_FIXED_ANTHEM],
        );
        ab.handlers = vec![json!({
            "handler_id": HANDLER_ANTHEM,
            "schema_version": 2,
            "event": EVENT_EVALUATE,
            "condition": {
                "target_controller": "source_controller",
                "exclude_source": false,
                "predicate": {
                    "zones": ["battlefield"],
                    "types_all": ["creature"],
                    "tapped": null,
                    "state_predicate": state_pred
                }
            },
            "modifier": { "power": power, "toughness": toughness }
        })];
        ab
    };

    // `attacking: true` (e.g., Weakstone) -> PublicCondition::ObjectMatches(Recipient, Attacking).
    match lower_continuous(
        &ctx,
        &make_anthem(
            json!({ "attacking": true, "entered_this_turn": false }),
            -1,
            0,
        ),
    )
    .expect("ok")
    .expect("some")
    {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert!(
                modifier
                    .base
                    .recipients
                    .predicate()
                    .state_predicate
                    .is_none()
            );
            assert_eq!(
                modifier.condition,
                Some(PublicCondition::ObjectMatches {
                    subject: ConditionSubject::Recipient,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        combat_state: Some(CombatStateFilter::Attacking),
                        ..ObjectPredicate::default()
                    },
                })
            );
        }
        other => panic!("unexpected kind: {other:?}"),
    }

    // `attacking: false, tapped: false` (e.g., Arcades Sabboth).
    match lower_continuous(
        &ctx,
        &make_anthem(
            json!({ "attacking": false, "tapped": false, "entered_this_turn": false }),
            0,
            2,
        ),
    )
    .expect("ok")
    .expect("some")
    {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert_eq!(modifier.base.recipients.predicate().tapped, Some(false));
            assert!(
                modifier
                    .base
                    .recipients
                    .predicate()
                    .state_predicate
                    .is_none()
            );
            assert_eq!(
                modifier.condition,
                Some(PublicCondition::ObjectMatches {
                    subject: ConditionSubject::Recipient,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        combat_state: Some(CombatStateFilter::Nonattacking),
                        ..ObjectPredicate::default()
                    },
                })
            );
        }
        other => panic!("unexpected kind: {other:?}"),
    }

    // `enchanted: true` (e.g., Syr Armont / Greater Auramancy) -> AttachedToSource Aura count >= 1.
    match lower_continuous(
        &ctx,
        &make_anthem(
            json!({ "enchanted": true, "entered_this_turn": false }),
            1,
            1,
        ),
    )
    .expect("ok")
    .expect("some")
    {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert!(
                modifier
                    .base
                    .recipients
                    .predicate()
                    .state_predicate
                    .is_none()
            );
            assert_eq!(
                modifier.condition,
                Some(enchanted_condition(ConditionSubject::Recipient))
            );
        }
        other => panic!("unexpected kind: {other:?}"),
    }

    // `entered_this_turn: true` (e.g., Deathleaper, Terror Weapon).
    match lower_continuous(
        &ctx,
        &make_anthem(json!({ "entered_this_turn": true }), 1, 0),
    )
    .expect("ok")
    .expect("some")
    {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert!(
                modifier
                    .base
                    .recipients
                    .predicate()
                    .state_predicate
                    .is_none()
            );
            assert_eq!(
                modifier.condition,
                Some(PublicCondition::ObjectMatches {
                    subject: ConditionSubject::Recipient,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        state_predicate: Some(ObjectStatePredicate {
                            entered_this_turn: Some(true),
                            ..ObjectStatePredicate::default()
                        }),
                        ..ObjectPredicate::default()
                    },
                })
            );
        }
        other => panic!("unexpected kind: {other:?}"),
    }

    // `face_down: true` (e.g., Secret Plans) passes directly to ObjectPredicate.
    match lower_continuous(&ctx, &make_anthem(json!({ "face_down": true }), 0, 1))
        .expect("ok")
        .expect("some")
    {
        AbilityKind::Continuous { modifier } => {
            assert_eq!(
                modifier
                    .recipients
                    .predicate()
                    .state_predicate
                    .as_ref()
                    .and_then(|s| s.face_down),
                Some(true)
            );
        }
        other => panic!("unexpected kind: {other:?}"),
    }

    // `counter_name` + `minimum_counter_count` (e.g., Zegana / Time of Heroes).
    match lower_continuous(
        &ctx,
        &make_anthem(
            json!({ "counter_name": "+1/+1", "minimum_counter_count": 1, "entered_this_turn": false }),
            1,
            1,
        ),
    )
    .expect("ok")
    .expect("some")
    {
        AbilityKind::Continuous { modifier } => {
            let cm = modifier
                .recipients
                .predicate()
                .state_predicate
                .as_ref()
                .and_then(|s| s.counter_minimum.as_ref())
                .expect("counter_minimum");
            assert_eq!(cm.counter_name, "+1/+1");
            assert_eq!(cm.minimum, 1);
        }
        other => panic!("unexpected kind: {other:?}"),
    }

    // Outer `source_condition` + recipient `state_predicate` (e.g., Raph's Bravado) -> PublicCondition::All.
    let mut raph_ab = base_ability(
        EVENT_EVALUATE,
        "battlefield",
        "continuous-fixed-public-state-v1",
        &[CAP_CONDITIONAL, CAP_FIXED_ANTHEM],
    );
    raph_ab.handlers = vec![json!({
        "handler_id": HANDLER_CONDITIONAL,
        "schema_version": 1,
        "event": EVENT_EVALUATE,
        "source_condition": {
            "amount": null,
            "counter_name": null,
            "kind": "controller_turn",
            "schema_version": 1
        },
        "target": {
            "kind": "fixed_query",
            "target_controller": "any",
            "exclude_source": false,
            "types_all": [],
            "predicate": {
                "zones": ["battlefield"],
                "types_all": ["creature"],
                "state_predicate": { "attacking": true, "entered_this_turn": false }
            }
        },
        "modifier": { "add_abilities": [], "power": 1, "toughness": 0 }
    })];
    match lower_continuous(&ctx, &raph_ab).expect("ok").expect("some") {
        AbilityKind::QualifiedContinuous { modifier } => match modifier.condition {
            Some(PublicCondition::All { conditions }) => assert_eq!(conditions.len(), 2),
            other => panic!("expected All condition, got {other:?}"),
        },
        other => panic!("unexpected kind: {other:?}"),
    }

    // Conflicting top-level `tapped` and `state_predicate.tapped` fails closed.
    let mut conflict_ab = make_anthem(json!({ "tapped": false }), 0, 2);
    conflict_ab.handlers[0]["condition"]["predicate"]["tapped"] = json!(true);
    assert!(lower_continuous(&ctx, &conflict_ab).is_err());
}

#[test]
fn lowers_pure_subtype_stat_anthem_and_rejects_keyword_grant() {
    let (rec, prog) = test_record_and_program("Creature — Goblin Warrior", "");
    let ctx = LoweringContext::new(&rec, &prog, 6);

    // Pure P/T anthem (e.g., Goblin Trashmaster) narrows to Creature losslessly per CR 208.3.
    let mut anthem_ab = base_ability(
        EVENT_EVALUATE,
        "battlefield",
        "continuous-fixed-query-anthem-v2",
        &[CAP_FIXED_ANTHEM],
    );
    anthem_ab.handlers = vec![json!({
        "handler_id": HANDLER_ANTHEM,
        "schema_version": 2,
        "event": EVENT_EVALUATE,
        "condition": {
            "target_controller": "source_controller",
            "exclude_source": true,
            "predicate": {
                "zones": ["battlefield"],
                "types_all": [],
                "subtypes_all": ["goblin"]
            }
        },
        "modifier": { "power": 1, "toughness": 1 }
    })];
    match lower_continuous(&ctx, &anthem_ab)
        .expect("ok")
        .expect("some")
    {
        AbilityKind::Continuous { modifier } => {
            assert_eq!(
                modifier.recipients.predicate().types_all,
                vec![CardType::Creature]
            );
            assert_eq!(
                modifier.recipients.predicate().subtypes_any,
                vec!["goblin".to_string()]
            );
        }
        other => panic!("unexpected kind: {other:?}"),
    }

    // Combined stat + keyword grant (e.g., Devil Dinosaur) splits into a stat member
    // restricted to creatures and a keyword grant member preserving noncreature Kindred.
    let mut grant_ab = base_ability(
        EVENT_EVALUATE,
        "battlefield",
        "continuous-fixed-query-characteristic-grant-v1",
        &[CAP_FIXED_ANTHEM, CAP_KEYWORD_GRANT],
    );
    grant_ab.handlers = vec![json!({
        "handler_id": HANDLER_FIXED_QUERY_CHAR_GRANT,
        "schema_version": 1,
        "event": EVENT_EVALUATE,
        "condition": {
            "target_controller": "source_controller",
            "exclude_source": true,
            "predicate": {
                "zones": ["battlefield"],
                "types_all": [],
                "subtypes_all": ["dinosaur"]
            }
        },
        "modifier": {
            "add_abilities": ["Hexproof"],
            "power": 1,
            "toughness": 1
        }
    })];
    match lower_continuous(&ctx, &grant_ab)
        .expect("combined stat + keyword grant lowers")
        .expect("some")
    {
        AbilityKind::QualifiedContinuousGroup { modifiers } => {
            assert_eq!(modifiers.len(), 2);
            assert_eq!(
                modifiers[0].base.recipients.predicate().types_all,
                vec![CardType::Creature]
            );
            assert!(modifiers[1].base.recipients.predicate().types_all.is_empty());
            assert_eq!(modifiers[1].base.modifier.keywords, vec![Keyword::Hexproof]);
        }
        other => panic!("expected QualifiedContinuousGroup, got {other:?}"),
    }
}

#[test]
fn controller_turn_hexproof_pair_requires_both_exact_source_roles() {
    use _np_rules_native::game::artifacts::PlayerTargetProtection;
    let (record, program) = test_record_and_program("Creature", "");
    let ctx = LoweringContext::new(&record, &program, 6);
    let mut ability = base_ability(EVENT_EVALUATE, "battlefield",
        "controller-turn-player-and-source-hexproof-v1", &[
            CAP_KEYWORD_GRANT, "continuous.characteristics.fixed_public_state",
            "target.player.static_hexproof_shroud", "target.protection.hexproof_permanent",
        ]);
    let condition = json!({"amount":null,"counter_name":null,"kind":"controller_turn","schema_version":1});
    ability.handlers = vec![
        json!({"event":EVENT_EVALUATE,"handler_id":"ability.static.controller-turn-player-hexproof.v1",
            "keyword":"hexproof","schema_version":1,"source_condition":condition.clone()}),
        json!({"event":EVENT_EVALUATE,"handler_id":"continuous.characteristics.fixed-public-state.v1",
            "modifier":{"add_abilities":["Hexproof"],"power":0,"toughness":0},"schema_version":1,
            "source_condition":condition,"target":{"exclude_source":false,"kind":"source",
                "predicate":null,"target_controller":null,"types_all":[]}}),
    ];
    let (player, source) = super::lower_player_and_permanent_hexproof(&ctx, &ability).unwrap().unwrap();
    assert_eq!(player, AbilityKind::ControllerPlayerTargetProtection {
        protection: PlayerTargetProtection::HexproofDuringControllerTurn,
    });
    assert!(matches!(source.as_slice(), [AbilityKind::QualifiedContinuous { modifier }]
        if modifier.condition == Some(PublicCondition::ControllerTurn)
            && modifier.base.recipients == super::common::source_object_recipient()
            && modifier.base.modifier.keywords == [Keyword::Hexproof]));
    let mut invalid = ability.clone();
    invalid.handlers[1]["target"]["kind"] = json!("battlefield");
    assert!(super::lower_player_and_permanent_hexproof(&ctx, &invalid).is_err());
    let mut invalid = ability.clone();
    invalid.handlers[0]["source_condition"]["kind"] = json!("opponent_turn");
    assert!(super::lower_player_and_permanent_hexproof(&ctx, &invalid).is_err());
}

#[test]
fn chosen_color_aura_requires_source_exception_and_attached_creature() {
    let (record, program) = test_record_and_program("Enchantment — Aura", "");
    let ctx = LoweringContext::new(&record, &program, 6);
    let mut ability = base_ability(EVENT_EVALUATE, "battlefield",
        "continuous-attached-source-chosen-color-protection-v1", &[
        "protection.attachment.source_chosen_color", "protection.attachment.source_aura_exception",
    ]);
    ability.handlers = vec![json!({
        "event":"characteristics.evaluate","schema_version":1,"subject":"source_attached_creature",
        "handler_id":"continuous.attached.source-chosen-color-protection.v1"
    })];
    let Some(AbilityKind::QualifiedContinuous { modifier }) =
        lower_continuous(&ctx, &ability).unwrap() else { panic!("missing Aura modifier") };
    assert_eq!(modifier.protection, [ProtectionQuality::AttachedSourceChosenColor]);
    assert!(lower_continuous(&LoweringContext::new(&record, &program, 5), &ability).is_err());
    let mut extra = ability.clone();
    extra.handlers[0]["condition"] = json!(null);
    assert!(lower_continuous(&ctx, &extra).is_err());
    let mut other = ability.clone();
    other.handlers[0]["subject"] = json!("source");
    assert!(lower_continuous(&ctx, &other).is_err());
    ability.capability_dependencies.pop();
    assert!(lower_continuous(&ctx, &ability).is_err());
}

#[test]
fn lowers_paired_attached_conditional_and_rejects_unrepresented_condition() {
    let (rec, prog) = test_record_and_program("Enchantment — Aura", "");
    let ctx = LoweringContext::new(&rec, &prog, 6);
    let mut ab = base_ability(
        EVENT_EVALUATE,
        "battlefield",
        "continuous-attached-conditional-v1",
        &[CAP_ATTACHED_FIXED, CAP_CONDITIONAL],
    );
    ab.handlers = vec![
        json!({
            "handler_id": HANDLER_ATTACHED,
            "schema_version": 1,
            "event": EVENT_EVALUATE,
            "condition": { "relation": "source_attached_object", "types_all": ["creature"] },
            "modifier": {
                "add_abilities": [],
                "add_ability_fragments": [],
                "add_rules_text": [],
                "base_power": null,
                "base_toughness": null,
                "color_operations": [],
                "power": -2,
                "quantity": null,
                "quantity_power": 0,
                "quantity_toughness": 0,
                "remove_abilities": [],
                "remove_all_abilities": false,
                "toughness": -1,
                "type_operations": []
            }
        }),
        json!({
            "handler_id": HANDLER_CONDITIONAL,
            "schema_version": 1,
            "event": EVENT_EVALUATE,
            "source_condition": {
                "schema_version": 2,
                "kind": "attached_matches_query",
                "amount": null,
                "counter_name": null,
                "quantity": null,
                "predicate": {
                    "zones": ["battlefield"],
                    "types_all": ["creature"],
                    "colors_all": ["W"]
                }
            },
            "target": {
                "kind": "attached",
                "target_controller": null,
                "exclude_source": false,
                "predicate": null,
                "types_all": ["creature"]
            },
            "modifier": {
                "add_abilities": [],
                "power": 3,
                "toughness": 3
            }
        }),
    ];
    match lower_continuous(&ctx, &ab).expect("ok").expect("some") {
        AbilityKind::QualifiedContinuousGroup { modifiers } => {
            assert_eq!(modifiers.len(), 2);
            assert_eq!(modifiers[0].base.modifier.power, -2);
            assert_eq!(modifiers[0].base.modifier.toughness, -1);
            assert!(modifiers[0].condition.is_some());
            assert_eq!(modifiers[1].base.modifier.power, 3);
            assert_eq!(modifiers[1].base.modifier.toughness, 3);
        }
        other => panic!("unexpected kind: {other:?}"),
    }

    // `layers::quantities::public_condition_holds` evaluates `combat_state` via
    // `PredicateFacts::before_modifiers_with_state`, so Tahngarth's Rage lowers on v6.
    let mut attacking_ab = ab.clone();
    attacking_ab.handlers[1]["source_condition"]["predicate"]["state_predicate"] =
        json!({ "attacking": true, "entered_this_turn": false });
    assert!(lower_continuous(&ctx, &attacking_ab).is_ok());

    // `layers::quantities::public_condition_holds` also evaluates `modified` via
    // `PredicateFacts::before_modifiers_with_state` (CR 700.9), so it lowers on v6.
    let mut modified_ab = ab.clone();
    modified_ab.handlers[1]["source_condition"]["predicate"]["state_predicate"] =
        json!({ "modified": true, "entered_this_turn": false });
    assert!(lower_continuous(&ctx, &modified_ab).is_ok());

    // Truly unrepresented `state_predicate.minimum_total_counter_count > 1` still fails closed.
    let mut bad_ab = ab;
    bad_ab.handlers[1]["source_condition"]["predicate"]["state_predicate"] =
        json!({ "minimum_total_counter_count": 2, "entered_this_turn": false });
    assert!(lower_continuous(&ctx, &bad_ab).is_err());
}

#[test]
fn lowers_protection_with_siblings_flanking_and_predicates() {
    let (rec, prog) = test_record_and_program("Creature — Human Rebel Knight", "");
    let ctx = LoweringContext::new(&rec, &prog, 6);

    // Stage B + C1: flying + enchantment + land + everything + flanking coexistence.
    let mut ab = base_ability(
        EVENT_CONTINUOUS,
        "battlefield",
        TEMPLATE_PRINTED_KEYWORDS,
        &[CAP_PROTECTION_DEBT, CAP_FLANKING],
    );
    ab.coverage = vec![
        "generated_oracle_ir".into(),
        "runtime_static_handler".into(),
        "flying".into(),
        "protection".into(),
        "flanking".into(),
    ];
    ab.handlers = vec![
        json!({
            "handler_id": HANDLER_PRINTED_FLANKING,
            "schema_version": 1,
            "event": EVENT_CONTINUOUS,
            "fragment": {
                "kind": "combat_keyword_trigger",
                "value": { "schema_version": 1, "kind": "flanking", "amount": 1 }
            }
        }),
        json!({
            "handler_id": HANDLER_PRINTED_PROTECTION,
            "schema_version": 1,
            "event": EVENT_CONTINUOUS,
            "fragment": {
                "kind": "protection",
                "value": { "schema_version": 1, "quality_kind": "card_type", "quality": "enchantment" }
            }
        }),
        json!({
            "handler_id": HANDLER_PRINTED_PROTECTION,
            "schema_version": 1,
            "event": EVENT_CONTINUOUS,
            "fragment": {
                "kind": "protection",
                "value": { "schema_version": 1, "quality_kind": "card_type", "quality": "land" }
            }
        }),
        json!({
            "handler_id": HANDLER_PRINTED_PROTECTION,
            "schema_version": 1,
            "event": EVENT_CONTINUOUS,
            "fragment": {
                "kind": "protection",
                "value": { "schema_version": 1, "quality_kind": "everything", "quality": null }
            }
        }),
        json!({
            "handler_id": HANDLER_PRINTED_PROTECTION,
            "schema_version": 1,
            "event": EVENT_CONTINUOUS,
            "fragment": {
                "kind": "protection",
                "value": {
                    "schema_version": 2,
                    "quality_kind": "predicate",
                    "quality": null,
                    "source_predicate": {
                        "types_all": ["creature"],
                        "subtypes_all": [],
                        "excluded_subtypes": ["spirit"],
                        "supertypes_all": [],
                        "color_count": null,
                        "minimum_mana_value": null
                    }
                }
            }
        }),
    ];
    match lower_printed_protection(&ctx, &ab)
        .expect("ok")
        .expect("some")
    {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert_eq!(modifier.base.modifier.keywords, vec![Keyword::Flying]);
            assert_eq!(
                modifier.granted_abilities,
                vec![GrantedAbility::Keyword(Keyword::Flanking)]
            );
            assert_eq!(modifier.protection.len(), 4);
            assert!(
                modifier
                    .protection
                    .contains(&ProtectionQuality::Enchantment)
            );
            assert!(modifier.protection.contains(&ProtectionQuality::Land));
            assert!(modifier.protection.contains(&ProtectionQuality::Everything));
            assert!(
                modifier
                    .protection
                    .iter()
                    .any(|q| matches!(q, ProtectionQuality::Predicate(_)))
            );
        }
        other => panic!("unexpected kind: {other:?}"),
    }

    // Conflicting subtypes_all / excluded_subtypes rejects cleanly.
    let mut conflict = ab.clone();
    conflict.handlers[4]["fragment"]["value"]["source_predicate"]["subtypes_all"] =
        json!(["spirit"]);
    assert!(lower_printed_protection(&ctx, &conflict).is_err());

    // Missing "protection" coverage tag fails closed.
    let mut no_cov = ab;
    no_cov.coverage.retain(|tag| tag != "protection");
    assert!(lower_printed_protection(&ctx, &no_cov).is_err());
}

#[test]
fn preserves_duplicate_ward_instances_for_cr_702_21b() {
    let (rec, prog) = test_record_and_program("Creature — Human", "");
    let ctx = LoweringContext::new(&rec, &prog, 6);
    let mut ab = base_ability(
        EVENT_CONTINUOUS,
        "battlefield",
        TEMPLATE_PRINTED_KEYWORDS,
        &[CAP_WARD_GENERIC],
    );
    ab.coverage = vec![
        "generated_oracle_ir".into(),
        "runtime_static_handler".into(),
        "ward".into(),
    ];
    let ward_two = json!({
        "handler_id": HANDLER_PRINTED_WARD,
        "schema_version": 1,
        "event": EVENT_CONTINUOUS,
        "fragment": {
            "kind": "ward",
            "value": { "schema_version": 1, "generic_cost": 2 }
        }
    });
    ab.handlers = vec![ward_two.clone(), ward_two];
    match lower_printed_keyword_handlers(&ctx, &ab)
        .expect("ok")
        .expect("some")
    {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert_eq!(
                modifier.granted_abilities,
                vec![
                    GrantedAbility::WardGeneric { mana_cost: 2 },
                    GrantedAbility::WardGeneric { mana_cost: 2 },
                ]
            );
        }
        other => panic!("unexpected kind: {other:?}"),
    }
}

#[test]
fn live_stat_definitions_preserve_count_domains_and_reject_near_misses() {
    let (record, program) = test_record_and_program("Creature", "");
    let lower = |quantity: Value, toughness: bool, names: bool, schema| {
        let mut ability = base_ability(EVENT_CONTINUOUS, "all",
            "continuous-query-power-toughness-definition-v1", &[CAP_PT_DEF]);
        if names {
            ability.capability_dependencies.push("quantity_expression.distinct_public_names".into());
        }
        ability.handlers = vec![json!({
            "handler_id":HANDLER_PT_DEF, "schema_version":1, "event":EVENT_CONTINUOUS,
            "fragment":{"kind":"query_power_toughness_definition","value":{
                "schema_version":1, "define_power":true, "define_toughness":toughness,
                "quantity":quantity
            }}
        })];
        lower_power_toughness_definition(&LoweringContext::new(&record, &program, schema), &ability)
    };
    for (name, expected) in [("time", CounterKind::Time), ("fade", CounterKind::Fade)] {
        let count = json!({"schema_version":1,"counter_name":name,"scope":"source_counter",
                           "query":null,"exclude_source":false,"exclude_attached_object":false});
        let axes = lower(count.clone(), true, false, 6).unwrap().unwrap();
        assert_eq!(axes.len(), 2);
        assert!(matches!(&axes[0].1, AbilityKind::StatDefinition {definition}
            if definition.quantity.domain == (QueryDomain::SourceCounter {counter:expected})));
        assert!(lower(count.clone(), false, false, 6).is_err());
        assert!(lower(count, true, false, 5).is_err());
    }
    let mut age = json!({"schema_version":2,"counter_name":"age","scope":"source_counter",
        "query":null,"exclude_source":false,"exclude_attached_object":false,"mana_colors":[],
        "reduction":"object_count","multiplier":2,"offset":1});
    let axes = lower(age.clone(), true, false, 6).unwrap().unwrap();
    assert!(matches!(&axes[1].1, AbilityKind::StatDefinition {definition}
        if definition.offset == 1 && matches!(&definition.quantity.domain,
            QueryDomain::Sum {terms} if terms.len() == 2 && terms[0] == terms[1])));
    age["multiplier"] = json!(3);
    assert!(lower(age, true, false, 6).is_err());
    let mut names = json!({"schema_version":2,"counter_name":null,"scope":"controller_zone",
        "query":{"zones":["battlefield"],"types_all":["land"]},
        "exclude_source":false,"exclude_attached_object":false,"mana_colors":[],
        "reduction":"distinct_public_names","multiplier":1,"offset":0});
    let axis = lower(names.clone(), false, true, 6).unwrap().unwrap();
    assert_eq!(axis.len(), 1);
    assert!(matches!(&axis[0].1, AbilityKind::StatDefinition {definition}
        if definition.quantity.reduction == QueryReduction::DistinctPublicNames));
    assert!(lower(names.clone(), true, false, 6).is_err());
    names["scope"] = json!("all_zones");
    assert!(lower(names, true, true, 6).is_err());

    let term = |scope: &str, query: Value| json!({
        "schema_version":1,"scope":scope,"query":query,"counter_name":null,
        "exclude_source":false,"exclude_attached_object":false
    });
    let sum = |a: Value,b: Value| json!({"schema_version":3,"counter_name":null,
        "scope":"controller_zone","query":null,"exclude_source":false,
        "exclude_attached_object":false,"mana_colors":[],"reduction":"sum_quantities",
        "multiplier":1,"offset":0,"terms":[a,b]});
    for (scope, subtype) in [("controller_zone","elf"),("all_zones","zombie")] {
        let field = term(scope, json!({"zones":["battlefield"],"subtypes_all":[subtype]}));
        let grave = json!({"schema_version":2,"scope":scope,"counter_name":null,
            "query":{"zones":["graveyard"],"subtypes_all":[subtype],"token":false},
            "exclude_source":false,"exclude_attached_object":false,
            "mana_colors":[],"reduction":"object_count","multiplier":1,"offset":0});
        let mut q = sum(field, grave);
        assert_eq!(lower(q.clone(), true, false, 6).unwrap().unwrap().len(), 2);
        q["terms"][1]["query"]["token"] = json!(true);
        assert!(lower(q, true, false, 6).is_err());
    }
    let forest = term("controller_zone", json!({"zones":["battlefield"],
        "types_all":["land"],"subtypes_all":["forest"]}));
    let treefolk = term("controller_zone", json!({"zones":["battlefield"],"subtypes_all":["treefolk"]}));
    assert_eq!(lower(sum(forest, treefolk), true, false, 6).unwrap().unwrap().len(), 2);
}

#[test]
fn characteristic_definition_live_life_mana_and_named_counters_lower_strictly() {
    let (record, program) = test_record_and_program("Creature", "");
    let ctx = LoweringContext::new(&record, &program, 6);
    let lower = |quantity: Value, toughness: bool| {
        let mut ability = base_ability(
            EVENT_CONTINUOUS, "all", "continuous-query-power-toughness-definition-v1",
            &[CAP_PT_DEF, "quantity_expression.current_player_value",
                "quantity_expression.public_named_counter_total"],
        );
        ability.handlers = vec![json!({
            "event": EVENT_CONTINUOUS, "handler_id": HANDLER_PT_DEF, "schema_version": 1,
            "fragment": {"kind": "query_power_toughness_definition", "value": {
                "schema_version":1, "define_power":true, "define_toughness":toughness, "quantity":quantity
            }}
        })];
        lower_power_toughness_definition(&ctx, &ability)
    };

    let mut life = json!({
        "counter_name":null, "exclude_attached_object":false, "exclude_source":false, "query":null,
        "schema_version":11, "scope":"defining_life_total"
    });
    let axes = lower(life.clone(), true).unwrap().unwrap();
    assert_eq!(axes.len(), 2);
    assert!(axes.iter().all(|(_, kind)| matches!(kind, AbilityKind::StatDefinition { definition }
        if definition.quantity.domain == QueryDomain::ControllerLifeTotal)));
    life["query"] = json!({"zones":["battlefield"]});
    assert!(lower(life, true).is_err());

    let mut total = json!({
        "schema_version":2, "scope":"controller_zone", "reduction":"total_mana_value",
        "counter_name":null, "exclude_source":true, "exclude_attached_object":false,
        "mana_colors":[], "multiplier":1, "offset":0,
        "query":{"zones":["battlefield"], "types_all":["creature"]}
    });
    let axes = lower(total.clone(), true).unwrap().unwrap();
    assert_eq!(axes.len(), 2);
    assert!(matches!(&axes[0].1, AbilityKind::StatDefinition { definition }
        if definition.quantity.reduction == QueryReduction::SumManaValue
            && definition.quantity.predicate.exclude_source));
    total["exclude_source"] = json!(false);
    assert!(lower(total.clone(), true).is_err());

    total["reduction"] = json!("named_counter_total");
    total["query"]["types_all"] = json!(["land"]);
    total["counter_name"] = json!("+1/+1");
    let axes = lower(total.clone(), false).unwrap().unwrap();
    assert_eq!(axes.len(), 1);
    assert!(matches!(&axes[0].1, AbilityKind::StatDefinition { definition }
        if definition.quantity.reduction == QueryReduction::NamedCounterTotal(CounterKind::PlusOnePlusOne)
            && definition.characteristic == EffectiveStat::Power));
    total["counter_name"] = json!("charge");
    assert!(lower(total, false).is_err());
}

#[test]
fn lowers_power_toughness_definitions_and_rejects_tier4_tail() {
    let (rec, prog) = test_record_and_program("Creature — Lhurgoyf", "");
    let ctx = LoweringContext::new(&rec, &prog, 6);

    // Tarmogoyf v2: distinct_card_types in all graveyards, */1+*.
    let mut goyf = base_ability(
        EVENT_CONTINUOUS,
        "all",
        "continuous-query-power-toughness-definition-v1",
        &[CAP_PT_DEF],
    );
    goyf.handlers = vec![json!({
        "handler_id": HANDLER_PT_DEF,
        "schema_version": 1,
        "event": EVENT_CONTINUOUS,
        "fragment": {
            "kind": "query_power_toughness_definition",
            "value": {
                "schema_version": 2,
                "define_power": true,
                "define_toughness": true,
                "power_adjustment": 0,
                "toughness_adjustment": 1,
                "quantity": {
                    "schema_version": 2,
                    "scope": "all_zones",
                    "reduction": "distinct_card_types",
                    "counter_name": null,
                    "exclude_attached_object": false,
                    "exclude_source": false,
                    "mana_colors": [],
                    "multiplier": 1,
                    "offset": 0,
                    "query": {
                        "zones": ["graveyard"],
                        "types_all": [],
                        "types_any": [],
                        "excluded_types": [],
                        "subtypes_all": [],
                        "supertypes_all": [],
                        "colors_all": [],
                        "colors_any": [],
                        "keywords_all": [],
                        "controller": null,
                        "owner": null,
                        "exclude_ref": null,
                        "known_to_actor": null,
                        "tapped": null,
                        "token": false,
                        "include_phased_out": false
                    }
                }
            }
        }
    })];
    let lowered = lower_power_toughness_definition(&ctx, &goyf)
        .expect("ok")
        .expect("some");
    assert_eq!(lowered.len(), 2);
    assert_eq!(lowered[0].0, "power");
    assert_eq!(lowered[1].0, "toughness");
    match (&lowered[0].1, &lowered[1].1) {
        (
            AbilityKind::StatDefinition { definition: p },
            AbilityKind::StatDefinition { definition: t },
        ) => {
            assert_eq!(p.characteristic, EffectiveStat::Power);
            assert_eq!(p.offset, 0);
            assert_eq!(t.characteristic, EffectiveStat::Toughness);
            assert_eq!(t.offset, 1);
            assert_eq!(p.quantity.reduction, QueryReduction::DistinctTypes);
        }
        other => panic!("unexpected kinds: {other:?}"),
    }

    // Multiplier != 1 (Tier 4 tail) fails closed.
    let mut mult = goyf;
    mult.handlers[0]["fragment"]["value"]["quantity"]["multiplier"] = json!(2);
    assert!(lower_power_toughness_definition(&ctx, &mult).is_err());
}

#[test]
fn lowers_combat_keyword_triggers_and_rejects_dynamic_bushido() {
    let (rec, prog) = test_record_and_program("Creature — Human Knight", "");
    let ctx = LoweringContext::new(&rec, &prog, 6);

    let make_ab = |hid: &str, kind: &str, marker: &str, cap: &str, amount: u32| {
        let mut ab = base_ability(
            EVENT_CONTINUOUS,
            "battlefield",
            TEMPLATE_PRINTED_KEYWORDS,
            &[cap],
        );
        ab.coverage = vec![
            "generated_oracle_ir".into(),
            "runtime_static_handler".into(),
            marker.into(),
        ];
        ab.handlers = vec![json!({
            "handler_id": hid,
            "schema_version": 1,
            "event": EVENT_CONTINUOUS,
            "fragment": {
                "kind": "combat_keyword_trigger",
                "value": { "schema_version": 1, "kind": kind, "amount": amount }
            }
        })];
        ab
    };

    let cases = [
        (
            HANDLER_PRINTED_EXALTED,
            "exalted",
            "exalted",
            CAP_EXALTED,
            1,
        ),
        (
            HANDLER_PRINTED_BUSHIDO,
            "bushido",
            "bushido",
            CAP_BUSHIDO,
            2,
        ),
        (HANDLER_PRINTED_MENTOR, "mentor", "mentor", CAP_MENTOR, 1),
        (
            HANDLER_PRINTED_BATTLE_CRY,
            "battle_cry",
            "battle cry",
            CAP_BATTLE_CRY,
            1,
        ),
        (HANDLER_PRINTED_MELEE, "melee", "melee", CAP_MELEE, 1),
        (
            HANDLER_PRINTED_RAMPAGE,
            "rampage",
            "rampage",
            CAP_RAMPAGE,
            2,
        ),
        (
            HANDLER_PRINTED_TRAINING,
            "training",
            "training",
            CAP_TRAINING,
            1,
        ),
        (
            HANDLER_PRINTED_DETHRONE,
            "dethrone",
            "dethrone",
            CAP_DETHRONE,
            1,
        ),
    ];
    for (hid, kind, marker, cap, amount) in cases {
        let ab = make_ab(hid, kind, marker, cap, amount);
        let out = lower_printed_combat_keyword_triggers(&ctx, &ab)
            .expect("ok")
            .expect("some");
        assert_eq!(out.len(), 1);
        assert_eq!(out[0].0, kind);
        assert!(matches!(out[0].1, AbilityKind::Triggered { .. }));
        assert_eq!(out[0].3.len(), 1);
    }

    // Dynamic Fumiko bushido fails closed.
    let bad = make_ab(
        HANDLER_PRINTED_BUSHIDO,
        "bushido_attacking_creature_count",
        "bushido",
        CAP_BUSHIDO,
        1,
    );
    assert!(lower_printed_combat_keyword_triggers(&ctx, &bad).is_err());
}

#[test]
fn self_creature_and_aura_bonus_preserves_both_counts_and_refuses_foreign_auras() {
    let (record, program) = test_record_and_program("Enchantment Creature — Spirit", "");
    let ctx = LoweringContext::new(&record, &program, 6);
    let mut ability = base_ability(EVENT_CONTINUOUS, "battlefield", "continuous-self-creature-and-aura-counts-v1",
        &[CAP_QUERY_COUNT_MODIFIER]);
    ability.handlers = vec![
        json!({"event":"continuous","fragment":{"kind":"query_characteristic_modifier","value":{"add_abilities":[],"calculation":"per_matching_object","minimum_count":0,"power":1,"quantity":{"counter_name":null,"exclude_attached_object":false,"exclude_source":false,"query":{"subtypes_all":[],"types_all":["creature"],"zones":["battlefield"]},"schema_version":1,"scope":"controller_zone"},"schema_version":1,"toughness":1}},"handler_id":"ability.static.query-characteristic-modifier.v1","schema_version":1}),
        json!({"event":"continuous","fragment":{"kind":"query_characteristic_modifier","value":{"add_abilities":[],"calculation":"per_matching_object","minimum_count":0,"power":1,"quantity":{"counter_name":null,"exclude_attached_object":false,"exclude_source":false,"query":{"subtypes_all":["aura"],"types_all":["enchantment"],"zones":["battlefield"]},"schema_version":1,"scope":"controller_zone"},"schema_version":1,"toughness":1}},"handler_id":"ability.static.query-characteristic-modifier.v1","schema_version":1})
    ];
    let Some(AbilityKind::QualifiedContinuousGroup { modifiers }) = lower_continuous(&ctx, &ability).unwrap()
        else { panic!("expected two independent self modifiers"); };
    assert_eq!(modifiers.len(), 2);
    assert!(modifiers.iter().all(|modifier| matches!(modifier.base.recipients, RecipientBinding::SourceObject { .. })));
    assert_eq!(modifiers[0].quantity.as_ref().unwrap().quantity.predicate.types_all, [CardType::Creature]);
    assert_eq!(modifiers[1].quantity.as_ref().unwrap().quantity.predicate.subtypes_all, ["aura"]);
    ability.handlers[1]["fragment"]["value"]["quantity"]["scope"] = json!("all_zones");
    assert!(lower_continuous(&ctx, &ability).is_err());
}

#[test]
fn dynamic_bushido_lowers_current_attackers_and_refuses_fixed_amount() {
    use _np_rules_native::game::artifacts::object_predicate::CombatStateFilter;
    use _np_rules_native::game::artifacts::quantity::{AmountExpr, ObjectRead};
    let (record, program) = test_record_and_program("Legendary Creature — Human Samurai", "");
    let ctx = LoweringContext::new(&record, &program, 6);
    let mut ability = base_ability(EVENT_CONTINUOUS, "battlefield", "attacking-creature-count-bushido-v1", &[CAP_BUSHIDO]);
    ability.coverage.push("runtime_static_handler".into());
    ability.handlers = vec![json!({"event": EVENT_CONTINUOUS, "handler_id": HANDLER_PRINTED_BUSHIDO,
        "schema_version":1,"fragment":{"kind":"combat_keyword_trigger","value":{
            "kind":"bushido_attacking_creature_count","amount":1,"schema_version":1,
        }},
    })];
    let effects = lower_printed_combat_keyword_triggers(&ctx, &ability).unwrap().unwrap();
    let [_np_rules_native::game::artifacts::Operation::ModifySourceDynamic { power, toughness, keywords }] = effects[0].3.as_slice()
        else { panic!("expected live combat amount"); };
    assert!(matches!(power, AmountExpr::PublicQuery { quantity, read: ObjectRead::Current }
        if quantity.predicate.combat_state == Some(CombatStateFilter::Attacking)));
    assert_eq!(power, toughness);
    assert!(keywords.is_empty());
    ability.handlers[0]["fragment"]["value"]["amount"] = json!(2);
    assert!(lower_printed_combat_keyword_triggers(&ctx, &ability).is_err());
}

#[test]
fn lowers_devotion_creature_type_removal_and_rejects_impending() {
    let (rec, prog) = test_record_and_program("Legendary Enchantment Creature — God", "");
    let ctx = LoweringContext::new(&rec, &prog, 6);

    let mut god = base_ability(
        EVENT_EVALUATE,
        "battlefield",
        "static-conditional-creature-type-removal-v1",
        &[CAP_CONDITIONAL_TYPE_REMOVAL],
    );
    god.handlers = vec![json!({
        "handler_id": HANDLER_CONDITIONAL_TYPE_REMOVAL,
        "schema_version": 1,
        "event": EVENT_EVALUATE,
        "source_condition": {
            "schema_version": 2,
            "kind": "query_count_at_most",
            "amount": 4,
            "counter_name": null,
            "predicate": null,
            "quantity": {
                "schema_version": 2,
                "scope": "controller_zone",
                "reduction": "devotion",
                "mana_colors": ["B"],
                "multiplier": 1,
                "offset": 0,
                "counter_name": null,
                "exclude_attached_object": false,
                "exclude_source": false,
                "query": {
                    "zones": ["battlefield"],
                    "types_all": [],
                    "types_any": [],
                    "excluded_types": [],
                    "subtypes_all": [],
                    "supertypes_all": [],
                    "colors_all": [],
                    "colors_any": [],
                    "keywords_all": [],
                    "controller": null,
                    "owner": null,
                    "exclude_ref": null,
                    "known_to_actor": null,
                    "tapped": null,
                    "token": null,
                    "include_phased_out": false
                }
            }
        }
    })];
    // Lowers cleanly to PublicCondition::QuantityAtMost + AttachedFormChange::RemoveCreature on v6+.
    let lowered = lower_continuous(&ctx, &god)
        .expect("devotion creature type removal lowers on v6+");
    assert!(lowered.is_some());

    // Impending Overlords fail closed with explicit error.
    let mut overlord = god;
    overlord.handlers[0]["source_condition"] = json!({
        "schema_version": 4,
        "kind": "public_fact_at_least",
        "fact": "source_paid_impending_with_time_counter",
        "fact_parameter": null,
        "amount": 1,
        "counter_name": null,
        "predicate": null,
        "quantity": null
    });
    assert!(lower_continuous(&ctx, &overlord).is_err());
}

#[test]
fn lowers_granted_triggered_fragment_and_rejects_payment_extension() {
    let ghostly_touch = json!({
        "kind": "granted_triggered",
        "value": {
            "ability_id": "trigger:front:n2:granted",
            "event": "creature.attacks",
            "label": "Whenever this creature attacks, you may tap or untap target permanent.",
            "schema_version": 1,
            "semantic_key": "02d25219-888d-4032-9e9e-8c6f879a9084:trigger:front:n2:granted"
        }
    });
    assert_eq!(
        lower_granted_ability_fragment(&ghostly_touch).expect("ghostly touch lowers"),
        GrantedAbility::Triggered {
            ability_id: "trigger:front:n2:granted".into(),
            event: "creature.attacks".into(),
            label: "Whenever this creature attacks, you may tap or untap target permanent."
                .into(),
            body: None,
        }
    );

    // `granting_attachment_payment` extension (e.g., Sunfire Torch, Spare Dagger) fails closed.
    let sunfire_torch = json!({
        "kind": "granted_triggered",
        "value": {
            "ability_id": "trigger:front:n1:granted",
            "event": "creature.attacks",
            "granting_attachment_payment": { "kind": "sacrifice" },
            "label": "Whenever this creature attacks, you may sacrifice Sunfire Torch.",
            "schema_version": 3,
            "semantic_key": "d2da26d6-b0f7-4af0-9ce8-fb8d82fe2d85:trigger:front:n1:granted"
        }
    });
    assert!(lower_granted_ability_fragment(&sunfire_torch).is_err());

    // Non-`trigger:` ability_id, schema_version 0, and untrimmed fields fail closed.
    for bad in [
        json!({
            "kind": "granted_triggered",
            "value": {
                "ability_id": "static:front:n1",
                "event": "creature.attacks",
                "label": "Valid label.",
                "schema_version": 1,
                "semantic_key": "k"
            }
        }),
        json!({
            "kind": "granted_triggered",
            "value": {
                "ability_id": "trigger:front:n1:granted",
                "event": "creature.attacks",
                "label": "Valid label.",
                "schema_version": 0,
                "semantic_key": "k"
            }
        }),
        json!({
            "kind": "granted_triggered",
            "value": {
                "ability_id": "trigger:front:n1:granted",
                "event": "creature.attacks ",
                "label": "Valid label.",
                "schema_version": 1,
                "semantic_key": "k"
            }
        }),
    ] {
        assert!(lower_granted_ability_fragment(&bad).is_err());
    }
}

#[test]
fn lowers_combat_and_spell_cast_keyword_trigger_fragments() {
    for (raw_kind, expected_kw) in [
        ("exalted", Keyword::Exalted),
        ("melee", Keyword::Melee),
        ("flanking", Keyword::Flanking),
        ("training", Keyword::Training),
        ("dethrone", Keyword::Dethrone),
        ("battle_cry", Keyword::BattleCry),
    ] {
        let frag = json!({
            "kind": "combat_keyword_trigger",
            "value": { "schema_version": 1, "kind": raw_kind, "amount": 1 }
        });
        assert_eq!(
            lower_granted_ability_fragment(&frag).expect("combat kw lowers"),
            GrantedAbility::Keyword(expected_kw)
        );
    }
    let prowess = json!({
        "kind": "spell_cast_keyword_trigger",
        "value": { "schema_version": 1, "kind": "prowess", "amount": 1 }
    });
    assert_eq!(
        lower_granted_ability_fragment(&prowess).expect("prowess lowers"),
        GrantedAbility::Keyword(Keyword::Prowess)
    );
    // Non-unit amount and unknown kind fail closed.
    assert!(
        lower_granted_ability_fragment(&json!({
            "kind": "combat_keyword_trigger",
            "value": { "schema_version": 1, "kind": "exalted", "amount": 2 }
        }))
        .is_err()
    );
    assert!(
        lower_granted_ability_fragment(&json!({
            "kind": "spell_cast_keyword_trigger",
            "value": { "schema_version": 1, "kind": "convoke", "amount": 1 }
        }))
        .is_err()
    );

    // Deduplicates plain add_abilities label when fragment yields GrantedAbility::Keyword.
    let (kw, prot, granted) = lower_attached_grants(
        &json!(["Prowess", "Ward {2}"]),
        &json!([
            { "kind": "spell_cast_keyword_trigger", "value": { "schema_version": 1, "kind": "prowess", "amount": 1 } },
            { "kind": "ward", "value": { "schema_version": 1, "generic_cost": 2 } }
        ]),
        6,
    )
    .expect("grants lower");
    assert!(kw.is_empty());
    assert!(prot.is_empty());
    assert_eq!(
        granted,
        vec![
            GrantedAbility::Keyword(Keyword::Prowess),
            GrantedAbility::WardGeneric { mana_cost: 2 },
        ]
    );
}

#[test]
fn lowers_source_counter_anthem_v3_and_rejects_unknown_counters() {
    let (rec, prog) = test_record_and_program(
        "Creature — Homarid",
        "Creatures get +1/+0 per tide counter.",
    );
    let ctx = LoweringContext::new(&rec, &prog, 6);
    let mut ab = base_ability(
        EVENT_EVALUATE,
        "battlefield",
        "continuous-fixed-query-anthem-v2-source-counter-v3",
        &[CAP_FIXED_ANTHEM],
    );
    ab.handlers = vec![json!({
        "handler_id": HANDLER_SOURCE_COUNTER_ANTHEM_V3,
        "schema_version": 3,
        "event": EVENT_EVALUATE,
        "condition": {
            "target_controller": "source_controller",
            "exclude_source": false,
            "predicate": {
                "zones": ["battlefield"],
                "types_all": ["creature"],
                "types_any": [],
                "excluded_types": [],
                "subtypes_all": [],
                "supertypes_all": [],
                "colors_all": [],
                "colors_any": [],
                "keywords_all": [],
                "controller": null,
                "owner": null,
                "exclude_ref": null,
                "known_to_actor": null,
                "tapped": null,
                "token": null,
                "include_phased_out": false
            }
        },
        "modifier": { "power": 1, "toughness": 0, "source_counter": "tide" }
    })];
    match lower_continuous(&ctx, &ab)
        .expect("tide lowers")
        .expect("some")
    {
        AbilityKind::QualifiedContinuous { modifier } => {
            let q = modifier.quantity.expect("quantity");
            assert_eq!(q.power_per, 1);
            assert_eq!(q.toughness_per, 0);
            assert_eq!(
                q.quantity.domain,
                QueryDomain::SourceCounter {
                    counter: CounterKind::Tide
                }
            );
        }
        other => panic!("unexpected kind: {other:?}"),
    }
    ab.handlers[0]["modifier"]["source_counter"] = json!("nonexistent_counter");
    assert!(lower_continuous(&ctx, &ab).is_err());
}

#[test]
fn lowers_shared_creature_type_anthem_global_and_attached() {
    let (rec, prog) = test_record_and_program("Artifact", "Coat of Arms");
    let ctx = LoweringContext::new(&rec, &prog, 6);
    let mut ab = base_ability(
        EVENT_EVALUATE,
        "battlefield",
        "continuous-recipient-shared-creature-type-v1",
        &[CAP_SHARED_TYPE_ANTHEM],
    );
    ab.handlers = vec![json!({
        "handler_id": HANDLER_SHARED_CREATURE_TYPE_ANTHEM,
        "schema_version": 1,
        "event": EVENT_EVALUATE,
        "relation": "none",
        "condition": {
            "target_controller": "any",
            "exclude_source": false,
            "predicate": {
                "zones": ["battlefield"],
                "types_all": ["creature"],
                "types_any": [],
                "excluded_types": [],
                "subtypes_all": [],
                "supertypes_all": [],
                "colors_all": [],
                "colors_any": [],
                "keywords_all": [],
                "controller": null,
                "owner": null,
                "exclude_ref": null,
                "known_to_actor": null,
                "tapped": null,
                "token": null,
                "include_phased_out": false
            }
        },
        "modifier": {
            "schema_version": 1,
            "power": 1,
            "toughness": 1,
            "quantity": {
                "schema_version": 2,
                "kind": "shared_creature_types",
                "controller_relation": "any",
                "counter": null,
                "mana_color": null,
                "maximum": null
            }
        }
    })];
    match lower_continuous(&ctx, &ab)
        .expect("coat lowers")
        .expect("some")
    {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert!(matches!(
                modifier.base.recipients,
                RecipientBinding::Battlefield { .. }
            ));
            let rq = modifier.recipient_quantity.expect("rq");
            assert_eq!(rq.power_per, 1);
            assert_eq!(rq.toughness_per, 1);
            assert_eq!(
                rq.kind,
                RecipientQuantityKind::SharedCreatureTypes {
                    controller: ControllerRelation::Any
                }
            );
        }
        other => panic!("unexpected kind: {other:?}"),
    }

    let (aura_rec, aura_prog) = test_record_and_program(
        "Enchantment — Aura",
        "Enchant creature\nEnchanted creature gets +2/+2 for each other creature that shares a creature type with it.",
    );
    let aura_ctx = LoweringContext::new(&aura_rec, &aura_prog, 6);
    ab.handlers[0]["relation"] = json!("source_attached_to_object");
    ab.handlers[0]["modifier"]["power"] = json!(2);
    ab.handlers[0]["modifier"]["toughness"] = json!(2);
    match lower_continuous(&aura_ctx, &ab)
        .expect("alpha status lowers")
        .expect("some")
    {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert!(matches!(
                modifier.base.recipients,
                RecipientBinding::AttachedObject { .. }
            ));
            assert_eq!(modifier.recipient_quantity.expect("rq").power_per, 2);
        }
        other => panic!("unexpected kind: {other:?}"),
    }
}


#[test]
fn lowers_all_five_exact_legendary_banding_grants() {
    use _np_rules_native::game::combat::BandQuality;
    let (record, program) = test_record_and_program("Land", "White legendary creatures you control have bands with other legendary creatures.");
    let ctx = LoweringContext::new(&record, &program, 6);
    for (symbol, color) in [
        ("W", ManaColor::White), ("U", ManaColor::Blue), ("B", ManaColor::Black),
        ("R", ManaColor::Red), ("G", ManaColor::Green),
    ] {
        let mut ability = base_ability(EVENT_EVALUATE, "battlefield",
            "continuous-fixed-query-keyword-grant-v1", &[CAP_KEYWORD_GRANT, "combat.banding.with_legendary"]);
        ability.handlers = vec![json!({
            "handler_id": HANDLER_KEYWORD_GRANT, "schema_version": 1, "event": EVENT_EVALUATE,
            "condition": {
                "target_controller": "source_controller", "exclude_source": false,
                "predicate": {"zones": ["battlefield"], "types_all": ["creature"],
                    "supertypes_all": ["legendary"], "colors_all": [symbol]}
            },
            "modifier": {"add_abilities": ["Bands With Other Legendary Creatures"]}
        })];
        let Some(AbilityKind::BandsWithOther {
            recipients: RecipientBinding::Battlefield { predicate }, quality: BandQuality::Legendary,
        }) = lower_continuous(&ctx, &ability).unwrap() else {
            panic!("expected one typed qualified band grant");
        };
        assert_eq!(predicate, ObjectPredicate {
            zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
            controller: ControllerRelation::ContextController, colors_all: vec![color],
            legendary: Some(true), ..ObjectPredicate::default()
        });
        let mut wrong_controller = ability.clone();
        wrong_controller.handlers[0]["condition"]["target_controller"] = json!("any");
        assert!(lower_continuous(&ctx, &wrong_controller).is_err());
        ability.handlers[0]["condition"]["predicate"]["supertypes_all"] = json!([]);
        assert!(lower_continuous(&ctx, &ability).is_err());
    }
}

#[test]
fn lowers_commander_keyword_grant() {
    let (rec, prog) = test_record_and_program(
        "Creature — Cat",
        "Commanders you control have menace and deathtouch.",
    );
    let ctx = LoweringContext::new(&rec, &prog, 6);
    let mut ab = base_ability(
        EVENT_EVALUATE,
        "battlefield",
        "continuous-fixed-query-keyword-grant-v2",
        &[CAP_KEYWORD_GRANT, CAP_COMMANDER_DESIGNATION],
    );
    ab.handlers = vec![json!({
        "handler_id": HANDLER_COMMANDER_KEYWORD_GRANT,
        "schema_version": 1,
        "event": EVENT_EVALUATE,
        "condition": {
            "target_controller": "source_controller",
            "exclude_source": false,
            "predicate": {
                "zones": ["battlefield"],
                "types_all": [],
                "types_any": [],
                "excluded_types": [],
                "subtypes_all": [],
                "supertypes_all": [],
                "colors_all": [],
                "colors_any": [],
                "keywords_all": [],
                "commander": true,
                "controller": null,
                "owner": null,
                "exclude_ref": null,
                "known_to_actor": null,
                "tapped": null,
                "token": null,
                "include_phased_out": false
            }
        },
        "modifier": { "add_abilities": ["Menace", "Deathtouch"] }
    })];
    match lower_continuous(&ctx, &ab)
        .expect("commander grant lowers")
        .expect("some")
    {
        AbilityKind::Continuous { modifier } => {
            assert_eq!(modifier.recipients.predicate().commander, Some(true));
            assert_eq!(
                modifier.modifier.keywords,
                vec![Keyword::Menace, Keyword::Deathtouch]
            );
        }
        other => panic!("unexpected kind: {other:?}"),
    }
}

#[test]
fn source_trigger_gate_requires_the_verified_sibling_and_its_exact_event() {
    let (record, mut program) = test_record_and_program("Artifact", "");
    let mut ab = base_ability(EVENT_EVALUATE, "battlefield", "continuous-public-conditional-typed-grant-v1",
        &["continuous.ability.fixed_public_state_grant",CAP_CONDITIONAL,"trigger.effect.fixed_event",
          "trigger.placement.apnap","trigger.event.normalized_zone_change","life.change.effect"]);
    ab.ability_id = "static:front:n2".into();
    ab.face_id = Some("front".into());
    let mut child = base_ability("creature.dies","battlefield","fixed-typed-effect-creature-death-trigger-v1",&[]);
    child.ability_id = "trigger:front:n2:granted".into();
    child.key = format!("{}:{}",record.oracle_id,child.ability_id);
    child.face_id = ab.face_id.clone();
    child.trust_level = "trusted".into();
    child.event_condition = Some(json!({"field":"controller","op":"eq","value":"$source.controller"}));
    child.effects = vec![json!({"op":"drain_each_opponent","amount":1})];
    ab.handlers = vec![json!({
        "handler_id":"continuous.characteristics.fixed-public-state.v2","event":EVENT_EVALUATE,
        "schema_version":2,"target":{"kind":"source","predicate":null,"types_all":[],
            "target_controller":null,"exclude_source":false},
        "modifier":{"power":0,"toughness":0,"add_abilities":[],"add_ability_fragments":[{
            "kind":"granted_triggered","value":{"schema_version":1,"event":"creature.dies",
            "label":"Whenever a creature you control dies, each opponent loses 1 life and you gain 1 life.",
            "ability_id":child.ability_id,"semantic_key":child.key}
        }]},
        "source_condition":{"amount":1,"counter_name":null,"kind":"query_count_at_least",
            "schema_version":2,"predicate":null,"quantity":{"counter_name":null,
            "exclude_attached_object":false,"exclude_source":false,"scope":"controller_zone",
            "schema_version":1,"query":{"zones":["battlefield"],"subtypes_all":["cleric"]}}}
    })];
    assert!(lower_continuous(&LoweringContext::new(&record,&program,6),&ab).is_err());
    program.abilities.push(child);
    assert!(matches!(lower_continuous(&LoweringContext::new(&record,&program,6),&ab).unwrap(),
        Some(AbilityKind::ConditionalTriggerGrant { .. })));
    program.abilities[0].event = "spell.cast".into();
    assert!(lower_continuous(&LoweringContext::new(&record,&program,6),&ab).is_err());
}

#[test]
fn linked_exile_modifier_rejects_missing_ambiguous_or_mismatched_producers() {
    // Captured modifier/producer pairs from Phyrexian Ingester and Duplicant.
    for (type_line, binding_id, last_creature) in [
        ("Creature — Phyrexian Beast", "ability-exile:89643867a54a01d4c42db80d", false),
        ("Artifact Creature — Shapeshifter", "ability-exile:bd13f5780bad9347f79dcf69", true),
    ] {
        let (record, mut program) = test_record_and_program(type_line, "");
        let mut ability = base_ability(
            EVENT_EVALUATE, "battlefield", "linked",
            &["continuous.characteristics.linked_exile_modifier", "zone.exile.linked_ability_pair",
              "continuous.characteristics.linked_exile_creature"],
        );
        ability.face_id = Some("front".into());
        let mut handler = json!({
            "event": EVENT_EVALUATE, "schema_version": 1, "binding_id": binding_id,
            "handler_id": "continuous.characteristics.linked-exile-creature.v1",
        });
        if !last_creature {
            handler["handler_id"] = json!("continuous.characteristics.linked-exile-modifier.v1");
            handler["scope"] = json!("self_creature_stats");
        }
        ability.handlers = vec![handler];
        let exile = json!({
            "op": "linked_exile_return", "phase": "exile", "cards": "$targets",
            "binding_id": binding_id, "spec": {
                "controller": "owner", "entry_counters": [], "keywords": [],
                "schema_version": 3, "tapped": false, "timing": "linked_ability",
            },
        });
        let mut producer = base_ability("permanent.enter.self", "battlefield", "exile", &[]);
        producer.ability_id = "trigger:front:n1".into();
        producer.face_id = Some("front".into());
        producer.trust_level = "trusted".into();
        producer.effects = vec![json!({
            "op": "offer_optional_effect", "player": "$controller", "effects": [exile.clone()],
        })];
        let lower = |program: &CardProgram, ability: &AbilityIR| {
            lower_continuous(&LoweringContext::new(&record, program, 6), ability)
        };
        assert!(lower(&program, &ability).is_err());
        program.abilities.push(producer.clone());

        let check_positive = |program: &CardProgram| {
            let positive = lower(program, &ability).unwrap();
            if last_creature {
                assert!(matches!(positive, Some(AbilityKind::LastLinkedCreature)));
            } else {
                assert!(matches!(positive, Some(AbilityKind::QualifiedContinuous { .. })));
            }
        };
        check_positive(&program);
        program.abilities[0].effects = vec![exile];
        check_positive(&program);

        let mut wrong_binding = ability.clone();
        wrong_binding.handlers[0]["binding_id"] = json!("different");
        assert!(lower(&program, &wrong_binding).is_err());
        program.abilities[0].trust_level = "untrusted".into();
        assert!(lower(&program, &ability).is_err());
        program.abilities[0] = producer.clone();
        program.abilities.push(producer);
        assert!(lower(&program, &ability).is_err());
    }
}

#[test]
fn lowers_multi_handler_qualified_continuous_group_and_rejects_decl_requirements() {
    let (rec, prog) = test_record_and_program(
        "Artifact",
        "Creatures you control have flying and protection from black.",
    );
    let ctx = LoweringContext::new(&rec, &prog, 6);
    let mut ab = base_ability(
        EVENT_EVALUATE,
        "battlefield",
        "continuous-fixed-query-keywords-and-color-protection-v1",
        &[CAP_KEYWORD_GRANT, CAP_PROTECTION_DEBT],
    );
    let creatures = json!({
        "target_controller": "source_controller",
        "exclude_source": false,
        "predicate": {
            "zones": ["battlefield"],
            "types_all": ["creature"],
            "types_any": [],
            "excluded_types": [],
            "subtypes_all": [],
            "supertypes_all": [],
            "colors_all": [],
            "colors_any": [],
            "keywords_all": [],
            "controller": null,
            "owner": null,
            "exclude_ref": null,
            "known_to_actor": null,
            "tapped": null,
            "token": null,
            "include_phased_out": false
        }
    });
    ab.handlers = vec![
        json!({
            "handler_id": HANDLER_KEYWORD_GRANT,
            "schema_version": 1,
            "event": EVENT_EVALUATE,
            "condition": creatures.clone(),
            "modifier": { "add_abilities": ["Flying"] }
        }),
        json!({
            "handler_id": HANDLER_FIXED_QUERY_PROTECTION_GRANT,
            "schema_version": 2,
            "event": EVENT_EVALUATE,
            "condition": creatures,
            "modifier": {
                "add_abilities": ["Protection"],
                "add_ability_fragments": [{
                    "kind": "protection",
                    "value": { "schema_version": 1, "quality_kind": "color", "quality": "B" }
                }]
            }
        }),
    ];
    match lower_continuous(&ctx, &ab)
        .expect("akroma group lowers")
        .expect("some")
    {
        AbilityKind::QualifiedContinuousGroup { modifiers } => {
            assert_eq!(modifiers.len(), 2);
            assert_eq!(modifiers[0].base.modifier.keywords, vec![Keyword::Flying]);
            assert_eq!(
                modifiers[1].protection,
                vec![ProtectionQuality::Color(ManaColor::Black)]
            );
        }
        other => panic!("unexpected kind: {other:?}"),
    }

    // Fixed-query anthem + blocker evasion declaration restriction lowers cleanly.
    let mut wall = base_ability(
        EVENT_EVALUATE,
        "battlefield",
        "static-query-anthem-bound-rules-v1",
        &[
            CAP_FIXED_ANTHEM,
            CAP_BOUND_DECLARATION_RULES,
            CAP_DECLARATION_TYPED,
        ],
    );
    let empty_filter = json!({
        "additional_stats": [],
        "colors_any": [],
        "colors_none": [],
        "enchanted": null,
        "goaded": null,
        "has_any_counter": null,
        "keywords_any": [],
        "keywords_none": [],
        "stat": null,
        "subtypes_any": [],
        "subtypes_none": [],
        "supertypes_any": [],
        "supertypes_none": [],
        "tapped": null,
        "token": null,
        "types_any": [],
        "types_none": []
    });
    let mut defender_filter = empty_filter.clone();
    defender_filter["keywords_any"] = json!(["Defender"]);
    wall.handlers = vec![
        json!({
            "handler_id": HANDLER_ANTHEM,
            "schema_version": 2,
            "event": EVENT_EVALUATE,
            "condition": {
                "target_controller": "source_controller",
                "exclude_source": false,
                "predicate": {
                    "zones": ["battlefield"],
                    "types_all": [],
                    "types_any": [],
                    "excluded_types": [],
                    "subtypes_all": ["spider"],
                    "supertypes_all": [],
                    "colors_all": [],
                    "colors_any": [],
                    "keywords_all": [],
                    "controller": null,
                    "owner": null,
                    "exclude_ref": null,
                    "known_to_actor": null,
                    "tapped": null,
                    "token": null,
                    "include_phased_out": false
                }
            },
            "modifier": { "power": 1, "toughness": 1 }
        }),
        json!({
            "handler_id": HANDLER_BOUND_DECLARATION_RULES,
            "schema_version": 1,
            "event": EVENT_EVALUATE,
            "fragment": {
                "kind": "bound_static_declaration_rules",
                "value": {
                    "schema_version": 1,
                    "scope": "fixed_query",
                    "controller": "source_controller",
                    "exclude_source": false,
                    "source_condition": null,
                    "query": {
                        "zones": ["battlefield"],
                        "types_all": [],
                        "types_any": [],
                        "excluded_types": [],
                        "subtypes_all": ["spider"],
                        "supertypes_all": [],
                        "colors_all": [],
                        "colors_any": [],
                        "keywords_all": [],
                        "controller": null,
                        "owner": null,
                        "exclude_ref": null,
                        "known_to_actor": null,
                        "tapped": null,
                        "token": null,
                        "include_phased_out": false
                    },
                    "rules": [{
                        "kind": "declaration_restriction",
                        "value": {
                            "applies_when_condition": true,
                            "condition": null,
                            "count": 0,
                            "declarations": ["block"],
                            "includes_planeswalkers": false,
                            "matching": empty_filter.clone(),
                            "mode": "prohibit",
                            "opposing": empty_filter,
                            "option_relation": null,
                            "scope": "source_option",
                            "subject": defender_filter,
                            "template_id": "intrinsic-blocker-filter-evasion-v1"
                        }
                    }]
                }
            }
        }),
    ];
    match lower_continuous(&ctx, &wall)
        .expect("wall crawl lowers")
        .expect("some")
    {
        AbilityKind::QualifiedContinuousGroup { modifiers } => {
            assert_eq!(modifiers.len(), 2);
            assert_eq!(modifiers[0].base.modifier.power, 1);
            assert_eq!(
                modifiers[1].declaration_rules,
                vec![DeclarationRestriction::CantBeBlockedBy {
                    predicate: ObjectPredicate {
                        keywords_all: vec![Keyword::Defender],
                        ..bare_creature_predicate()
                    }
                }]
            );
        }
        other => panic!("unexpected kind: {other:?}"),
    }

    // Reviewed `declaration_requirement` child lowers on existing variants.
    wall.handlers[1]["fragment"]["value"]["rules"] = json!([{
        "kind": "declaration_requirement",
        "value": {
            "declaration": "attack",
            "kind": "attack_each_combat",
            "template_id": "intrinsic-attack-each-combat-if-able-v1"
        }
    }]);
    match lower_continuous(&ctx, &wall)
        .expect("attack_each_combat lowers")
        .expect("some")
    {
        AbilityKind::QualifiedContinuousGroup { modifiers } => {
            assert_eq!(
                modifiers[1].declaration_rules,
                vec![DeclarationRestriction::AttackEachCombatIfAble]
            );
        }
        other => panic!("unexpected kind: {other:?}"),
    }

    // Unsupported `declaration_requirement` child must fail closed.
    wall.handlers[1]["fragment"]["value"]["rules"] = json!([{
        "kind": "declaration_requirement",
        "value": {
            "declaration": "attack",
            "kind": "unsupported_requirement",
            "template_id": "intrinsic-attack-each-combat-if-able-v1"
        }
    }]);
    assert!(lower_continuous(&ctx, &wall).is_err());
}

#[test]
fn lowers_battlefield_colored_mana_symbols_pt_definition_and_rejects_graveyard() {
    let (rec, prog) = test_record_and_program("Creature — Elemental", "Trample");
    let ctx = LoweringContext::new(&rec, &prog, 6);
    let mut ab = base_ability(
        EVENT_CONTINUOUS,
        "all",
        "continuous-query-power-toughness-definition-v1",
        &[CAP_PT_DEF],
    );
    ab.handlers = vec![json!({
        "handler_id": HANDLER_PT_DEF,
        "schema_version": 1,
        "event": EVENT_CONTINUOUS,
        "fragment": {
            "kind": "query_power_toughness_definition",
            "value": {
                "schema_version": 1,
                "define_power": true,
                "define_toughness": true,
                "quantity": {
                    "schema_version": 2,
                    "scope": "controller_zone",
                    "reduction": "colored_mana_symbols",
                    "mana_colors": ["G"],
                    "multiplier": 1,
                    "offset": 0,
                    "counter_name": null,
                    "exclude_attached_object": false,
                    "exclude_source": false,
                    "query": {
                        "zones": ["battlefield"],
                        "types_all": [],
                        "types_any": [],
                        "excluded_types": [],
                        "subtypes_all": [],
                        "supertypes_all": [],
                        "colors_all": [],
                        "colors_any": [],
                        "keywords_all": [],
                        "controller": null,
                        "owner": null,
                        "exclude_ref": null,
                        "known_to_actor": null,
                        "tapped": null,
                        "token": null,
                        "include_phased_out": false
                    }
                }
            }
        }
    })];
    let defs = lower_power_toughness_definition(&ctx, &ab)
        .expect("primalcrux lowers")
        .expect("some");
    assert_eq!(defs.len(), 2);
    match &defs[0].1 {
        AbilityKind::StatDefinition { definition } => {
            assert_eq!(
                definition.quantity.domain,
                QueryDomain::ControllerDevotion(ManaColor::Green)
            );
        }
        other => panic!("unexpected kind: {other:?}"),
    }

    // Graveyard devotion (e.g., Umbra Stalker) fails closed.
    ab.handlers[0]["fragment"]["value"]["quantity"]["query"]["zones"] = json!(["graveyard"]);
    assert!(lower_power_toughness_definition(&ctx, &ab).is_err());
}

#[test]
fn lowers_wave7_declaration_components_bound_rules_and_grants() {
    let empty_filter = || {
        json!({
            "additional_stats": [],
            "colors_any": [],
            "colors_none": [],
            "enchanted": null,
            "goaded": null,
            "has_any_counter": null,
            "keywords_any": [],
            "keywords_none": [],
            "stat": null,
            "subtypes_any": [],
            "subtypes_none": [],
            "supertypes_any": [],
            "supertypes_none": [],
            "tapped": null,
            "token": null,
            "types_any": [],
            "types_none": []
        })
    };
    let (aura_rec, aura_prog) =
        test_record_and_program("Enchantment — Aura", "Enchant creature");
    let aura_ctx = LoweringContext::new(&aura_rec, &aura_prog, 6);

    // 1. Single-handler attached declaration restrictions: Compulsory Rest, Black Scarab, Canopy Cover, Air Bladder, Hobble.
    let mut comp_ab = base_ability(
        EVENT_EVALUATE,
        "battlefield",
        "declaration-restriction-component-v1",
        &[CAP_DECLARATION_TYPED],
    );
    comp_ab.handlers = vec![json!({
        "handler_id": HANDLER_DECLARATION_COMPONENT,
        "schema_version": 1,
        "event": EVENT_EVALUATE,
        "fragment": {
            "kind": "declaration_restriction",
            "value": {
                "applies_when_condition": true,
                "condition": null,
                "count": 0,
                "declarations": ["attack", "block"],
                "includes_planeswalkers": false,
                "matching": empty_filter(),
                "mode": "prohibit",
                "opposing": empty_filter(),
                "option_relation": null,
                "scope": "attached",
                "subject": empty_filter(),
                "template_id": "attached-attack-block-prohibition-v1"
            }
        }
    })];
    match lower_continuous(&aura_ctx, &comp_ab)
        .expect("compulsory rest")
        .expect("some")
    {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert_eq!(
                modifier.declaration_rules,
                vec![
                    DeclarationRestriction::CantAttack,
                    DeclarationRestriction::CantBlock
                ]
            );
        }
        other => panic!("unexpected kind: {other:?}"),
    }

    let mut black_filter = empty_filter();
    black_filter["colors_any"] = json!(["B"]);
    let mut scarab_ab = comp_ab.clone();
    scarab_ab.handlers[0]["fragment"]["value"]["declarations"] = json!(["block"]);
    scarab_ab.handlers[0]["fragment"]["value"]["scope"] = json!("attached_option");
    scarab_ab.handlers[0]["fragment"]["value"]["subject"] = black_filter;
    scarab_ab.handlers[0]["fragment"]["value"]["template_id"] =
        json!("attached-blocker-filter-evasion-v1");
    match lower_continuous(&aura_ctx, &scarab_ab)
        .expect("black scarab")
        .expect("some")
    {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert_eq!(
                modifier.declaration_rules,
                vec![DeclarationRestriction::CantBeBlockedByColor {
                    color: ManaColor::Black
                }]
            );
        }
        other => panic!("unexpected kind: {other:?}"),
    }

    let mut no_flying_opposing = empty_filter();
    no_flying_opposing["keywords_none"] = json!(["Flying"]);
    let mut air_ab = comp_ab.clone();
    air_ab.handlers[0]["fragment"]["value"]["declarations"] = json!(["block"]);
    air_ab.handlers[0]["fragment"]["value"]["opposing"] = no_flying_opposing;
    air_ab.handlers[0]["fragment"]["value"]["template_id"] =
        json!("attached-block-only-filter-v1");
    match lower_continuous(&aura_ctx, &air_ab)
        .expect("air bladder")
        .expect("some")
    {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert_eq!(
                modifier.declaration_rules,
                vec![DeclarationRestriction::BlockOnly {
                    allow: ObjectPredicate {
                        keywords_all: vec![Keyword::Flying],
                        ..bare_creature_predicate()
                    }
                }]
            );
        }
        other => panic!("unexpected kind: {other:?}"),
    }

    let mut hobble_ab = comp_ab.clone();
    hobble_ab.handlers[0]["fragment"]["value"]["declarations"] = json!(["block"]);
    hobble_ab.handlers[0]["fragment"]["value"]["template_id"] =
        json!("attached-public-state-block-if-v1");
    hobble_ab.handlers[0]["fragment"]["value"]["condition"] = json!({
        "kind": "source_matches_query",
        "amount": null,
        "quantity": null,
        "schema_version": 2,
        "predicate": {
            "zones": ["battlefield"],
            "colors_all": ["B"],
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
            "types_any": []
        }
    });
    match lower_continuous(&aura_ctx, &hobble_ab)
        .expect("hobble")
        .expect("some")
    {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert_eq!(
                modifier.declaration_rules,
                vec![DeclarationRestriction::CantBlock]
            );
            assert!(matches!(
                modifier.condition,
                Some(PublicCondition::ObjectMatches {
                    subject: ConditionSubject::Recipient,
                    ..
                })
            ));
        }
        other => panic!("unexpected kind: {other:?}"),
    }

    // 2. Paired attached declaration grant: stat evasion (Wrecking Ball Arm) & reject missing variant (Vow of Duty).
    let mut paired_ab = base_ability(
        EVENT_EVALUATE,
        "battlefield",
        "attached-declaration-v1",
        &[CAP_ATTACHED_FIXED, CAP_DECLARATION_TYPED],
    );
    let mut stat_filter = empty_filter();
    stat_filter["stat"] =
        json!({ "operand": "fixed", "operator": "le", "stat": "power", "value": 2 });
    paired_ab.handlers = vec![
        json!({
            "handler_id": HANDLER_ATTACHED,
            "schema_version": 1,
            "event": EVENT_EVALUATE,
            "condition": { "relation": "source_attached_object", "types_all": ["creature"] },
            "modifier": {
                "add_abilities": [],
                "add_ability_fragments": [],
                "add_rules_text": [],
                "base_power": null,
                "base_toughness": null,
                "color_operations": [],
                "power": 2,
                "quantity": null,
                "quantity_power": 0,
                "quantity_toughness": 0,
                "remove_abilities": [],
                "remove_all_abilities": false,
                "toughness": 0,
                "type_operations": []
            }
        }),
        json!({
            "handler_id": HANDLER_DECLARATION_COMPONENT,
            "schema_version": 1,
            "event": EVENT_EVALUATE,
            "fragment": {
                "kind": "declaration_restriction",
                "value": {
                    "applies_when_condition": true,
                    "condition": null,
                    "count": 0,
                    "declarations": ["block"],
                    "includes_planeswalkers": false,
                    "matching": empty_filter(),
                    "mode": "prohibit",
                    "opposing": empty_filter(),
                    "option_relation": null,
                    "scope": "attached_option",
                    "subject": stat_filter,
                    "template_id": "intrinsic-blocker-stat-evasion-v1"
                }
            }
        }),
    ];
    match lower_continuous(&aura_ctx, &paired_ab)
        .expect("stat evasion")
        .expect("some")
    {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert_eq!(modifier.base.modifier.power, 2);
            assert_eq!(
                modifier.declaration_rules,
                vec![DeclarationRestriction::CantBeBlockedByPowerAtMost { maximum: 2 }]
            );
        }
        other => panic!("unexpected kind: {other:?}"),
    }

    paired_ab.handlers[1]["fragment"]["value"]["template_id"] =
        json!("intrinsic-source-controller-attack-v1");
    paired_ab.handlers[1]["fragment"]["value"]["includes_planeswalkers"] = json!(true);
    paired_ab.handlers[1]["fragment"]["value"]["option_relation"] = json!("source_controller");
    assert!(lower_continuous(&aura_ctx, &paired_ab).is_err());

    // 3. Single-handler V6 bound declaration rules (Yuan Shao / Prowler's Helm).
    let (cr_rec, cr_prog) = test_record_and_program("Legendary Creature — Human Soldier", "");
    let cr_ctx = LoweringContext::new(&cr_rec, &cr_prog, 6);
    let mut bound_ab = base_ability(
        EVENT_EVALUATE,
        "battlefield",
        "bound-declaration-rules-v1",
        &[CAP_BOUND_DECLARATION_RULES, CAP_DECLARATION_TYPED],
    );
    bound_ab.handlers = vec![json!({
        "handler_id": HANDLER_BOUND_DECLARATION_RULES,
        "schema_version": 1,
        "event": EVENT_EVALUATE,
        "fragment": {
            "kind": "bound_static_declaration_rules",
            "value": {
                "schema_version": 1,
                "scope": "fixed_query",
                "controller": "source_controller",
                "exclude_source": false,
                "source_condition": null,
                "query": {
                    "zones": ["battlefield"],
                    "types_all": ["creature"],
                    "include_phased_out": false
                },
                "rules": [{
                    "kind": "declaration_restriction",
                    "value": {
                        "applies_when_condition": true,
                        "condition": null,
                        "count": 1,
                        "declarations": ["block"],
                        "includes_planeswalkers": false,
                        "matching": empty_filter(),
                        "mode": "maximum_option_uses",
                        "opposing": empty_filter(),
                        "option_relation": null,
                        "scope": "source_option",
                        "subject": empty_filter(),
                        "template_id": "intrinsic-maximum-blockers-v1"
                    }
                }]
            }
        }
    })];
    match lower_continuous(&cr_ctx, &bound_ab)
        .expect("yuan shao")
        .expect("some")
    {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert_eq!(
                modifier.declaration_rules,
                vec![DeclarationRestriction::BlockCap { maximum: 1 }]
            );
        }
        other => panic!("unexpected kind: {other:?}"),
    }

    // 4. Granted defender_attack_permission and block_capacity fragments (Ghalta / Brave the Sands).
    let mut grant_ab = base_ability(
        EVENT_EVALUATE,
        "battlefield",
        "fixed-query-grant-v1",
        &[CAP_FIXED_QUERY_GRANT],
    );
    grant_ab.handlers = vec![json!({
        "handler_id": HANDLER_FIXED_QUERY_ABILITY_GRANT,
        "schema_version": 1,
        "event": EVENT_EVALUATE,
        "condition": {
            "target_controller": "source_controller",
            "exclude_source": false,
            "predicate": { "zones": ["battlefield"], "types_all": ["creature"] }
        },
        "modifier": {
            "add_abilities": [],
            "add_ability_fragments": [
                { "kind": "defender_attack_permission", "value": { "schema_version": 1 } },
                { "kind": "block_capacity", "value": { "additional": 1, "schema_version": 1, "unlimited": false } }
            ]
        }
    })];
    match lower_continuous(&cr_ctx, &grant_ab)
        .expect("decl fragments")
        .expect("some")
    {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert_eq!(
                modifier.declaration_rules,
                vec![
                    DeclarationRestriction::CanAttackWithDefender,
                    DeclarationRestriction::AdditionalBlockCapacity { count: 1 }
                ]
            );
        }
        other => panic!("unexpected kind: {other:?}"),
    }

    // 5. Mirror Box shared-creature-name anthem.
    let (art_rec, art_prog) = test_record_and_program("Artifact", "");
    let art_ctx = LoweringContext::new(&art_rec, &art_prog, 6);
    let mut mirror_ab = base_ability(
        EVENT_EVALUATE,
        "battlefield",
        "shared-creature-name-v1",
        &[CAP_SHARED_NAME_ANTHEM],
    );
    mirror_ab.handlers = vec![json!({
        "handler_id": HANDLER_SHARED_CREATURE_NAME_ANTHEM,
        "schema_version": 1,
        "event": EVENT_EVALUATE,
        "condition": {
            "target_controller": "source_controller",
            "exclude_source": false,
            "predicate": {
                "zones": ["battlefield"],
                "types_all": ["creature"],
                "token": false
            }
        },
        "modifier": { "power": 1, "toughness": 1 }
    })];
    match lower_continuous(&art_ctx, &mirror_ab)
        .expect("mirror box")
        .expect("some")
    {
        AbilityKind::QualifiedContinuous { modifier } => {
            let rq = modifier.recipient_quantity.as_ref().expect("recipient_quantity");
            assert_eq!(
                rq.kind,
                RecipientQuantityKind::OtherSameNameCreatures {
                    controller: ControllerRelation::ContextController
                }
            );
            assert_eq!((rq.power_per, rq.toughness_per), (1, 1));
        }
        other => panic!("unexpected kind: {other:?}"),
    }
}

#[test]
fn lowers_bound_declaration_requirements_and_wave7b_filters() {
    let (rec, prog) = test_record_and_program("Enchantment", "");
    let ctx = LoweringContext::new(&rec, &prog, 6);
    let empty_filter = json!({
        "additional_stats": [],
        "colors_any": [],
        "colors_none": [],
        "enchanted": null,
        "goaded": null,
        "has_any_counter": null,
        "keywords_any": [],
        "keywords_none": [],
        "stat": null,
        "subtypes_any": [],
        "subtypes_none": [],
        "supertypes_any": [],
        "supertypes_none": [],
        "tapped": null,
        "token": null,
        "types_any": [],
        "types_none": []
    });
    let base_query = json!({
        "zones": ["battlefield"],
        "types_all": ["creature"],
        "types_any": [],
        "excluded_types": [],
        "subtypes_all": [],
        "supertypes_all": [],
        "colors_all": [],
        "colors_any": [],
        "keywords_all": [],
        "controller": null,
        "owner": null,
        "exclude_ref": null,
        "known_to_actor": null,
        "tapped": null,
        "token": null,
        "include_phased_out": false
    });
    let make_ab = |controller: &str, query: Value, rule: Value| {
        let mut ab = base_ability(
            EVENT_EVALUATE,
            "battlefield",
            "static-bound-declaration-rules-v1",
            &[CAP_BOUND_DECLARATION_RULES, CAP_DECLARATION_TYPED],
        );
        ab.handlers = vec![json!({
            "handler_id": HANDLER_BOUND_DECLARATION_RULES,
            "schema_version": 1,
            "event": EVENT_EVALUATE,
            "fragment": {
                "kind": "bound_static_declaration_rules",
                "value": {
                    "schema_version": 1,
                    "scope": "fixed_query",
                    "controller": controller,
                    "exclude_source": false,
                    "source_condition": null,
                    "query": query,
                    "rules": [rule]
                }
            }
        })];
        ab
    };

    // 1. Grand Melee: block_each_combat.
    let block_each = make_ab(
        "any",
        base_query.clone(),
        json!({
            "kind": "declaration_requirement",
            "value": {
                "declaration": "block",
                "kind": "block_each_combat",
                "template_id": "intrinsic-block-each-combat-if-able-v1"
            }
        }),
    );
    match lower_continuous(&ctx, &block_each)
        .expect("block_each_combat")
        .expect("some")
    {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert_eq!(
                modifier.declaration_rules,
                vec![DeclarationRestriction::BlockEachCombatIfAble]
            );
        }
        other => panic!("unexpected kind: {other:?}"),
    }

    // 2. Kargan Intimidator: Cowards can't block Warriors.
    let mut coward_query = base_query.clone();
    coward_query["types_all"] = json!([]);
    coward_query["subtypes_all"] = json!(["coward"]);
    let mut opp_warrior = empty_filter.clone();
    opp_warrior["subtypes_any"] = json!(["Warrior"]);
    let cant_block_warriors = make_ab(
        "any",
        coward_query,
        json!({
            "kind": "declaration_restriction",
            "value": {
                "applies_when_condition": true,
                "condition": null,
                "count": 0,
                "declarations": ["block"],
                "includes_planeswalkers": false,
                "matching": empty_filter.clone(),
                "mode": "prohibit",
                "opposing": opp_warrior,
                "option_relation": null,
                "scope": "self",
                "subject": empty_filter.clone(),
                "template_id": "intrinsic-block-filter-prohibition-v1"
            }
        }),
    );
    match lower_continuous(&ctx, &cant_block_warriors)
        .expect("cant block warriors")
        .expect("some")
    {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert_eq!(
                modifier.declaration_rules,
                vec![DeclarationRestriction::BlockOnly {
                    allow: ObjectPredicate {
                        subtypes_none: vec!["warrior".into()],
                        ..bare_creature_predicate()
                    }
                }]
            );
        }
        other => panic!("unexpected kind: {other:?}"),
    }

    // 3. Midnight Pathlighter: can't be blocked except by legendary creatures.
    let mut non_leg = empty_filter.clone();
    non_leg["supertypes_none"] = json!(["Legendary"]);
    let pathlighter = make_ab(
        "source_controller",
        base_query.clone(),
        json!({
            "kind": "declaration_restriction",
            "value": {
                "applies_when_condition": true,
                "condition": null,
                "count": 0,
                "declarations": ["block"],
                "includes_planeswalkers": false,
                "matching": empty_filter.clone(),
                "mode": "prohibit",
                "opposing": empty_filter.clone(),
                "option_relation": null,
                "scope": "source_option",
                "subject": non_leg,
                "template_id": "intrinsic-allowed-blocker-filter-v1"
            }
        }),
    );
    match lower_continuous(&ctx, &pathlighter)
        .expect("pathlighter")
        .expect("some")
    {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert_eq!(
                modifier.declaration_rules,
                vec![DeclarationRestriction::CantBeBlockedBy {
                    predicate: ObjectPredicate {
                        supertypes_none: vec!["legendary".into()],
                        ..bare_creature_predicate()
                    }
                }]
            );
        }
        other => panic!("unexpected kind: {other:?}"),
    }

    // 4. Magistrate's Veto: any_of creature branches hoist CardType::Creature.
    let veto_query = json!({
        "any_of": [
            {
                "zones": ["battlefield"],
                "types_all": ["creature"],
                "types_any": [],
                "excluded_types": [],
                "subtypes_all": [],
                "supertypes_all": [],
                "colors_all": ["W"],
                "colors_any": [],
                "keywords_all": [],
                "controller": null,
                "owner": null,
                "exclude_ref": null,
                "known_to_actor": null,
                "tapped": null,
                "token": null,
                "include_phased_out": false
            },
            {
                "zones": ["battlefield"],
                "types_all": ["creature"],
                "types_any": [],
                "excluded_types": [],
                "subtypes_all": [],
                "supertypes_all": [],
                "colors_all": ["U"],
                "colors_any": [],
                "keywords_all": [],
                "controller": null,
                "owner": null,
                "exclude_ref": null,
                "known_to_actor": null,
                "tapped": null,
                "token": null,
                "include_phased_out": false
            }
        ]
    });
    let veto = make_ab(
        "any",
        veto_query,
        json!({
            "kind": "declaration_restriction",
            "value": {
                "applies_when_condition": true,
                "condition": null,
                "count": 0,
                "declarations": ["block"],
                "includes_planeswalkers": false,
                "matching": empty_filter.clone(),
                "mode": "prohibit",
                "opposing": empty_filter.clone(),
                "option_relation": null,
                "scope": "self",
                "subject": empty_filter,
                "template_id": "intrinsic-block-prohibition-v1"
            }
        }),
    );
    match lower_continuous(&ctx, &veto).expect("veto").expect("some") {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert_eq!(
                modifier.base.recipients.predicate().types_all,
                vec![CardType::Creature]
            );
            assert_eq!(
                modifier.declaration_rules,
                vec![DeclarationRestriction::CantBlock]
            );
        }
        other => panic!("unexpected kind: {other:?}"),
    }
}

#[test]
fn lowers_declaration_requirement_components_and_fails_closed_on_licid() {
    let req_handler = |scope: &str, condition: Value| {
        json!({
            "handler_id": HANDLER_DECLARATION_REQ_COMPONENT,
            "schema_version": 1,
            "event": EVENT_EVALUATE,
            "fragment": {
                "kind": "declaration_requirement",
                "value": {
                    "condition": condition,
                    "declaration": "block",
                    "kind": "all_able_blockers",
                    "schema_version": 2,
                    "scope": scope,
                    "template_id": "intrinsic-all-able-blockers-v1"
                }
            }
        })
    };
    let empty_pred = |types_all: Value, colors_all: Value, zones: Value, token: Value| {
        json!({
            "colors_all": colors_all,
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
            "token": token,
            "types_all": types_all,
            "types_any": [],
            "zones": zones
        })
    };

    // 1. Nemesis Mask (Equipment, attached, unconditional).
    let (eq_rec, eq_prog) = test_record_and_program("Artifact — Equipment", "Equip {3}");
    let eq_ctx = LoweringContext::new(&eq_rec, &eq_prog, 6);
    let mut mask_ab = base_ability(
        EVENT_EVALUATE,
        "battlefield",
        "static-bound-all-blocker-requirement-v2",
        &[CAP_DECLARATION_TYPED, CAP_DECLARATION_ALL_BLOCKERS],
    );
    mask_ab.handlers = vec![req_handler("attached", Value::Null)];
    match lower_continuous(&eq_ctx, &mask_ab)
        .expect("nemesis mask")
        .expect("some")
    {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert!(matches!(
                modifier.base.recipients,
                RecipientBinding::AttachedObject { .. }
            ));
            assert!(modifier.condition.is_none());
            assert_eq!(
                modifier.declaration_rules,
                vec![DeclarationRestriction::MustBeBlockedByAllIfAble]
            );
        }
        other => panic!("unexpected kind: {other:?}"),
    }

    // 2. Tempting Licid (non-attachment creature) must fail closed on attached scope.
    let (lic_rec, lic_prog) = test_record_and_program("Creature — Licid", "");
    let lic_ctx = LoweringContext::new(&lic_rec, &lic_prog, 6);
    assert!(lower_continuous(&lic_ctx, &mask_ab).is_err());

    // 3. Stone-Tongue Basilisk (self + graveyard threshold >= 7).
    let gy_threshold = json!({
        "amount": 7,
        "counter_name": null,
        "kind": "query_count_at_least",
        "predicate": null,
        "quantity": {
            "counter_name": null,
            "exclude_attached_object": false,
            "exclude_source": false,
            "mana_colors": [],
            "multiplier": 1,
            "offset": 0,
            "query": empty_pred(json!([]), json!([]), json!(["graveyard"]), json!(false)),
            "reduction": "object_count",
            "schema_version": 2,
            "scope": "controller_zone"
        },
        "schema_version": 2
    });
    let (bas_rec, bas_prog) = test_record_and_program("Creature — Basilisk", "");
    let bas_ctx = LoweringContext::new(&bas_rec, &bas_prog, 6);
    let mut bas_ab = base_ability(
        EVENT_EVALUATE,
        "battlefield",
        "static-bound-all-blocker-requirement-v2",
        &[
            CAP_DECLARATION_TYPED,
            CAP_DECLARATION_ALL_BLOCKERS,
            CAP_CONDITIONAL,
        ],
    );
    bas_ab.handlers = vec![req_handler("self", gy_threshold)];
    match lower_continuous(&bas_ctx, &bas_ab)
        .expect("basilisk")
        .expect("some")
    {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert!(matches!(
                modifier.base.recipients,
                RecipientBinding::SourceObject { .. }
            ));
            assert!(matches!(
                modifier.condition,
                Some(PublicCondition::QuantityAtLeast { minimum: 7, .. })
            ));
            assert_eq!(
                modifier.declaration_rules,
                vec![DeclarationRestriction::MustBeBlockedByAllIfAble]
            );
        }
        other => panic!("unexpected kind: {other:?}"),
    }

    // 4. Gift of the Deity (2-handler group: conditional +1/+1 + conditional MustBeBlockedByAllIfAble).
    let (aura_rec, aura_prog) =
        test_record_and_program("Enchantment — Aura", "Enchant creature");
    let aura_ctx = LoweringContext::new(&aura_rec, &aura_prog, 6);
    let green_cond = json!({
        "amount": null,
        "counter_name": null,
        "kind": "attached_matches_query",
        "predicate": empty_pred(json!(["creature"]), json!(["G"]), json!(["battlefield"]), Value::Null),
        "quantity": null,
        "schema_version": 2
    });
    let mut gift_ab = base_ability(
        EVENT_EVALUATE,
        "battlefield",
        "static-characteristics-bound-all-blocker-requirement-v2",
        &[
            CAP_DECLARATION_TYPED,
            CAP_DECLARATION_ALL_BLOCKERS,
            CAP_ATTACHED_FIXED,
            CAP_CONDITIONAL,
        ],
    );
    gift_ab.handlers = vec![
        json!({
            "handler_id": HANDLER_CONDITIONAL,
            "schema_version": 1,
            "event": EVENT_EVALUATE,
            "source_condition": green_cond.clone(),
            "target": {
                "exclude_source": false,
                "kind": "attached",
                "predicate": null,
                "target_controller": null,
                "types_all": ["creature"]
            },
            "modifier": {
                "add_abilities": [],
                "power": 1,
                "toughness": 1
            }
        }),
        req_handler("attached", green_cond),
    ];
    match lower_continuous(&aura_ctx, &gift_ab)
        .expect("gift of the deity")
        .expect("some")
    {
        AbilityKind::QualifiedContinuousGroup { modifiers } => {
            assert_eq!(modifiers.len(), 2);
            assert_eq!(modifiers[0].base.modifier.power, 1);
            assert_eq!(modifiers[0].base.modifier.toughness, 1);
            assert_eq!(
                modifiers[1].declaration_rules,
                vec![DeclarationRestriction::MustBeBlockedByAllIfAble]
            );
        }
        other => panic!("unexpected kind: {other:?}"),
    }

    // 5. Noble Quarry (Bestow creature, self_or_attached -> 2-member group).
    let (nq_rec, mut nq_prog) =
        test_record_and_program("Enchantment Creature — Unicorn", "Bestow {5}{G}");
    let mut bestow_ab = base_ability(
        "cast.cost",
        "all",
        "fixed-mana-bestow-alternate-cost-v1",
        &["casting.bestow.fixed_mana"],
    );
    bestow_ab.handlers = vec![json!({
        "handler_id": "casting.bestow.fixed-mana.v1",
        "schema_version": 1,
        "event": "cast.cost",
        "bestow": {
            "schema_version": 1,
            "ability_id": "ab1",
            "cost_text": "{5}{G}",
            "mana_cost": { "GENERIC": 5, "G": 1, "W": 0, "U": 0, "B": 0, "R": 0, "C": 0 }
        }
    })];
    nq_prog.abilities.push(bestow_ab);
    let nq_ctx = LoweringContext::new(&nq_rec, &nq_prog, 6);
    let mut nq_ab = base_ability(
        EVENT_EVALUATE,
        "battlefield",
        "static-bound-all-blocker-requirement-v2",
        &[CAP_DECLARATION_TYPED, CAP_DECLARATION_ALL_BLOCKERS],
    );
    nq_ab.handlers = vec![req_handler("self_or_attached", Value::Null)];
    match lower_continuous(&nq_ctx, &nq_ab)
        .expect("noble quarry")
        .expect("some")
    {
        AbilityKind::QualifiedContinuousGroup { modifiers } => {
            assert_eq!(modifiers.len(), 2);
            assert!(matches!(
                modifiers[0].base.recipients,
                RecipientBinding::SourceObject { .. }
            ));
            assert!(matches!(
                modifiers[1].base.recipients,
                RecipientBinding::AttachedObject { .. }
            ));
            assert_eq!(
                modifiers[0].declaration_rules,
                vec![DeclarationRestriction::MustBeBlockedByAllIfAble]
            );
            assert_eq!(
                modifiers[1].declaration_rules,
                vec![DeclarationRestriction::MustBeBlockedByAllIfAble]
            );
        }
        other => panic!("unexpected kind: {other:?}"),
    }
}

#[test]
fn lowers_composite_grant_equipment_and_fails_closed_on_loyalty_and_land_loss() {
    let base_modifier = |fragments: Value, remove_all: bool, type_ops: Value| {
        json!({
            "add_abilities": [],
            "add_ability_fragments": fragments,
            "add_rules_text": [],
            "base_power": null,
            "base_toughness": null,
            "color_operations": [],
            "power": 0,
            "quantity": null,
            "quantity_power": 0,
            "quantity_toughness": 0,
            "remove_abilities": [],
            "remove_all_abilities": remove_all,
            "toughness": 0,
            "type_operations": type_ops
        })
    };
    let pred = |types_all: Value| {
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
            "types_all": types_all,
            "types_any": [],
            "zones": ["battlefield"]
        })
    };
    let make_ab = |target: Value, modifier: Value| {
        let mut ab = base_ability(
            EVENT_EVALUATE,
            "battlefield",
            "composite-grant-v1",
            &[CAP_FIXED_QUERY_GRANT, CAP_COMPOSITE_GRANT],
        );
        ab.handlers = vec![json!({
            "handler_id": HANDLER_COMPOSITE_GRANT,
            "schema_version": 1,
            "event": EVENT_EVALUATE,
            "target": target,
            "modifier": modifier
        })];
        ab
    };

    // 1. Diviner's Wand (Equipment granting triggered + activated ability).
    let (eq_rec, eq_prog) = test_record_and_program("Kindred Artifact — Wizard Equipment", "");
    let eq_ctx = LoweringContext::new(&eq_rec, &eq_prog, 6);
    let wand_ab = make_ab(
        json!({
            "controller": null,
            "exclude_source": false,
            "kind": "attached",
            "predicate": pred(json!(["creature"]))
        }),
        base_modifier(
            json!([
                {
                    "kind": "granted_triggered",
                    "value": {
                        "ability_id": "trigger:front:n1:granted:quote:1",
                        "event": "card.drawn",
                        "label": "Whenever you draw a card, this creature gets +1/+1 and gains flying until end of turn.",
                        "schema_version": 1,
                        "semantic_key": "test:trigger:front:n1:granted:quote:1"
                    }
                },
                {
                    "kind": "granted_activated",
                    "value": {
                        "ability_id": "ability:granted:front:n1:quote:2",
                        "cost_text": "{4}",
                        "effect_text": "Draw a card.",
                        "fixed_mana_outputs": [],
                        "mana": { "GENERIC": 4 },
                        "mana_ability": false,
                        "schema_version": 1,
                        "semantic_key": "test:ability:granted:front:n1:quote:2",
                        "sorcery_speed": false,
                        "tap_source": false
                    }
                }
            ]),
            false,
            json!([]),
        ),
    );
    match lower_continuous(&eq_ctx, &wand_ab)
        .expect("diviner's wand")
        .expect("some")
    {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert!(matches!(
                modifier.base.recipients,
                RecipientBinding::AttachedObject { .. }
            ));
            assert_eq!(modifier.granted_abilities.len(), 2);
            assert!(matches!(
                &modifier.granted_abilities[0],
                GrantedAbility::Triggered { event, .. } if event == "card.drawn"
            ));
            assert!(matches!(
                &modifier.granted_abilities[1],
                GrantedAbility::TapActivated { label } if label == "{4}: Draw a card."
            ));
        }
        other => panic!("unexpected kind: {other:?}"),
    }

    // 2. Way of the Pyromancer (planeswalker loyalty_delta) fails closed.
    let (pw_rec, pw_prog) = test_record_and_program("Legendary Enchantment", "");
    let pw_ctx = LoweringContext::new(&pw_rec, &pw_prog, 6);
    let way_ab = make_ab(
        json!({
            "controller": "source_controller",
            "exclude_source": false,
            "kind": "fixed_query",
            "predicate": pred(json!(["planeswalker"]))
        }),
        base_modifier(
            json!([{
                "kind": "granted_activated",
                "value": {
                    "ability_id": "ability:granted:front:n2:quote:1",
                    "cost_text": "+1",
                    "effect_text": "Add {R}.",
                    "fixed_mana_outputs": [],
                    "loyalty_delta": 1,
                    "mana": {},
                    "mana_ability": false,
                    "schema_version": 11,
                    "semantic_key": "test:ability:granted:front:n2:quote:1",
                    "sorcery_speed": false,
                    "tap_source": false
                }
            }]),
            false,
            json!([]),
        ),
    );
    assert!(lower_continuous(&pw_ctx, &way_ab).is_err());

    // 3. Toxicrene (global remove_all_abilities + mana tap on lands) lowers on v6 and fails closed on v5.
    let (tx_rec, tx_prog) = test_record_and_program("Creature — Tyranid", "");
    let tx_ctx = LoweringContext::new(&tx_rec, &tx_prog, 6);
    let tx_ab = make_ab(
        json!({
            "controller": "any",
            "exclude_source": false,
            "kind": "fixed_query",
            "predicate": pred(json!(["land"]))
        }),
        base_modifier(
            json!([{
                "kind": "granted_activated",
                "value": {
                    "ability_id": "ability:granted:front:n2:quote:1",
                    "cost_text": "{T}",
                    "effect_text": "Add one mana of any color.",
                    "fixed_mana_outputs": [{"W": 1}, {"U": 1}, {"B": 1}, {"R": 1}, {"G": 1}],
                    "mana": {},
                    "mana_ability": true,
                    "schema_version": 1,
                    "semantic_key": "test:ability:granted:front:n2:quote:1",
                    "sorcery_speed": false,
                    "tap_source": true
                }
            }]),
            true,
            json!([]),
        ),
    );
    match lower_continuous(&tx_ctx, &tx_ab)
        .expect("toxicrene v6")
        .expect("some")
    {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert!(matches!(
                modifier.base.recipients,
                RecipientBinding::Battlefield { .. }
            ));
            assert_eq!(
                modifier.form_changes,
                vec![AttachedFormChange::RemoveAllAbilities]
            );
            assert_eq!(
                modifier.granted_abilities,
                vec![GrantedAbility::ActivatedManaTap {
                    colors: vec![
                        ManaColor::White,
                        ManaColor::Blue,
                        ManaColor::Black,
                        ManaColor::Red,
                        ManaColor::Green,
                    ],
                }]
            );
        }
        other => panic!("unexpected kind: {other:?}"),
    }
    let tx_ctx_v5 = LoweringContext::new(&tx_rec, &tx_prog, 5);
    assert!(lower_continuous(&tx_ctx_v5, &tx_ab).is_err());

    // 4. Lithoform Blight (attached land + subtype removal) fails closed.
    let (lb_rec, lb_prog) = test_record_and_program("Enchantment — Aura", "Enchant land");
    let lb_ctx = LoweringContext::new(&lb_rec, &lb_prog, 6);
    let lb_ab = make_ab(
        json!({
            "controller": null,
            "exclude_source": false,
            "kind": "attached",
            "predicate": pred(json!(["land"]))
        }),
        base_modifier(
            json!([]),
            true,
            json!([{
                "field": "subtypes",
                "op": "remove_types",
                "values": ["Forest", "Island"]
            }]),
        ),
    );
    assert!(lower_continuous(&lb_ctx, &lb_ab).is_err());
}

#[test]
fn fixed_hand_size_is_not_an_adjustment_or_linked_opponent_setting() {
    let (record, program) = test_record_and_program("Enchantment", "");
    let ctx = LoweringContext::new(&record, &program, 6);
    let mut ab = base_ability(EVENT_EVALUATE, "battlefield", "fixed-maximum-hand-size-setting-v1",
        &[CAP_FIXED_HAND_SIZE_ADJUSTMENT]);
    ab.coverage.push("runtime_static_handler".into());
    ab.handlers.push(json!({
        "handler_id":"rule.cleanup.fixed-hand-size-setting.v1",
        "schema_version":1,"event":"characteristics.evaluate",
        "spec":{"amount":2,"schema_version":1}
    }));
    assert_eq!(lower_continuous(&ctx, &ab).unwrap(), Some(AbilityKind::FixedHandSize { maximum: 2 }));
    assert!(lower_continuous(&LoweringContext::new(&record, &program, 5), &ab).is_err());
    ab.handlers[0]["spec"]["player_scope"] = json!("linked_opponent");
    assert!(lower_continuous(&ctx, &ab).is_err());
}

#[test]
fn closed_payment_riot_flash_and_linked_hand_size_reject_extra_fields() {
    let (record, program) = test_record_and_program("Creature — Pilot", "");
    let ctx = LoweringContext::new(&record, &program, 6);
    for (id, cap, mut handler) in [
        ("ability.static.crew-power-bonus.v1", "activation.crew.fixed_power_bonus",
            json!({"fragment":{"kind":"crew_power_bonus","value":{"amount":2,"schema_version":1}}})),
        ("ability.static.crew-toughness-contribution.v1", "activation.crew.toughness_contribution",
            json!({"fragment":{"kind":"crew_toughness_contribution","value":{"saddle_mounts":false,"schema_version":1}}})),
        ("continuous.keyword.nontoken-riot-grant.v1","continuous.ability.nontoken_riot_grant",json!({})),
        ("continuous.keyword.other-spider-riot-grant.v1","continuous.ability.other_spider_riot_grant",json!({})),
        ("continuous.ability.owned-off-battlefield-flash.v1","continuous.ability.owned_off_battlefield_flash",json!({})),
    ] {
        handler["event"] = json!(EVENT_EVALUATE);
        handler["schema_version"] = json!(1);
        handler["handler_id"] = json!(id);
        let mut ab = base_ability(EVENT_EVALUATE, "battlefield", "static",
            &[cap,"counter.producer.riot","counter.placement.prohibition.static","zone.entry.public_designation"]);
        ab.handlers = vec![handler];
        assert!(lower_continuous(&ctx,&ab).unwrap().is_some());
        assert!(lower_continuous(&LoweringContext::new(&record,&program,5),&ab).is_err());
        let mut missing = ab.clone();
        missing.capability_dependencies.clear();
        assert!(lower_continuous(&ctx,&missing).is_err());
        ab.handlers[0]["other"] = json!(true);
        assert!(lower_continuous(&ctx,&ab).is_err());
    }

    // Cursed Rack's captured entry selection and maximum hand size.
    let (record, mut program) = test_record_and_program("Artifact", "");
    let entry = AbilityIR {
        ability_id: "static:front:n1".into(),
        face_id: Some("front".into()),
        event: "zone.change".into(),
        active_zone: "all".into(),
        trust_level: "trusted".into(),
        coverage: ["generated_oracle_ir", "runtime_static_handler", "current_ability_fragment_required"].map(str::to_owned).to_vec(),
        capability_dependencies: ["zone.entry.public_designation"].map(str::to_owned).to_vec(),
        handlers: vec![json!({"event": "zone.change", "handler_id": "replacement.zone.linked-entry-opponent.v1", "schema_version": 1})],
        ..AbilityIR::default()
    };
    let ability = AbilityIR {
        ability_id: "static:front:n2".into(),
        face_id: Some("front".into()),
        event: "characteristics.evaluate".into(),
        active_zone: "battlefield".into(),
        trust_level: "trusted".into(),
        coverage: ["generated_oracle_ir", "runtime_static_handler"].map(str::to_owned).to_vec(),
        capability_dependencies: ["hand.cleanup.fixed_adjustment", "zone.entry.public_designation"].map(str::to_owned).to_vec(),
        handlers: vec![json!({"event": "characteristics.evaluate", "handler_id": "rule.cleanup.fixed-hand-size-setting.v1", "schema_version": 1, "spec": {"amount": 4, "player_scope": "linked_opponent", "schema_version": 2}})],
        ..AbilityIR::default()
    };
    let lower = |program: &CardProgram, ability: &AbilityIR, version| {
        lower_continuous(&LoweringContext::new(&record, program, version), ability)
    };
    assert!(lower(&program, &ability, 6).is_err());
    program.abilities.push(entry.clone());
    assert_eq!(lower(&program, &ability, 6).unwrap(),
        Some(AbilityKind::LinkedOpponentHandSize { amount: 4 }));
    assert!(lower(&program, &ability, 5).is_err());
    let mut missing = ability.clone();
    missing.capability_dependencies.clear();
    assert!(lower(&program, &missing, 6).is_err());
    let mut extra = ability.clone();
    extra.handlers[0]["other"] = json!(true);
    assert!(lower(&program, &extra, 6).is_err());
    let mut wrong_scope = ability.clone();
    wrong_scope.handlers[0]["spec"]["player_scope"] = json!("opponents");
    assert!(lower(&program, &wrong_scope, 6).is_err());
    program.abilities[0].handlers[0]["schema_version"] = json!(3);
    assert!(lower(&program, &ability, 6).is_err());
    program.abilities[0] = entry.clone();
    program.abilities.push(entry);
    assert!(lower(&program, &ability, 6).is_err());
}

#[test]
fn conditional_roles_preserve_land_filter_and_source_exclusion() {
    let (record, program) = test_record_and_program("Creature — Elf", "");
    let ctx = LoweringContext::new(&record, &program, 6);
    for (role, exclude, types) in [
        ("controlled_creatures",false,json!(["creature"])),
        ("other_land_creatures",true,json!(["creature","land"])),
    ] {
        let mut ab = base_ability(EVENT_EVALUATE, "battlefield", "conditional-recipients",
            &[CAP_CONDITIONAL,CAP_FIXED_ANTHEM,CAP_KEYWORD_GRANT,"continuous.characteristics.conditional_recipients"]);
        let guard = json!({"schema_version":4,"fact":"controller_controls_own_commander",
            "kind":"public_fact_at_least","amount":1,"counter_name":null,"fact_parameter":null,
            "quantity":null,"predicate":null});
        ab.handlers = vec![
            json!({"handler_id":HANDLER_CONDITIONAL,"schema_version":1,"event":EVENT_EVALUATE,
                "recipient":{"role":"source","schema_version":1},"source_condition":guard,
                "target":{"kind":"source","types_all":[],"target_controller":null,"exclude_source":false,"predicate":null},
                "modifier":{"power":2,"toughness":2,"add_abilities":[]}}),
            json!({"handler_id":HANDLER_CONDITIONAL,"schema_version":1,"event":EVENT_EVALUATE,
                "recipient":{"role":role,"schema_version":1},"source_condition":guard,
                "target":{"kind":"fixed_query","types_all":[],"target_controller":"source_controller",
                    "exclude_source":exclude,"predicate":{"types_all":types,"zones":["battlefield"]}},
                "modifier":{"power":0,"toughness":0,"add_abilities":["Vigilance"]}})
        ];
        let Some(AbilityKind::QualifiedContinuousGroup { modifiers }) = lower_continuous(&ctx,&ab).unwrap()
        else { panic!("expected paired recipients") };
        assert_eq!(modifiers.len(), 2);
        assert_eq!(modifiers[1].base.recipients.predicate().exclude_source, exclude);
        ab.handlers[1]["target"]["exclude_source"] = json!(!exclude);
        assert!(lower_continuous(&ctx,&ab).is_err());
    }
}

#[test]
fn lowers_fixed_hand_size_adjustment_and_rejects_invalid() {
    let make_ab = |handler: Value| {
        let mut ab = base_ability(
            EVENT_EVALUATE,
            "battlefield",
            "fixed-hand-size-adjustment-v1",
            &[CAP_FIXED_HAND_SIZE_ADJUSTMENT],
        );
        ab.handlers = vec![handler];
        ab
    };

    // Trusted Advisor: +2 controller
    let (ta_rec, ta_prog) = test_record_and_program(
        "Creature — Human Advisor",
        "Your maximum hand size is increased by two.",
    );
    let ta_ctx = LoweringContext::new(&ta_rec, &ta_prog, 6);
    let ta_ab = make_ab(json!({
        "event": EVENT_EVALUATE,
        "handler_id": HANDLER_FIXED_HAND_SIZE_ADJUSTMENT,
        "schema_version": 1,
        "spec": { "amount": 2, "player_scope": "controller", "schema_version": 1 }
    }));
    assert_eq!(
        lower_continuous(&ta_ctx, &ta_ab)
            .expect("trusted advisor ok")
            .expect("some"),
        AbilityKind::HandSizeAdjustment {
            delta: 2,
            player_scope: HandSizeScope::Controller,
        }
    );

    // Jin-Gitaxias, Core Augur: -7 opponents
    let (jg_rec, jg_prog) = test_record_and_program(
        "Legendary Creature — Phyrexian Praetor",
        "Each opponent's maximum hand size is reduced by seven.",
    );
    let jg_ctx = LoweringContext::new(&jg_rec, &jg_prog, 6);
    let jg_ab = make_ab(json!({
        "event": EVENT_EVALUATE,
        "handler_id": HANDLER_FIXED_HAND_SIZE_ADJUSTMENT,
        "schema_version": 1,
        "spec": { "amount": -7, "player_scope": "opponents", "schema_version": 1 }
    }));
    assert_eq!(
        lower_continuous(&jg_ctx, &jg_ab)
            .expect("jin-gitaxias ok")
            .expect("some"),
        AbilityKind::HandSizeAdjustment {
            delta: -7,
            player_scope: HandSizeScope::Opponents,
        }
    );

    // Reject amount: 0
    let zero_ab = make_ab(json!({
        "event": EVENT_EVALUATE,
        "handler_id": HANDLER_FIXED_HAND_SIZE_ADJUSTMENT,
        "schema_version": 1,
        "spec": { "amount": 0, "player_scope": "controller", "schema_version": 1 }
    }));
    assert!(lower_continuous(&ta_ctx, &zero_ab).is_err());

    // Reject bad player_scope
    let bad_scope_ab = make_ab(json!({
        "event": EVENT_EVALUATE,
        "handler_id": HANDLER_FIXED_HAND_SIZE_ADJUSTMENT,
        "schema_version": 1,
        "spec": { "amount": -1, "player_scope": "all", "schema_version": 1 }
    }));
    assert!(lower_continuous(&ta_ctx, &bad_scope_ab).is_err());

    // Reject extra key in handler envelope
    let extra_env_ab = make_ab(json!({
        "event": EVENT_EVALUATE,
        "handler_id": HANDLER_FIXED_HAND_SIZE_ADJUSTMENT,
        "schema_version": 1,
        "extra": true,
        "spec": { "amount": 1, "player_scope": "controller", "schema_version": 1 }
    }));
    assert!(lower_continuous(&ta_ctx, &extra_env_ab).is_err());

    // Reject extra key in spec
    let extra_spec_ab = make_ab(json!({
        "event": EVENT_EVALUATE,
        "handler_id": HANDLER_FIXED_HAND_SIZE_ADJUSTMENT,
        "schema_version": 1,
        "spec": {
            "amount": 1,
            "player_scope": "controller",
            "schema_version": 1,
            "extra": "nope"
        }
    }));
    assert!(lower_continuous(&ta_ctx, &extra_spec_ab).is_err());

    // Reject non-integer amount
    let float_ab = make_ab(json!({
        "event": EVENT_EVALUATE,
        "handler_id": HANDLER_FIXED_HAND_SIZE_ADJUSTMENT,
        "schema_version": 1,
        "spec": { "amount": 1.5, "player_scope": "controller", "schema_version": 1 }
    }));
    assert!(lower_continuous(&ta_ctx, &float_ab).is_err());

    // Reject bad spec.schema_version
    let bad_ver_ab = make_ab(json!({
        "event": EVENT_EVALUATE,
        "handler_id": HANDLER_FIXED_HAND_SIZE_ADJUSTMENT,
        "schema_version": 1,
        "spec": { "amount": 1, "player_scope": "controller", "schema_version": 2 }
    }));
    assert!(lower_continuous(&ta_ctx, &bad_ver_ab).is_err());
}

#[test]
fn lowers_block_capacity_static_and_rejects_v2_or_non_creature() {
    let (spider_rec, spider_prog) = test_record_and_program(
        "Creature — Spider",
        "This creature can block an additional seven creatures each combat.",
    );
    let spider_ctx = LoweringContext::new(&spider_rec, &spider_prog, 6);
    let spider_v5_ctx = LoweringContext::new(&spider_rec, &spider_prog, 5);
    let make_ab = |fragment: Value| {
        let mut ab = base_ability(
            EVENT_EVALUATE,
            "battlefield",
            "block-capacity-v1",
            &[CAP_BLOCK_CAPACITY],
        );
        ab.handlers = vec![json!({
            "event": EVENT_EVALUATE,
            "handler_id": HANDLER_BLOCK_CAPACITY_STATIC,
            "schema_version": 1,
            "fragment": fragment
        })];
        ab
    };

    // Watcher in the Web: additional 7
    let watcher = make_ab(json!({
        "kind": "block_capacity",
        "value": { "additional": 7, "schema_version": 1, "unlimited": false }
    }));
    match lower_continuous(&spider_ctx, &watcher).expect("watcher lowers") {
        Some(AbilityKind::QualifiedContinuous { modifier }) => {
            assert_eq!(
                modifier.declaration_rules,
                vec![DeclarationRestriction::AdditionalBlockCapacity { count: 7 }]
            );
            assert!(matches!(
                modifier.base.recipients,
                RecipientBinding::SourceObject { .. }
            ));
            assert!(modifier.condition.is_none());
        }
        other => panic!("unexpected watcher lowering: {other:?}"),
    }

    // Palace Guard / Thoughtweft Trio: unlimited
    let unlimited = make_ab(json!({
        "kind": "block_capacity",
        "value": { "additional": 0, "schema_version": 1, "unlimited": true }
    }));
    match lower_continuous(&spider_ctx, &unlimited).expect("unlimited lowers") {
        Some(AbilityKind::QualifiedContinuous { modifier }) => {
            assert_eq!(
                modifier.declaration_rules,
                vec![DeclarationRestriction::UnlimitedBlockCapacity]
            );
        }
        other => panic!("unexpected unlimited lowering: {other:?}"),
    }

    // Kemba's Legion v2 (additional_per_equipment) stays fail-closed
    let kemba_v2 = make_ab(json!({
        "kind": "block_capacity",
        "value": { "additional_per_equipment": 1, "schema_version": 2 }
    }));
    assert!(lower_continuous(&spider_ctx, &kemba_v2).is_err());

    // Non-creature source stays fail-closed
    let (ench_rec, ench_prog) = test_record_and_program(
        "Enchantment",
        "Creatures you control can block an additional creature each combat.",
    );
    let ench_ctx = LoweringContext::new(&ench_rec, &ench_prog, 6);
    assert!(lower_continuous(&ench_ctx, &watcher).is_err());

    // Schema v5 stays fail-closed
    assert!(lower_continuous(&spider_v5_ctx, &watcher).is_err());
}

#[test]
fn lowers_block_capacity_and_defender_permission_public_state_v6() {
    // Foriysian Totem (Artifact animating into a Creature)
    let (totem_rec, totem_prog) = test_record_and_program(
        "Artifact",
        "As long as this permanent is a creature, it can block an additional creature each combat.",
    );
    let totem_ctx = LoweringContext::new(&totem_rec, &totem_prog, 6);
    let mut totem_ab = base_ability(
        EVENT_EVALUATE,
        "battlefield",
        "block-capacity-public-state-v1",
        &[CAP_BLOCK_CAPACITY, CAP_CONDITIONAL],
    );
    totem_ab.handlers = vec![json!({
        "event": EVENT_EVALUATE,
        "handler_id": HANDLER_BLOCK_CAPACITY_PUBLIC_STATE,
        "schema_version": 5,
        "source_condition": {
            "amount": null,
            "counter_name": null,
            "kind": "source_matches_query",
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
                "zones": ["battlefield"]
            },
            "quantity": null,
            "schema_version": 2
        },
        "target": {
            "exclude_source": false,
            "kind": "source",
            "predicate": null,
            "target_controller": null,
            "types_all": []
        },
        "modifier": {
            "add_abilities": [],
            "add_ability_fragments": [{
                "kind": "block_capacity",
                "value": { "additional": 1, "schema_version": 1, "unlimited": false }
            }],
            "power": 0,
            "toughness": 0
        }
    })];
    match lower_continuous(&totem_ctx, &totem_ab).expect("foriysian totem lowers") {
        Some(AbilityKind::QualifiedContinuous { modifier }) => {
            assert_eq!(
                modifier.declaration_rules,
                vec![DeclarationRestriction::AdditionalBlockCapacity { count: 1 }]
            );
            assert!(modifier.condition.is_some());
        }
        other => panic!("unexpected totem lowering: {other:?}"),
    }

    // Spire Serpent: defender permission + +2/+2 with artifact count >= 3
    let (serpent_rec, serpent_prog) = test_record_and_program(
        "Creature — Serpent",
        "Metalcraft — As long as you control three or more artifacts, this creature gets +2/+2 and can attack as though it didn't have defender.",
    );
    let serpent_ctx = LoweringContext::new(&serpent_rec, &serpent_prog, 6);
    let mut serpent_ab = base_ability(
        EVENT_EVALUATE,
        "battlefield",
        "defender-permission-public-state-v1",
        &[CAP_DEFENDER_PERMISSION, CAP_CONDITIONAL, CAP_FIXED_ANTHEM],
    );
    serpent_ab.handlers = vec![json!({
        "event": EVENT_EVALUATE,
        "handler_id": HANDLER_DEFENDER_PERMISSION_PUBLIC_STATE,
        "schema_version": 3,
        "source_condition": {
            "amount": 3,
            "counter_name": null,
            "kind": "query_count_at_least",
            "predicate": null,
            "quantity": {
                "counter_name": null,
                "exclude_attached_object": false,
                "exclude_source": false,
                "query": {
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
                    "types_all": ["artifact"],
                    "types_any": [],
                    "zones": ["battlefield"]
                },
                "schema_version": 1,
                "scope": "controller_zone"
            },
            "schema_version": 2
        },
        "target": {
            "exclude_source": false,
            "kind": "source",
            "predicate": null,
            "target_controller": null,
            "types_all": []
        },
        "modifier": {
            "add_abilities": [],
            "add_ability_fragments": [{
                "kind": "defender_attack_permission",
                "value": { "schema_version": 1 }
            }],
            "power": 2,
            "toughness": 2
        }
    })];
    match lower_continuous(&serpent_ctx, &serpent_ab).expect("spire serpent lowers") {
        Some(AbilityKind::QualifiedContinuous { modifier }) => {
            assert_eq!(
                modifier.declaration_rules,
                vec![DeclarationRestriction::CanAttackWithDefender]
            );
            assert_eq!(modifier.base.modifier.power, 2);
            assert_eq!(modifier.base.modifier.toughness, 2);
            assert!(modifier.condition.is_some());
        }
        other => panic!("unexpected serpent lowering: {other:?}"),
    }

    // Reject wrong fragment kind inside defender permission handler
    let mut bad_serpent = serpent_ab;
    bad_serpent.handlers[0]["modifier"]["add_ability_fragments"] = json!([{
        "kind": "block_capacity",
        "value": { "additional": 1, "schema_version": 1, "unlimited": false }
    }]);
    assert!(lower_continuous(&serpent_ctx, &bad_serpent).is_err());

    // Reject Entourage of Trest (monarch condition unsupported)
    let (entourage_rec, entourage_prog) = test_record_and_program(
        "Creature — Elf Soldier",
        "As long as you're the monarch, this creature can block an additional creature each combat.",
    );
    let entourage_ctx = LoweringContext::new(&entourage_rec, &entourage_prog, 6);
    let mut entourage_ab = base_ability(
        EVENT_EVALUATE,
        "battlefield",
        "block-capacity-public-state-v1",
        &[CAP_BLOCK_CAPACITY, CAP_CONDITIONAL],
    );
    entourage_ab.handlers = vec![json!({
        "event": EVENT_EVALUATE,
        "handler_id": HANDLER_BLOCK_CAPACITY_PUBLIC_STATE,
        "schema_version": 5,
        "source_condition": {
            "amount": null,
            "counter_name": null,
            "kind": "controller_is_monarch",
            "schema_version": 1
        },
        "target": {
            "exclude_source": false,
            "kind": "source",
            "predicate": null,
            "target_controller": null,
            "types_all": []
        },
        "modifier": {
            "add_abilities": [],
            "add_ability_fragments": [{
                "kind": "block_capacity",
                "value": { "additional": 1, "schema_version": 1, "unlimited": false }
            }],
            "power": 0,
            "toughness": 0
        }
    })];
    assert!(lower_continuous(&entourage_ctx, &entourage_ab).is_ok());
}

#[test]
fn lowers_fixed_public_state_v2_source_and_rejects_non_creature_source() {
    let (rec, prog) = test_record_and_program(
        "Artifact Creature — Scarecrow",
        "This creature has persist as long as you control a creature.",
    );
    let ctx = LoweringContext::new(&rec, &prog, 6);
    let mut ab = base_ability(
        EVENT_EVALUATE,
        "battlefield",
        "fixed-public-state-v2",
        &[CAP_CONDITIONAL_GRANT],
    );
    ab.handlers = vec![json!({
        "event": EVENT_EVALUATE,
        "handler_id": HANDLER_CONDITIONAL_V2,
        "schema_version": 2,
        "source_condition": {
            "amount": 1,
            "counter_name": null,
            "kind": "query_count_at_least",
            "predicate": null,
            "quantity": {
                "counter_name": null,
                "exclude_attached_object": false,
                "exclude_source": false,
                "query": {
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
                    "zones": ["battlefield"]
                },
                "schema_version": 1,
                "scope": "controller_zone"
            },
            "schema_version": 2
        },
        "target": {
            "exclude_source": false,
            "kind": "source",
            "predicate": null,
            "target_controller": null,
            "types_all": []
        },
        "modifier": {
            "add_abilities": [],
            "add_ability_fragments": [{
                "kind": "granted_triggered",
                "value": {
                    "ability_id": "trigger:front:n2:granted",
                    "event": "permanent.graveyard.self",
                    "label": "persist",
                    "schema_version": 1,
                    "semantic_key": "034264da-a404-4037-b215-b095bba77490:trigger:front:n2:granted"
                }
            }],
            "power": 0,
            "toughness": 0
        }
    })];
    match lower_continuous(&ctx, &ab).expect("v2 source lowers") {
        Some(AbilityKind::QualifiedContinuous { modifier }) => {
            assert!(matches!(
                modifier.base.recipients,
                RecipientBinding::SourceObject { .. }
            ));
            assert_eq!(modifier.granted_abilities.len(), 1);
            assert!(modifier.condition.is_some());
        }
        other => panic!("unexpected v2 source lowering: {other:?}"),
    }

    // Non-creature source stays fail-closed
    let (ench_rec, ench_prog) = test_record_and_program(
        "Enchantment",
        "Threshold — Enchantment grants triggered ability.",
    );
    let ench_ctx = LoweringContext::new(&ench_rec, &ench_prog, 6);
    assert!(lower_continuous(&ench_ctx, &ab).is_err());

    // Attached target with empty types_all stays fail-closed (no implicit creature narrowing)
    let (aura_rec, aura_prog) =
        test_record_and_program("Enchantment — Aura Rune", "Enchant permanent");
    let aura_ctx = LoweringContext::new(&aura_rec, &aura_prog, 6);
    let mut bad_attached = ab;
    bad_attached.handlers[0]["target"] = json!({
        "exclude_source": false,
        "kind": "attached",
        "predicate": null,
        "target_controller": null,
        "types_all": []
    });
    assert!(lower_continuous(&aura_ctx, &bad_attached).is_err());
}

#[test]
fn lowers_basic_land_type_fixed_addition_all_scopes_and_rejects_adjacent() {
    let make_ab = |addition: Value, caps: &[&str]| {
        let mut ab = base_ability(
            EVENT_EVALUATE,
            "battlefield",
            "scoped-basic-type-addition-v1",
            caps,
        );
        ab.handlers = vec![json!({
            "handler_id": HANDLER_BASIC_LAND_TYPE_ADDITION,
            "schema_version": 1,
            "event": EVENT_EVALUATE,
            "addition": addition,
        })];
        ab
    };

    // 1. Stormtide Leviathan (all_lands -> island)
    let (st_rec, st_prog) = test_record_and_program("Creature — Leviathan", "");
    let st_ctx = LoweringContext::new(&st_rec, &st_prog, 6);
    let st_ab = make_ab(
        json!({ "basic_types": ["island"], "scope": "all_lands" }),
        &[CAP_BASIC_LAND_TYPE_ADDITION],
    );
    match lower_continuous(&st_ctx, &st_ab)
        .expect("stormtide")
        .expect("some")
    {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert!(matches!(
                modifier.base.recipients,
                RecipientBinding::Battlefield { ref predicate }
                    if predicate.types_all == vec![CardType::Land]
                        && predicate.controller == ControllerRelation::Any
            ));
            assert_eq!(
                modifier.form_changes,
                vec![AttachedFormChange::AddBasicLandTypes {
                    basic_types: vec![BasicLandType::Island],
                }]
            );
        }
        other => panic!("unexpected kind: {other:?}"),
    }

    // 2. Prismatic Omen (controller_lands -> all 5 basic land types)
    let (om_rec, om_prog) = test_record_and_program("Enchantment", "");
    let om_ctx = LoweringContext::new(&om_rec, &om_prog, 6);
    let om_ab = make_ab(
        json!({
            "basic_types": ["forest", "island", "mountain", "plains", "swamp"],
            "scope": "controller_lands"
        }),
        &[CAP_BASIC_LAND_TYPE_ADDITION],
    );
    match lower_continuous(&om_ctx, &om_ab)
        .expect("omen")
        .expect("some")
    {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert!(matches!(
                modifier.base.recipients,
                RecipientBinding::Battlefield { ref predicate }
                    if predicate.types_all == vec![CardType::Land]
                        && predicate.controller == ControllerRelation::ContextController
            ));
            assert_eq!(
                modifier.form_changes,
                vec![AttachedFormChange::AddBasicLandTypes {
                    basic_types: vec![
                        BasicLandType::Forest,
                        BasicLandType::Island,
                        BasicLandType::Mountain,
                        BasicLandType::Plains,
                        BasicLandType::Swamp,
                    ],
                }]
            );
        }
        other => panic!("unexpected kind: {other:?}"),
    }

    // 3. Nylea's Presence (attached_land -> all 5 basic land types)
    let (np_rec, np_prog) = test_record_and_program("Enchantment — Aura", "Enchant land");
    let np_ctx = LoweringContext::new(&np_rec, &np_prog, 6);
    let np_ab = make_ab(
        json!({
            "basic_types": ["forest", "island", "mountain", "plains", "swamp"],
            "scope": "attached_land"
        }),
        &[CAP_BASIC_LAND_TYPE_ADDITION],
    );
    match lower_continuous(&np_ctx, &np_ab)
        .expect("nylea")
        .expect("some")
    {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert!(matches!(
                modifier.base.recipients,
                RecipientBinding::AttachedObject { ref predicate }
                    if predicate.types_all == vec![CardType::Land]
            ));
        }
        other => panic!("unexpected kind: {other:?}"),
    }

    // 4. Ashaya, Soul of the Wild (controller_nontoken_creatures v2 -> Land + Forest)
    let (as_rec, as_prog) = test_record_and_program("Legendary Creature — Elemental", "");
    let as_ctx = LoweringContext::new(&as_rec, &as_prog, 6);
    let as_ab = make_ab(
        json!({
            "basic_types": ["forest"],
            "schema_version": 2,
            "scope": "controller_nontoken_creatures"
        }),
        &[
            CAP_BASIC_LAND_TYPE_ADDITION,
            CAP_BASIC_LAND_TYPE_CREATURE_ADDITION,
        ],
    );
    match lower_continuous(&as_ctx, &as_ab)
        .expect("ashaya")
        .expect("some")
    {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert!(matches!(
                modifier.base.recipients,
                RecipientBinding::Battlefield { ref predicate }
                    if predicate.types_all == vec![CardType::Creature]
                        && predicate.controller == ControllerRelation::ContextController
                        && predicate.token == Some(false)
            ));
            assert_eq!(
                modifier.form_changes,
                vec![
                    AttachedFormChange::AddCardType {
                        card_type: CardType::Land,
                    },
                    AttachedFormChange::AddBasicLandTypes {
                        basic_types: vec![BasicLandType::Forest],
                    },
                ]
            );
        }
        other => panic!("unexpected kind: {other:?}"),
    }

    // Adjacent rejects: v5, empty, duplicate, unknown type, unknown scope, non-attachment attached_land, missing v2/cap for Ashaya
    let st_v5 = LoweringContext::new(&st_rec, &st_prog, 5);
    assert!(lower_continuous(&st_v5, &st_ab).is_err());
    assert!(
        lower_continuous(
            &st_ctx,
            &make_ab(
                json!({ "basic_types": [], "scope": "all_lands" }),
                &[CAP_BASIC_LAND_TYPE_ADDITION]
            )
        )
        .is_err()
    );
    assert!(
        lower_continuous(
            &st_ctx,
            &make_ab(
                json!({ "basic_types": ["island", "island"], "scope": "all_lands" }),
                &[CAP_BASIC_LAND_TYPE_ADDITION]
            )
        )
        .is_err()
    );
    assert!(
        lower_continuous(
            &st_ctx,
            &make_ab(
                json!({ "basic_types": ["desert"], "scope": "all_lands" }),
                &[CAP_BASIC_LAND_TYPE_ADDITION]
            )
        )
        .is_err()
    );
    assert!(
        lower_continuous(
            &st_ctx,
            &make_ab(
                json!({ "basic_types": ["island"], "scope": "opponent_lands" }),
                &[CAP_BASIC_LAND_TYPE_ADDITION]
            )
        )
        .is_err()
    );
    assert!(lower_continuous(&st_ctx, &np_ab).is_err());
    assert!(
        lower_continuous(
            &as_ctx,
            &make_ab(
                json!({ "basic_types": ["forest"], "scope": "controller_nontoken_creatures" }),
                &[
                    CAP_BASIC_LAND_TYPE_ADDITION,
                    CAP_BASIC_LAND_TYPE_CREATURE_ADDITION
                ]
            )
        )
        .is_err()
    );
    assert!(
        lower_continuous(
            &as_ctx,
            &make_ab(
                json!({
                    "basic_types": ["forest"],
                    "schema_version": 2,
                    "scope": "controller_nontoken_creatures"
                }),
                &[CAP_BASIC_LAND_TYPE_ADDITION]
            )
        )
        .is_err()
    );
}

#[test]
fn lowers_battlefield_power_bound_v6_only() {
    let (rec, prog) = test_record_and_program("Creature — Human", "Power-bounded anthem");
    let ctx_v6 = LoweringContext::new(&rec, &prog, 6);
    let ctx_v5 = LoweringContext::new(&rec, &prog, 5);
    let predicate = |types_all: Value| {
        json!({
            "zones": ["battlefield"],
            "types_all": types_all,
            "types_any": [],
            "excluded_types": [],
            "subtypes_all": [],
            "supertypes_all": [],
            "colors_all": [],
            "colors_any": [],
            "keywords_all": [],
            "controller": null,
            "owner": null,
            "exclude_ref": null,
            "known_to_actor": null,
            "tapped": null,
            "token": null,
            "include_phased_out": false,
            "numeric_characteristic": {
                "characteristic": "power",
                "comparison": "at_most",
                "value": 2
            }
        })
    };
    let make_anthem = |types_all: Value| {
        let mut ab = base_ability(EVENT_EVALUATE, "battlefield", "anthem", &[CAP_FIXED_ANTHEM]);
        ab.handlers = vec![json!({
            "handler_id": HANDLER_ANTHEM,
            "schema_version": 2,
            "event": EVENT_EVALUATE,
            "condition": {
                "target_controller": "source_controller",
                "exclude_source": false,
                "predicate": predicate(types_all)
            },
            "modifier": { "power": 1, "toughness": 1 }
        })];
        ab
    };

    let creature_anthem = make_anthem(json!(["creature"]));
    match lower_continuous(&ctx_v6, &creature_anthem)
        .expect("v6 power-bounded anthem ok")
        .expect("some")
    {
        AbilityKind::Continuous { modifier } => {
            assert!(modifier.requires_v6());
            assert!(matches!(
                modifier.recipients,
                RecipientBinding::Battlefield { ref predicate }
                    if predicate.power == Some(PowerBound::AtMost(2))
            ));
        }
        other => panic!("unexpected kind: {other:?}"),
    }

    // Pre-v6 must remain rejected.
    assert!(lower_continuous(&ctx_v5, &creature_anthem).is_err());

    // Non-creature stat anthem with power bound must remain rejected.
    assert!(lower_continuous(&ctx_v6, &make_anthem(json!([]))).is_err());

    // BattlefieldOfChosenColor cannot carry completed-fact power predicates.
    let mut chosen_ab = base_ability(
        EVENT_EVALUATE,
        "battlefield",
        "chosen-anthem",
        &[CAP_CHOSEN_DESIGNATION, CAP_FIXED_ANTHEM],
    );
    chosen_ab.handlers = vec![json!({
        "handler_id": HANDLER_CHOSEN_DESIGNATION,
        "schema_version": 1,
        "event": EVENT_EVALUATE,
        "designation": "color",
        "body": {
            "handler_id": HANDLER_ANTHEM,
            "schema_version": 2,
            "event": EVENT_EVALUATE,
            "condition": {
                "target_controller": "source_controller",
                "exclude_source": false,
                "predicate": predicate(json!(["creature"]))
            },
            "modifier": { "power": 1, "toughness": 1 }
        }
    })];
    assert!(lower_continuous(&ctx_v6, &chosen_ab).is_err());
}

#[test]
fn lowers_puresteel_paladin_v2_equip_zero_fragment_as_equip_grant() {
    let oracle_id = "74a62c7b-4753-4af2-b7a1-9a4ae8988801";
    let (mut rec, mut prog) = test_record_and_program(
        "Creature — Human Knight",
        "Metalcraft — Equipment you control have equip {0} as long as you control three or more artifacts.",
    );
    rec.oracle_id = oracle_id.into();
    prog.oracle_id = oracle_id.into();
    let ctx_v6 = LoweringContext::new(&rec, &prog, 6);
    let ctx_v5 = LoweringContext::new(&rec, &prog, 5);

    let make_ability = |cost_text: &str,
                        mana: Value,
                        semantic_key: &str,
                        add_abilities: Value|
     -> AbilityIR {
        let mut ab = base_ability(
            EVENT_EVALUATE,
            "battlefield",
            "continuous-public-conditional-typed-grant-v1",
            &[CAP_CONDITIONAL_GRANT],
        );
        ab.key = format!("{oracle_id}:static:front:n2");
        ab.ability_id = "static:front:n2".into();
        ab.handlers = vec![json!({
            "event": EVENT_EVALUATE,
            "handler_id": HANDLER_CONDITIONAL_V2,
            "schema_version": 2,
            "modifier": {
                "add_abilities": add_abilities,
                "add_ability_fragments": [{
                    "kind": "granted_activated",
                    "value": {
                        "ability_id": "ability:granted:front:n2",
                        "cost_text": cost_text,
                        "effect_text": "Attach this Equipment to target creature you control. Activate only as a sorcery.",
                        "fixed_mana_outputs": [],
                        "mana": mana,
                        "mana_ability": false,
                        "schema_version": 1,
                        "semantic_key": semantic_key,
                        "sorcery_speed": true,
                        "tap_source": false
                    }
                }],
                "power": 0,
                "toughness": 0
            },
            "source_condition": {
                "amount": 3,
                "counter_name": null,
                "kind": "query_count_at_least",
                "predicate": null,
                "quantity": {
                    "counter_name": null,
                    "exclude_attached_object": false,
                    "exclude_source": false,
                    "query": {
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
                        "types_all": ["artifact"],
                        "types_any": [],
                        "zones": ["battlefield"]
                    },
                    "schema_version": 1,
                    "scope": "controller_zone"
                },
                "schema_version": 2
            },
            "target": {
                "exclude_source": false,
                "kind": "fixed_query",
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
                    "subtypes_all": ["equipment"],
                    "supertypes_all": [],
                    "tapped": null,
                    "token": null,
                    "types_all": ["artifact"],
                    "types_any": [],
                    "zones": ["battlefield"]
                },
                "target_controller": "source_controller",
                "types_all": []
            }
        })];
        ab
    };

    let expected_key = format!("{oracle_id}:ability:granted:front:n2");
    let valid_ab = make_ability("{0}", json!({}), &expected_key, json!([]));
    match lower_continuous(&ctx_v6, &valid_ab)
        .expect("puresteel paladin v2 equip grant lowers")
        .expect("some")
    {
        AbilityKind::EquipGrant { grant } => {
            assert_eq!(grant.ability, expected_key);
            assert!(grant.validate(6).is_ok());
        }
        other => panic!("expected EquipGrant, got {other:?}"),
    }

    // Pre-v6 must remain rejected.
    assert!(lower_continuous(&ctx_v5, &valid_ab).is_err());

    // Non-zero cost, wrong semantic_key prefix/suffix, self-key, or mixed add_abilities must not lower as EquipGrant.
    for bad_ab in [
        make_ability("{1}", json!({ "GENERIC": 1 }), &expected_key, json!([])),
        make_ability(
            "{0}",
            json!({}),
            "other-card:ability:granted:front:n2",
            json!([]),
        ),
        make_ability(
            "{0}",
            json!({}),
            &format!("{oracle_id}:ability:granted:front:n9"),
            json!([]),
        ),
        make_ability("{0}", json!({}), &expected_key, json!(["equip {0}"])),
    ] {
        if let Ok(Some(AbilityKind::EquipGrant { .. })) = lower_continuous(&ctx_v6, &bad_ab) {
            panic!("unexpected EquipGrant for negative case");
        }
    }
}

#[test]
fn splits_subtype_only_stat_and_keyword_grant_into_group() {
    let (rec, prog) = test_record_and_program("Legendary Creature — Angel", "");
    let ctx_v6 = LoweringContext::new(&rec, &prog, 6);
    let ctx_v5 = LoweringContext::new(&rec, &prog, 5);
    let mut ab = base_ability(
        EVENT_EVALUATE,
        "battlefield",
        "continuous-fixed-query-characteristic-grant-v1",
        &[CAP_FIXED_ANTHEM, CAP_KEYWORD_GRANT],
    );
    ab.handlers = vec![json!({
        "handler_id": HANDLER_FIXED_QUERY_CHAR_GRANT,
        "schema_version": 1,
        "event": EVENT_EVALUATE,
        "condition": {
            "exclude_source": true,
            "target_controller": "source_controller",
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
                "subtypes_all": ["angel"],
                "supertypes_all": [],
                "tapped": null,
                "token": null,
                "types_all": [],
                "types_any": [],
                "zones": ["battlefield"]
            }
        },
        "modifier": {
            "add_abilities": ["Lifelink"],
            "power": 1,
            "toughness": 1
        }
    })];

    match lower_continuous(&ctx_v6, &ab).expect("lyra lowers").expect("some") {
        AbilityKind::QualifiedContinuousGroup { modifiers } => {
            assert_eq!(modifiers.len(), 2);
            assert_eq!(modifiers[0].base.modifier.power, 1);
            assert_eq!(modifiers[0].base.modifier.toughness, 1);
            assert!(modifiers[0].base.modifier.keywords.is_empty());
            assert!(modifiers[0].base.recipients.predicate().types_all.contains(&CardType::Creature));
            assert_eq!(modifiers[1].base.modifier.power, 0);
            assert_eq!(modifiers[1].base.modifier.toughness, 0);
            assert_eq!(modifiers[1].base.modifier.keywords, vec![Keyword::Lifelink]);
            assert!(modifiers[1].base.recipients.predicate().types_all.is_empty());
            assert!(QualifiedContinuousModifier::validate_group(&modifiers, 6).is_ok());
        }
        other => panic!("expected QualifiedContinuousGroup, got {other:?}"),
    }
    assert!(lower_continuous(&ctx_v5, &ab).is_err());

    // Non-subtype or creature-excluding predicates must remain rejected.
    ab.handlers[0]["condition"]["predicate"]["excluded_types"] = json!(["creature"]);
    assert!(lower_continuous(&ctx_v6, &ab).is_err());
}

#[test]
fn lowers_any_of_creature_and_subtype_only_anthems() {
    let (rec, prog) = test_record_and_program("Legendary Creature — Zombie Wizard", "");
    let ctx_v6 = LoweringContext::new(&rec, &prog, 6);
    let make_anthem = |branches: Value| {
        let mut ab = base_ability(
            EVENT_EVALUATE,
            "battlefield",
            "continuous-fixed-query-anthem-v2",
            &[CAP_FIXED_ANTHEM],
        );
        ab.handlers = vec![json!({
            "handler_id": HANDLER_ANTHEM,
            "schema_version": 2,
            "event": EVENT_EVALUATE,
            "condition": {
                "exclude_source": true,
                "target_controller": "source_controller",
                "predicate": {
                    "any_of": branches,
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
                    "subtypes_any": [],
                    "supertypes_all": [],
                    "tapped": null,
                    "token": null,
                    "types_all": [],
                    "types_any": [],
                    "zones": ["battlefield"]
                }
            },
            "modifier": { "power": 1, "toughness": 1 }
        })];
        ab
    };
    let creature_branches = json!([
        {
            "colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null,
            "excluded_types": [], "include_phased_out": false, "keywords_all": [],
            "known_to_actor": null, "owner": null, "subtypes_all": [],
            "supertypes_all": ["snow"], "tapped": null, "token": null,
            "types_all": ["creature"], "types_any": [], "zones": ["battlefield"]
        },
        {
            "colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null,
            "excluded_types": [], "include_phased_out": false, "keywords_all": [],
            "known_to_actor": null, "owner": null, "subtypes_all": ["zombie"],
            "supertypes_all": [], "tapped": null, "token": null,
            "types_all": ["creature"], "types_any": [], "zones": ["battlefield"]
        }
    ]);
    match lower_continuous(&ctx_v6, &make_anthem(creature_branches))
        .expect("narfi lowers")
        .expect("some")
    {
        AbilityKind::Continuous { modifier } => {
            assert!(modifier.recipients.predicate().types_all.contains(&CardType::Creature));
            assert_eq!(modifier.recipients.predicate().any_of.len(), 2);
        }
        other => panic!("expected Continuous, got {other:?}"),
    }

    let subtype_branches = json!([
        {
            "colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null,
            "excluded_types": [], "include_phased_out": false, "keywords_all": [],
            "known_to_actor": null, "owner": null, "subtypes_all": ["robot"],
            "supertypes_all": [], "tapped": null, "token": null,
            "types_all": [], "types_any": [], "zones": ["battlefield"]
        },
        {
            "colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null,
            "excluded_types": [], "include_phased_out": false, "keywords_all": [],
            "known_to_actor": null, "owner": null, "subtypes_all": ["construct"],
            "supertypes_all": [], "tapped": null, "token": null,
            "types_all": [], "types_any": [], "zones": ["battlefield"]
        }
    ]);
    assert!(lower_continuous(&ctx_v6, &make_anthem(subtype_branches)).is_ok());
}

#[test]
fn lowers_attached_exclude_recipient_and_distinct_colors() {
    let (rec, prog) = test_record_and_program("Enchantment — Aura", "Enchant creature");
    let ctx_v6 = LoweringContext::new(&rec, &prog, 6);
    let ctx_v5 = LoweringContext::new(&rec, &prog, 5);
    let make_attached = |quantity: Value, qp: i32, qt: i32| {
        let mut ab = base_ability(
            EVENT_EVALUATE,
            "battlefield",
            "continuous-attached-fixed-characteristics-v1",
            &[CAP_ATTACHED_FIXED],
        );
        ab.handlers = vec![json!({
            "handler_id": HANDLER_ATTACHED,
            "schema_version": 1,
            "event": EVENT_EVALUATE,
            "condition": { "relation": "source_attached_object", "types_all": ["creature"] },
            "modifier": {
                "add_abilities": [],
                "add_ability_fragments": [],
                "add_rules_text": [],
                "base_power": null,
                "base_toughness": null,
                "color_operations": [],
                "power": 0,
                "quantity": quantity,
                "quantity_power": qp,
                "quantity_toughness": qt,
                "remove_abilities": [],
                "remove_all_abilities": false,
                "toughness": 0,
                "type_operations": []
            }
        })];
        ab
    };

    let vampirism = make_attached(
        json!({
            "counter_name": null,
            "exclude_attached_object": true,
            "exclude_source": false,
            "query": {
                "colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null,
                "excluded_types": [], "include_phased_out": false, "keywords_all": [],
                "known_to_actor": null, "owner": null, "subtypes_all": [],
                "supertypes_all": [], "tapped": null, "token": null,
                "types_all": ["creature"], "types_any": [], "zones": ["battlefield"]
            },
            "schema_version": 1,
            "scope": "controller_zone"
        }),
        1,
        1,
    );
    match lower_continuous(&ctx_v6, &vampirism)
        .expect("vampirism lowers")
        .expect("some")
    {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert!(modifier.exclude_recipient_from_quantity);
            assert!(modifier.quantity.is_some());
            assert!(modifier.validate(6).is_ok());
        }
        other => panic!("expected QualifiedContinuous, got {other:?}"),
    }
    assert!(lower_continuous(&ctx_v5, &vampirism).is_err());

    let civic_saber = make_attached(
        json!({
            "counter_name": null,
            "exclude_attached_object": false,
            "exclude_source": false,
            "mana_colors": [],
            "multiplier": 1,
            "offset": 0,
            "query": null,
            "reduction": "distinct_colors",
            "schema_version": 4,
            "scope": "attached_object"
        }),
        1,
        0,
    );
    match lower_continuous(&ctx_v6, &civic_saber)
        .expect("civic saber lowers")
        .expect("some")
    {
        AbilityKind::QualifiedContinuous { modifier } => {
            let rq = modifier.recipient_quantity.as_ref().expect("recipient_quantity");
            assert_eq!(rq.kind, RecipientQuantityKind::Colors);
            assert_eq!(rq.power_per, 1);
            assert_eq!(rq.toughness_per, 0);
            assert!(modifier.validate(6).is_ok());
        }
        other => panic!("expected QualifiedContinuous, got {other:?}"),
    }
    assert!(lower_continuous(&ctx_v5, &civic_saber).is_err());
}

#[test]
fn other_flying_self_bonus_requires_exact_keyword_and_exclusion() {
    let (rec, prog) = test_record_and_program("Creature — Bird", "Flying");
    let ctx = LoweringContext::new(&rec, &prog, 6);
    let mut ab = base_ability(
        EVENT_CONTINUOUS,
        "battlefield",
        "continuous-self-query-characteristics-v1",
        &[CAP_QUERY_COUNT_MODIFIER],
    );
    for (scope, expected) in [
        ("controller_zone", ControllerRelation::ContextController),
        ("all_zones", ControllerRelation::Any),
    ] {
        ab.handlers = vec![json!({
            "handler_id": HANDLER_SELF_QUERY_MODIFIER,
            "schema_version": 1, "event": EVENT_CONTINUOUS,
            "fragment": {
                "kind": "query_characteristic_modifier",
                "value": {
                    "schema_version": 1, "add_abilities": [], "calculation": "per_matching_object",
                    "minimum_count": 0, "power": 1, "toughness": 1,
                    "quantity": {
                        "counter_name": null, "exclude_attached_object": false,
                        "exclude_source": true, "mana_colors": [], "multiplier": 1,
                        "offset": 0, "reduction": "object_count", "schema_version": 6,
                        "scope": scope, "query": {
                            "colors_all": [], "colors_any": [], "controller": null,
                            "exclude_ref": null, "excluded_types": [], "include_phased_out": false,
                            "known_to_actor": null, "owner": null, "subtypes_all": [],
                            "supertypes_all": [], "tapped": null, "token": null,
                            "types_all": ["creature"], "types_any": [],
                            "zones": ["battlefield"], "keywords_all": ["flying"]
                        }
                    }
                }
            }
        })];
        let Some(AbilityKind::QualifiedContinuous { modifier }) =
            lower_continuous(&ctx, &ab).unwrap()
        else { panic!("expected self bonus") };
        assert_eq!(
            modifier.recipient_quantity.unwrap().kind,
            RecipientQuantityKind::OtherFlyingCreatures { controller: expected }
        );
        let mut bad = ab.clone();
        bad.handlers[0]["fragment"]["value"]["quantity"]["exclude_source"] = json!(false);
        assert!(lower_continuous(&ctx, &bad).is_err());
        ab.handlers[0]["fragment"]["value"]["quantity"]["query"]["keywords_all"] = json!(["haste"]);
        assert!(lower_continuous(&ctx, &ab).is_err());
    }
}

#[test]
fn lowers_sum_quantities_self_and_anthem() {
    let (rec, prog) = test_record_and_program("Legendary Creature — Elemental Avatar", "");
    let ctx_v6 = LoweringContext::new(&rec, &prog, 6);
    let ctx_v5 = LoweringContext::new(&rec, &prog, 5);
    let terms = json!([
        {
            "counter_name": null, "exclude_attached_object": false, "exclude_source": false,
            "query": {
                "colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null,
                "excluded_types": [], "include_phased_out": false, "keywords_all": [],
                "known_to_actor": null, "owner": null, "subtypes_all": [],
                "supertypes_all": [], "tapped": null, "token": null,
                "types_all": ["land"], "types_any": [], "zones": ["battlefield"]
            },
            "schema_version": 1, "scope": "controller_zone"
        },
        {
            "counter_name": null, "exclude_attached_object": false, "exclude_source": false,
            "mana_colors": [], "multiplier": 1, "offset": 0,
            "query": {
                "colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null,
                "excluded_types": [], "include_phased_out": false, "keywords_all": [],
                "known_to_actor": null, "owner": null, "subtypes_all": [],
                "supertypes_all": [], "tapped": null, "token": false,
                "types_all": ["land"], "types_any": [], "zones": ["graveyard"]
            },
            "reduction": "object_count", "schema_version": 2, "scope": "controller_zone"
        }
    ]);
    let mut ab = base_ability(
        EVENT_CONTINUOUS,
        "battlefield",
        "continuous-self-query-characteristics-v1",
        &[CAP_QUERY_COUNT_MODIFIER],
    );
    ab.handlers = vec![json!({
        "handler_id": HANDLER_SELF_QUERY_MODIFIER,
        "schema_version": 1,
        "event": EVENT_CONTINUOUS,
        "fragment": {
            "kind": "query_characteristic_modifier",
            "value": {
                "add_abilities": [],
                "calculation": "per_matching_object",
                "minimum_count": 0,
                "power": 1,
                "toughness": 1,
                "schema_version": 1,
                "quantity": {
                    "counter_name": null, "exclude_attached_object": false,
                    "exclude_source": false, "mana_colors": [], "multiplier": 1,
                    "offset": 0, "query": null, "reduction": "sum_quantities",
                    "schema_version": 3, "scope": "controller_zone", "terms": terms
                }
            }
        }
    })];
    match lower_continuous(&ctx_v6, &ab).expect("multani lowers").expect("some") {
        AbilityKind::QualifiedContinuousGroup { modifiers } => {
            assert_eq!(modifiers.len(), 2);
            assert_eq!(
                modifiers[0].quantity.as_ref().expect("qty0").quantity.domain,
                QueryDomain::Battlefield
            );
            assert!(matches!(
                modifiers[1].quantity.as_ref().expect("qty1").quantity.domain,
                QueryDomain::Graveyard { .. }
            ));
            assert!(QualifiedContinuousModifier::validate_group(&modifiers, 6).is_ok());
        }
        other => panic!("expected QualifiedContinuousGroup, got {other:?}"),
    }
    assert!(lower_continuous(&ctx_v5, &ab).is_err());

    // Non-identity multiplier must fail closed.
    ab.handlers[0]["fragment"]["value"]["quantity"]["multiplier"] = json!(2);
    assert!(lower_continuous(&ctx_v6, &ab).is_err());
}

#[test]
fn lowers_thorin_subtype_only_live_quantity_anthem() {
    let (rec, prog) = test_record_and_program("Legendary Creature — Dwarf Noble", "");
    let ctx_v6 = LoweringContext::new(&rec, &prog, 6);
    let mut ab = base_ability(
        EVENT_EVALUATE,
        "battlefield",
        "continuous-public-query-anthem-v1",
        &[CAP_FIXED_ANTHEM, CAP_QUANTIFIED_ANTHEM],
    );
    ab.handlers = vec![json!({
        "handler_id": HANDLER_QUANTIFIED_ANTHEM,
        "schema_version": 1,
        "event": EVENT_EVALUATE,
        "condition": {
            "exclude_source": true,
            "target_controller": "source_controller",
            "predicate": {
                "colors_all": [], "colors_any": [], "controller": null, "exclude_ref": null,
                "excluded_types": [], "include_phased_out": false, "keywords_all": [],
                "known_to_actor": null, "owner": null, "subtypes_all": ["dwarf"],
                "supertypes_all": [], "tapped": null, "token": null,
                "types_all": [], "types_any": [], "zones": ["battlefield"]
            }
        },
        "modifier": {
            "exclude_recipient": false,
            "power": 1,
            "toughness": 0,
            "quantity": {
                "counter_name": null, "exclude_attached_object": false,
                "exclude_source": false, "mana_colors": [], "multiplier": 1,
                "offset": 0,
                "query": {
                    "colors_all": [], "colors_any": [], "controller": null,
                    "exclude_ref": null, "excluded_types": [], "include_phased_out": false,
                    "keywords_all": [], "known_to_actor": null, "owner": null,
                    "subtypes_all": [], "supertypes_all": [], "tapped": null,
                    "token": true, "types_all": ["artifact"], "types_any": [],
                    "zones": ["battlefield"]
                },
                "reduction": "object_count", "schema_version": 2, "scope": "controller_zone"
            }
        }
    })];
    match lower_continuous(&ctx_v6, &ab).expect("thorin lowers").expect("some") {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert!(modifier.base.recipients.predicate().types_all.contains(&CardType::Creature));
            assert!(modifier.validate(6).is_ok());
        }
        other => panic!("expected QualifiedContinuous, got {other:?}"),
    }
}

#[test]
fn doubled_public_definitions_admit_stable_domain_hand_and_graveyard_spell_counts() {
    use _np_rules_native::game::artifacts::quantity::ZoneScope;
    let (rec,prog) = test_record_and_program("Creature", "");
    let lower = |query:Value, reduction:&str, version, multiplier| {
        let mut a = base_ability(EVENT_CONTINUOUS,"all","continuous-query-power-toughness-definition-v1",&[CAP_PT_DEF]);
        a.handlers = vec![json!({"event":"continuous","handler_id":HANDLER_PT_DEF,"schema_version":1,
            "fragment":{"kind":"query_power_toughness_definition","value":{"schema_version":1,
                "define_power":true,"define_toughness":true,
                "quantity":{"schema_version":2,"scope":"controller_zone","counter_name":null,
                    "exclude_source":false,"exclude_attached_object":false,"query":query,
                    "multiplier":multiplier,"offset":0,"mana_colors":[],"reduction":reduction}
            }}
        })];
        lower_power_toughness_definition(&LoweringContext::new(&rec,&prog,version),&a)
    };
    for (query,reduction,domain) in [
        (json!({"zones":["graveyard"],"types_any":["instant","sorcery"],"token":false}),
            "object_count", QueryDomain::Graveyard {scope:ZoneScope::Controller}),
        (json!({"zones":["hand"]}),"object_count",QueryDomain::ControllerHandCount),
        (json!({"zones":["battlefield"],"types_all":["land"]}),"distinct_basic_land_types",
            QueryDomain::BasicLandTypes {scope:ZoneScope::Controller}),
    ] {
        let axes = lower(query.clone(),reduction,6,2).unwrap().unwrap();
        assert_eq!(axes.len(),2);
        for (_,kind) in axes {
            let AbilityKind::StatDefinition { definition } = kind else { panic!("expected stat") };
            assert!(matches!(&definition.quantity.domain,QueryDomain::Sum {terms}
                if terms.len()==2 && terms[0]==terms[1] && terms[0].domain==domain));
        }
        assert!(lower(query.clone(),reduction,5,2).is_err());
        assert!(lower(query,reduction,6,3).is_err());
    }
    assert!(lower(json!({"zones":["graveyard"],"types_any":["instant","creature"],"token":false}),
        "object_count",6,2).is_err());
    assert!(lower(json!({"zones":["hand"],"types_all":["creature"]}),"object_count",6,2).is_err());
}

#[test]
fn vehicle_scaling_requires_a_live_creature_receiver_and_exact_amount() {
    let lower = |line:&str,quantity:Value,delta:i32| {
        let (rec,prog) = test_record_and_program(line,"");
        let mut a = base_ability(EVENT_CONTINUOUS, "battlefield","continuous-self-query-characteristics-v1",
            &[CAP_QUERY_COUNT_MODIFIER,"quantity_expression.current_player_value"]);
        a.handlers = vec![json!({"event":"continuous","handler_id":HANDLER_SELF_QUERY_MODIFIER,
            "schema_version":1,"fragment":{"kind":"query_characteristic_modifier","value":{
            "schema_version":1,"add_abilities":[],"calculation":"per_matching_object",
            "minimum_count":0,"power":delta,"toughness":delta,"quantity":quantity}}})];
        lower_continuous(&LoweringContext::new(&rec,&prog,6),&a)
    };
    for (quantity,delta) in [
        (json!({"schema_version":4,"scope":"controller_life_total","counter_name":null,
            "query":null,"multiplier":1,"offset":0,"mana_colors":[],"reduction":"object_count",
            "exclude_source":false,"exclude_attached_object":false}),-1),
        (json!({"schema_version":1,"scope":"controller_zone","counter_name":null,
            "query":{"zones":["battlefield"],"subtypes_all":["hamster"]},
            "exclude_source":false,"exclude_attached_object":false}),1),
    ] {
        let Some(AbilityKind::QualifiedContinuous { modifier }) =
            lower("Artifact — Vehicle",quantity.clone(),delta).unwrap() else { panic!("missing quantity") };
        assert!(matches!(&modifier.base.recipients,RecipientBinding::SourceObject {predicate}
            if *predicate == bare_creature_predicate()));
        assert_eq!(modifier.quantity.unwrap().power_per,delta);
        assert!(lower("Artifact",quantity.clone(),delta).is_err());
        assert!(lower("Artifact — Vehicle",quantity,-delta).is_err());
    }
}

#[test]
fn combined_hexproof_keeps_player_grant_and_distinct_recipient_sets() {
    let (rec,prog) = test_record_and_program("Creature — Angel","");
    let ctx = LoweringContext::new(&rec,&prog,6);
    let player = json!({"event":EVENT_EVALUATE,
        "handler_id":"ability.static.controller-player-target-protection.v1",
        "keyword":"hexproof","schema_version":1});
    let grant = |predicate:Value,other:bool| json!({
        "event":EVENT_EVALUATE,"handler_id":HANDLER_KEYWORD_GRANT,"schema_version":1,
        "condition":{"target_controller":"source_controller","exclude_source":other,"predicate":predicate},
        "modifier":{"add_abilities":["Hexproof"]}
    });
    for (template,handlers) in [
        ("controller-player-human-hexproof-v1",vec![player.clone(),
            grant(json!({"zones":["battlefield"],"subtypes_all":["human"]}),false)]),
        ("controller-player-planeswalker-creature-hexproof-v1",vec![player.clone(),
            grant(json!({"zones":["battlefield"],"types_all":["planeswalker"]}),false),
            grant(json!({"zones":["battlefield"],"types_all":["creature"]}),true)]),
    ] {
        let mut a = base_ability(EVENT_EVALUATE,"battlefield",template,
            &[CAP_KEYWORD_GRANT,"target.player.static_hexproof_shroud","target.protection.hexproof_permanent"]);
        a.handlers = handlers;
        let (_,others) = super::lower_player_and_permanent_hexproof(&ctx,&a).unwrap().unwrap();
        assert_eq!(others.len(),a.handlers.len()-1);
        let mut bad = a.clone();
        bad.handlers[1]["condition"]["target_controller"]=json!("source_opponents");
        assert!(super::lower_player_and_permanent_hexproof(&ctx,&bad).is_err());
        a.handlers.pop();
        assert!(super::lower_player_and_permanent_hexproof(&ctx,&a).is_err());
    }
}

#[test]
fn source_color_protection_requires_its_own_entry_designation() {
    let (rec,mut prog) = test_record_and_program("Creature","");
    let mut a = base_ability(EVENT_EVALUATE,"battlefield","linked-entry-color-protection-v1",
        &["zone.entry.public_designation","protection.typed.debt",
          "continuous.characteristics.linked_entry_color_protection"]);
    a.handlers = vec![json!({"event":EVENT_EVALUATE,"schema_version":1,
        "handler_id":"continuous.characteristics.linked-color-protection.v1"})];
    assert!(lower_continuous(&LoweringContext::new(&rec,&prog,6),&a).is_err());
    let mut entry = base_ability("zone.change","all","intrinsic-entry-designation-v1",
        &["zone.entry.public_designation"]);
    entry.handlers = vec![json!({"event":"zone.change","schema_version":1,"designation":"color",
        "handler_id":"replacement.zone.entry-designation.v1"})];
    prog.abilities.push(entry);
    let ctx = LoweringContext::new(&rec,&prog,6);
    let Some(AbilityKind::QualifiedContinuous {modifier})=lower_continuous(&ctx,&a).unwrap()
        else {panic!("missing linked protection")};
    assert_eq!(modifier.protection,[ProtectionQuality::SourceEntryColor]);
    a.handlers[0]["condition"]=json!(null);
    assert!(lower_continuous(&ctx,&a).is_err());
}

#[test]
fn station_stat_scaling_checks_its_unique_animated_symbol_owner() {
    use super::printed_keywords::lower_self_query_characteristic_modifier;
    let (record, mut program) = test_record_and_program("Artifact — Spacecraft", "");
    let mut owner = base_ability(EVENT_EVALUATE, "battlefield", "station-symbol-scopes-v1",
        &["continuous.characteristics.station_symbols"]);
    owner.face_id = Some("front".into());
    owner.key = "test-card:static:front:n2:station-symbol-scope".into();
    owner.handlers = serde_json::from_str(r#"[{"event":"characteristics.evaluate","handler_id":"continuous.characteristics.station-symbols.v1","schema_version":1,"symbols":[{"keywords":[],"minimum":3,"power":null,"semantic_keys":["test-card:trigger:front:n2"],"toughness":null},{"keywords":["flying"],"minimum":12,"power":0,"semantic_keys":["test-card:static:front:n3","test-card:static:front:n4"],"toughness":8}]},{"event":"characteristics.evaluate","fragment":{"kind":"static_component_scope","value":{"child_semantic_keys":["test-card:static:front:n3","test-card:static:front:n4","test-card:trigger:front:n2"],"keywords":["flying"],"parent_semantic_key":"test-card:static:front:n2:station-symbol-scope","schema_version":1}},"handler_id":"ability.static.component-scope.v1","schema_version":1}]"#).unwrap();
    let mut child = base_ability(EVENT_CONTINUOUS, "battlefield", "continuous-self-query-characteristics-v1",
        &[CAP_QUERY_COUNT_MODIFIER, "continuous.characteristics.station_symbols"]);
    child.face_id = Some("front".into());
    child.key = "test-card:static:front:n4".into();
    child.handlers = serde_json::from_str(r#"[{"event":"continuous","fragment":{"kind":"query_characteristic_modifier","value":{"add_abilities":[],"calculation":"per_matching_object","minimum_count":0,"power":1,"quantity":{"counter_name":null,"exclude_attached_object":false,"exclude_source":false,"query":{"colors_all":[],"colors_any":[],"controller":null,"exclude_ref":null,"excluded_types":[],"include_phased_out":false,"keywords_all":[],"known_to_actor":null,"owner":null,"subtypes_all":[],"supertypes_all":[],"tapped":null,"token":null,"types_all":["artifact"],"types_any":[],"zones":["battlefield"]},"schema_version":1,"scope":"controller_zone"},"schema_version":1,"toughness":0}},"handler_id":"ability.static.query-characteristic-modifier.v1","schema_version":1}]"#).unwrap();
    program.abilities.push(owner);
    let check = |program: &CardProgram, child: &AbilityIR| {
        let ctx = LoweringContext::new(&record, program, 6).for_ability(child).unwrap();
        lower_self_query_characteristic_modifier(&ctx, child)
    };
    assert!(matches!(check(&program, &child).unwrap(),
        Some(AbilityKind::QualifiedContinuous { modifier }) if
            modifier.quantity.as_ref().is_some_and(|q| q.power_per == 1 && q.toughness_per == 0
                && q.quantity.predicate.types_all == [CardType::Artifact])
            && matches!(&modifier.base.recipients, RecipientBinding::SourceObject { predicate }
                if predicate.types_all == [CardType::Creature])));
    let mut wrong_child = child.clone();
    wrong_child.key = "test-card:static:front:n9".into();
    assert!(check(&program, &wrong_child).is_err());
    program.abilities[0].handlers[0]["symbols"][1]["semantic_keys"] = json!([]);
    assert!(check(&program, &child).is_err());
}

#[test]
fn leveler_protection_requires_the_exact_same_face_band_child() {
    let (mut record, mut program) = test_record_and_program("Creature — Snake", "");
    record.layout = "leveler".into();
    let mut owner = base_ability(EVENT_EVALUATE, "battlefield", "leveler-bands-v1",
        &[CAP_LEVELER_BANDS]);
    owner.face_id = Some("front".into());
    owner.key = "test-card:static:front:n2".into();
    owner.handlers = serde_json::from_str(r#"[{"bands":[{"keywords":["Protection"],"maximum_level":7,"minimum_level":3,"power":4,"semantic_keys":["test-card:static:front:n4"],"toughness":4},{"keywords":["Protection"],"maximum_level":null,"minimum_level":8,"power":6,"semantic_keys":["test-card:static:front:n7"],"toughness":6}],"event":"characteristics.evaluate","handler_id":"continuous.characteristics.leveler-bands.v1","schema_version":1},{"event":"characteristics.evaluate","fragment":{"kind":"static_component_scope","value":{"child_semantic_keys":["test-card:static:front:n4","test-card:static:front:n7"],"keywords":["Protection"],"parent_semantic_key":"test-card:static:front:n2","schema_version":1}},"handler_id":"ability.static.component-scope.v1","schema_version":1}]"#).unwrap();
    // The upper band's membership is still present. Both children remain in their
    // corresponding bands, while each executable protection has its own quality.
    let mut child = base_ability(EVENT_CONTINUOUS, "battlefield", "printed-protection-v1",
        &[CAP_LEVELER_BANDS,CAP_PROTECTION_DEBT]);
    child.face_id = Some("front".into());
    child.key = "test-card:static:front:n4".into();
    child.coverage = serde_json::from_str(r#"["generated_oracle_ir","runtime_static_handler","current_ability_fragment_required","protection","cr-711-leveler-cards"]"#).unwrap();
    child.handlers = serde_json::from_str(r#"[{"event":"continuous","fragment":{"kind":"protection","value":{"quality":"instant","quality_kind":"card_type","schema_version":1}},"handler_id":"ability.static.protection.v1","schema_version":1}]"#).unwrap();
    program.abilities.push(owner);
    let check = |program: &CardProgram, child: &AbilityIR| {
        let ctx = LoweringContext::new(&record, program, 6).for_ability(child).unwrap();
        lower_printed_protection(&ctx, child)
    };
    assert!(matches!(check(&program, &child).unwrap(),
        Some(AbilityKind::QualifiedContinuous { modifier }) if modifier.protection.len() == 1));
    let mut wrong = child.clone();
    wrong.key = "test-card:static:front:n8".into();
    assert!(check(&program, &wrong).is_err());
    program.abilities[0].face_id = Some("back".into());
    assert!(check(&program, &child).is_err());
}
