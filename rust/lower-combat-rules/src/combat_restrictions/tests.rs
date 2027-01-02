//! Unit tests for combat restriction lowering.

use super::*;
use np_card_program::artifacts::object_predicate::{
    CombatStateFilter, ManaValueFilter, ToughnessBound,
};
use np_card_program::artifacts::quantity::{ConditionSubject, PublicCondition};
use np_card_program::artifacts::ManaColor;
use np_card_program::combat_spec::declaration::{
    ControllerCreatureStatRequirement, DefendingPlayerEvasion,
};
use np_card_program::combat_spec::restrictions::AttackTaxScope;
use np_lowering_input::input::AbilityIR;
use np_lowering_input::input::{CardProgram, CardRecord};
use serde_json::json;

fn empty_pred(stat: Value, keywords_none: Value) -> Value {
    json!({
        "types_any": [],
        "types_none": [],
        "supertypes_any": [],
        "supertypes_none": [],
        "subtypes_any": [],
        "subtypes_none": [],
        "colors_any": [],
        "colors_none": [],
        "keywords_any": [],
        "keywords_none": keywords_none,
        "token": null,
        "goaded": null,
        "stat": stat,
        "additional_stats": [],
        "tapped": null,
        "enchanted": null,
    })
}

fn static_ability(
    oracle_id: &str,
    template_id: &str,
    declaration: &str,
    scope: &str,
    subject: Value,
    opposing: Value,
    condition: Value,
    applies_when_condition: bool,
) -> AbilityIR {
    let coverage = if declaration == "attack" {
        COVERAGE_ATTACK
    } else {
        COVERAGE_BLOCK
    };
    AbilityIR {
        key: format!("{oracle_id}:static:front:n1"),
        face_id: Some("front".into()),
        event: EVENT.into(),
        active_zone: "battlefield".into(),
        trust_level: "trusted".into(),
        coverage: coverage.iter().map(|s| (*s).to_string()).collect(),
        capability_dependencies: vec![CAPABILITY.into()],
        provenance: json!({ "template_id": template_id }),
        handlers: vec![json!({
            "handler_id": HANDLER,
            "schema_version": 1,
            "event": EVENT,
            "fragment": {
                "kind": "declaration_restriction",
                "value": {
                    "template_id": template_id,
                    "declarations": [declaration],
                    "scope": scope,
                    "mode": "prohibit",
                    "count": 0,
                    "subject": subject,
                    "opposing": opposing,
                    "matching": empty_pred(json!(null), json!([])),
                    "condition": condition,
                    "applies_when_condition": applies_when_condition,
                    "option_relation": null,
                    "includes_planeswalkers": false,
                }
            }
        })],
        ..AbilityIR::default()
    }
}

#[test]
fn opponent_keywordless_blocking_preserves_both_participants() {
    let (record, program) = make_record();
    let ctx = LoweringContext::new(&record, &program, 6);
    let mut ability = static_ability("oracle-1", "opponent-keywordless-power-block-prohibition-v1",
        "block", "source_opponents", empty_pred(Value::Null, json!(["Flying","Reach"])),
        empty_pred(json!({"stat":"power","operator":"le","operand":"fixed","value":2}), json!([])),
        Value::Null, true);
    assert!(matches!(lower_combat_restriction(&ctx, &ability).unwrap().unwrap(),
        AbilityKind::QualifiedContinuous { modifier } if matches!(&modifier.base.recipients,
            RecipientBinding::Battlefield { predicate }
                if predicate.controller == ControllerRelation::Opponent
                    && predicate.keywords_none == [Keyword::Flying, Keyword::Reach])
            && matches!(modifier.declaration_rules.as_slice(), [DeclarationRestriction::CantBlockMatching { predicate }]
                if predicate.power == Some(PowerBound::AtMost(2)))));
    ability.handlers[0]["fragment"]["value"]["opposing"]["stat"]["operator"] = json!("gt");
    assert!(lower_combat_restriction(&ctx, &ability).is_err());
}

#[test]
fn attached_transform_prohibition_requires_all_three_authored_actions() {
    let (record, program) = make_record();
    let ctx = LoweringContext::new(&record, &program, 6);
    let mut ability = static_ability("oracle-1", "attached-attack-block-transform-prohibition-v1",
        "block", "attached", empty_pred(Value::Null, json!([])), empty_pred(Value::Null, json!([])),
        Value::Null, true);
    let fragment = &mut ability.handlers[0]["fragment"]["value"];
    fragment["declarations"] = json!(["attack","block"]);
    fragment["cant_transform"] = json!(true);
    assert!(matches!(lower_combat_restriction(&ctx, &ability).unwrap().unwrap(),
        AbilityKind::QualifiedContinuous { modifier }
            if matches!(modifier.base.recipients, RecipientBinding::AttachedObject { .. })
                && modifier.declaration_rules == [DeclarationRestriction::CantAttackOrBlock, DeclarationRestriction::CantTransform]));
    ability.handlers[0]["fragment"]["value"]["cant_transform"] = json!(false);
    assert!(lower_combat_restriction(&ctx, &ability).is_err());
}

#[test]
fn lowers_combat_power_filters_on_the_correct_participant() {
    let (record, program) = make_record();
    let ctx = LoweringContext::new(&record, &program, 6);
    let plain = || empty_pred(Value::Null, json!([]));
    let stat = |name, operator, operand, value| {
        empty_pred(json!({"stat": name, "operator": operator, "operand": operand, "value": value}), json!([]))
    };
    let opposing = stat("power", "gt", "source", Value::Null);
    let mut ability = static_ability(
        "oracle-1", TEMPLATE_SOURCE_POWER_BLOCK_PROHIBITION, "block", "self",
        plain(), opposing, Value::Null, true,
    );
    let Some(AbilityKind::QualifiedContinuous { modifier }) = lower_combat_restriction(&ctx, &ability).unwrap()
    else { panic!("expected blocker-side restriction") };
    assert_eq!(modifier.declaration_rules, vec![DeclarationRestriction::CantBlockPowerGreater]);
    ability.handlers[0]["fragment"]["value"]["opposing"]["stat"]["operator"] = json!("lt");
    assert!(lower_combat_restriction(&ctx, &ability).is_err());

    let mut opposing = stat("power", "ge", "fixed", json!(2));
    opposing["colors_any"] = json!(["W"]);
    let mut ability = static_ability(
        "oracle-1", TEMPLATE_COLOR_POWER_BLOCK_PROHIBITION, "block", "self",
        plain(), opposing, Value::Null, true,
    );
    let Some(AbilityKind::QualifiedContinuous { modifier }) = lower_combat_restriction(&ctx, &ability).unwrap()
    else { panic!("expected conjunctive blocker-side restriction") };
    assert!(matches!(&modifier.declaration_rules[..], [
        DeclarationRestriction::CantBlockMatching { predicate }
    ] if predicate.power == Some(PowerBound::AtLeast(2)) && predicate.colors_any == [ManaColor::White]));
    ability.handlers[0]["fragment"]["value"]["opposing"]["colors_any"] = json!([]);
    assert!(lower_combat_restriction(&ctx, &ability).is_err());

    let ability = static_ability(
        "oracle-1", TEMPLATE_POWER_EVASION, "block", "source_option",
        stat("toughness", "ge", "fixed", json!(3)), plain(), Value::Null, true,
    );
    let Some(AbilityKind::QualifiedContinuous { modifier }) = lower_combat_restriction(&ctx, &ability).unwrap()
    else { panic!("expected attacker-side evasion") };
    assert!(matches!(&modifier.declaration_rules[..], [
        DeclarationRestriction::CantBeBlockedBy { predicate }
    ] if predicate.toughness == Some(ToughnessBound::AtLeast(3))));
}

