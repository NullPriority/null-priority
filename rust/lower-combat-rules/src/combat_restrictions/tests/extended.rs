//! Extended unit tests for declaration requirements, public-state conditions, and permissions.

use super::super::*;
use super::{empty_pred, make_record, static_ability};
use np_card_program::artifacts::instruction::CounterKind;
use np_card_program::artifacts::object_predicate::ToughnessBound;
use np_card_program::artifacts::quantity::{
    PublicCondition, QueryDomain, QueryQuantity, TurnMetric, ZoneScope,
};
use np_card_program::artifacts::ManaColor;
use np_card_program::combat_spec::restrictions::AttackTaxScope;
use np_card_program::layer_spec::Modifier;
use np_lowering_input::input::AbilityIR;
use serde_json::json;

fn requirement_ability(
    oracle_id: &str,
    template_id: &str,
    handlers: Vec<Value>,
    coverage: &[&str],
) -> AbilityIR {
    let mut ability = static_ability(
        oracle_id,
        template_id,
        "block",
        "source_option",
        empty_pred(json!(null), json!([])),
        empty_pred(json!(null), json!([])),
        json!(null),
        true,
    );
    ability.coverage = coverage.iter().map(|s| (*s).to_string()).collect();
    ability.handlers = handlers;
    ability
}

#[test]
fn lowers_declaration_requirement_variants_including_all_able_blockers() {
    let (record, program) = make_record();
    let ctx_v5 = LoweringContext::new(&record, &program, 5);
    let ctx_v6 = LoweringContext::new(&record, &program, 6);

    let attack_each = requirement_ability(
        "oracle-1",
        TEMPLATE_ATTACK_EACH_COMBAT,
        vec![json!({
            "handler_id": HANDLER_REQUIREMENT,
            "schema_version": 1,
            "event": EVENT,
            "fragment": {
                "kind": "declaration_requirement",
                "value": {
                    "declaration": "attack",
                    "kind": "attack_each_combat",
                    "template_id": TEMPLATE_ATTACK_EACH_COMBAT,
                }
            }
        })],
        COVERAGE_ATTACK,
    );
    assert!(lower_combat_restriction(&ctx_v5, &attack_each).is_err());
    match lower_combat_restriction(&ctx_v6, &attack_each)
        .unwrap()
        .unwrap()
    {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert_eq!(
                modifier.declaration_rules,
                vec![DeclarationRestriction::AttackEachCombatIfAble]
            );
        }
        other => panic!("unexpected ability kind: {other:?}"),
    }

    let must_be_blocked = requirement_ability(
        "oracle-1",
        TEMPLATE_MUST_BE_BLOCKED,
        vec![json!({
            "handler_id": HANDLER_REQUIREMENT,
            "schema_version": 1,
            "event": EVENT,
            "fragment": {
                "kind": "declaration_requirement",
                "value": {
                    "declaration": "block",
                    "kind": "must_be_blocked",
                    "template_id": TEMPLATE_MUST_BE_BLOCKED,
                }
            }
        })],
        COVERAGE_BLOCK,
    );
    match lower_combat_restriction(&ctx_v6, &must_be_blocked)
        .unwrap()
        .unwrap()
    {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert_eq!(
                modifier.declaration_rules,
                vec![DeclarationRestriction::MustBeBlockedIfAble]
            );
        }
        other => panic!("unexpected ability kind: {other:?}"),
    }

    let block_each = requirement_ability(
        "oracle-1",
        TEMPLATE_BLOCK_EACH_COMBAT,
        vec![json!({
            "handler_id": HANDLER_REQUIREMENT,
            "schema_version": 1,
            "event": EVENT,
            "fragment": {
                "kind": "declaration_requirement",
                "value": {
                    "declaration": "block",
                    "kind": "block_each_combat",
                    "template_id": TEMPLATE_BLOCK_EACH_COMBAT,
                }
            }
        })],
        COVERAGE_BLOCK,
    );
    match lower_combat_restriction(&ctx_v6, &block_each)
        .unwrap()
        .unwrap()
    {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert_eq!(
                modifier.declaration_rules,
                vec![DeclarationRestriction::BlockEachCombatIfAble]
            );
        }
        other => panic!("unexpected ability kind: {other:?}"),
    }

    let compound = requirement_ability(
        "oracle-1",
        TEMPLATE_COMPOUND_FRAGMENTS,
        vec![
            json!({
                "handler_id": HANDLER_REQUIREMENT,
                "schema_version": 1,
                "event": EVENT,
                "fragment": {
                    "kind": "declaration_requirement",
                    "value": {
                        "declaration": "attack",
                        "kind": "attack_each_combat",
                        "template_id": TEMPLATE_ATTACK_EACH_COMBAT,
                    }
                }
            }),
            json!({
                "handler_id": HANDLER_REQUIREMENT,
                "schema_version": 1,
                "event": EVENT,
                "fragment": {
                    "kind": "declaration_requirement",
                    "value": {
                        "declaration": "block",
                        "kind": "block_each_combat",
                        "template_id": TEMPLATE_BLOCK_EACH_COMBAT,
                    }
                }
            }),
        ],
        COVERAGE_PARTICIPATION,
    );
    match lower_combat_restriction(&ctx_v6, &compound)
        .unwrap()
        .unwrap()
    {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert_eq!(
                modifier.declaration_rules,
                vec![
                    DeclarationRestriction::AttackEachCombatIfAble,
                    DeclarationRestriction::BlockEachCombatIfAble,
                ]
            );
        }
        other => panic!("unexpected ability kind: {other:?}"),
    }

    let all_able = requirement_ability(
        "oracle-1",
        TEMPLATE_ALL_ABLE_BLOCKERS,
        vec![json!({
            "handler_id": HANDLER_REQUIREMENT,
            "schema_version": 1,
            "event": EVENT,
            "fragment": {
                "kind": "declaration_requirement",
                "value": {
                    "declaration": "block",
                    "kind": "all_able_blockers",
                    "template_id": TEMPLATE_ALL_ABLE_BLOCKERS,
                }
            }
        })],
        COVERAGE_BLOCK,
    );
    assert!(lower_combat_restriction(&ctx_v5, &all_able).is_err());
    match lower_combat_restriction(&ctx_v6, &all_able)
        .unwrap()
        .unwrap()
    {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert_eq!(
                modifier.declaration_rules,
                vec![DeclarationRestriction::MustBeBlockedByAllIfAble]
            );
        }
        other => panic!("unexpected ability kind: {other:?}"),
    }
    for bad_value in [
        json!({
            "declaration": "attack",
            "kind": "all_able_blockers",
            "template_id": TEMPLATE_ALL_ABLE_BLOCKERS,
        }),
        json!({
            "declaration": "block",
            "kind": "must_be_blocked",
            "template_id": TEMPLATE_ALL_ABLE_BLOCKERS,
        }),
        json!({
            "declaration": "block",
            "kind": "all_able_blockers",
            "template_id": TEMPLATE_MUST_BE_BLOCKED,
        }),
        json!({
            "declaration": "block",
            "kind": "all_able_blockers",
            "template_id": TEMPLATE_ALL_ABLE_BLOCKERS,
            "scope": "attached",
        }),
    ] {
        let bad = requirement_ability(
            "oracle-1",
            TEMPLATE_ALL_ABLE_BLOCKERS,
            vec![json!({
                "handler_id": HANDLER_REQUIREMENT,
                "schema_version": 1,
                "event": EVENT,
                "fragment": {
                    "kind": "declaration_requirement",
                    "value": bad_value,
                }
            })],
            COVERAGE_BLOCK,
        );
        assert!(lower_combat_restriction(&ctx_v6, &bad).is_err());
    }

    for (tag, expected) in [
        (
            "attack_each_combat_if_able",
            DeclarationRestriction::AttackEachCombatIfAble,
        ),
        (
            "attack_each_combat_this_turn",
            DeclarationRestriction::AttackEachCombatIfAble,
        ),
        (
            "block_each_combat_if_able",
            DeclarationRestriction::BlockEachCombatIfAble,
        ),
        (
            "must_be_blocked_if_able",
            DeclarationRestriction::MustBeBlockedIfAble,
        ),
        (
            "be_blocked_this_turn",
            DeclarationRestriction::MustBeBlockedIfAble,
        ),
    ] {
        assert_eq!(
            lower_declaration_restriction(&json!(tag), 6).unwrap(),
            expected
        );
        assert!(lower_declaration_restriction(&json!(tag), 5).is_err());
    }
}

