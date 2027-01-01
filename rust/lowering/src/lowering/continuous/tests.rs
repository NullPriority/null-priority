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

    // Compound ward v13 (mana + discard) fails closed.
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
    assert!(lower_continuous(&ctx, &compound_ab).is_err());

    // Mismatched capability fails closed.
    let mut bad_cap = ab;
    bad_cap.capability_dependencies = vec![CAP_WARD_NONMANA.into()];
    assert!(lower_continuous(&ctx, &bad_cap).is_err());
}

#[test]
fn lowers_printed_ward_life_and_sacrifice_and_rejects_discard() {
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

    // Discard-card ward v2 is not representable in GrantedAbility yet.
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
    assert!(lower_continuous(&ctx, &discard_ab).is_err());

    // Sacrifice-a-permanent ward v3 lowers cleanly, while non-single scopes fail closed.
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

    // Truly unrepresented recipient state flags stay rejected.
    for bad_state in [
        json!({ "modified": true, "entered_this_turn": false }),
        json!({ "minimum_total_counter_count": 2, "entered_this_turn": false }),
        json!({ "monstrous": true, "entered_this_turn": false }),
        json!({ "blocking": true, "entered_this_turn": false }),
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