#[test]
fn lowers_live_attack_block_conditions_without_inverting_the_actor() {
    let (record, program) = make_record();
    let ctx = LoweringContext::new(&record, &program, 6);
    let plain = || empty_pred(Value::Null, json!([]));
    let make = |condition: Value| {
        let mut ability = static_ability(
            "oracle-1", TEMPLATE_PUBLIC_STATE_ATTACK_BLOCK_UNLESS, "attack", "self",
            plain(), plain(), condition, false,
        );
        ability.coverage = COVERAGE_PARTICIPATION.iter().map(|v| (*v).to_owned()).collect();
        ability.handlers[0]["fragment"]["value"]["declarations"] = json!(["attack", "block"]);
        ability
    };

    let ability = make(json!({
        "kind": "source_matches_query", "schema_version": 2, "counter_name": null,
        "quantity": null, "amount": null,
        "predicate": {
            "zones": ["battlefield"], "state_predicate": {"equipped": true}
        }
    }));
    let Some(AbilityKind::QualifiedContinuous { modifier }) = lower_combat_restriction(&ctx, &ability).unwrap()
    else { panic!("expected equipment condition") };
    assert!(matches!(modifier.condition,
        Some(PublicCondition::Not { condition }) if matches!(condition.as_ref(),
            PublicCondition::ObjectMatches { subject: ConditionSubject::Source, predicate }
            if predicate.state_predicate.as_ref().is_some_and(|state| state.equipped == Some(true)))));
    assert_eq!(modifier.declaration_rules, vec![
        DeclarationRestriction::CantAttack, DeclarationRestriction::CantBlock,
    ]);

    let mut malformed = ability;
    let condition = malformed.handlers[0]["fragment"]["value"]["condition"].as_object_mut().unwrap();
    condition.remove("predicate");
    condition.insert("unrecognized_predicate".into(), json!({"zones": ["battlefield"]}));
    assert!(lower_combat_restriction(&ctx, &malformed).is_err());

    let mut powered = make(json!({
        "kind": "source_matches_query", "schema_version": 2, "counter_name": null,
        "quantity": null, "amount": null,
        "predicate": {
            "zones": ["battlefield"], "types_all": ["creature"],
            "numeric_characteristic": {"characteristic": "power", "comparison": "at_least", "value": 6}
        }
    }));
    let Some(AbilityKind::QualifiedContinuous { modifier }) = lower_combat_restriction(&ctx, &powered).unwrap()
    else { panic!("expected completed source power restriction") };
    assert_eq!(modifier.condition, None);
    assert_eq!(modifier.declaration_rules, vec![
        DeclarationRestriction::CantAttackOrBlockUnlessPowerAtLeast { minimum: 6 },
    ]);
    powered.handlers[0]["fragment"]["value"]["condition"]["predicate"]["token"] = json!(true);
    assert!(lower_combat_restriction(&ctx, &powered).is_err());

    let mut hand = make(json!({
        "kind": "any_player_hand_count_at_most", "schema_version": 1,
        "counter_name": null, "amount": 0,
    }));
    assert!(lower_combat_restriction(&ctx, &hand).is_ok());
    hand.handlers[0]["fragment"]["value"]["condition"]["amount"] = json!(-1);
    assert!(lower_combat_restriction(&ctx, &hand).is_err());
}

#[test]
fn lowers_defender_only_evasion_and_rejects_wrong_player_role() {
    let (record, program) = make_record();
    let ctx = LoweringContext::new(&record, &program, 6);
    for (template, name, expected) in [
        (TEMPLATE_DEFENDER_MONARCH_EVASION, "monarch", DefendingPlayerEvasion::IsMonarch),
        (TEMPLATE_DEFENDER_MOST_CREATURES, "most_creatures", DefendingPlayerEvasion::ControlsMostCreatures),
    ] {
        let mut ability = static_ability(
            "oracle-1", template, "block", "source_option", empty_pred(Value::Null, json!([])),
            empty_pred(Value::Null, json!([])),
            json!({"kind": "player_state", "player": "defending_player", "state": name}), true,
        );
        let Some(AbilityKind::QualifiedContinuous { modifier }) = lower_combat_restriction(&ctx, &ability).unwrap()
        else { panic!("expected defender-only evasion") };
        assert_eq!(modifier.declaration_rules, vec![
            DeclarationRestriction::CantBeBlockedForDefendingPlayer { condition: expected },
        ]);
        ability.handlers[0]["fragment"]["value"]["condition"]["player"] = json!("source_controller");
        assert!(lower_combat_restriction(&ctx, &ability).is_err());
    }
    let plain = || empty_pred(Value::Null, json!([]));
    let mut shared = static_ability(
        "oracle-1", TEMPLATE_DEFENDER_SHARED_SUBTYPE_EVASION, "block", "source_option",
        plain(), plain(),
        json!({"kind": "shared_creature_subtype_count", "player": "defending_player", "minimum": 3}),
        false,
    );
    let Some(AbilityKind::QualifiedContinuous { modifier }) = lower_combat_restriction(&ctx, &shared).unwrap()
    else { panic!("expected shared type evasion") };
    assert_eq!(modifier.declaration_rules, vec![
        DeclarationRestriction::CantBeBlockedForDefendingPlayer {
            condition: DefendingPlayerEvasion::ControlsFewerSharingCreatureType { minimum: 3 },
        },
    ]);
    shared.handlers[0]["fragment"]["value"]["condition"]["minimum"] = json!(0);
    assert!(lower_combat_restriction(&ctx, &shared).is_err());

    let mut snow_land = plain();
    snow_land["supertypes_any"] = json!(["Snow"]);
    snow_land["types_any"] = json!(["Land"]);
    let mut foxes = static_ability(
        "oracle-1", TEMPLATE_DEFENDER_FILTERED_EVASION, "block", "source_option",
        empty_pred(json!({"stat": "power", "operator": "ge", "operand": "fixed", "value": 2}), json!([])),
        plain(),
        json!({
            "kind": "battlefield_count", "player": "defending_player", "predicates_any": [snow_land],
            "minimum": 1, "maximum": null, "compare_player": null, "exclude_source": false,
        }),
        true,
    );
    let Some(AbilityKind::QualifiedContinuous { modifier }) = lower_combat_restriction(&ctx, &foxes).unwrap()
    else { panic!("expected defender and blocker predicates") };
    assert!(matches!(&modifier.declaration_rules[..], [
        DeclarationRestriction::CantBeBlockedWhileDefendingPlayerControls {
            predicates_any, minimum: 1, blocker_filter: Some(filter),
        }
    ] if predicates_any[0].supertypes_all == ["snow"]
        && filter.power == Some(PowerBound::AtLeast(2))));
    foxes.handlers[0]["fragment"]["value"]["condition"]["predicates_any"][0]["supertypes_any"] = json!([]);
    assert!(lower_combat_restriction(&ctx, &foxes).is_err());
}