#[test]
fn lowers_w7r_color_subtype_power_floor_allowed_and_attack_block_prohibition() {
    let (record, program) = make_record();
    let ctx_v5 = LoweringContext::new(&record, &program, 5);
    let ctx_v6 = LoweringContext::new(&record, &program, 6);

    // 1. intrinsic-blocker-color-evasion-v1 -> CantBeBlockedByColor
    let mut color_subj = empty_pred(json!(null), json!([]));
    color_subj["colors_any"] = json!(["W"]);
    let color_evasion = static_ability(
        "oracle-1",
        TEMPLATE_BLOCKER_COLOR_EVASION,
        "block",
        "source_option",
        color_subj,
        empty_pred(json!(null), json!([])),
        json!(null),
        true,
    );
    assert!(lower_combat_restriction(&ctx_v5, &color_evasion).is_err());
    match lower_combat_restriction(&ctx_v6, &color_evasion)
        .unwrap()
        .unwrap()
    {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert_eq!(
                modifier.declaration_rules,
                vec![DeclarationRestriction::CantBeBlockedByColor {
                    color: ManaColor::White
                }]
            );
        }
        other => panic!("unexpected ability kind: {other:?}"),
    }

    // 2. intrinsic-blocker-subtype-evasion-v1 -> CantBeBlockedBy (rejects "Token")
    let mut sub_subj = empty_pred(json!(null), json!([]));
    sub_subj["subtypes_any"] = json!(["Wall"]);
    let sub_evasion = static_ability(
        "oracle-1",
        TEMPLATE_BLOCKER_SUBTYPE_EVASION,
        "block",
        "source_option",
        sub_subj,
        empty_pred(json!(null), json!([])),
        json!(null),
        true,
    );
    match lower_combat_restriction(&ctx_v6, &sub_evasion)
        .unwrap()
        .unwrap()
    {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert_eq!(
                modifier.declaration_rules,
                vec![DeclarationRestriction::CantBeBlockedBy {
                    predicate: ObjectPredicate {
                        subtypes_any: vec!["wall".into()],
                        ..battlefield_creature_predicate()
                    },
                }]
            );
        }
        other => panic!("unexpected ability kind: {other:?}"),
    }

    let mut token_subj = empty_pred(json!(null), json!([]));
    token_subj["subtypes_any"] = json!(["Token"]);
    let token_evasion = static_ability(
        "oracle-1",
        TEMPLATE_BLOCKER_SUBTYPE_EVASION,
        "block",
        "source_option",
        token_subj,
        empty_pred(json!(null), json!([])),
        json!(null),
        true,
    );
    assert!(matches!(
        lower_combat_restriction(&ctx_v6, &token_evasion).unwrap().unwrap(),
        AbilityKind::QualifiedContinuous { modifier }
            if modifier.declaration_rules == [DeclarationRestriction::CantBeBlockedBy {
                predicate: ObjectPredicate { token: Some(true), ..battlefield_creature_predicate() }
            }]
    ));
    let mut mixed = token_evasion;
    mixed.handlers[0]["fragment"]["value"]["subject"]["subtypes_any"] = json!(["Token", "Wall"]);
    assert!(lower_combat_restriction(&ctx_v6, &mixed).is_err());

    // 3. intrinsic-blocker-stat-evasion-v1 power >= N -> CantBeBlockedBy (toughness fails closed)
    let power_floor = static_ability(
        "oracle-1",
        TEMPLATE_POWER_EVASION,
        "block",
        "source_option",
        empty_pred(
            json!({ "stat": "power", "operator": "ge", "operand": "fixed", "value": 3 }),
            json!([]),
        ),
        empty_pred(json!(null), json!([])),
        json!(null),
        true,
    );
    assert!(lower_combat_restriction(&ctx_v5, &power_floor).is_err());
    match lower_combat_restriction(&ctx_v6, &power_floor)
        .unwrap()
        .unwrap()
    {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert_eq!(
                modifier.declaration_rules,
                vec![DeclarationRestriction::CantBeBlockedBy {
                    predicate: ObjectPredicate {
                        power: Some(PowerBound::AtLeast(3)),
                        ..battlefield_creature_predicate()
                    },
                }]
            );
        }
        other => panic!("unexpected ability kind: {other:?}"),
    }

    let mut toughness_floor = static_ability(
        "oracle-1",
        TEMPLATE_POWER_EVASION,
        "block",
        "source_option",
        empty_pred(
            json!({ "stat": "toughness", "operator": "ge", "operand": "fixed", "value": 3 }),
            json!([]),
        ),
        empty_pred(json!(null), json!([])),
        json!(null),
        true,
    );
    let Some(AbilityKind::QualifiedContinuous { modifier }) =
        lower_combat_restriction(&ctx_v6, &toughness_floor).unwrap()
    else {
        panic!("expected the blocker toughness floor");
    };
    assert_eq!(
        modifier.declaration_rules,
        vec![DeclarationRestriction::CantBeBlockedBy {
            predicate: ObjectPredicate {
                toughness: Some(ToughnessBound::AtLeast(3)),
                ..battlefield_creature_predicate()
            },
        }],
    );
    toughness_floor.handlers[0]["fragment"]["value"]["subject"]["stat"]["operator"] = json!("eq");
    assert!(lower_combat_restriction(&ctx_v6, &toughness_floor).is_err());

    // 4. intrinsic-allowed-blocker-filter-v1 keywords_none / colors_none -> CantBeBlockedBy
    let mut kw_none_subj = empty_pred(json!(null), json!(["Flying", "Reach"]));
    kw_none_subj["subtypes_none"] = json!([]);
    let kw_none = static_ability(
        "oracle-1",
        TEMPLATE_ALLOWED_BLOCKER_FILTER,
        "block",
        "source_option",
        kw_none_subj,
        empty_pred(json!(null), json!([])),
        json!(null),
        true,
    );
    match lower_combat_restriction(&ctx_v6, &kw_none)
        .unwrap()
        .unwrap()
    {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert_eq!(
                modifier.declaration_rules,
                vec![DeclarationRestriction::CantBeBlockedBy {
                    predicate: ObjectPredicate {
                        keywords_none: vec![Keyword::Flying, Keyword::Reach],
                        ..battlefield_creature_predicate()
                    },
                }]
            );
        }
        other => panic!("unexpected ability kind: {other:?}"),
    }

    let mut color_none_subj = empty_pred(json!(null), json!([]));
    color_none_subj["colors_none"] = json!(["B"]);
    let color_none = static_ability(
        "oracle-1",
        TEMPLATE_ALLOWED_BLOCKER_FILTER,
        "block",
        "source_option",
        color_none_subj,
        empty_pred(json!(null), json!([])),
        json!(null),
        true,
    );
    match lower_combat_restriction(&ctx_v6, &color_none)
        .unwrap()
        .unwrap()
    {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert_eq!(
                modifier.declaration_rules,
                vec![DeclarationRestriction::CantBeBlockedBy {
                    predicate: ObjectPredicate {
                        colors_none: vec![ManaColor::Black],
                        ..battlefield_creature_predicate()
                    },
                }]
            );
        }
        other => panic!("unexpected ability kind: {other:?}"),
    }

    // 5. intrinsic-attack-block-prohibition-v1 self -> [CantAttack, CantBlock]; attached rejects
    let mut both_prohibit = static_ability(
        "oracle-1",
        TEMPLATE_ATTACK_BLOCK_PROHIBITION,
        "attack",
        "self",
        empty_pred(json!(null), json!([])),
        empty_pred(json!(null), json!([])),
        json!(null),
        true,
    );
    both_prohibit.coverage = COVERAGE_PARTICIPATION
        .iter()
        .map(|s| (*s).to_string())
        .collect();
    both_prohibit.handlers[0]["fragment"]["value"]["declarations"] = json!(["attack", "block"]);
    assert!(lower_combat_restriction(&ctx_v5, &both_prohibit).is_err());
    match lower_combat_restriction(&ctx_v6, &both_prohibit)
        .unwrap()
        .unwrap()
    {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert_eq!(
                modifier.declaration_rules,
                vec![
                    DeclarationRestriction::CantAttack,
                    DeclarationRestriction::CantBlock,
                ]
            );
        }
        other => panic!("unexpected ability kind: {other:?}"),
    }

    let mut attached_prohibit = both_prohibit;
    attached_prohibit.handlers[0]["fragment"]["value"]["scope"] = json!("attached");
    assert!(lower_combat_restriction(&ctx_v6, &attached_prohibit).is_err());

    // 6. Sphere of Safety empty mana map with enchantment scaling succeeds; unscaled empty fails
    assert_eq!(
        lower_attack_tax_spec(&json!({
            "declarations": ["attack"],
            "includes_planeswalkers": true,
            "mana": {},
            "mana_calculation": "source_controller_enchantment_count",
            "printed_cost": "{x}",
            "scope": "source_controller",
            "source_condition": null,
            "template_id": "source-controller-enchantment-count-attack-tax-v1",
        }))
        .unwrap(),
        (AttackTaxScope::PlayerOrPlaneswalker, None, true)
    );
    assert!(
        lower_attack_tax_spec(&json!({
            "declarations": ["attack"],
            "includes_planeswalkers": false,
            "mana": {},
            "scope": "source_controller",
            "source_condition": null,
        }))
        .is_err()
    );
}

