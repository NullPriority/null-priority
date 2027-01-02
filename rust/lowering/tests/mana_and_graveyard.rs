#![cfg(feature = "native-game")]

use serde_json::{Map, Value, json};

use np_card_program::artifacts::ActivationAccess;
use np_card_program::artifacts::ActivationCost;
use np_card_program::artifacts::ActivationRequirements;
use np_card_program::artifacts::ActivationResult;
use np_card_program::artifacts::ActivationSpec;
use np_card_program::artifacts::ActivationTiming;
use np_card_program::artifacts::CardType;
use np_card_program::artifacts::DevourMultiplier;
use np_card_program::artifacts::DevourQuality;
use np_card_program::artifacts::EntryRule;
use np_card_program::artifacts::entry::EntryRuleExt;
use np_card_program::artifacts::ManaColor;
use np_card_program::artifacts::ManaColorDomain;
use np_card_program::artifacts::ManaCost;
use np_card_program::artifacts::ManaOutput;
use np_card_program::artifacts::ObjectPredicate;
use np_card_program::artifacts::StackAbilityKind;
use np_card_program::artifacts::TargetRequirement;
use np_game_types::object::Zone;
use np_lowering::lowering::activations::mana::non_tap_mana_tap_free::{
    TapFreeManaOutput, TapFreeManaSpec, TapFreeSacrificeManaSpec, parse_tap_free_mana_ability,
};