#[test]
fn lowers_opponent_even_mana_value_blocker_filter() {
    let (record, program) = make_record();
    let ctx = LoweringContext::new(&record, &program, 6);
    let mut subject = empty_pred(Value::Null, json!([]));
    subject["types_any"] = json!(["creature"]);
    subject["mana_value_even"] = json!(true);
    let mut ability = static_ability(
        "oracle-1", TEMPLATE_OPPONENT_EVEN_MANA_VALUE_BLOCK_PROHIBITION, "block",
        "source_opponents", subject, empty_pred(Value::Null, json!([])), Value::Null, true,
    );
    let Some(AbilityKind::QualifiedContinuous { modifier }) = lower_combat_restriction(&ctx, &ability).unwrap()
    else { panic!("expected opponent blocker prohibition") };
    assert_eq!(modifier.declaration_rules, vec![DeclarationRestriction::CantBlock]);
    assert!(matches!(modifier.base.recipients,
        RecipientBinding::Battlefield { predicate }
        if predicate.controller == ControllerRelation::Opponent
            && predicate.mana_value == Some(ManaValueFilter::Even)));
    assert!(ManaValueFilter::Even.matches(0));
    assert!(!ManaValueFilter::Even.matches(3));
    ability.handlers[0]["fragment"]["value"]["subject"]["mana_value_even"] = json!(false);
    assert!(lower_combat_restriction(&ctx, &ability).is_err());
}

#[test]
fn lowers_attacking_alone_evasion_for_attacker_or_live_attachment() {
    let (record, program) = make_record();
    let ctx = LoweringContext::new(&record, &program, 6);
    for (template, scope, subject) in [
        (TEMPLATE_ATTACKING_ALONE_EVASION, "source_option", ConditionSubject::Source),
        (TEMPLATE_ATTACHED_ATTACKING_ALONE_EVASION, "attached_option", ConditionSubject::Recipient),
    ] {
        let mut ability = static_ability(
            "oracle-1", template, "block", scope, empty_pred(Value::Null, json!([])),
            empty_pred(Value::Null, json!([])), json!({"kind": "attacking_alone"}), true,
        );
        let Some(AbilityKind::QualifiedContinuous { modifier }) = lower_combat_restriction(&ctx, &ability).unwrap()
        else { panic!("expected conditional evasion") };
        if subject == ConditionSubject::Source {
            assert!(modifier.condition.is_none());
            assert_eq!(
                modifier.declaration_rules,
                [DeclarationRestriction::CantBeBlockedWhileAttackingAlone],
            );
        } else {
            assert!(matches!(modifier.condition,
                Some(PublicCondition::ObjectMatches { subject: ConditionSubject::Recipient, predicate })
                    if predicate.combat_state == Some(CombatStateFilter::AttackingAlone)));
            assert_eq!(modifier.declaration_rules, [DeclarationRestriction::CantBeBlocked]);
        }
        assert_eq!(matches!(modifier.base.recipients, RecipientBinding::AttachedObject { .. }),
            subject == ConditionSubject::Recipient);
        ability.handlers[0]["fragment"]["value"]["condition"]["kind"] = json!("attacked_alone");
        assert!(lower_combat_restriction(&ctx, &ability).is_err());
    }
}

#[test]
fn temporary_blocker_subtype_prohibition_keeps_positive_and_except_polarities() {
    for except_matching in [false, true] {
        let mut spec = json!({
            "schema_version": 1, "kind": "subtype", "quality": "wall",
            "except_matching": except_matching,
        });
        let lowered = lower_fixed_blocker_spec(&spec, 6).unwrap();
        let actual = match (except_matching, lowered) {
            (false, DeclarationRestriction::CantBeBlockedBy { predicate })
            | (true, DeclarationRestriction::CantBeBlockedExcept { allow: predicate }) => predicate,
            _ => panic!("temporary blocker subtype changed its polarity"),
        };
        assert_eq!(actual.subtypes_any, ["wall"]);
        spec["quality"] = json!(" Wall ");
        assert!(lower_fixed_blocker_spec(&spec, 6).is_err());
    }
}

#[test]
fn controller_participation_counts_lands_creatures_and_other_subtypes() {
    let (record, program) = make_record();
    let ctx = LoweringContext::new(&record, &program, 6);
    let plain = || empty_pred(Value::Null, json!([]));
    for (minimum, types, subtypes, exclude) in [
        (7, json!(["Land"]), json!([]), false),
        (3, json!(["Creature"]), json!([]), false),
        (1, json!([]), json!(["Giant"]), true),
    ] {
        let mut pred = plain();
        pred["types_any"] = types;
        pred["subtypes_any"] = subtypes;
        let mut ability = static_ability(
            "oracle-1", TEMPLATE_CONTROLLER_PARTICIPATION, "attack", "self", plain(), plain(),
            json!({"kind":"battlefield_count","player":"source_controller","predicates_any":[pred],
                "minimum":minimum,"maximum":null,"exclude_source":exclude,"compare_player":null}), false,
        );
        ability.coverage = COVERAGE_PARTICIPATION.iter().map(|x| (*x).into()).collect();
        ability.handlers[0]["fragment"]["value"]["declarations"] = json!(["attack", "block"]);
        let Some(AbilityKind::QualifiedContinuous { modifier }) =
            lower_combat_restriction(&ctx, &ability).unwrap()
        else { panic!("missing the declaration gate") };
        assert_eq!(modifier.declaration_rules, [DeclarationRestriction::CantAttack, DeclarationRestriction::CantBlock]);
        assert!(matches!(modifier.condition,
            Some(PublicCondition::QuantityAtMost { quantity, maximum })
                if maximum == minimum - 1 && quantity.predicate.exclude_source == exclude
                    && quantity.predicate.controller == ControllerRelation::ContextController));
        ability.handlers[0]["fragment"]["value"]["condition"]["maximum"] = json!(1);
        assert!(lower_combat_restriction(&ctx, &ability).is_err());
    }
}