#[test]
fn lowers_wave7ab_power_less_and_minimum_blockers() {
    let (record, program) = make_record();
    let ctx_v5 = LoweringContext::new(&record, &program, 5);
    let ctx_v6 = LoweringContext::new(&record, &program, 6);

    // 1. Wandering Wolf / source-power-evasion-v1 -> CantBeBlockedByPowerLess
    let power_less = static_ability(
        "oracle-1",
        TEMPLATE_SOURCE_POWER_EVASION,
        "block",
        "source_option",
        empty_pred(
            json!({ "stat": "power", "operator": "lt", "operand": "source", "value": null }),
            json!([]),
        ),
        empty_pred(json!(null), json!([])),
        json!(null),
        true,
    );
    assert!(lower_combat_restriction(&ctx_v5, &power_less).is_err());
    assert!(matches!(
        lower_combat_restriction(&ctx_v6, &power_less).unwrap().unwrap(),
        AbilityKind::QualifiedContinuous { modifier }
            if modifier.declaration_rules == vec![DeclarationRestriction::CantBeBlockedByPowerLess]
    ));

    // intrinsic-source-stat-evasion-v1 with lt also lowers to CantBeBlockedByPowerLess
    let mut intrinsic_lt = power_less.clone();
    intrinsic_lt.provenance["template_id"] = json!(TEMPLATE_SOURCE_STAT_EVASION);
    intrinsic_lt.handlers[0]["fragment"]["value"]["template_id"] =
        json!(TEMPLATE_SOURCE_STAT_EVASION);
    assert!(matches!(
        lower_combat_restriction(&ctx_v6, &intrinsic_lt).unwrap().unwrap(),
        AbilityKind::QualifiedContinuous { modifier }
            if modifier.declaration_rules == vec![DeclarationRestriction::CantBeBlockedByPowerLess]
    ));

    // The global form binds the grant's source, rather than each attacker's power.
    let mut global_power_less = power_less;
    global_power_less.handlers[0]["fragment"]["value"]["template_id"] =
        json!("source-power-controller-block-prohibition-v1");
    global_power_less.handlers[0]["fragment"]["value"]["scope"] = json!("global");
    global_power_less.provenance["template_id"] = json!("source-power-controller-block-prohibition-v1");
    assert!(lower_combat_restriction(&ctx_v6, &global_power_less).is_err());
    global_power_less.handlers[0]["fragment"]["value"]["option_relation"] = json!("source_controller");
    assert!(matches!(
        lower_combat_restriction(&ctx_v6, &global_power_less).unwrap().unwrap(),
        AbilityKind::QualifiedContinuous { modifier }
            if modifier.declaration_rules == [DeclarationRestriction::CantBeBlockedByLessThanGrantSourcePower]
    ));

    // String tag lowering + v5 reject
    assert_eq!(
        lower_declaration_restriction(&json!("cant_be_blocked_by_power_less"), 6).unwrap(),
        DeclarationRestriction::CantBeBlockedByPowerLess
    );
    assert!(lower_declaration_restriction(&json!("cant_be_blocked_by_power_less"), 5).is_err());

    // 2. intrinsic-minimum-blockers-v1 (count=3, count=6) -> MinimumBlockers
    let mut min3 = static_ability(
        "oracle-1",
        TEMPLATE_MINIMUM_BLOCKERS,
        "block",
        "source_option",
        empty_pred(json!(null), json!([])),
        empty_pred(json!(null), json!([])),
        json!(null),
        true,
    );
    min3.handlers[0]["fragment"]["value"]["mode"] = json!("minimum_option_uses");
    min3.handlers[0]["fragment"]["value"]["count"] = json!(3);
    assert!(lower_combat_restriction(&ctx_v5, &min3).is_err());
    assert!(matches!(
        lower_combat_restriction(&ctx_v6, &min3).unwrap().unwrap(),
        AbilityKind::QualifiedContinuous { modifier }
            if modifier.declaration_rules == vec![DeclarationRestriction::MinimumBlockers { minimum: 3 }]
    ));

    let mut min6 = min3.clone();
    min6.handlers[0]["fragment"]["value"]["count"] = json!(6);
    assert!(matches!(
        lower_combat_restriction(&ctx_v6, &min6).unwrap().unwrap(),
        AbilityKind::QualifiedContinuous { modifier }
            if modifier.declaration_rules == vec![DeclarationRestriction::MinimumBlockers { minimum: 6 }]
    ));

    // Adjacent rejects: count=1, count=0, filtered subject
    let mut min1 = min3.clone();
    min1.handlers[0]["fragment"]["value"]["count"] = json!(1);
    assert!(lower_combat_restriction(&ctx_v6, &min1).is_err());
    let mut min0 = min3.clone();
    min0.handlers[0]["fragment"]["value"]["count"] = json!(0);
    assert!(lower_combat_restriction(&ctx_v6, &min0).is_err());
    let mut filtered = min3;
    filtered.handlers[0]["fragment"]["value"]["subject"]["colors_any"] = json!(["G"]);
    assert!(lower_combat_restriction(&ctx_v6, &filtered).is_err());
}