fn tap_free_sacrifice_pinned(cost_text: &str, fixed_mana_outputs: Value) -> Map<String, Value> {
    json!({
        "ability_id": "ab1",
        "activation_conditions": [],
        "activation_limit": null,
        "builtin_semantic_key": "00000000-0000-0000-0000-000000000000:ability:ab1",
        "choices": [],
        "color_set_mana_output": null,
        "complex_symbols": [],
        "cost_text": cost_text,
        "crew_threshold": null,
        "discard_source": false,
        "dynamic_mana_output": null,
        "effect_text": "test",
        "energy_payment": 0,
        "exile_source": false,
        "fixed_mana_outputs": fixed_mana_outputs,
        "generic_reduction_per_legendary_creature": 0,
        "library_search_types": [],
        "life_payment": 0,
        "line_index": 0,
        "loyalty_delta": null,
        "mana": { "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0, "GENERIC": 0 },
        "mana_ability": true,
        "mana_spend_restriction": null,
        "oracle_line": "test",
        "sacrifice_source": true,
        "schema_version": 1,
        "sorcery_speed": false,
        "tap_source": false,
        "target_schema": null,
        "uncompiled_costs": [],
        "untap_source": false,
        "zones": ["battlefield"]
    })
    .as_object()
    .expect("pinned object")
    .clone()
}

fn any_color_outputs(amount: u32) -> Value {
    json!([
        { "bundle": { "W": amount, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0 } },
        { "bundle": { "W": 0, "U": amount, "B": 0, "R": 0, "G": 0, "C": 0 } },
        { "bundle": { "W": 0, "U": 0, "B": amount, "R": 0, "G": 0, "C": 0 } },
        { "bundle": { "W": 0, "U": 0, "B": 0, "R": amount, "G": 0, "C": 0 } },
        { "bundle": { "W": 0, "U": 0, "B": 0, "R": 0, "G": amount, "C": 0 } }
    ])
}

#[test]
fn tap_free_sacrifice_mana_fails_closed_pre_v6_and_lowers_on_v6() {
    // Wild Cantor shape: sacrifice without tapping for one mana of any color.
    let wild_cantor = tap_free_sacrifice_pinned("Sacrifice this creature", any_color_outputs(1));
    assert!(parse_tap_free_mana_ability(5, &wild_cantor, &[]).is_err());

    let parsed_cantor = parse_tap_free_mana_ability(6, &wild_cantor, &[])
        .expect("Wild Cantor shape must lower on schema v6");
    assert_eq!(
        parsed_cantor,
        TapFreeManaSpec::Sacrifice(TapFreeSacrificeManaSpec {
            mana_cost: ManaCost {
                generic: 0,
                colored: [0; 6],
            },
            cost_text: "Sacrifice this creature".to_owned(),
            output: TapFreeManaOutput::OneFrom(ManaColorDomain::FixedColors(vec![
                ManaColor::White,
                ManaColor::Blue,
                ManaColor::Black,
                ManaColor::Red,
                ManaColor::Green,
            ])),
        })
    );

    let cantor_output = match &parsed_cantor {
        TapFreeManaSpec::Sacrifice(spec) => spec
            .output
            .to_mana_output()
            .expect("WUBRG OneFrom must convert to ManaOutput"),
        other => panic!("expected Sacrifice spec, got {other:?}"),
    };
    let cantor_activation = ActivationSpec {
        access: ActivationAccess::BattlefieldController,
        timing: ActivationTiming::Priority,
        cost: ActivationCost {
            mana: ManaCost {
                generic: 0,
                colored: [0; 6],
            },
            tap_source: false,
            untap_source: false,
            sacrifice_source: true,
            exile_source: false,
            discard_source: false,
            life_payment: 0,
            loyalty_delta: None,
            crew_power: None,
            energy_payment: 0,
            selected_cost: None,
            station: None,
        },
        result: ActivationResult::Mana(cantor_output),
        spend_restriction: None,
        requirements: ActivationRequirements::default(),
    };
    assert!(cantor_activation.validate(None).is_ok());

    // Composite Golem shape: sacrifice without tapping for {W}{U}{B}{R}{G}.
    let composite_golem = tap_free_sacrifice_pinned(
        "Sacrifice this artifact",
        json!([
            { "bundle": { "W": 1, "U": 1, "B": 1, "R": 1, "G": 1, "C": 0 } }
        ]),
    );
    assert!(parse_tap_free_mana_ability(5, &composite_golem, &[]).is_err());

    let parsed_golem = parse_tap_free_mana_ability(6, &composite_golem, &[])
        .expect("Composite Golem shape must lower on schema v6");
    let golem_output = match &parsed_golem {
        TapFreeManaSpec::Sacrifice(spec) => spec
            .output
            .to_mana_output()
            .expect("WUBRG fixed bundle must convert to ManaOutput"),
        other => panic!("expected Sacrifice spec, got {other:?}"),
    };
    assert_eq!(golem_output, ManaOutput::FixedBundle([1, 1, 1, 1, 1, 0]));

    let wire = serde_json::to_string(&parsed_golem).expect("serialize TapFreeManaSpec");
    assert_eq!(
        serde_json::from_str::<TapFreeManaSpec>(&wire).expect("deserialize TapFreeManaSpec"),
        parsed_golem
    );
}

#[test]
fn choose_color_excluding_serde_roundtrips_and_rejects_colorless() {
    assert!(!EntryRule::ChooseColor.requires_v6());
    assert!(EntryRule::ChooseColor.is_designation_choice());

    for excluded in [
        ManaColor::White,
        ManaColor::Blue,
        ManaColor::Black,
        ManaColor::Red,
        ManaColor::Green,
    ] {
        let rule = EntryRule::ChooseColorExcluding { excluded };
        assert!(rule.validate().is_ok());
        assert!(rule.requires_v6());
        assert!(rule.requires_entry_choice_carrier());
        assert!(rule.is_designation_choice());

        let wire = serde_json::to_string(&rule).expect("serialize ChooseColorExcluding");
        assert_eq!(
            serde_json::from_str::<EntryRule>(&wire).expect("deserialize ChooseColorExcluding"),
            rule
        );
    }

    assert!(
        EntryRule::ChooseColorExcluding {
            excluded: ManaColor::Colorless,
        }
        .validate()
        .is_err()
    );
    assert!(
        serde_json::from_str::<EntryRule>(
            r#"{"kind":"choose_color_excluding","excluded":"red","extra":true}"#
        )
        .is_err()
    );
}

#[test]
fn devour_and_amplify_serde_roundtrip_and_validate_invariants() {
    let valid_devour = [
        EntryRule::Devour {
            quality: DevourQuality::Creature,
            multiplier: DevourMultiplier::Fixed(2),
        },
        EntryRule::Devour {
            quality: DevourQuality::Artifact,
            multiplier: DevourMultiplier::Fixed(1),
        },
        EntryRule::Devour {
            quality: DevourQuality::Food,
            multiplier: DevourMultiplier::Fixed(3),
        },
        EntryRule::Devour {
            quality: DevourQuality::Creature,
            multiplier: DevourMultiplier::DevouredCount,
        },
    ];
    for rule in valid_devour {
        assert!(rule.validate().is_ok());
        assert!(rule.requires_v6());
        let wire = serde_json::to_string(&rule).expect("serialize Devour");
        assert_eq!(
            serde_json::from_str::<EntryRule>(&wire).expect("deserialize Devour"),
            rule
        );
    }

    assert!(
        EntryRule::Devour {
            quality: DevourQuality::Artifact,
            multiplier: DevourMultiplier::DevouredCount,
        }
        .validate()
        .is_err()
    );
    assert!(
        EntryRule::Devour {
            quality: DevourQuality::Food,
            multiplier: DevourMultiplier::DevouredCount,
        }
        .validate()
        .is_err()
    );
    assert!(
        EntryRule::Devour {
            quality: DevourQuality::Creature,
            multiplier: DevourMultiplier::Fixed(u32::MAX),
        }
        .validate()
        .is_err()
    );

    for multiplier in [0, 1, 3] {
        let rule = EntryRule::Amplify { multiplier };
        assert!(rule.validate().is_ok());
        assert!(rule.requires_v6());
        let wire = serde_json::to_string(&rule).expect("serialize Amplify");
        assert_eq!(
            serde_json::from_str::<EntryRule>(&wire).expect("deserialize Amplify"),
            rule
        );
    }

    assert!(
        EntryRule::Amplify {
            multiplier: u32::MAX,
        }
        .validate()
        .is_err()
    );
    assert!(serde_json::from_str::<EntryRule>(r#"{"kind":"amplify","multiplier":2,"extra":true}"#).is_err());
}

#[test]
fn stack_ability_target_requirement_serde_roundtrip_with_source_predicate() {
    let any_ability = TargetRequirement::StackAbility {
        kind: StackAbilityKind::Any,
        source_predicate: None,
    };
    assert!(any_ability.is_stack());
    assert!(!any_ability.is_player());
    assert!(!any_ability.is_opponent_only());
    assert!(any_ability.requires_v6());
    assert!(!any_ability.requires_v4());
    assert!(any_ability.matches_zone(Zone::Stack));
    assert!(!any_ability.matches_zone(Zone::Battlefield));
    assert!(any_ability.validate().is_ok());

    let any_json = serde_json::to_string(&any_ability).expect("serialize any StackAbility");
    assert_eq!(any_json, r#"{"stack_ability":{}}"#);
    assert_eq!(
        serde_json::from_str::<TargetRequirement>(&any_json)
            .expect("deserialize any StackAbility"),
        any_ability
    );

    for kind in [StackAbilityKind::Activated, StackAbilityKind::Triggered] {
        let req = TargetRequirement::StackAbility {
            kind,
            source_predicate: None,
        };
        assert!(req.validate().is_ok());
        let wire = serde_json::to_string(&req).expect("serialize StackAbility kind");
        assert_eq!(
            serde_json::from_str::<TargetRequirement>(&wire)
                .expect("deserialize StackAbility kind"),
            req
        );
    }

    let source_predicate = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        types_any: vec![CardType::Artifact, CardType::Enchantment],
        ..ObjectPredicate::default()
    };
    let filtered = TargetRequirement::StackAbility {
        kind: StackAbilityKind::Activated,
        source_predicate: Some(source_predicate),
    };
    assert!(filtered.validate().is_ok());
    assert!(filtered.requires_v6());
    assert!(!filtered.requires_v4());

    let filtered_json =
        serde_json::to_string(&filtered).expect("serialize filtered StackAbility");
    assert_eq!(
        serde_json::from_str::<TargetRequirement>(&filtered_json)
            .expect("deserialize filtered StackAbility"),
        filtered
    );
    assert!(
        serde_json::from_str::<TargetRequirement>(r#"{"stack_ability":{"extra":true}}"#).is_err()
    );
}