#[test]
fn complete_attack_condition_keeps_exact_stats_and_source_exclusion() {
    let (record, program) = make_record();
    let ctx = LoweringContext::new(&record, &program, 6);
    let plain = || empty_pred(Value::Null, json!([]));
    let equal = |stat| json!({"stat":stat,"operator":"eq","operand":"fixed","value":1});
    for (exclude_source, power, additional, expected) in [
        (false, json!({"stat":"power","operator":"ge","operand":"fixed","value":4}), json!([]),
            ControllerCreatureStatRequirement::MinimumPower { minimum: 4 }),
        (true, json!({"stat":"power","operator":"ge","operand":"fixed","value":4}), json!([]),
            ControllerCreatureStatRequirement::MinimumPower { minimum: 4 }),
        (false, equal("power"), json!([equal("toughness")]),
            ControllerCreatureStatRequirement::ExactPowerToughness { power: 1, toughness: 1 }),
    ] {
        let mut pred = plain();
        pred["types_any"] = json!(["Creature"]);
        pred["stat"] = power;
        pred["additional_stats"] = additional;
        let mut ability = static_ability(
            "oracle-1", TEMPLATE_CONTROLLER_ATTACK_UNLESS, "attack", "self", plain(), plain(),
            json!({"kind":"battlefield_count","player":"source_controller","predicates_any":[pred],
                "minimum":1,"maximum":null,"exclude_source":exclude_source,"compare_player":null}), false,
        );
        let Some(AbilityKind::QualifiedContinuous { modifier }) =
            lower_combat_restriction(&ctx, &ability).unwrap()
        else { panic!("missing completed-stat declaration rule") };
        assert_eq!(modifier.declaration_rules, [DeclarationRestriction::CantAttackUnlessControllerHasCreature {
            stat: expected, exclude_source,
        }]);
        assert_eq!(modifier.condition, None);
        ability.handlers[0]["fragment"]["value"]["condition"]["predicates_any"][0]["stat"]["operand"] =
            json!("source");
        assert!(lower_combat_restriction(&ctx, &ability).is_err());
    }
}

#[test]
fn opponent_graveyard_threshold_preserves_single_seat_and_exact_counter_fields() {
    let (record, program) = make_record();
    let ctx = LoweringContext::new(&record, &program, 6);
    let plain = || empty_pred(Value::Null, json!([]));
    let mut ability = static_ability(
        "oracle-1", TEMPLATE_PUBLIC_STATE_ATTACK_BLOCK_UNLESS, "attack", "self", plain(), plain(),
        json!({"kind":"query_count_at_least","schema_version":2,"amount":8,
            "counter_name":null,"predicate":null,"quantity":{
                "schema_version":2,"scope":"opponent_zones","reduction":"object_count",
                "query":{"zones":["graveyard"],"token":false}
            }}), false,
    );
    ability.coverage = COVERAGE_PARTICIPATION.iter().map(|x| (*x).into()).collect();
    ability.handlers[0]["fragment"]["value"]["declarations"] = json!(["attack","block"]);
    let Some(AbilityKind::QualifiedContinuous { modifier }) =
        lower_combat_restriction(&ctx, &ability).unwrap()
    else { panic!("missing per-opponent threshold") };
    assert_eq!(modifier.condition, Some(PublicCondition::Not { condition: Box::new(
        PublicCondition::OpponentGraveyardCountAtLeast { minimum: 8 },
    ) }));
    ability.handlers[0]["fragment"]["value"]["condition"]["quantity"]["query"]["types_any"] =
        json!(["creature"]);
    assert!(lower_combat_restriction(&ctx, &ability).is_err());
}

fn make_record() -> (CardRecord, CardProgram) {
    (
        CardRecord {
            oracle_id: "oracle-1".into(),
            ..CardRecord::default()
        },
        CardProgram::default(),
    )
}

#[test]
fn attacking_alone_requires_a_positive_unfiltered_block_condition() {
    let (record, program) = make_record();
    let ctx = LoweringContext::new(&record, &program, 6);
    let make = |condition, positive| static_ability(
        "oracle-1", "intrinsic-attacking-alone-evasion-v1", "block", "source_option",
        empty_pred(json!(null), json!([])), empty_pred(json!(null), json!([])),
        condition, positive,
    );
    let valid = make(json!({"kind":"attacking_alone"}), true);
    assert!(matches!(lower_combat_restriction(&ctx, &valid).unwrap(),
        Some(AbilityKind::QualifiedContinuous { modifier })
            if modifier.declaration_rules == [DeclarationRestriction::CantBeBlockedWhileAttackingAlone]));
    assert!(lower_combat_restriction(&ctx, &make(json!({"kind":"attacking_alone"}), false)).is_err());
    assert!(lower_combat_restriction(&ctx, &make(json!({"kind":"attacked_alone"}), true)).is_err());
    assert!(lower_combat_restriction(&LoweringContext::new(&record, &program, 5), &valid).is_err());
}

#[test]
fn lowers_block_prohibition_unblockable_and_power_evasion() {
    let (record, program) = make_record();
    let ctx_v4 = LoweringContext::new(&record, &program, 4);
    let ctx_v5 = LoweringContext::new(&record, &program, 5);
    let ctx_v6 = LoweringContext::new(&record, &program, 6);

    let cant_block = static_ability(
        "oracle-1",
        TEMPLATE_BLOCK_PROHIBITION,
        "block",
        "self",
        empty_pred(json!(null), json!([])),
        empty_pred(json!(null), json!([])),
        json!(null),
        true,
    );
    assert!(lower_combat_restriction(&ctx_v4, &cant_block).is_err());
    match lower_combat_restriction(&ctx_v5, &cant_block)
        .unwrap()
        .unwrap()
    {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert_eq!(
                modifier.declaration_rules,
                vec![DeclarationRestriction::CantBlock]
            );
        }
        other => panic!("unexpected ability kind: {other:?}"),
    }

    let unblockable = static_ability(
        "oracle-1",
        TEMPLATE_UNBLOCKABLE,
        "block",
        "source_option",
        empty_pred(json!(null), json!([])),
        empty_pred(json!(null), json!([])),
        json!(null),
        true,
    );
    match lower_combat_restriction(&ctx_v5, &unblockable)
        .unwrap()
        .unwrap()
    {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert_eq!(
                modifier.declaration_rules,
                vec![DeclarationRestriction::CantBeBlocked]
            );
        }
        other => panic!("unexpected ability kind: {other:?}"),
    }

    let power_cap = static_ability(
        "oracle-1",
        TEMPLATE_POWER_EVASION,
        "block",
        "source_option",
        empty_pred(
            json!({ "stat": "power", "operator": "le", "operand": "fixed", "value": 2 }),
            json!([]),
        ),
        empty_pred(json!(null), json!([])),
        json!(null),
        true,
    );
    assert!(matches!(
        lower_combat_restriction(&ctx_v4, &power_cap)
            .unwrap()
            .unwrap(),
        AbilityKind::BlockerRestriction { .. }
    ));

    let skulk_like = static_ability(
        "oracle-1",
        TEMPLATE_SOURCE_STAT_EVASION,
        "block",
        "source_option",
        empty_pred(
            json!({ "stat": "power", "operator": "gt", "operand": "source", "value": null }),
            json!([]),
        ),
        empty_pred(json!(null), json!([])),
        json!(null),
        true,
    );
    assert!(lower_combat_restriction(&ctx_v5, &skulk_like).is_err());
    assert!(matches!(
        lower_combat_restriction(&ctx_v6, &skulk_like).unwrap().unwrap(),
        AbilityKind::QualifiedContinuous { modifier }
            if modifier.declaration_rules == vec![DeclarationRestriction::CantBeBlockedByPowerGreater]
    ));
}