#[test]
fn lowers_wave8_temporary_declaration_requirements() {
    assert_eq!(
        lower_declaration_restriction(&json!("block_this_turn"), 6).unwrap(),
        DeclarationRestriction::BlockEachCombatIfAble
    );
    assert!(lower_declaration_restriction(&json!("block_this_turn"), 5).is_err());

    assert_eq!(
        lower_declaration_restriction(
            &json!("source_must_be_blocked_each_combat_this_turn"),
            6
        )
        .unwrap(),
        DeclarationRestriction::MustBeBlockedIfAble
    );
    assert!(
        lower_declaration_restriction(
            &json!("source_must_be_blocked_each_combat_this_turn"),
            5
        )
        .is_err()
    );

    assert_eq!(
        lower_declaration_restriction(
            &json!({ "kind": "all_able_blockers", "schema_version": 1 }),
            6
        )
        .unwrap(),
        DeclarationRestriction::MustBeBlockedByAllIfAble
    );
    assert!(
        lower_declaration_restriction(
            &json!({ "kind": "all_able_blockers", "schema_version": 1 }),
            5
        )
        .is_err()
    );
    assert!(
        lower_declaration_restriction(
            &json!({ "kind": "all_able_blockers", "schema_version": 2 }),
            6
        )
        .is_err()
    );
    assert!(
        lower_declaration_restriction(
            &json!({ "kind": "all_able_blockers", "schema_version": 1, "extra": true }),
            6
        )
        .is_err()
    );

    for ver in 1..=3 {
        assert_eq!(
            lower_declaration_restriction(
                &json!({ "kind": "attack_each_combat_this_turn", "schema_version": ver }),
                6
            )
            .unwrap(),
            DeclarationRestriction::AttackEachCombatIfAble
        );
    }
    // v4 ("attacks you this turn if able", Alluring Siren) must stay fail-closed.
    assert!(
        lower_declaration_restriction(
            &json!({ "kind": "attack_each_combat_this_turn", "schema_version": 4 }),
            6
        )
        .is_err()
    );
    assert!(
        lower_declaration_restriction(
            &json!({ "kind": "attack_each_combat_this_turn", "schema_version": 1 }),
            5
        )
        .is_err()
    );
    assert!(
        lower_declaration_restriction(
            &json!({ "kind": "attack_each_combat_this_turn", "schema_version": 1, "extra": 1 }),
            6
        )
        .is_err()
    );
}

#[test]
fn lowers_multi_handler_compound_declaration_without_provenance_template_id() {
    let (record, program) = make_record();
    let ctx = LoweringContext::new(&record, &program, 6);

    // Marang River Prowler / Changeling Outcast / Tormented Soul shape:
    // two handlers with no provenance template_id.
    let unblockable_cant_block = AbilityIR {
        key: "oracle-1:static:front:n1".into(),
        face_id: Some("front".into()),
        event: EVENT.into(),
        active_zone: "battlefield".into(),
        trust_level: "trusted".into(),
        coverage: COVERAGE_BLOCK.iter().map(|s| (*s).to_string()).collect(),
        capability_dependencies: vec![CAPABILITY.into()],
        provenance: json!({}),
        handlers: vec![
            json!({
                "handler_id": HANDLER,
                "schema_version": 1,
                "event": EVENT,
                "fragment": {
                    "kind": "declaration_restriction",
                    "value": {
                        "template_id": TEMPLATE_BLOCK_PROHIBITION,
                        "scope": "self",
                        "mode": "prohibit",
                        "count": 0,
                        "declarations": ["block"],
                        "condition": null,
                        "applies_when_condition": true,
                        "option_relation": null,
                        "includes_planeswalkers": false,
                        "subject": empty_pred(json!(null), json!([])),
                        "opposing": empty_pred(json!(null), json!([])),
                        "matching": empty_pred(json!(null), json!([])),
                    }
                }
            }),
            json!({
                "handler_id": HANDLER,
                "schema_version": 1,
                "event": EVENT,
                "fragment": {
                    "kind": "declaration_restriction",
                    "value": {
                        "template_id": TEMPLATE_UNBLOCKABLE,
                        "scope": "source_option",
                        "mode": "prohibit",
                        "count": 0,
                        "declarations": ["block"],
                        "condition": null,
                        "applies_when_condition": true,
                        "option_relation": null,
                        "includes_planeswalkers": false,
                        "subject": empty_pred(json!(null), json!([])),
                        "opposing": empty_pred(json!(null), json!([])),
                        "matching": empty_pred(json!(null), json!([])),
                    }
                }
            }),
        ],
        ..AbilityIR::default()
    };
    match lower_combat_restriction(&ctx, &unblockable_cant_block).unwrap() {
        Some(AbilityKind::QualifiedContinuous { modifier }) => {
            assert_eq!(
                modifier.declaration_rules,
                vec![
                    DeclarationRestriction::CantBlock,
                    DeclarationRestriction::CantBeBlocked,
                ]
            );
        }
        other => panic!("unexpected compound lowering: {other:?}"),
    }

    // Khârn the Betrayer / Iron Golem / Relentless Raptor shape.
    let attack_and_block = AbilityIR {
        key: "oracle-1:static:front:n2".into(),
        face_id: Some("front".into()),
        event: EVENT.into(),
        active_zone: "battlefield".into(),
        trust_level: "trusted".into(),
        coverage: COVERAGE_PARTICIPATION
            .iter()
            .map(|s| (*s).to_string())
            .collect(),
        capability_dependencies: vec![CAPABILITY.into()],
        provenance: json!({}),
        handlers: vec![
            json!({
                "handler_id": HANDLER_REQUIREMENT,
                "schema_version": 1,
                "event": EVENT,
                "fragment": {
                    "kind": "declaration_requirement",
                    "value": {
                        "template_id": TEMPLATE_ATTACK_EACH_COMBAT,
                        "declaration": "attack",
                        "kind": "attack_each_combat",
                    }
                }
            }),
            json!({
                "handler_id": HANDLER_REQUIREMENT,
                "schema_version": 1,
                "event": EVENT,
                "fragment": {
                    "kind": "declaration_requirement",
                    "value": {
                        "template_id": TEMPLATE_BLOCK_EACH_COMBAT,
                        "declaration": "block",
                        "kind": "block_each_combat",
                    }
                }
            }),
        ],
        ..AbilityIR::default()
    };
    match lower_combat_restriction(&ctx, &attack_and_block).unwrap() {
        Some(AbilityKind::QualifiedContinuous { modifier }) => {
            assert_eq!(
                modifier.declaration_rules,
                vec![
                    DeclarationRestriction::AttackEachCombatIfAble,
                    DeclarationRestriction::BlockEachCombatIfAble,
                ]
            );
        }
        other => panic!("unexpected compound requirement lowering: {other:?}"),
    }

    // Tetsuko Umezawa global template must stay fail-closed.
    let unsupported = AbilityIR {
        key: "oracle-1:static:front:n3".into(),
        face_id: Some("front".into()),
        event: EVENT.into(),
        active_zone: "battlefield".into(),
        trust_level: "trusted".into(),
        coverage: COVERAGE_BLOCK.iter().map(|s| (*s).to_string()).collect(),
        capability_dependencies: vec![CAPABILITY.into()],
        provenance: json!({}),
        handlers: vec![
            json!({
                "handler_id": HANDLER,
                "schema_version": 1,
                "event": EVENT,
                "fragment": {
                    "kind": "declaration_restriction",
                    "value": {
                        "template_id": "controller-stat-unblockable-v1",
                        "scope": "global",
                        "mode": "prohibit",
                        "count": 0,
                        "declarations": ["block"],
                        "condition": null,
                        "applies_when_condition": true,
                        "option_relation": null,
                        "includes_planeswalkers": false,
                        "subject": empty_pred(json!(null), json!([])),
                        "opposing": empty_pred(json!(null), json!([])),
                        "matching": empty_pred(json!(null), json!([])),
                    }
                }
            }),
            json!({
                "handler_id": HANDLER,
                "schema_version": 1,
                "event": EVENT,
                "fragment": {
                    "kind": "declaration_restriction",
                    "value": {
                        "template_id": "controller-stat-unblockable-v1",
                        "scope": "global",
                        "mode": "prohibit",
                        "count": 0,
                        "declarations": ["block"],
                        "condition": null,
                        "applies_when_condition": true,
                        "option_relation": null,
                        "includes_planeswalkers": false,
                        "subject": empty_pred(json!(null), json!([])),
                        "opposing": empty_pred(json!(null), json!([])),
                        "matching": empty_pred(json!(null), json!([])),
                    }
                }
            }),
        ],
        ..AbilityIR::default()
    };
    assert!(lower_combat_restriction(&ctx, &unsupported).is_err());
}

#[test]
fn lowers_controller_battlefield_block_unless_and_block_if() {
    let (record, program) = make_record();
    let ctx = LoweringContext::new(&record, &program, 6);

    let pred_with = |overrides: &[(&str, Value)]| {
        let mut p = empty_pred(json!(null), json!([]));
        let obj = p.as_object_mut().unwrap();
        for (k, v) in overrides {
            obj.insert((*k).to_string(), v.clone());
        }
        p
    };

    // Mindless Null: can't block unless you control a Vampire.
    let mindless = static_ability(
        "oracle-1",
        TEMPLATE_CONTROLLER_BLOCK_UNLESS,
        "block",
        "self",
        empty_pred(json!(null), json!([])),
        empty_pred(json!(null), json!([])),
        json!({
            "kind": "battlefield_count",
            "player": "source_controller",
            "exclude_source": false,
            "minimum": 1,
            "maximum": null,
            "compare_player": null,
            "predicates_any": [pred_with(&[("subtypes_any", json!(["Vampire"]))])]
        }),
        false,
    );
    match lower_combat_restriction(&ctx, &mindless).unwrap() {
        Some(AbilityKind::QualifiedContinuous { modifier }) => {
            assert_eq!(modifier.declaration_rules, vec![DeclarationRestriction::CantBlock]);
            match modifier.condition {
                Some(PublicCondition::QuantityAtMost { quantity, maximum }) => {
                    assert_eq!(maximum, 0);
                    assert!(!quantity.predicate.exclude_source);
                    assert_eq!(quantity.predicate.subtypes_any, vec!["vampire".to_string()]);
                }
                other => panic!("unexpected condition: {other:?}"),
            }
        }
        other => panic!("unexpected lowering: {other:?}"),
    }

    // Howlpack Wolf: multi-predicate Wolf/Werewolf + exclude_source.
    let howlpack = static_ability(
        "oracle-1",
        TEMPLATE_CONTROLLER_BLOCK_UNLESS,
        "block",
        "self",
        empty_pred(json!(null), json!([])),
        empty_pred(json!(null), json!([])),
        json!({
            "kind": "battlefield_count",
            "player": "source_controller",
            "exclude_source": true,
            "minimum": 1,
            "maximum": null,
            "compare_player": null,
            "predicates_any": [
                pred_with(&[("subtypes_any", json!(["Wolf"]))]),
                pred_with(&[("subtypes_any", json!(["Werewolf"]))])
            ]
        }),
        false,
    );
    match lower_combat_restriction(&ctx, &howlpack).unwrap() {
        Some(AbilityKind::QualifiedContinuous { modifier }) => {
            assert_eq!(modifier.declaration_rules, vec![DeclarationRestriction::CantBlock]);
            match modifier.condition {
                Some(PublicCondition::QuantityAtMost { quantity, maximum }) => {
                    assert_eq!(maximum, 0);
                    assert!(quantity.predicate.exclude_source);
                    assert_eq!(
                        quantity.predicate.subtypes_any,
                        vec!["wolf".to_string(), "werewolf".to_string()]
                    );
                }
                other => panic!("unexpected condition: {other:?}"),
            }
        }
        other => panic!("unexpected lowering: {other:?}"),
    }

    // Veteran Brawlers / Branded Brawlers: can't block if you control an untapped land.
    let brawlers = static_ability(
        "oracle-1",
        TEMPLATE_CONTROLLER_BLOCK_IF,
        "block",
        "self",
        empty_pred(json!(null), json!([])),
        empty_pred(json!(null), json!([])),
        json!({
            "kind": "battlefield_count",
            "player": "source_controller",
            "exclude_source": false,
            "minimum": 1,
            "maximum": null,
            "compare_player": null,
            "predicates_any": [
                pred_with(&[
                    ("types_any", json!(["Land"])),
                    ("tapped", json!(false)),
                ])
            ]
        }),
        true,
    );
    match lower_combat_restriction(&ctx, &brawlers).unwrap() {
        Some(AbilityKind::QualifiedContinuous { modifier }) => {
            assert_eq!(modifier.declaration_rules, vec![DeclarationRestriction::CantBlock]);
            match modifier.condition {
                Some(PublicCondition::QuantityAtLeast {
                    quantity, minimum, ..
                }) => {
                    assert_eq!(minimum, 1);
                    assert_eq!(quantity.predicate.types_any, vec![CardType::Land]);
                    assert_eq!(quantity.predicate.tapped, Some(false));
                }
                other => panic!("unexpected condition: {other:?}"),
            }
        }
        other => panic!("unexpected lowering: {other:?}"),
    }

    // Mogg Toady / Monstrous Hound / Goblin Goon (compare_player != null) stay fail-closed.
    let compared = static_ability(
        "oracle-1",
        TEMPLATE_CONTROLLER_BLOCK_UNLESS,
        "block",
        "self",
        empty_pred(json!(null), json!([])),
        empty_pred(json!(null), json!([])),
        json!({
            "kind": "battlefield_count",
            "player": "source_controller",
            "exclude_source": false,
            "minimum": 1,
            "maximum": null,
            "compare_player": "defending_player",
            "predicates_any": [pred_with(&[("types_any", json!(["Creature"]))])]
        }),
        false,
    );
    assert!(lower_combat_restriction(&ctx, &compared).is_err());
}

#[test]
fn validates_source_block_pair_shape_and_v6_gate() {
    let prohibition = json!({ "schema_version": 1, "kind": "source_block_pair" });
    let requirement = json!({ "schema_version": 2, "kind": "source_block_pair", "required": true });

    // v6 gate: schema version < 6 rejects both roles explicitly.
    for spec in [&prohibition, &requirement] {
        let err = lower_declaration_restriction(spec, 5)
            .expect_err("source_block_pair must require schema version 6");
        assert!(
            err.to_string().contains("schema version 6"),
            "unexpected v5 error: {err}"
        );
    }

    for (spec, required) in [(&prohibition, false), (&requirement, true)] {
        assert_eq!(
            lower_declaration_restriction(spec, 6).unwrap(),
            DeclarationRestriction::SourceBlockPair { required }
        );
    }

    // Adjacent allowed block restrictions remain unaffected.
    assert_eq!(
        lower_declaration_restriction(&json!("cant_block"), 6).unwrap(),
        DeclarationRestriction::CantBlock
    );
    assert_eq!(
        lower_declaration_restriction(&json!("block_this_turn"), 6).unwrap(),
        DeclarationRestriction::BlockEachCombatIfAble
    );
    assert_eq!(
        lower_declaration_restriction(&json!("be_blocked_this_turn"), 6).unwrap(),
        DeclarationRestriction::MustBeBlockedIfAble
    );

    // Malformed shapes reject strictly.
    let malformed = [
        json!({ "schema_version": 1, "kind": "source_block_pair", "required": false }),
        json!({ "schema_version": 1, "kind": "source_block_pair", "required": true }),
        json!({ "schema_version": 2, "kind": "source_block_pair" }),
        json!({ "schema_version": 2, "kind": "source_block_pair", "required": false }),
        json!({ "schema_version": 2, "kind": "source_block_pair", "required": 1 }),
        json!({ "schema_version": 3, "kind": "source_block_pair", "required": true }),
        json!({ "schema_version": 1, "kind": "source_block_pair", "extra": true }),
    ];
    for bad in malformed {
        let err = lower_declaration_restriction(&bad, 6)
            .expect_err("malformed source_block_pair must reject");
        assert!(
            !err.to_string().contains("runtime declaration rule"),
            "malformed shape bypassed schema check for {bad}: {err}"
        );
    }
}