#[test]
fn lowers_block_only_and_reports_attack_unless() {
    let (record, program) = make_record();
    let ctx = LoweringContext::new(&record, &program, 6);

    let block_only = static_ability(
        "oracle-1",
        TEMPLATE_BLOCK_ONLY_KEYWORD,
        "block",
        "self",
        empty_pred(json!(null), json!([])),
        empty_pred(json!(null), json!(["Flying"])),
        json!(null),
        true,
    );
    match lower_combat_restriction(&ctx, &block_only)
        .unwrap()
        .unwrap()
    {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert_eq!(
                modifier.declaration_rules,
                vec![DeclarationRestriction::BlockOnly {
                    allow: ObjectPredicate {
                        keywords_all: vec![Keyword::Flying],
                        ..battlefield_creature_predicate()
                    },
                }]
            );
        }
        other => panic!("unexpected ability kind: {other:?}"),
    }

    let attack_unless = static_ability(
        "oracle-1",
        TEMPLATE_DEFENDING_BATTLEFIELD_ATTACK_UNLESS,
        "attack",
        "self",
        empty_pred(json!(null), json!([])),
        empty_pred(json!(null), json!([])),
        json!({
            "kind": "battlefield_count",
            "player": "defending_player",
            "predicates_any": [empty_pred(json!(null), json!([]))],
            "minimum": 1,
            "maximum": null,
            "exclude_source": false,
            "compare_player": null,
        }),
        false,
    );
    let err = lower_combat_restriction(&ctx, &attack_unless).unwrap_err();
    assert!(err.message.contains("at least one non-default filter"));
}

#[test]
fn lowers_defending_battlefield_attack_unless_island_and_disjunction() {
    let (record, program) = make_record();
    let ctx = LoweringContext::new(&record, &program, 6);
    let ctx_v5 = LoweringContext::new(&record, &program, 5);

    // Red Cliffs Armada: "This creature can't attack unless defending player controls an Island."
    let red_cliffs = static_ability(
        "oracle-1",
        TEMPLATE_DEFENDING_BATTLEFIELD_ATTACK_UNLESS,
        "attack",
        "self",
        empty_pred(json!(null), json!([])),
        empty_pred(json!(null), json!([])),
        json!({
            "kind": "battlefield_count",
            "player": "defending_player",
            "predicates_any": [
                {
                    "types_any": [],
                    "types_none": [],
                    "supertypes_any": [],
                    "supertypes_none": [],
                    "subtypes_any": ["Island"],
                    "subtypes_none": [],
                    "colors_any": [],
                    "colors_none": [],
                    "keywords_any": [],
                    "keywords_none": [],
                    "token": null,
                    "goaded": null,
                    "tapped": null,
                    "enchanted": null,
                    "stat": null,
                    "additional_stats": [],
                }
            ],
            "minimum": 1,
            "maximum": null,
            "exclude_source": false,
            "compare_player": null,
        }),
        false,
    );
    assert!(lower_combat_restriction(&ctx_v5, &red_cliffs).is_err());
    match lower_combat_restriction(&ctx, &red_cliffs)
        .unwrap()
        .unwrap()
    {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert_eq!(
                modifier.declaration_rules,
                vec![
                    DeclarationRestriction::CantAttackUnlessDefendingPlayerControls {
                        predicates_any: vec![ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            subtypes_any: vec!["island".into()],
                            ..ObjectPredicate::default()
                        }],
                        minimum: 1,
                        maximum: None,
                    }
                ]
            );
        }
        other => panic!("unexpected ability kind: {other:?}"),
    }

    // Godhunter Octopus: 2-predicate OR ("an enchantment or a creature with power 4 or greater" /
    // modeled here as two battlefield predicates joined by predicates_any).
    let godhunter = static_ability(
        "oracle-1",
        TEMPLATE_DEFENDING_BATTLEFIELD_ATTACK_UNLESS,
        "attack",
        "self",
        empty_pred(json!(null), json!([])),
        empty_pred(json!(null), json!([])),
        json!({
            "kind": "battlefield_count",
            "player": "defending_player",
            "predicates_any": [
                {
                    "types_any": ["Enchantment"],
                    "types_none": [],
                    "supertypes_any": [],
                    "supertypes_none": [],
                    "subtypes_any": [],
                    "subtypes_none": [],
                    "colors_any": [],
                    "colors_none": [],
                    "keywords_any": [],
                    "keywords_none": [],
                    "token": null,
                    "goaded": null,
                    "tapped": null,
                    "enchanted": null,
                    "stat": null,
                    "additional_stats": [],
                },
                {
                    "types_any": ["Creature"],
                    "types_none": [],
                    "supertypes_any": [],
                    "supertypes_none": [],
                    "subtypes_any": [],
                    "subtypes_none": [],
                    "colors_any": [],
                    "colors_none": [],
                    "keywords_any": [],
                    "keywords_none": [],
                    "token": null,
                    "goaded": null,
                    "tapped": null,
                    "enchanted": null,
                    "stat": {
                        "stat": "power",
                        "operator": "ge",
                        "operand": "fixed",
                        "value": 4,
                    },
                    "additional_stats": [],
                }
            ],
            "minimum": 1,
            "maximum": null,
            "exclude_source": false,
            "compare_player": null,
        }),
        false,
    );
    match lower_combat_restriction(&ctx, &godhunter).unwrap().unwrap() {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert_eq!(
                modifier.declaration_rules,
                vec![
                    DeclarationRestriction::CantAttackUnlessDefendingPlayerControls {
                        predicates_any: vec![
                            ObjectPredicate {
                                zones: vec![Zone::Battlefield],
                                types_any: vec![CardType::Enchantment],
                                ..ObjectPredicate::default()
                            },
                            ObjectPredicate {
                                zones: vec![Zone::Battlefield],
                                types_any: vec![CardType::Creature],
                                power: Some(PowerBound::AtLeast(4)),
                                ..ObjectPredicate::default()
                            },
                        ],
                        minimum: 1,
                        maximum: None,
                    }
                ]
            );
        }
        other => panic!("unexpected ability kind: {other:?}"),
    }
}