#[test]
fn lowers_public_state_attack_block_if_and_unless() {
    let (record, program) = make_record();
    let ctx_v5 = LoweringContext::new(&record, &program, 5);
    let ctx_v6 = LoweringContext::new(&record, &program, 6);
    let make_ab = |template: &str, applies_when: bool, condition: Value| {
        let mut ability = static_ability(
            "oracle-1",
            template,
            "attack",
            "self",
            empty_pred(json!(null), json!([])),
            empty_pred(json!(null), json!([])),
            condition,
            applies_when,
        );
        ability.coverage = COVERAGE_PARTICIPATION.iter().map(|s| (*s).to_string()).collect();
        ability.handlers[0]["fragment"]["value"]["declarations"] = json!(["attack", "block"]);
        ability
    };

    // Wirecat: attack/block prohibited if an enchantment is on the battlefield.
    let wirecat = make_ab(
        TEMPLATE_PUBLIC_STATE_ATTACK_BLOCK_IF,
        true,
        json!({
            "kind": "query_count_at_least",
            "amount": 1,
            "counter_name": null,
            "predicate": null,
            "quantity": {
                "scope": "all_zones",
                "exclude_source": false,
                "exclude_attached_object": false,
                "counter_name": null,
                "query": {
                    "zones": ["battlefield"],
                    "types_all": ["enchantment"],
                    "types_any": [],
                    "subtypes_all": []
                }
            }
        }),
    );
    assert!(lower_combat_restriction(&ctx_v5, &wirecat).is_err());
    match lower_combat_restriction(&ctx_v6, &wirecat).unwrap().unwrap() {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert_eq!(
                modifier.declaration_rules,
                vec![
                    DeclarationRestriction::CantAttack,
                    DeclarationRestriction::CantBlock,
                ]
            );
            assert!(matches!(
                modifier.condition,
                Some(PublicCondition::QuantityAtLeast { minimum: 1, .. })
            ));
        }
        other => panic!("unexpected ability kind: {other:?}"),
    }

    // Oketra the True: unless you control >= 3 other creatures.
    let oketra = make_ab(
        TEMPLATE_PUBLIC_STATE_ATTACK_BLOCK_UNLESS,
        false,
        json!({
            "kind": "query_count_at_least",
            "amount": 3,
            "counter_name": null,
            "predicate": null,
            "quantity": {
                "scope": "controller_zone",
                "exclude_source": true,
                "exclude_attached_object": false,
                "counter_name": null,
                "query": {
                    "zones": ["battlefield"],
                    "types_all": ["creature"],
                    "types_any": [],
                    "subtypes_all": []
                }
            }
        }),
    );
    match lower_combat_restriction(&ctx_v6, &oketra).unwrap().unwrap() {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert_eq!(
                modifier.declaration_rules,
                vec![
                    DeclarationRestriction::CantAttack,
                    DeclarationRestriction::CantBlock,
                ]
            );
            assert!(matches!(
                modifier.condition,
                Some(PublicCondition::QuantityAtMost { maximum: 2, .. })
            ));
        }
        other => panic!("unexpected ability kind: {other:?}"),
    }

    // Hazoret the Fervent: unless hand count <= 1 (prohibited when hand >= 2).
    let hazoret = make_ab(
        TEMPLATE_PUBLIC_STATE_ATTACK_BLOCK_UNLESS,
        false,
        json!({
            "kind": "controller_hand_count_at_most",
            "amount": 1,
            "counter_name": null
        }),
    );
    match lower_combat_restriction(&ctx_v6, &hazoret).unwrap().unwrap() {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert!(matches!(
                modifier.condition,
                Some(PublicCondition::QuantityAtLeast {
                    minimum: 2,
                    ref quantity,
                    ..
                }) if quantity.domain == QueryDomain::ControllerHandCount
            ));
        }
        other => panic!("unexpected ability kind: {other:?}"),
    }

    // Slumbering Dragon: unless 5+ +1/+1 counters (prohibited when <= 4).
    let dragon = make_ab(
        TEMPLATE_PUBLIC_STATE_ATTACK_BLOCK_UNLESS,
        false,
        json!({
            "kind": "source_counter_at_least",
            "amount": 5,
            "counter_name": "+1/+1"
        }),
    );
    match lower_combat_restriction(&ctx_v6, &dragon).unwrap().unwrap() {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert!(matches!(
                modifier.condition,
                Some(PublicCondition::QuantityAtMost {
                    maximum: 4,
                    ref quantity,
                }) if matches!(quantity.domain, QueryDomain::SourceCounter { counter: CounterKind::PlusOnePlusOne })
            ));
        }
        other => panic!("unexpected ability kind: {other:?}"),
    }

    // Relic Golem (opponent_zones graveyard) must stay rejected (multiplayer max semantics).
    let relic_golem = make_ab(
        TEMPLATE_PUBLIC_STATE_ATTACK_BLOCK_UNLESS,
        false,
        json!({
            "kind": "query_count_at_least",
            "amount": 8,
            "counter_name": null,
            "predicate": null,
            "quantity": {
                "scope": "opponent_zones",
                "exclude_source": false,
                "exclude_attached_object": false,
                "counter_name": null,
                "query": {
                    "zones": ["graveyard"],
                    "types_all": [],
                    "types_any": [],
                    "subtypes_all": []
                }
            }
        }),
    );
    assert!(lower_combat_restriction(&ctx_v6, &relic_golem).is_err());
}