#[test]
fn lowers_color_and_artifact_or_color_declaration_restrictions() {
    assert_eq!(
        lower_declaration_restriction(&json!("flying"), 6).unwrap(),
        DeclarationRestriction::Flying
    );
    assert_eq!(
        lower_declaration_restriction(&json!("fear"), 6).unwrap(),
        DeclarationRestriction::Fear
    );
    assert_eq!(
        lower_declaration_restriction(&json!("swampwalk"), 6).unwrap(),
        DeclarationRestriction::Landwalk {
            land_type: "swamp".into()
        }
    );
    assert!(lower_declaration_restriction(&json!("fear"), 5).is_err());

    let single_any_of = json!({
        "kind": "cant_be_blocked_except",
        "any_of": [{
            "zones": ["battlefield"],
            "controller": "any",
            "types_all": ["creature"],
            "subtypes_any": ["wall"],
        }]
    });
    assert!(matches!(
        lower_declaration_restriction(&single_any_of, 5).unwrap(),
        DeclarationRestriction::CantBeBlockedExcept { .. }
    ));

    let multi_any_of = json!({
        "kind": "cant_be_blocked_except",
        "any_of": [
            { "zones": ["battlefield"], "controller": "any", "types_all": ["artifact", "creature"] },
            { "zones": ["battlefield"], "controller": "any", "types_all": ["creature"], "colors_all": ["black"] }
        ]
    });
    assert_eq!(
        lower_declaration_restriction(&multi_any_of, 6).unwrap(),
        DeclarationRestriction::CantBeBlockedExceptArtifactOrColor {
            color: ManaColor::Black
        }
    );

    let by_color = lower_declaration_restriction(
        &json!({
            "schema_version": 3,
            "kind": "color",
            "quality": "B",
            "except_matching": false,
        }),
        6,
    )
    .unwrap();
    assert_eq!(
        by_color,
        DeclarationRestriction::CantBeBlockedByColor {
            color: ManaColor::Black
        }
    );

    let artifact_or_color = lower_declaration_restriction(
        &json!({
            "schema_version": 1,
            "kind": "artifact_or_color",
            "quality": "B",
            "except_matching": true,
        }),
        6,
    )
    .unwrap();
    assert_eq!(
        artifact_or_color,
        DeclarationRestriction::CantBeBlockedExceptArtifactOrColor {
            color: ManaColor::Black
        }
    );

    assert_eq!(
        lower_attack_tax_spec(&json!({
            "scope": "source_planeswalkers",
            "mana_calculation": "source_controller_enchantment_count",
        }))
        .unwrap(),
        (AttackTaxScope::PlayerOrPlaneswalker, None, true)
    );
}

#[test]
fn lowers_attack_tax_generic_mana_map_and_rejects_phyrexian_or_conditioned() {
    // Ghostly Prison / Propaganda shape (declaration_cost fragment)
    assert_eq!(
        lower_attack_tax_spec(&json!({
            "scope": "source_controller",
            "mana": { "GENERIC": 2 },
            "printed_cost": "{2}",
            "source_condition": null,
        }))
        .unwrap(),
        (AttackTaxScope::PlayerOnly, Some(2), false)
    );

    // Baird / Archon / Onakke shape with ability.costs `printed` key
    assert_eq!(
        lower_attack_tax_spec(&json!({
            "scope": "source_planeswalkers",
            "mana": { "GENERIC": 1 },
            "printed": "{1}",
        }))
        .unwrap(),
        (AttackTaxScope::PlayerOrPlaneswalker, Some(1), false)
    );

    // Mismatched printed_cost / printed must fail closed
    assert!(
        lower_attack_tax_spec(&json!({
            "scope": "source_controller",
            "mana": { "GENERIC": 2 },
            "printed_cost": "{3}",
        }))
        .is_err()
    );

    // Non-positive GENERIC mana must fail closed
    assert!(
        lower_attack_tax_spec(&json!({
            "scope": "source_controller",
            "mana": { "GENERIC": 0 },
            "printed_cost": "{0}",
        }))
        .is_err()
    );

    // Norn's Annex: colored / phyrexian_life must fail closed
    assert!(
        lower_attack_tax_spec(&json!({
            "scope": "source_controller",
            "mana": { "W": 1 },
            "phyrexian_life": 2,
            "printed_cost": "{W/P}",
            "source_condition": null,
        }))
        .is_err()
    );

    // Mixed GENERIC + colored key must fail closed
    assert!(
        lower_attack_tax_spec(&json!({
            "scope": "source_controller",
            "mana": { "GENERIC": 1, "W": 1 },
            "printed_cost": "{1}{W}",
        }))
        .is_err()
    );

    // Archangel of Tithes: source_untapped condition must fail closed
    assert!(
        lower_attack_tax_spec(&json!({
            "scope": "source_controller",
            "mana": { "GENERIC": 1 },
            "printed_cost": "{1}",
            "source_condition": "source_untapped",
        }))
        .is_err()
    );

    // Wave 7O exact corpus payload: Ghostly Prison / Propaganda / Windborn Muse / Koskun Falls
    assert_eq!(
        lower_attack_tax_spec(&json!({
            "declarations": ["attack"],
            "includes_planeswalkers": false,
            "mana": { "GENERIC": 2 },
            "printed_cost": "{2}",
            "scope": "source_controller",
            "source_condition": null,
            "template_id": "source-controller-fixed-mana-attack-tax-player-v1",
        }))
        .unwrap(),
        (AttackTaxScope::PlayerOnly, Some(2), false)
    );

    // Wave 7O exact corpus payload: Baird, Steward of Argive / Archon of Absolution
    assert_eq!(
        lower_attack_tax_spec(&json!({
            "declarations": ["attack"],
            "includes_planeswalkers": true,
            "mana": { "GENERIC": 1 },
            "printed_cost": "{1}",
            "scope": "source_controller",
            "source_condition": null,
            "template_id": "source-controller-fixed-mana-attack-tax-player-planeswalker-v1",
        }))
        .unwrap(),
        (AttackTaxScope::PlayerOrPlaneswalker, Some(1), false)
    );

    // Wave 7AD exact corpus payload: Onakke Oathkeeper (planeswalkers only)
    assert_eq!(
        lower_attack_tax_spec(&json!({
            "declarations": ["attack"],
            "includes_planeswalkers": true,
            "mana": { "GENERIC": 1 },
            "printed_cost": "{1}",
            "scope": "source_planeswalkers",
            "source_condition": null,
            "template_id": "source-controller-fixed-mana-attack-tax-planeswalker-v1",
        }))
        .unwrap(),
        (AttackTaxScope::PlaneswalkerOnly, Some(1), false)
    );

    // Planeswalker-only template with contradictory scope or includes_planeswalkers fails closed
    assert!(
        lower_attack_tax_spec(&json!({
            "declarations": ["attack"],
            "includes_planeswalkers": true,
            "mana": { "GENERIC": 1 },
            "printed_cost": "{1}",
            "scope": "source_controller",
            "source_condition": null,
            "template_id": "source-controller-fixed-mana-attack-tax-planeswalker-v1",
        }))
        .is_err()
    );
    assert!(
        lower_attack_tax_spec(&json!({
            "declarations": ["attack"],
            "includes_planeswalkers": false,
            "mana": { "GENERIC": 1 },
            "printed_cost": "{1}",
            "scope": "source_planeswalkers",
            "source_condition": null,
            "template_id": "source-controller-fixed-mana-attack-tax-planeswalker-v1",
        }))
        .is_err()
    );

    // Non-attack declarations must fail closed
    assert!(
        lower_attack_tax_spec(&json!({
            "declarations": ["block"],
            "includes_planeswalkers": false,
            "mana": { "GENERIC": 2 },
            "printed_cost": "{2}",
            "scope": "source_controller",
            "source_condition": null,
        }))
        .is_err()
    );
}

#[test]
fn participation_templates_bind_scope_action_count_and_condition() {
    use DeclarationRestriction as Rule;
    let (record, program) = make_record();
    let ctx = LoweringContext::new(&record, &program, 6);
    let older = LoweringContext::new(&record, &program, 5);
    for (template, action, scope, count, rule) in [
        (ATTACK_ONLY_ALONE, "attack", "self", 1, Rule::AttackOnlyAlone),
        (OTHER_DECLARATIONS_MINIMUM, "attack", "self", 3, Rule::RequiresTwoOtherAttackers),
        (OTHER_DECLARATIONS_MINIMUM, "block", "self", 3, Rule::RequiresTwoOtherBlockers),
        (ATTACKED_PLAYER_THIS_TURN, "attack", "self", 0, Rule::CantAttackSamePlayerThisTurn),
        (GLOBAL_ONE_ATTACK, "attack", "global", 1, Rule::MaxTotalAttackers { maximum: 1 }),
        (GLOBAL_TWO_ATTACK, "attack", "global", 2, Rule::MaxTotalAttackers { maximum: 2 }),
        (GLOBAL_ONE_BLOCK, "block", "global", 1, Rule::MaxTotalBlockers { maximum: 1 }),
        (GLOBAL_TWO_BLOCK, "block", "global", 2, Rule::MaxTotalBlockers { maximum: 2 }),
        (ATTACHED_CONTROLLER_ATTACK, "attack", "attached", 0, Rule::CantAttackSourceController),
        (ATTACHED_CONTROLLER_BLOCK, "block", "attached", 0, Rule::CantBlockSourceControllerCreatures),
    ] {
        let condition = if template == ATTACKED_PLAYER_THIS_TURN {
            json!({"kind":"turn_history", "fact":"attacked_player", "player":null})
        } else { Value::Null };
        let mut ab = static_ability("oracle-1", template, action, scope,
            empty_pred(Value::Null, json!([])), empty_pred(Value::Null, json!([])), condition, true);
        let value = &mut ab.handlers[0]["fragment"]["value"];
        value["count"] = json!(count);
        value["mode"] = json!(match count {
            0 => "prohibit",
            3 => "minimum_total_selections",
            _ => "maximum_total_selections",
        });
        if scope == "attached" {
            value["option_relation"] = json!("source_controller");
            value["includes_planeswalkers"] = json!(action == "attack");
        }
        let Some(AbilityKind::QualifiedContinuous { modifier }) =
            lower_combat_restriction(&ctx, &ab).unwrap() else { panic!("expected a declaration rule") };
        let wire = serde_json::to_value(&rule).unwrap();
        if template != ATTACHED_CONTROLLER_ATTACK {
            assert!(lower_declaration_restriction(&wire, 6).is_err());
        }
        assert_eq!(modifier.declaration_rules, vec![rule]);
        assert!(matches!((scope, modifier.base.recipients),
            ("self", RecipientBinding::SourceObject { .. })
            | ("global", RecipientBinding::Battlefield { .. })
            | ("attached", RecipientBinding::AttachedObject { .. })));
        assert!(lower_combat_restriction(&older, &ab).is_err());
        for (key, bad) in [
            ("count", json!(count + 1)),
            ("declarations", json!(["attack", "block"])),
            ("condition", json!({"kind":"turn_history", "fact":"attacked_player", "player":"$controller"})),
            ("scope", json!("any")), ("extra", json!(1)),
        ] {
            let mut malformed = ab.clone();
            malformed.handlers[0]["fragment"]["value"][key] = bad;
            assert!(lower_combat_restriction(&ctx, &malformed).is_err());
        }
    }
}

#[test]
fn combined_not_alone_requires_both_declarations_and_exact_count() {
    let (record, program) = make_record();
    let ctx = LoweringContext::new(&record, &program, 6);
    let mut ability = static_ability(
        "oracle-1",
        TEMPLATE_ATTACK_BLOCK_NOT_ALONE,
        "attack",
        "self",
        empty_pred(json!(null), json!([])),
        empty_pred(json!(null), json!([])),
        Value::Null,
        true,
    );
    ability.coverage = COVERAGE_PARTICIPATION.iter().map(|s| (*s).into()).collect();
    let value = &mut ability.handlers[0]["fragment"]["value"];
    value["declarations"] = json!(["attack", "block"]);
    value["mode"] = json!("minimum_total_selections");
    value["count"] = json!(2);
    let Some(AbilityKind::QualifiedContinuous { modifier }) =
        lower_combat_restriction(&ctx, &ability).unwrap()
    else {
        panic!("missing participation modifier");
    };
    assert_eq!(
        modifier.declaration_rules,
        vec![
            DeclarationRestriction::RequiresAnotherAttacker,
            DeclarationRestriction::RequiresAnotherBlocker,
        ]
    );
    let v5 = LoweringContext::new(&record, &program, 5);
    assert!(lower_combat_restriction(&v5, &ability).is_err());
    for (field, replacement) in [
        ("declarations", json!(["attack_or_block"])),
        ("declarations", json!(["attack"])),
        ("declarations", json!(["block", "attack"])),
        ("declarations", json!(["attack", "attack"])),
        ("count", json!(3)),
        ("extra", json!(true)),
    ] {
        let mut bad = ability.clone();
        bad.handlers[0]["fragment"]["value"][field] = replacement;
        assert!(lower_combat_restriction(&ctx, &bad).is_err());
    }
}

#[test]
fn lowers_attack_not_alone_and_rejects_adjacent_shapes() {
    let (record, program) = make_record();
    let ctx_v5 = LoweringContext::new(&record, &program, 5);
    let ctx_v6 = LoweringContext::new(&record, &program, 6);

    let make_not_alone = |count: u64, opposing: Value| {
        let mut ability = static_ability(
            "oracle-1",
            TEMPLATE_ATTACK_NOT_ALONE,
            "attack",
            "self",
            empty_pred(json!(null), json!([])),
            opposing,
            json!(null),
            true,
        );
        ability.handlers[0]["fragment"]["value"]["mode"] = json!("minimum_total_selections");
        ability.handlers[0]["fragment"]["value"]["count"] = json!(count);
        ability
    };

    let valid = make_not_alone(2, empty_pred(json!(null), json!([])));
    assert!(lower_combat_restriction(&ctx_v5, &valid).is_err());
    match lower_combat_restriction(&ctx_v6, &valid).unwrap().unwrap() {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert_eq!(
                modifier.declaration_rules,
                vec![DeclarationRestriction::RequiresAnotherAttacker]
            );
        }
        other => panic!("unexpected ability kind: {other:?}"),
    }

    let wrong_count = make_not_alone(3, empty_pred(json!(null), json!([])));
    assert!(lower_combat_restriction(&ctx_v6, &wrong_count).is_err());

    let filtered = make_not_alone(
        2,
        empty_pred(
            json!({ "stat": "power", "operator": "ge", "operand": "fixed", "value": 2 }),
            json!([]),
        ),
    );
    assert!(lower_combat_restriction(&ctx_v6, &filtered).is_err());
}