#[test]
fn conditional_evasion_checks_defender_and_live_controller_predicates() {
    let (record, program) = make_record();
    let ctx = LoweringContext::new(&record, &program, 6);
    let older = LoweringContext::new(&record, &program, 5);
    let make = |template: &str, cond: Value| static_ability(
        "oracle-1", template, "block", "source_option",
        empty_pred(Value::Null, json!([])), empty_pred(Value::Null, json!([])), cond, true,
    );
    for (name, kind, tapped) in [
        ("Artifact", CardType::Artifact, None),
        ("Enchantment", CardType::Enchantment, None),
        ("Land", CardType::Land, Some(false)),
    ] {
        let mut filter = empty_pred(Value::Null, json!([]));
        filter["types_any"] = json!([name]);
        filter["tapped"] = json!(tapped);
        let cond = json!({
            "kind":"battlefield_count", "player":"defending_player", "minimum":1,
            "maximum":null, "exclude_source":false, "compare_player":null, "predicates_any":[filter]
        });
        let ab = make(TEMPLATE_DEFENDER_EVASION, cond.clone());
        let Some(AbilityKind::QualifiedContinuous { modifier }) =
            lower_combat_restriction(&ctx, &ab).unwrap() else { panic!("missing rule") };
        assert_eq!(modifier.declaration_rules, vec![DeclarationRestriction::CantBeBlockedWhileDefendingPlayerControls {
            predicates_any: vec![ObjectPredicate {
                zones: vec![Zone::Battlefield], types_all: vec![kind], tapped, ..ObjectPredicate::default()
            }],
            minimum: 1, blocker_filter: None,
        }]);
        assert!(lower_combat_restriction(&older, &ab).is_err());
        for (field, replacement) in [("player", json!("opponent")), ("minimum", json!(2)), ("extra", json!(false))] {
            let mut wrong = cond.clone();
            wrong[field] = replacement;
            assert!(lower_combat_restriction(&ctx, &make(TEMPLATE_DEFENDER_EVASION, wrong)).is_err());
        }
        let mut wrong = cond;
        wrong["predicates_any"][0]["tapped"] = json!(true);
        assert!(lower_combat_restriction(&ctx, &make(TEMPLATE_DEFENDER_EVASION, wrong)).is_err());
    }
    for (cond, minimum) in [
        (json!({"amount":2,"counter_name":null,"kind":"controller_draw_count_at_least","schema_version":1}), 2),
        (json!({"amount":1,"counter_name":null,"kind":"controller_instant_sorcery_cast_count_at_least","schema_version":1}), 1),
        (json!({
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
                    "token": false,
                    "types_all": [],
                    "types_any": [],
                    "zones": [
                        "graveyard"
                    ]
                },
                "reduction": "object_count",
                "schema_version": 2,
                "scope": "controller_zone"
            },
            "schema_version": 2
        }), 7),
        (json!({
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
                    "attacking": null,
                    "blocking": null,
                    "counter_name": null,
                    "enchanted": true,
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
        }), 0),
    ] {
        let ab = make(TEMPLATE_PUBLIC_STATE_EVASION_AS_LONG_AS, cond.clone());
        let Some(AbilityKind::QualifiedContinuous { modifier }) =
            lower_combat_restriction(&ctx, &ab).unwrap() else { panic!("missing rule") };
        assert_eq!(modifier.declaration_rules, vec![DeclarationRestriction::CantBeBlocked]);
        match modifier.condition.unwrap() {
            PublicCondition::QuantityAtLeast { minimum: n, quantity, .. } => {
                assert_eq!(minimum, n);
                match minimum {
                    2 => assert!(matches!(quantity.domain, QueryDomain::TurnHistory(TurnMetric::CardsDrawn { scope: ZoneScope::Controller }))),
                    1 => assert!(matches!(quantity.domain, QueryDomain::TurnHistory(TurnMetric::InstantOrSorcerySpellsCast { scope: ZoneScope::Controller }))),
                    7 => {
                        assert_eq!(quantity.domain, QueryDomain::Graveyard { scope: ZoneScope::Controller });
                        assert_eq!(quantity.predicate.token, Some(false));
                    }
                    _ => panic!("unexpected threshold"),
                }
            }
            PublicCondition::ObjectMatches { predicate, .. } if minimum == 0 => {
                assert_eq!(predicate.state_predicate.unwrap().enchanted, Some(true));
            }
            _ => panic!("unexpected condition"),
        }
        assert!(lower_combat_restriction(&older, &ab).is_err());
        let mut wrong = cond;
        wrong["amount"] = json!(3);
        assert!(lower_combat_restriction(&ctx, &make(TEMPLATE_PUBLIC_STATE_EVASION_AS_LONG_AS, wrong)).is_err());
    }
}

#[test]
fn lowers_public_state_evasion_if_supported_conditions() {
    let (record, program) = make_record();
    let ctx_v5 = LoweringContext::new(&record, &program, 5);
    let ctx_v6 = LoweringContext::new(&record, &program, 6);
    let make_evasion = |condition: Value| {
        static_ability(
            "oracle-1",
            TEMPLATE_PUBLIC_STATE_EVASION_IF,
            "block",
            "source_option",
            empty_pred(json!(null), json!([])),
            empty_pred(json!(null), json!([])),
            condition,
            true,
        )
    };

    // Illvoi Infiltrator: 2+ spells cast this turn.
    let illvoi = make_evasion(json!({
        "kind": "controller_spell_cast_count_at_least",
        "amount": 2,
        "counter_name": null
    }));
    assert!(lower_combat_restriction(&ctx_v5, &illvoi).is_err());
    match lower_combat_restriction(&ctx_v6, &illvoi).unwrap().unwrap() {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert_eq!(modifier.declaration_rules, vec![DeclarationRestriction::CantBeBlocked]);
            assert!(matches!(
                modifier.condition,
                Some(PublicCondition::QuantityAtLeast {
                    minimum: 2,
                    ref quantity,
                    ..
                }) if matches!(quantity.domain, QueryDomain::TurnHistory(TurnMetric::SpellsCast { scope: ZoneScope::Controller }))
            ));
        }
        other => panic!("unexpected ability kind: {other:?}"),
    }

    // Nimble Brigand: committed a crime this turn.
    let brigand = make_evasion(json!({
        "kind": "public_fact_at_least",
        "fact": "controller_committed_crime_this_turn",
        "fact_parameter": null,
        "amount": 1,
        "counter_name": null,
        "predicate": null,
        "quantity": null
    }));
    match lower_combat_restriction(&ctx_v6, &brigand).unwrap().unwrap() {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert!(matches!(
                modifier.condition,
                Some(PublicCondition::QuantityAtLeast {
                    minimum: 1,
                    ref quantity,
                    ..
                }) if matches!(quantity.domain, QueryDomain::TurnHistory(TurnMetric::CommittedCrime { scope: ZoneScope::Controller }))
            ));
        }
        other => panic!("unexpected ability kind: {other:?}"),
    }

    // Fugitive Droid: artifact entered this turn.
    let droid = make_evasion(json!({
        "kind": "public_fact_at_least",
        "fact": "controller_artifacts_entered_this_turn",
        "fact_parameter": null,
        "amount": 1,
        "counter_name": null,
        "predicate": null,
        "quantity": null
    }));
    match lower_combat_restriction(&ctx_v6, &droid).unwrap().unwrap() {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert!(matches!(
                modifier.condition,
                Some(PublicCondition::QuantityAtLeast {
                    minimum: 1,
                    ref quantity,
                    ..
                }) if matches!(quantity.domain, QueryDomain::TurnHistory(TurnMetric::PermanentsEntered { scope: ZoneScope::Controller, card_type: Some(CardType::Artifact), exclude_lands: false }))
            ));
        }
        other => panic!("unexpected ability kind: {other:?}"),
    }

    // Geordi La Forge: control a Spacecraft.
    let geordi = make_evasion(json!({
        "kind": "query_count_at_least",
        "amount": 1,
        "counter_name": null,
        "predicate": null,
        "quantity": {
            "scope": "controller_zone",
            "exclude_source": false,
            "exclude_attached_object": false,
            "counter_name": null,
            "query": {
                "zones": ["battlefield"],
                "types_all": ["artifact"],
                "types_any": [],
                "subtypes_all": ["spacecraft"]
            }
        }
    }));
    assert!(lower_combat_restriction(&ctx_v6, &geordi).is_ok());

    // Unknown fact must reject.
    let unknown = make_evasion(json!({
        "kind": "public_fact_at_least",
        "fact": "controller_unknown_fact",
        "fact_parameter": null,
        "amount": 1,
        "counter_name": null,
        "predicate": null,
        "quantity": null
    }));
    assert!(lower_combat_restriction(&ctx_v6, &unknown).is_err());
}

#[test]
fn defending_player_battlefield_attack_if_lowers_to_zero_max_bound() {
    let (record, program) = make_record();
    let ctx_v6 = LoweringContext::new(&record, &program, 6);
    let make_ability = |minimum: u32, maximum: Value, pred: Value| {
        static_ability(
            "oracle-1",
            TEMPLATE_DEFENDING_BATTLEFIELD_ATTACK_IF,
            "attack",
            "self",
            empty_pred(json!(null), json!([])),
            empty_pred(json!(null), json!([])),
            json!({
                "kind": "battlefield_count",
                "player": "defending_player",
                "predicates_any": [pred],
                "minimum": minimum,
                "maximum": maximum,
                "exclude_source": false,
                "compare_player": null
            }),
            true,
        )
    };

    // Mogg Jailer: untapped creature with power <= 2.
    let mut jailer_pred = empty_pred(
        json!({"stat": "power", "operator": "le", "operand": "fixed", "value": 2}),
        json!([]),
    );
    jailer_pred["types_any"] = json!(["Creature"]);
    jailer_pred["tapped"] = json!(false);
    let jailer = make_ability(1, Value::Null, jailer_pred);
    match lower_combat_restriction(&ctx_v6, &jailer).unwrap().unwrap() {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert_eq!(modifier.declaration_rules.len(), 1);
            assert!(matches!(
                &modifier.declaration_rules[0],
                DeclarationRestriction::CantAttackUnlessDefendingPlayerControls {
                    predicates_any,
                    minimum: 0,
                    maximum: Some(0),
                } if predicates_any.len() == 1
                    && predicates_any[0].types_any == vec![CardType::Creature]
                    && predicates_any[0].tapped == Some(false)
                    && predicates_any[0].power == Some(PowerBound::AtMost(2))
            ));
        }
        other => panic!("unexpected ability kind: {other:?}"),
    }

    // Veteran Brawlers / Branded Brawlers: untapped land.
    let mut land_pred = empty_pred(json!(null), json!([]));
    land_pred["types_any"] = json!(["Land"]);
    land_pred["tapped"] = json!(false);
    let brawlers = make_ability(1, Value::Null, land_pred.clone());
    assert!(lower_combat_restriction(&ctx_v6, &brawlers).is_ok());

    // Reject unsupported minimum > 1 or non-null maximum for attack-if inversion.
    assert!(lower_combat_restriction(&ctx_v6, &make_ability(2, Value::Null, land_pred.clone())).is_err());
    assert!(lower_combat_restriction(&ctx_v6, &make_ability(1, json!(1), land_pred)).is_err());
}