#[test]
fn lowers_compound_cant_block_and_unblockable_and_rejects_unsupported_member() {
    let (record, program) = make_record();
    let ctx = LoweringContext::new(&record, &program, 6);

    let compound = AbilityIR {
        key: "oracle-1:static:front:n1".into(),
        face_id: Some("front".into()),
        event: EVENT.into(),
        active_zone: "battlefield".into(),
        trust_level: "trusted".into(),
        coverage: COVERAGE_BLOCK.iter().map(|s| (*s).to_string()).collect(),
        capability_dependencies: vec![CAPABILITY.into()],
        provenance: json!({ "template_id": TEMPLATE_COMPOUND_FRAGMENTS }),
        handlers: vec![
            json!({
                "handler_id": HANDLER,
                "schema_version": 1,
                "event": EVENT,
                "fragment": {
                    "kind": "declaration_restriction",
                    "value": {
                        "template_id": TEMPLATE_BLOCK_PROHIBITION,
                        "declarations": ["block"],
                        "scope": "self",
                        "mode": "prohibit",
                        "count": 0,
                        "subject": empty_pred(json!(null), json!([])),
                        "opposing": empty_pred(json!(null), json!([])),
                        "matching": empty_pred(json!(null), json!([])),
                        "condition": null,
                        "applies_when_condition": true,
                        "option_relation": null,
                        "includes_planeswalkers": false,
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
                        "declarations": ["block"],
                        "scope": "source_option",
                        "mode": "prohibit",
                        "count": 0,
                        "subject": empty_pred(json!(null), json!([])),
                        "opposing": empty_pred(json!(null), json!([])),
                        "matching": empty_pred(json!(null), json!([])),
                        "condition": null,
                        "applies_when_condition": true,
                        "option_relation": null,
                        "includes_planeswalkers": false,
                    }
                }
            }),
        ],
        ..AbilityIR::default()
    };

    match lower_combat_restriction(&ctx, &compound).unwrap().unwrap() {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert_eq!(
                modifier.declaration_rules,
                vec![
                    DeclarationRestriction::CantBlock,
                    DeclarationRestriction::CantBeBlocked,
                ]
            );
        }
        other => panic!("unexpected ability kind: {other:?}"),
    }

    let mut mixed_blocker_restriction = compound;
    mixed_blocker_restriction.handlers[1]["fragment"]["value"]["template_id"] =
        json!(TEMPLATE_POWER_EVASION);
    mixed_blocker_restriction.handlers[1]["fragment"]["value"]["subject"] = empty_pred(
        json!({ "stat": "power", "operator": "le", "operand": "fixed", "value": 2 }),
        json!([]),
    );
    assert!(lower_combat_restriction(&ctx, &mixed_blocker_restriction).is_err());
}

#[test]
fn lowers_maximum_blockers_to_block_cap() {
    let (record, program) = make_record();
    let ctx_v5 = LoweringContext::new(&record, &program, 5);
    let ctx_v6 = LoweringContext::new(&record, &program, 6);

    let mut ability = static_ability(
        "oracle-1",
        TEMPLATE_MAX_BLOCKERS,
        "block",
        "source_option",
        empty_pred(json!(null), json!([])),
        empty_pred(json!(null), json!([])),
        json!(null),
        true,
    );
    ability.handlers[0]["fragment"]["value"]["mode"] = json!("maximum_option_uses");
    ability.handlers[0]["fragment"]["value"]["count"] = json!(1);

    assert!(lower_combat_restriction(&ctx_v5, &ability).is_err());
    match lower_combat_restriction(&ctx_v6, &ability)
        .unwrap()
        .unwrap()
    {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert_eq!(
                modifier.declaration_rules,
                vec![DeclarationRestriction::BlockCap { maximum: 1 }]
            );
        }
        other => panic!("unexpected ability kind: {other:?}"),
    }

    ability.handlers[0]["fragment"]["value"]["count"] = json!(2);
    match lower_combat_restriction(&ctx_v6, &ability)
        .unwrap()
        .unwrap()
    {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert_eq!(
                modifier.declaration_rules,
                vec![DeclarationRestriction::BlockCap { maximum: 2 }]
            );
        }
        other => panic!("unexpected ability kind: {other:?}"),
    }

    ability.handlers[0]["fragment"]["value"]["count"] = json!(0);
    assert!(lower_combat_restriction(&ctx_v6, &ability).is_err());
}

#[test]
fn lowers_blocker_filter_evasion_to_cant_be_blocked_by() {
    let (record, program) = make_record();
    let ctx_v5 = LoweringContext::new(&record, &program, 5);
    let ctx_v6 = LoweringContext::new(&record, &program, 6);

    let mut subject = empty_pred(json!(null), json!([]));
    subject["colors_any"] = json!(["G"]);
    subject["subtypes_any"] = json!(["Wall"]);
    let ability = static_ability(
        "oracle-1",
        TEMPLATE_BLOCKER_FILTER_EVASION,
        "block",
        "source_option",
        subject,
        empty_pred(json!(null), json!([])),
        json!(null),
        true,
    );

    assert!(lower_combat_restriction(&ctx_v5, &ability).is_err());
    match lower_combat_restriction(&ctx_v6, &ability)
        .unwrap()
        .unwrap()
    {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert_eq!(
                modifier.declaration_rules,
                vec![DeclarationRestriction::CantBeBlockedBy {
                    predicate: ObjectPredicate {
                        colors_any: vec![ManaColor::Green],
                        subtypes_any: vec!["wall".into()],
                        ..battlefield_creature_predicate()
                    },
                }]
            );
        }
        other => panic!("unexpected ability kind: {other:?}"),
    }

    let mut stat_subject = empty_pred(
        json!({ "stat": "power", "operator": "ge", "operand": "fixed", "value": 3 }),
        json!([]),
    );
    stat_subject["token"] = json!(true);
    let stat_ability = static_ability(
        "oracle-1",
        TEMPLATE_BLOCKER_FILTER_EVASION,
        "block",
        "source_option",
        stat_subject,
        empty_pred(json!(null), json!([])),
        json!(null),
        true,
    );
    match lower_combat_restriction(&ctx_v6, &stat_ability)
        .unwrap()
        .unwrap()
    {
        AbilityKind::QualifiedContinuous { modifier } => {
            assert_eq!(
                modifier.declaration_rules,
                vec![DeclarationRestriction::CantBeBlockedBy {
                    predicate: ObjectPredicate {
                        token: Some(true),
                        power: Some(PowerBound::AtLeast(3)),
                        ..battlefield_creature_predicate()
                    },
                }]
            );
        }
        other => panic!("unexpected ability kind: {other:?}"),
    }

    let empty_subject = static_ability(
        "oracle-1",
        TEMPLATE_BLOCKER_FILTER_EVASION,
        "block",
        "source_option",
        empty_pred(json!(null), json!([])),
        empty_pred(json!(null), json!([])),
        json!(null),
        true,
    );
    assert!(lower_combat_restriction(&ctx_v6, &empty_subject).is_err());

    let via_tag = lower_declaration_restriction(
        &json!({
            "kind": "cant_be_blocked_by",
            "predicate": {
                "zones": ["battlefield"],
                "controller": "any",
                "types_all": ["creature"],
                "subtypes_any": ["wall"]
            }
        }),
        6,
    )
    .unwrap();
    assert_eq!(
        via_tag,
        DeclarationRestriction::CantBeBlockedBy {
            predicate: ObjectPredicate {
                subtypes_any: vec!["wall".into()],
                ..battlefield_creature_predicate()
            },
        }
    );
}

mod extended;