#[test]
fn cast_creature_spell_attack_unless_lowers_to_turn_history_guard() {
    let (record, program) = make_record();
    let ctx_v6 = LoweringContext::new(&record, &program, 6);
    let make_ability = |fact: &str| {
        static_ability(
            "oracle-1",
            TEMPLATE_CAST_CREATURE_ATTACK_UNLESS,
            "attack",
            "self",
            empty_pred(json!(null), json!([])),
            empty_pred(json!(null), json!([])),
            json!({
                "kind": "turn_history",
                "fact": fact,
                "player": "source_controller"
            }),
            false,
        )
    };

    let cohort = make_ability("cast_creature_spell");
    match lower_combat_restriction(&ctx_v6, &cohort).unwrap().unwrap() {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert_eq!(modifier.declaration_rules, vec![DeclarationRestriction::CantAttack]);
            assert!(matches!(
                modifier.condition,
                Some(PublicCondition::QuantityAtMost {
                    quantity: QueryQuantity {
                        domain: QueryDomain::TurnHistory(TurnMetric::CreatureSpellsCast {
                            scope: ZoneScope::Controller,
                        }),
                        ..
                    },
                    maximum: 0,
                })
            ));
        }
        other => panic!("unexpected ability kind: {other:?}"),
    }

    // Fact mismatch must fail closed.
    assert!(lower_combat_restriction(&ctx_v6, &make_ability("cast_noncreature_spell")).is_err());
}

#[test]
fn lowers_ignore_defender_permission_self_target_and_combined_stats() {
    let (record, program) = make_record();
    let ctx_v5 = LoweringContext::new(&record, &program, 5);
    let ctx_v6 = LoweringContext::new(&record, &program, 6);

    let self_pure = json!({
        "card": "$source.zone_object",
        "keywords": [],
        "op": "apply_source_characteristics_until_end_of_turn",
        "permission": "ignore_defender",
        "power": 0,
        "schema_version": 3,
        "toughness": 0
    });
    assert_eq!(
        try_lower_ignore_defender_permission(&ctx_v6, &self_pure, &[])
            .unwrap()
            .unwrap(),
        vec![Operation::GrantSelfDeclarationRestriction {
            restriction: DeclarationRestriction::CanAttackWithDefender,
        }]
    );
    // Requires schema v6.
    assert!(try_lower_ignore_defender_permission(&ctx_v5, &self_pure, &[]).is_err());
    // Self permission must not carry targets.
    assert!(
        try_lower_ignore_defender_permission(
            &ctx_v6,
            &self_pure,
            &[TargetRequirement::Creature]
        )
        .is_err()
    );

    let target_pure = json!({
        "card": "$target.0",
        "keywords": [],
        "op": "apply_source_characteristics_until_end_of_turn",
        "permission": "ignore_defender",
        "power": 0,
        "schema_version": 3,
        "toughness": 0
    });
    let defender_creature = TargetRequirement::Object {
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Creature],
            keywords_all: vec![Keyword::Defender],
            ..ObjectPredicate::default()
        },
    };
    assert_eq!(
        try_lower_ignore_defender_permission(&ctx_v6, &target_pure, &[defender_creature])
            .unwrap()
            .unwrap(),
        vec![Operation::GrantDeclarationRestriction {
            target: 0,
            restriction: DeclarationRestriction::CanAttackWithDefender,
        }]
    );
    // Target permission without a target fails closed.
    assert!(try_lower_ignore_defender_permission(&ctx_v6, &target_pure, &[]).is_err());

    // Mobile Fort / Walking Wall shape: +3/-1 + ignore_defender.
    let self_pump = json!({
        "card": "$source.zone_object",
        "keywords": [],
        "op": "apply_source_characteristics_until_end_of_turn",
        "permission": "ignore_defender",
        "power": 3,
        "schema_version": 3,
        "toughness": -1
    });
    assert_eq!(
        try_lower_ignore_defender_permission(&ctx_v6, &self_pump, &[])
            .unwrap()
            .unwrap(),
        vec![
            Operation::ModifySource {
                modifier: Modifier {
                    granted_abilities: Vec::new(),
                    power: 3,
                    toughness: -1,
                    keywords: Vec::new(),
                    remove_keywords: Vec::new(),
                    protection: Vec::new(),
                },
            },
            Operation::GrantSelfDeclarationRestriction {
                restriction: DeclarationRestriction::CanAttackWithDefender,
            },
        ]
    );

    // Roving Keep shape: +2/+0, Trample, ignore_defender (schema_version 13).
    let self_pump_kw = json!({
        "card": "$source.zone_object",
        "keywords": ["Trample"],
        "op": "apply_source_characteristics_until_end_of_turn",
        "permission": "ignore_defender",
        "power": 2,
        "schema_version": 13,
        "toughness": 0
    });
    assert_eq!(
        try_lower_ignore_defender_permission(&ctx_v6, &self_pump_kw, &[])
            .unwrap()
            .unwrap(),
        vec![
            Operation::ModifySource {
                modifier: Modifier {
                    granted_abilities: Vec::new(),
                    power: 2,
                    toughness: 0,
                    keywords: vec![Keyword::Trample],
                    remove_keywords: Vec::new(),
                    protection: Vec::new(),
                },
            },
            Operation::GrantSelfDeclarationRestriction {
                restriction: DeclarationRestriction::CanAttackWithDefender,
            },
        ]
    );

    // Non-ignore_defender permission (e.g. Bill the Pony `use_toughness`) returns Ok(None).
    let use_toughness = json!({
        "card": "$target.0",
        "op": "apply_source_characteristics_until_end_of_turn",
        "permission": "use_toughness",
        "schema_version": 5
    });
    assert_eq!(
        try_lower_ignore_defender_permission(&ctx_v6, &use_toughness, &[]).unwrap(),
        None
    );

    // Unknown extra field fails closed.
    let extra_field = json!({
        "card": "$source.zone_object",
        "keywords": [],
        "op": "apply_source_characteristics_until_end_of_turn",
        "permission": "ignore_defender",
        "power": 0,
        "schema_version": 3,
        "toughness": 0,
        "factor": 2
    });
    assert!(try_lower_ignore_defender_permission(&ctx_v6, &extra_field, &[]).is_err());

    // Unexpected node schema_version fails closed.
    let bad_version = json!({
        "card": "$source.zone_object",
        "keywords": [],
        "op": "apply_source_characteristics_until_end_of_turn",
        "permission": "ignore_defender",
        "power": 0,
        "schema_version": 9,
        "toughness": 0
    });
    assert!(try_lower_ignore_defender_permission(&ctx_v6, &bad_version, &[]).is_err());
}
