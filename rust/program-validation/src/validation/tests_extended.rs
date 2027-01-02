use super::*;
use super::ability_checks::{validate_ability_targets, validate_haunt_token_derivatives};
use super::tests_core::{equip_target_predicate, mana_ability};
use crate::test_support::{fixture_ability, fixture_catalog_v6};
use np_program_mechanics::artifacts::entry::EntryRule;
use np_program_mechanics::artifacts::quantity::{QueryDomain, QueryQuantity, QueryReduction};
use np_program_mechanics::artifacts::{
    AbilityDefinition, ActivationCost, ActivationRequirements, ActivationSpec,
    CounterKind, ModeDefinition, ModeId,
};
use np_program_mechanics::combat_spec::creature_damage::CreatureDamageMode;
use crate::test_support::{
    VALIDATION_CARD_ID as CARD_A, validation_base_card as base_card, validation_zero_mana as zero_mana,
};

#[test]
fn opponent_attachment_requires_equipment_sorcery_activation_and_exact_target() {
    use np_program_mechanics::artifacts::{ActivationAccess};
    let mut equipment = base_card(vec![CardType::Artifact]);
    equipment.subtypes = vec!["equipment".into()];
    equipment.abilities.push(fixture_ability(
        format!("{CARD_A}:spell"), AbilityKind::Spell, vec![], vec![],
    ));
    equipment.abilities.push(fixture_ability(
        format!("{CARD_A}:attach"),
        AbilityKind::Activated {
            activation: ActivationSpec {
                access: ActivationAccess::BattlefieldController,
                timing: ActivationTiming::Sorcery,
                cost: ActivationCost {
                    mana: ManaCost { generic: 1, colored: [0; 6] },
                    tap_source: false, untap_source: false,
                    sacrifice_source: false, exile_source: false, discard_source: false,
                    life_payment: 0, energy_payment: 0, loyalty_delta: None, crew_power: None,
                    selected_cost: None, station: None,
                },
                result: ActivationResult::Stack,
                spend_restriction: None,
                requirements: ActivationRequirements::default(),
            },
        },
        vec![TargetRequirement::Object { predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_any: vec![CardType::Creature],
            controller: ControllerRelation::Opponent,
            ..Default::default()
        }}],
        vec![Operation::AttachSource { target: 0 }],
    ));
    equipment.abilities.push(fixture_ability(
        format!("{CARD_A}:modifier"),
        AbilityKind::Continuous {
            modifier: np_program_mechanics::artifacts::ContinuousModifier {
                recipients: RecipientBinding::AttachedObject {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_all: vec![CardType::Creature],
                        ..Default::default()
                    },
                },
                modifier: np_program_ir::layer_spec::Modifier { power: 2, ..Default::default() },
            },
        },
        vec![], vec![],
    ));
    equipment.abilities.push(fixture_ability(
        format!("{CARD_A}:goad"),
        AbilityKind::AttachedGoad {
            source_subtype: np_program_mechanics::artifacts::AttachedGoadSubtype::Equipment,
        },
        vec![], vec![],
    ));
    fixture_catalog_v6(vec![equipment.clone()]).unwrap();
    assert!(!ordinary_equip(&equipment.abilities[1]));
    assert!(validate_card(&equipment, 5).is_err());
    let mut bad = equipment.clone();
    bad.subtypes.clear();
    assert!(fixture_catalog_v6(vec![bad]).is_err());
    let mut bad = equipment.clone();
    if let AbilityKind::Activated { activation } = &mut bad.abilities[1].kind {
        activation.timing = ActivationTiming::Priority;
    }
    assert!(fixture_catalog_v6(vec![bad]).is_err());
    if let TargetRequirement::Object { predicate } = &mut equipment.abilities[1].targets[0] {
        predicate.controller = ControllerRelation::Any;
    }
    assert!(fixture_catalog_v6(vec![equipment]).is_err());
}

#[test]
fn v6_verified_equip_activation_admits_equipment_without_changing_ordinary_equip() {
    use np_program_mechanics::artifacts::ActivationAccess;
    let mut equipment = base_card(vec![CardType::Artifact]);
    equipment.subtypes = vec!["equipment".into()];
    let equip_target = vec![TargetRequirement::Object {
        predicate: equip_target_predicate(),
    }];
    let equip_ability = AbilityDefinition {
        id: format!("{CARD_A}:activated:equip"),
        kind: AbilityKind::Activated {
            activation: ActivationSpec {
                access: ActivationAccess::BattlefieldController,
                timing: ActivationTiming::Sorcery,
                cost: ActivationCost {
                    mana: ManaCost {
                        generic: 0,
                        colored: [0; 6],
                    },
                    tap_source: false,
                    untap_source: false,
                    sacrifice_source: false,
                    exile_source: false,
                    discard_source: false,
                    life_payment: 3,
                    energy_payment: 0,
                    loyalty_delta: None,
                    crew_power: None,
                    selected_cost: None,
                    station: None,
                },
                result: ActivationResult::Stack,
                spend_restriction: None,
                requirements: ActivationRequirements {
                    attachment: Some(
                        np_program_mechanics::artifacts::activation_requirements::AttachmentActivation::Equip,
                    ),
                    ..ActivationRequirements::default()
                },
            },
        },
        targets: equip_target,
        instructions: vec![Operation::AttachSource { target: 0 }],
        costs: None,
        modes: Vec::new(),
        mode_count: None,
        min_modes: None,
        max_modes: None,
        allow_repeat_modes: false,
        target_groups: Vec::new(),
    };
    equipment.abilities = vec![
        AbilityDefinition {
            id: format!("{CARD_A}:spell:front"),
            kind: AbilityKind::Spell,
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        },
        equip_ability,
    ];
    assert!(validate_card(&equipment, 6).is_ok());
    assert!(!ordinary_equip(&equipment.abilities[1]));
    assert!(validate_card(&equipment, 5).is_err());

    let mut non_equipment = equipment.clone();
    non_equipment.subtypes.clear();
    assert!(validate_card(&non_equipment, 6).is_err());
}

#[test]
fn qualified_continuous_group_wires_validate_group() {
    use np_program_mechanics::artifacts::{ContinuousModifier, QualifiedContinuousModifier};
    use np_program_mechanics::combat_spec::declaration::DeclarationRestriction;
    use np_program_ir::layer_spec::Modifier;

    let empty_qualified = |power: i32, toughness: i32| QualifiedContinuousModifier {
        base: ContinuousModifier {
            recipients: RecipientBinding::Battlefield {
                predicate: equip_target_predicate(),
            },
            modifier: Modifier {
                granted_abilities: Vec::new(),
                power,
                toughness,
                keywords: Vec::new(),
                remove_keywords: Vec::new(),
                protection: Vec::new(),
            },
        },
        condition: None,
        quantity: None,
        exclude_recipient_from_quantity: false,
        recipient_quantity: None,
        protection: Vec::new(),
        declaration_rules: Vec::new(),
        form: None,
        form_changes: Vec::new(),
        hexproof_from: Vec::new(),
        hexproof_from_qualities: Vec::new(),
        granted_abilities: Vec::new(),
        all_creature_types: false,
        leveler_bands: None,
        control_change: None,
        station_symbols: None,
    };

    let base_anthem = empty_qualified(1, 1);
    let mut bound_rule = empty_qualified(0, 0);
    bound_rule.declaration_rules = vec![DeclarationRestriction::CantBlock];

    let group_card = |modifiers: Vec<QualifiedContinuousModifier>| {
        let mut card = base_card(vec![CardType::Creature]);
        card.power = Some(2);
        card.toughness = Some(2);
        card.abilities = vec![
            AbilityDefinition {
                id: format!("{CARD_A}:spell:front"),
                kind: AbilityKind::Spell,
                targets: Vec::new(),
                instructions: Vec::new(),
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            },
            AbilityDefinition {
                id: format!("{CARD_A}:static:group"),
                kind: AbilityKind::QualifiedContinuousGroup { modifiers },
                targets: Vec::new(),
                instructions: Vec::new(),
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            },
        ];
        card
    };

    // Unqualified base modifier paired with a qualified sibling is admitted on v6 only.
    let mixed = group_card(vec![base_anthem.clone(), bound_rule.clone()]);
    assert!(validate_card(&mixed, 6).is_ok());
    assert!(validate_card(&mixed, 5).is_err());

    // Two-member plain unqualified group (e.g., Scion of Draco) is admitted on v6 only.
    let all_unqualified = group_card(vec![base_anthem.clone(), base_anthem.clone()]);
    assert!(validate_card(&all_unqualified, 6).is_ok());
    assert!(validate_card(&all_unqualified, 5).is_err());

    // Single-member unqualified group stays rejected on v6.
    let single_unqualified = group_card(vec![base_anthem]);
    assert!(validate_card(&single_unqualified, 6).is_err());

    // Empty unqualified modifier stays rejected even alongside a qualified sibling.
    let empty_in_group = group_card(vec![empty_qualified(0, 0), bound_rule]);
    assert!(validate_card(&empty_in_group, 6).is_err());
}

#[test]
fn modal_activated_stack_ability_requires_v6_and_valid_modes() {
    use np_program_mechanics::artifacts::{ActivationAccess, ManaOutput};

    let predicate_of = |card_type: CardType| ObjectPredicate {
        zones: vec![Zone::Battlefield],
        types_all: vec![card_type],
        ..ObjectPredicate::default()
    };
    let fungus_modes = || {
        vec![
            ModeDefinition {
                id: ModeId(0),
                targets: vec![TargetRequirement::Object {
                    predicate: predicate_of(CardType::Artifact),
                }],
                instructions: vec![Operation::Destroy { target: 0 }],
                target_groups: Vec::new(),
                distinct_this_turn: false,
            },
            ModeDefinition {
                id: ModeId(1),
                targets: vec![TargetRequirement::Object {
                    predicate: predicate_of(CardType::Enchantment),
                }],
                instructions: vec![Operation::Destroy { target: 0 }],
                target_groups: Vec::new(),
                distinct_this_turn: false,
            },
            ModeDefinition {
                id: ModeId(2),
                targets: Vec::new(),
                instructions: vec![Operation::Draw { amount: 1 }],
                target_groups: Vec::new(),
                distinct_this_turn: false,
            },
        ]
    };
    let creature_with_ability = |ability: AbilityDefinition| {
        let mut card = base_card(vec![CardType::Creature]);
        card.power = Some(1);
        card.toughness = Some(1);
        card.abilities = vec![
            AbilityDefinition {
                id: format!("{CARD_A}:spell:front"),
                kind: AbilityKind::Spell,
                targets: Vec::new(),
                instructions: Vec::new(),
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            },
            ability,
        ];
        card
    };

    let modal_stack = creature_with_ability(AbilityDefinition {
        id: format!("{CARD_A}:activated:fungus"),
        kind: AbilityKind::Activated {
            activation: ActivationSpec {
                access: ActivationAccess::BattlefieldController,
                timing: ActivationTiming::Priority,
                cost: ActivationCost {
                    mana: ManaCost {
                        generic: 2,
                        colored: [0; 6],
                    },
                    tap_source: false,
                    untap_source: false,
                    sacrifice_source: true,
                    exile_source: false,
                    discard_source: false,
                    life_payment: 0,
                    energy_payment: 0,
                    loyalty_delta: None,
                    crew_power: None,
                    selected_cost: None,
                    station: None,
                },
                result: ActivationResult::Stack,
                spend_restriction: None,
                requirements: ActivationRequirements::default(),
            },
        },
        targets: Vec::new(),
        instructions: Vec::new(),
        costs: None,
        modes: fungus_modes(),
        mode_count: None,
        min_modes: None,
        max_modes: None,
        allow_repeat_modes: false,
        target_groups: Vec::new(),
    });
    assert!(validate_card(&modal_stack, 6).is_ok());
    assert!(validate_card(&modal_stack, 5).is_err());

    // Modal activated ability with top-level instructions fails closed.
    let mut with_top_instructions = modal_stack.clone();
    with_top_instructions.abilities[1].instructions = vec![Operation::Draw { amount: 1 }];
    assert!(validate_card(&with_top_instructions, 6).is_err());

    // Modal mana activation stays rejected.
    let modal_mana = creature_with_ability(AbilityDefinition {
        id: format!("{CARD_A}:activated:mana_modal"),
        kind: AbilityKind::Activated {
            activation: ActivationSpec {
                access: ActivationAccess::BattlefieldController,
                timing: ActivationTiming::Priority,
                cost: ActivationCost {
                    mana: zero_mana(),
                    tap_source: true,
                    untap_source: false,
                    sacrifice_source: false,
                    exile_source: false,
                    discard_source: false,
                    life_payment: 0,
                    energy_payment: 0,
                    loyalty_delta: None,
                    crew_power: None,
                    selected_cost: None,
                    station: None,
                },
                result: ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 0, 0, 1, 0])),
                spend_restriction: None,
                requirements: ActivationRequirements::default(),
            },
        },
        targets: Vec::new(),
        instructions: Vec::new(),
        costs: None,
        modes: fungus_modes(),
        mode_count: None,
        min_modes: None,
        max_modes: None,
        allow_repeat_modes: false,
        target_groups: Vec::new(),
    });
    assert!(validate_card(&modal_mana, 6).is_err());

    // Priority-timing {0} battlefield stack activation is admitted on schema-v6
    // and remains rejected on schema-v4/v5.
    let zero_stack = creature_with_ability(AbilityDefinition {
        id: format!("{CARD_A}:activated:zero"),
        kind: AbilityKind::Activated {
            activation: ActivationSpec {
                access: ActivationAccess::BattlefieldController,
                timing: ActivationTiming::Priority,
                cost: ActivationCost {
                    mana: zero_mana(),
                    tap_source: false,
                    untap_source: false,
                    sacrifice_source: false,
                    exile_source: false,
                    discard_source: false,
                    life_payment: 0,
                    energy_payment: 0,
                    loyalty_delta: None,
                    crew_power: None,
                    selected_cost: None,
                    station: None,
                },
                result: ActivationResult::Stack,
                spend_restriction: None,
                requirements: ActivationRequirements::default(),
            },
        },
        targets: Vec::new(),
        instructions: vec![Operation::Draw { amount: 1 }],
        costs: None,
        modes: Vec::new(),
        mode_count: None,
        min_modes: None,
        max_modes: None,
        allow_repeat_modes: false,
        target_groups: Vec::new(),
    });
    assert!(validate_card(&zero_stack, 6).is_ok());
    assert!(validate_card(&zero_stack, 5).is_err());
    assert!(validate_card(&zero_stack, 4).is_err());

    // Non-Equip sorcery {0} stack activation is also admitted on v6 and rejected on v4/v5.
    let mut zero_sorcery = zero_stack.clone();
    if let AbilityKind::Activated { activation } = &mut zero_sorcery.abilities[1].kind {
        activation.timing = ActivationTiming::Sorcery;
    }
    assert!(validate_card(&zero_sorcery, 6).is_ok());
    assert!(validate_card(&zero_sorcery, 5).is_err());
    assert!(validate_card(&zero_sorcery, 4).is_err());

    // CR 702.179 max speed uses ActivationRequirements::condition = PublicCondition::ControllerMaxSpeed.
    let mut max_speed_stack = zero_stack;
    if let AbilityKind::Activated { activation } = &mut max_speed_stack.abilities[1].kind {
        activation.requirements.condition =
            Some(np_program_mechanics::artifacts::quantity::PublicCondition::ControllerMaxSpeed);
    }
    assert!(validate_card(&max_speed_stack, 6).is_ok());
    assert!(validate_card(&max_speed_stack, 5).is_err());
    assert!(validate_card(&max_speed_stack, 4).is_err());

    let max_speed_mana = creature_with_ability(AbilityDefinition {
        id: format!("{CARD_A}:activated:max_speed_mana"),
        kind: AbilityKind::Activated {
            activation: ActivationSpec {
                access: ActivationAccess::BattlefieldController,
                timing: ActivationTiming::Priority,
                cost: ActivationCost {
                    mana: zero_mana(),
                    tap_source: true,
                    untap_source: false,
                    sacrifice_source: false,
                    exile_source: false,
                    discard_source: false,
                    life_payment: 0,
                    energy_payment: 0,
                    loyalty_delta: None,
                    crew_power: None,
                    selected_cost: None,
                    station: None,
                },
                result: ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 0, 0, 0, 1])),
                spend_restriction: None,
                requirements: ActivationRequirements {
                    condition: Some(np_program_mechanics::artifacts::quantity::PublicCondition::ControllerMaxSpeed),
                    ..ActivationRequirements::default()
                },
            },
        },
        targets: Vec::new(),
        instructions: Vec::new(),
        costs: None,
        modes: Vec::new(),
        mode_count: None,
        min_modes: None,
        max_modes: None,
        allow_repeat_modes: false,
        target_groups: Vec::new(),
    });
    assert!(validate_card(&max_speed_mana, 6).is_ok());
    assert!(validate_card(&max_speed_mana, 5).is_err());
    assert!(validate_card(&max_speed_mana, 4).is_err());
}

#[test]
fn mill_followup_derivative_is_bound_to_its_exact_parent_address() {
    use np_program_mechanics::artifacts::{LibraryInstruction, MillFollowup, MillPlayer};
    let mut card = base_card(vec![CardType::Artifact]);
    let parent = format!("{CARD_A}:trigger:front:n2");
    let id = format!("token:{parent}:0");
    card.abilities = vec![fixture_ability(parent.clone(),
        AbilityKind::Triggered { event: TriggerEvent::SelfAttacked }, vec![],
        vec![Operation::Library { instruction: LibraryInstruction::MillAndFollowup {
            count: 3, player: MillPlayer::Controller,
            followup: MillFollowup::TokenPerMilledCreature { token: id.clone() },
        }}])];
    let mut token = TokenDefinition {
        id, parent_card: CARD_A.into(), parent_ability: parent,
        instruction_path: None, definition_sha256: String::new(),
        name: "Warrior".into(), card_types: vec![CardType::Artifact, CardType::Creature],
        legendary: false, subtypes: vec!["warrior".into()], colors: vec![ManaColor::Black],
        power: Some(2), toughness: Some(2), keywords: vec![], abilities: vec![],
    };
    token.definition_sha256 = fingerprint(&token, "definition_sha256").unwrap();
    assert!(materialize_tokens(&[card.clone()], &[token.clone()], 6).is_ok());
    let Operation::Library { instruction: LibraryInstruction::MillAndFollowup { followup, .. }} =
        &mut card.abilities[0].instructions[0] else { panic!("missing mill followup"); };
    *followup = MillFollowup::TokenPerMilledCreature { token: "different-derivative".into() };
    assert!(materialize_tokens(&[card], &[token], 6).is_err());
}

#[test]
fn sorcery_self_recycle_requires_the_library_arrival_and_exact_owner() {
    use np_program_mechanics::artifacts::{RecipientRef};
    use np_program_mechanics::artifacts::instruction::RecycleLibraryPlacement;
    use np_program_mechanics::artifacts::object_predicate::SeatRelation;
    use np_program_mechanics::event_spec::{Cardinality, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming};
    let mut card = base_card(vec![CardType::Sorcery]);
    card.abilities.push(fixture_ability(format!("{CARD_A}:spell"),
        AbilityKind::Spell, vec![], vec![Operation::Draw { amount: 1 }]));
    let predicate = ObjectPredicate { zones: vec![Zone::Graveyard],
        owner: Some(SeatRelation::SourceOwner), ..Default::default() };
    let mut trigger = fixture_ability(format!("{CARD_A}:recycle"),
        AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Graveyard, cardinality: Cardinality::EachMember,
            limit: None, intervening: None,
            timing: Timing::ZoneFiltered {
                transition: ZoneTiming::EnterGraveyard, subject: SubjectRelation::Source,
                predicate, token: Some(false), mana_value_at_most: None, equipped: None,
                from_zone: Some(Zone::Library), exclude_from_zone: None, to_zones: vec![],
                active_player_only: false,
            },
        })},
        vec![], vec![Operation::RecycleGraveyardsIntoLibraries {
            players: RecipientRef::OccurrenceOwner, include_hand: false, include_source: false,
            nonland_only: false, return_owned_commanders: false, placement: RecycleLibraryPlacement::Shuffle,
        }]);
    card.abilities.push(trigger.clone());
    assert!(crate::test_support::fixture_catalog_v6(vec![card.clone()]).is_ok());
    let mut wrong = card.clone();
    let Operation::RecycleGraveyardsIntoLibraries { include_hand, .. } =
        &mut wrong.abilities[1].instructions[0]
    else { panic!("missing arrival-owner recycle"); };
    *include_hand = true;
    assert!(crate::test_support::fixture_catalog_v6(vec![wrong]).is_err());
    let AbilityKind::Triggered { event: TriggerEvent::Subscription(sub) } = &mut trigger.kind
        else { panic!("missing zone subscription"); };
    let Timing::ZoneFiltered { from_zone, .. } = &mut sub.timing
        else { panic!("missing library origin"); };
    *from_zone = Some(Zone::Hand);
    card.abilities[1] = trigger;
    assert!(crate::test_support::fixture_catalog_v6(vec![card]).is_err());
}


#[test]
fn haunt_token_pair_requires_distinct_owned_derivatives_with_identical_characteristics() {
    use crate::test_support::fixture_ability;
    let mut card = base_card(vec![CardType::Creature]);
    let entry = format!("{CARD_A}:entry");
    let exile = format!("{CARD_A}:exile");
    let make = |id: String, event, token: &str| fixture_ability(id,
        AbilityKind::Triggered { event }, vec![], vec![Operation::CreateToken {
            token: token.into(), count: 2, recipient: None, tapped: false,
            attacking: false, cleanup: None,
        }]);
    card.abilities = vec![
        make(entry.clone(), TriggerEvent::SelfEnteredBattlefield, "fixture-entry-bat"),
        make(exile.clone(), TriggerEvent::HauntedPermanentDied, "fixture-exile-bat"),
    ];
    let token = |id: &str, parent| TokenDefinition {
        id: id.into(), parent_card: CARD_A.into(), parent_ability: parent,
        instruction_path: None, definition_sha256: String::new(), name: "Bat Token".into(),
        card_types: vec![CardType::Creature], legendary: false, subtypes: vec!["bat".into()],
        colors: vec![ManaColor::Black], power: Some(1), toughness: Some(1),
        keywords: vec![np_program_mechanics::artifacts::Keyword::Flying], abilities: vec![],
    };
    let mut rows=vec![token("fixture-entry-bat",entry), token("fixture-exile-bat",exile)];
    assert!(validate_haunt_token_derivatives(&card,&rows).is_ok());
    rows[1].power=Some(2);
    assert!(validate_haunt_token_derivatives(&card,&rows).is_err());
    rows[1].power=Some(1);
    rows[1].parent_ability=rows[0].parent_ability.clone();
    assert!(validate_haunt_token_derivatives(&card,&rows).is_err());
}

#[test]
fn materialize_tokens_validates_modal_derivatives_and_closure() {
    use np_program_mechanics::artifacts::derivative_address::{derivative_id, derivative_id_for_mode};
    use np_program_mechanics::artifacts::instruction_path::{InstructionBranch, InstructionPath};

    let ability_id = format!("{CARD_A}:spell:modal");
    let mode0_path = InstructionPath::flat(0).unwrap();
    let mode1_path = InstructionPath::flat(0)
        .unwrap()
        .child(InstructionBranch::Sequence, 0)
        .unwrap();
    let mode0_id = derivative_id_for_mode(&ability_id, 0, &mode0_path).unwrap();
    let mode1_id = derivative_id_for_mode(&ability_id, 1, &mode1_path).unwrap();

    let make_token = |id: String, path: Option<InstructionPath>| {
        let mut token = TokenDefinition {
            id,
            parent_card: CARD_A.into(),
            parent_ability: ability_id.clone(),
            instruction_path: path,
            definition_sha256: String::new(),
            name: "Spirit".into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            subtypes: vec!["Spirit".into()],
            colors: vec![ManaColor::White],
            power: Some(1),
            toughness: Some(1),
            keywords: Vec::new(),
            abilities: Vec::new(),
        };
        token.definition_sha256 = fingerprint(&token, "definition_sha256").unwrap();
        token
    };

    let create_token = |token: String| Operation::CreateToken {
        token,
        count: 1,
        recipient: None,
        tapped: false,
        attacking: false,
        cleanup: None,
    };

    let mut card = base_card(vec![CardType::Instant]);
    card.abilities = vec![AbilityDefinition {
        id: ability_id.clone(),
        kind: AbilityKind::Spell,
        targets: Vec::new(),
        instructions: Vec::new(),
        costs: None,
        modes: vec![
            ModeDefinition {
                id: ModeId(0),
                targets: Vec::new(),
                instructions: vec![create_token(mode0_id.clone())],
                target_groups: Vec::new(),
                distinct_this_turn: false,
            },
            ModeDefinition {
                id: ModeId(1),
                targets: Vec::new(),
                instructions: vec![Operation::Sequence {
                    body: vec![create_token(mode1_id.clone())],
                }],
                target_groups: Vec::new(),
                distinct_this_turn: false,
            },
        ],
        mode_count: None,
        min_modes: None,
        max_modes: None,
        allow_repeat_modes: false,
        target_groups: Vec::new(),
    }];

    let token0 = make_token(mode0_id.clone(), Some(mode0_path.clone()));
    let token1 = make_token(mode1_id.clone(), Some(mode1_path.clone()));

    let rows = materialize_tokens(
        std::slice::from_ref(&card),
        &[token0.clone(), token1.clone()],
        6,
    )
    .unwrap();
    assert_eq!(rows.len(), 2);
    assert_eq!(rows[0].id, mode0_id);
    assert_eq!(rows[1].id, mode1_id);
    assert!(rows.iter().all(|row| row.token && !row.source.commander_legal));

    let key = format!("{CARD_A}:trigger:front:n1:granted:token:1");
    let child_id = format!("token:{key}:0");
    let mut child = make_token(child_id.clone(), None);
    child.parent_ability = key.clone();
    child.definition_sha256 = fingerprint(&child, "definition_sha256").unwrap();
    let mut owner = token0.clone();
    owner.abilities.push(AbilityDefinition {
        id: format!("{}:granted:{key}", owner.id),
        kind: AbilityKind::Triggered { event: np_program_mechanics::artifacts::TriggerEvent::SelfAttacked },
        targets: vec![], instructions: vec![create_token(child_id)],
        costs: None, modes: vec![], mode_count: None, min_modes: None,
        max_modes: None, allow_repeat_modes: false, target_groups: vec![],
    });
    owner.definition_sha256 = fingerprint(&owner, "definition_sha256").unwrap();
    let mut nested = vec![child, owner, token1.clone()];
    assert!(materialize_tokens(std::slice::from_ref(&card), &nested, 6).is_ok());
    assert!(materialize_tokens(std::slice::from_ref(&card), &nested[1..], 6).is_err());
    nested[1].abilities[0].id.push_str(":other");
    nested[1].definition_sha256 = fingerprint(&nested[1], "definition_sha256").unwrap();
    assert!(materialize_tokens(std::slice::from_ref(&card), &nested, 6).is_err());

    // Modal derivative identities require schema-v6.
    assert!(
        materialize_tokens(
            std::slice::from_ref(&card),
            &[token0.clone(), token1.clone()],
            5,
        )
        .unwrap_err()
        .to_string()
        .contains("invalid authored parent instruction address")
    );

    // Missing modal derivative token fails closure check.
    assert!(
        materialize_tokens(std::slice::from_ref(&card), std::slice::from_ref(&token0), 6)
            .unwrap_err()
            .to_string()
            .contains("exact derivative closure missing")
    );

    // Swapped mode IDs fail parent instruction verification.
    let mut swapped = card.clone();
    swapped.abilities[0].modes[0].instructions = vec![create_token(mode1_id.clone())];
    swapped.abilities[0].modes[1].instructions = vec![Operation::Sequence {
        body: vec![create_token(mode0_id.clone())],
    }];
    assert!(
        materialize_tokens(&[swapped], &[token0.clone(), token1], 6)
            .unwrap_err()
            .to_string()
            .contains("parent instruction does not create this exact derivative")
    );

    // Modal derivative without instruction_path fails closed.
    let token0_no_path = make_token(mode0_id.clone(), None);
    assert!(materialize_tokens(std::slice::from_ref(&card), &[token0_no_path], 6).is_err());

    // Non-modal flat derivative ID cannot satisfy a modal instruction body.
    let flat_id = derivative_id(&ability_id, &mode0_path).unwrap();
    let flat_token = make_token(flat_id.clone(), None);
    let mut flat_modal_card = card.clone();
    flat_modal_card.abilities[0].modes[0].instructions = vec![create_token(flat_id)];
    assert!(
        materialize_tokens(&[flat_modal_card], &[flat_token], 6)
            .unwrap_err()
            .to_string()
            .contains("parent instruction does not create this exact derivative")
    );

    // Modal derivative ID cannot target a non-modal ability.
    let mut non_modal_card = card;
    non_modal_card.abilities[0].modes.clear();
    assert!(
        materialize_tokens(&[non_modal_card], &[token0], 6)
            .unwrap_err()
            .to_string()
            .contains("invalid authored parent instruction address")
    );
}

#[test]
fn announced_mana_value_targets_require_paid_x_and_v6() {
    use np_program_mechanics::artifacts::object_predicate::{ManaValueFilter, TargetPredicateFilter};
    let invalid = |reason: &str| ArtifactError::new(reason.to_string());
    let mut ability = AbilityDefinition {
        id: format!("{CARD_A}:spell:x"),
        kind: AbilityKind::Spell,
        targets: vec![TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                target_predicate: Some(TargetPredicateFilter::ManaValueEqualsAnnouncedX),
                ..ObjectPredicate::default()
            },
        }],
        instructions: Vec::new(),
        costs: None,
        modes: Vec::new(),
        mode_count: None,
        min_modes: None,
        max_modes: None,
        allow_repeat_modes: false,
        target_groups: Vec::new(),
    };
    assert!(validate_ability_targets(&ability, 6, &invalid).is_err());
    ability.costs = Some(np_program_mechanics::artifacts::cost::CostSpec {
        x_units: 2,
        ..Default::default()
    });
    assert!(validate_ability_targets(&ability, 5, &invalid).is_err());
    assert!(validate_ability_targets(&ability, 6, &invalid).is_ok());
    if let TargetRequirement::Object { predicate } = &mut ability.targets[0] {
        predicate.mana_value = Some(ManaValueFilter::AtMost(2));
    }
    assert!(validate_ability_targets(&ability, 6, &invalid).is_err());
}

#[test]
fn validate_ability_targets_checks_stack_ability_source_predicate() {
    use np_program_mechanics::artifacts::action_targets::StackAbilityKind;

    let invalid = |reason: &str| ArtifactError::new(reason.to_string());
    let ability_with_target = |target: TargetRequirement| AbilityDefinition {
        id: format!("{CARD_A}:spell:stifle"),
        kind: AbilityKind::Spell,
        targets: vec![target],
        instructions: Vec::new(),
        costs: None,
        modes: Vec::new(),
        mode_count: None,
        min_modes: None,
        max_modes: None,
        allow_repeat_modes: false,
        target_groups: Vec::new(),
    };

    let battlefield_artifact = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        types_all: vec![CardType::Artifact],
        ..ObjectPredicate::default()
    };
    let graveyard_creature = ObjectPredicate {
        zones: vec![Zone::Graveyard],
        types_all: vec![CardType::Creature],
        ..ObjectPredicate::default()
    };

    let any_ability = ability_with_target(TargetRequirement::StackAbility {
        kind: StackAbilityKind::Any,
        source_predicate: None,
    });
    assert!(validate_ability_targets(&any_ability, 6, &invalid).is_ok());
    assert!(
        validate_ability_targets(&any_ability, 5, &invalid)
            .unwrap_err()
            .to_string()
            .contains("schema-v6")
    );

    let activated_artifact = ability_with_target(TargetRequirement::StackAbility {
        kind: StackAbilityKind::Activated,
        source_predicate: Some(battlefield_artifact),
    });
    assert!(validate_ability_targets(&activated_artifact, 6, &invalid).is_ok());
    assert!(
        validate_ability_targets(&activated_artifact, 5, &invalid)
            .unwrap_err()
            .to_string()
            .contains("schema-v6")
    );

    // Source predicate allows non-stack source zones (e.g., Graveyard).
    let graveyard_source = ability_with_target(TargetRequirement::StackAbility {
        kind: StackAbilityKind::Triggered,
        source_predicate: Some(graveyard_creature),
    });
    assert!(validate_ability_targets(&graveyard_source, 6, &invalid).is_ok());

    // Invalid source predicate (empty zones) fails validation.
    let invalid_source = ability_with_target(TargetRequirement::StackAbility {
        kind: StackAbilityKind::Activated,
        source_predicate: Some(ObjectPredicate::default()),
    });
    assert!(validate_ability_targets(&invalid_source, 6, &invalid).is_err());
}

#[test]
fn v6_allows_duplicate_cascade_and_face_down_cast_permissions_on_lands() {
    use np_program_mechanics::artifacts::{CastPermission, Keyword};

    let empty_spell = || AbilityDefinition {
        id: format!("{CARD_A}:spell:front"),
        kind: AbilityKind::Spell,
        targets: Vec::new(),
        instructions: Vec::new(),
        costs: None,
        modes: Vec::new(),
        mode_count: None,
        min_modes: None,
        max_modes: None,
        allow_repeat_modes: false,
        target_groups: Vec::new(),
    };

    // CR 702.85b: duplicate printed Cascade (Maelstrom Wanderer / Apex Devastator)
    // is allowed on schema-v6 and rejected on schema-v5.
    for cascade_count in [2usize, 4usize] {
        let mut cascade_creature = base_card(vec![CardType::Creature]);
        cascade_creature.power = Some(7);
        cascade_creature.toughness = Some(5);
        cascade_creature.keywords = vec![Keyword::Cascade; cascade_count];
        cascade_creature.abilities = vec![empty_spell()];
        assert!(validate_card(&cascade_creature, 6).is_ok());
        assert!(
            validate_card(&cascade_creature, 5)
                .unwrap_err()
                .to_string()
                .contains("unsupported or duplicated printed characteristics")
        );
    }

    // Non-repeatable printed keywords remain strictly rejected on schema-v6.
    let mut dup_flying = base_card(vec![CardType::Creature]);
    dup_flying.power = Some(2);
    dup_flying.toughness = Some(2);
    dup_flying.keywords = vec![Keyword::Flying, Keyword::Flying];
    dup_flying.abilities = vec![empty_spell()];
    assert!(
        validate_card(&dup_flying, 6)
            .unwrap_err()
            .to_string()
            .contains("unsupported or duplicated printed characteristics")
    );

    let mut mixed_dup = dup_flying.clone();
    mixed_dup.keywords = vec![Keyword::Cascade, Keyword::Flying, Keyword::Flying];
    assert!(
        validate_card(&mixed_dup, 6)
            .unwrap_err()
            .to_string()
            .contains("unsupported or duplicated printed characteristics")
    );

    // Face-down CastPermission (Morph/Megamorph/Disguise/Cloak) on Land sources
    // (e.g., Zoetic Cavern) is allowed on schema-v6 and rejected on schema-v5.
    let land_with_permission = |permission: CastPermission, token: bool| {
        let mut land = base_card(vec![CardType::Land]);
        land.mana_cost = None;
        land.token = token;
        land.abilities = vec![
            mana_ability(&format!("{CARD_A}:mana:0"), ManaColor::Colorless),
            AbilityDefinition {
                id: format!("{CARD_A}:cast:perm"),
                kind: AbilityKind::CastPermission { permission },
                targets: Vec::new(),
                instructions: Vec::new(),
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            },
        ];
        land
    };
    let two_generic = ManaCost {
        generic: 2,
        colored: [0; 6],
    };
    for permission in [
        CastPermission::Morph {
            mana: two_generic,
            additional_costs: Vec::new(),
        },
        CastPermission::Megamorph { mana: two_generic },
        CastPermission::Disguise {
            mana: two_generic,
            extended_mana: None,
        },
        CastPermission::Cloak { mana: two_generic },
    ] {
        let land = land_with_permission(permission, false);
        assert!(validate_card(&land, 6).is_ok());
        assert!(
            validate_card(&land, 5)
                .unwrap_err()
                .to_string()
                .contains("cast permission requires a V5 printed spell source")
        );
    }

    // Non-face-down CastPermission and token Lands remain rejected on schema-v6.
    for illegal in [
        CastPermission::PrintedFlash,
        CastPermission::Flashback {
            mana: two_generic,
            life_payment: 0,
        },
        CastPermission::Escape {
            mana: two_generic,
            exile_other_count: 1,
        },
    ] {
        assert!(
            validate_card(&land_with_permission(illegal, false), 6)
                .unwrap_err()
                .to_string()
                .contains("cast permission requires a V5 printed spell source")
        );
    }
    assert!(
        validate_card(
            &land_with_permission(
                CastPermission::Morph {
                    mana: two_generic,
                    additional_costs: Vec::new(),
                },
                true,
            ),
            6
        )
        .is_err()
    );
}

#[test]
fn v6_allows_kindred_auras_and_vehicle_stat_definition_pt() {
    use np_program_mechanics::artifacts::AuraEnchant;
    use np_program_mechanics::artifacts::quantity::DefinedStat;

    // Kindred Enchantment Aura (e.g., Bound in Silence) allowed on schema-v6 only,
    // without equipment/fortification subtypes or extra card types.
    let enchant = AuraEnchant {
        ability: format!("{CARD_A}:static:front:n1"),
        predicate: Some(ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::Any,
            exclude_source: true,
            types_all: vec![CardType::Creature],
            ..ObjectPredicate::default()
        }),
        player: None,
    };
    let kindred_aura = |card_types: Vec<CardType>, subtypes: Vec<&str>| {
        let mut card = base_card(card_types);
        card.subtypes = subtypes.into_iter().map(String::from).collect();
        card.aura_enchant = Some(enchant.clone());
        card.abilities = vec![AbilityDefinition {
            id: format!("{CARD_A}:spell:front"),
            kind: AbilityKind::Spell,
            targets: vec![enchant.target_requirement()],
            instructions: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        }];
        card
    };
    for types in [
        vec![CardType::Kindred, CardType::Enchantment],
        vec![CardType::Enchantment, CardType::Kindred],
    ] {
        let card = kindred_aura(types, vec!["rebel", "aura"]);
        assert!(validate_card(&card, 6).is_ok());
        assert!(validate_card(&card, 5).is_err());
    }
    assert!(
        validate_card(
            &kindred_aura(
                vec![CardType::Kindred, CardType::Enchantment, CardType::Artifact],
                vec!["rebel", "aura"],
            ),
            6
        )
        .unwrap_err()
        .to_string()
        .contains("unsupported mixed Aura source form")
    );
    for bad_subtype in ["equipment", "fortification"] {
        assert!(
            validate_card(
                &kindred_aura(
                    vec![CardType::Kindred, CardType::Enchantment],
                    vec!["aura", bad_subtype],
                ),
                6
            )
            .unwrap_err()
            .to_string()
            .contains("unsupported mixed Aura source form")
        );
    }

    // Artifact Vehicle with StatDefinition P/T (Brotherhood Vertibird / Lumbering Worldwagon)
    // is allowed on schema-v6 and rejected on schema-v5 and adjacent invalid shapes.
    let battlefield_creatures = QueryQuantity {
        domain: QueryDomain::Battlefield,
        predicate: equip_target_predicate(),
        reduction: QueryReduction::Count,
    };
    let stat_ability = |id: &str, characteristic: EffectiveStat| AbilityDefinition {
        id: id.into(),
        kind: AbilityKind::StatDefinition {
            definition: DefinedStat {
                characteristic,
                quantity: battlefield_creatures.clone(),
                offset: 0,
            },
        },
        targets: Vec::new(),
        instructions: Vec::new(),
        costs: None,
        modes: Vec::new(),
        mode_count: None,
        min_modes: None,
        max_modes: None,
        allow_repeat_modes: false,
        target_groups: Vec::new(),
    };
    let empty_spell = || AbilityDefinition {
        id: format!("{CARD_A}:spell:front"),
        kind: AbilityKind::Spell,
        targets: Vec::new(),
        instructions: Vec::new(),
        costs: None,
        modes: Vec::new(),
        mode_count: None,
        min_modes: None,
        max_modes: None,
        allow_repeat_modes: false,
        target_groups: Vec::new(),
    };

    let mut star_four_vehicle = base_card(vec![CardType::Artifact]);
    star_four_vehicle.subtypes = vec!["vehicle".into()];
    star_four_vehicle.power = None;
    star_four_vehicle.toughness = Some(4);
    star_four_vehicle.abilities = vec![
        empty_spell(),
        stat_ability(&format!("{CARD_A}:stat:power"), EffectiveStat::Power),
    ];
    assert!(validate_card(&star_four_vehicle, 6).is_ok());
    assert!(validate_card(&star_four_vehicle, 5).is_err());

    let mut star_star_vehicle = base_card(vec![CardType::Artifact]);
    star_star_vehicle.subtypes = vec!["vehicle".into()];
    star_star_vehicle.abilities = vec![
        empty_spell(),
        stat_ability(&format!("{CARD_A}:stat:power"), EffectiveStat::Power),
        stat_ability(&format!("{CARD_A}:stat:toughness"), EffectiveStat::Toughness),
    ];
    assert!(validate_card(&star_star_vehicle, 6).is_ok());
    assert!(validate_card(&star_star_vehicle, 5).is_err());

    // Partial StatDefinition Vehicle, printed+StatDefinition conflict, duplicate axis,
    // and non-Vehicle Artifact with StatDefinition all fail closed on schema-v6.
    let mut partial_vehicle = star_four_vehicle.clone();
    partial_vehicle.toughness = None;
    assert!(validate_card(&partial_vehicle, 6).is_err());

    let mut conflict_vehicle = star_four_vehicle.clone();
    conflict_vehicle.power = Some(3);
    assert!(validate_card(&conflict_vehicle, 6).is_err());

    let mut dup_axis_vehicle = star_four_vehicle.clone();
    dup_axis_vehicle
        .abilities
        .push(stat_ability(&format!("{CARD_A}:stat:power2"), EffectiveStat::Power));
    assert!(validate_card(&dup_axis_vehicle, 6).is_err());

    let mut non_vehicle = star_four_vehicle.clone();
    non_vehicle.subtypes.clear();
    assert!(validate_card(&non_vehicle, 6).is_err());
}

#[test]
fn v6_allows_prelude_creature_power_damage_pair_without_weakening_v5() {
    use np_program_mechanics::artifacts::CounterKind;
    use np_program_ir::layer_spec::Modifier;

    let creature_req = |controller: ControllerRelation| TargetRequirement::Object {
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller,
            types_all: vec![CardType::Creature],
            ..ObjectPredicate::default()
        },
    };
    let two_targets = || {
        vec![
            creature_req(ControllerRelation::ContextController),
            creature_req(ControllerRelation::Opponent),
        ]
    };
    let make_spell = |targets: Vec<TargetRequirement>, instructions: Vec<Operation>| {
        let mut card = base_card(vec![CardType::Sorcery]);
        card.abilities = vec![AbilityDefinition {
            id: format!("{CARD_A}:spell:front"),
            kind: AbilityKind::Spell,
            targets,
            instructions,
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        }];
        card
    };

    let valid_cases = [
        vec![
            Operation::ModifyTarget {
                target: 0,
                modifier: Modifier {
                    granted_abilities: Vec::new(),
                    power: 2,
                    toughness: 2,
                    keywords: Vec::new(),
                    remove_keywords: Vec::new(),
                    protection: Vec::new(),
                },
                condition: None,
            },
            Operation::CreaturePowerDamage {
                source: 0,
                recipient: 1,
                mode: CreatureDamageMode::Fight,
            },
        ],
        vec![
            Operation::AddCounters {
                target: 0,
                kind: CounterKind::PlusOnePlusOne,
                count: 1,
            },
            Operation::CreaturePowerDamage {
                source: 0,
                recipient: 1,
                mode: CreatureDamageMode::OneSided,
            },
        ],
        vec![
            Operation::Proliferate,
            Operation::CreaturePowerDamage {
                source: 0,
                recipient: 1,
                mode: CreatureDamageMode::Fight,
            },
        ],
    ];
    for instructions in valid_cases {
        let card = make_spell(two_targets(), instructions);
        assert!(validate_card(&card, 6).is_ok());
        assert!(
            validate_card(&card, 5)
                .unwrap_err()
                .to_string()
                .contains("invalid ability key or number of target slots")
        );
    }

    // Adjacent invalid shapes stay rejected on schema-v6.
    let invalid_cases = [
        (
            two_targets(),
            vec![
                Operation::Proliferate,
                Operation::CreaturePowerDamage {
                    source: 1,
                    recipient: 0,
                    mode: CreatureDamageMode::Fight,
                },
            ],
        ),
        (
            two_targets(),
            vec![
                Operation::ModifyTarget {
                    target: 1,
                    modifier: Modifier {
                        granted_abilities: Vec::new(),
                        power: 1,
                        toughness: 0,
                        keywords: Vec::new(),
                        remove_keywords: Vec::new(),
                        protection: Vec::new(),
                    },
                    condition: None,
                },
                Operation::CreaturePowerDamage {
                    source: 0,
                    recipient: 1,
                    mode: CreatureDamageMode::OneSided,
                },
            ],
        ),
        (
            two_targets(),
            vec![
                Operation::Draw { amount: 1 },
                Operation::CreaturePowerDamage {
                    source: 0,
                    recipient: 1,
                    mode: CreatureDamageMode::Fight,
                },
            ],
        ),
        (
            two_targets(),
            vec![
                Operation::Proliferate,
                Operation::CreaturePowerDamage {
                    source: 0,
                    recipient: 1,
                    mode: CreatureDamageMode::Fight,
                },
                Operation::Draw { amount: 1 },
            ],
        ),
        (
            vec![
                creature_req(ControllerRelation::ContextController),
                creature_req(ControllerRelation::Opponent),
                creature_req(ControllerRelation::Opponent),
            ],
            vec![
                Operation::Proliferate,
                Operation::CreaturePowerDamage {
                    source: 0,
                    recipient: 1,
                    mode: CreatureDamageMode::Fight,
                },
            ],
        ),
    ];
    for (targets, instructions) in invalid_cases {
        let card = make_spell(targets, instructions);
        assert!(
            validate_card(&card, 6)
                .unwrap_err()
                .to_string()
                .contains("invalid ability key or number of target slots")
        );
    }
}

#[test]
fn v5_and_v6_allow_snow_instant_and_sorcery_but_reject_v4_and_tokens() {
    for card_type in [CardType::Instant, CardType::Sorcery] {
        let mut card = base_card(vec![card_type]);
        card.snow = true;
        card.abilities.push(AbilityDefinition {
            id: format!("{CARD_A}:spell:front"),
            kind: AbilityKind::Spell,
            targets: Vec::new(),
            instructions: vec![Operation::Draw { amount: 1 }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        });
        assert!(validate_card(&card, 6).is_ok());
        assert!(validate_card(&card, 5).is_ok());
        assert!(validate_card(&card, 4).is_err());
    }

    let mut snow_token = base_card(vec![CardType::Creature]);
    snow_token.snow = true;
    snow_token.token = true;
    snow_token.mana_cost = None;
    snow_token.power = Some(1);
    snow_token.toughness = Some(1);
    assert!(validate_card(&snow_token, 6).is_err());
}

#[test]
fn v6_cast_cost_allows_keywords_all_predicate_and_keeps_v5_and_token_gated() {
    use np_program_mechanics::artifacts::action_targets::AffectedSpellController;
    use np_program_mechanics::artifacts::{CastCostModifier, Keyword};

    let make_card = |predicate: ObjectPredicate| {
        let mut card = base_card(vec![CardType::Creature]);
        card.power = Some(2);
        card.toughness = Some(2);
        card.abilities = vec![
            AbilityDefinition {
                id: format!("{CARD_A}:spell:front"),
                kind: AbilityKind::Spell,
                targets: Vec::new(),
                instructions: Vec::new(),
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            },
            AbilityDefinition {
                id: format!("{CARD_A}:static:front:0"),
                kind: AbilityKind::CastCost {
                    modifier: CastCostModifier {
                        rule: None,
                        predicate,
                        generic_reduction: 1,
                        generic_increase: 0,
                        affected_controller: AffectedSpellController::SourceController,
                        quantity: None,
                        applies_to_self: false,
                        condition: None,
                        target_condition: None,
                    },
                },
                targets: Vec::new(),
                instructions: Vec::new(),
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            },
        ];
        card
    };

    let flying_spell = ObjectPredicate {
        zones: vec![Zone::Stack],
        types_all: vec![CardType::Creature],
        keywords_all: vec![Keyword::Flying],
        ..ObjectPredicate::default()
    };
    let card = make_card(flying_spell.clone());
    assert!(validate_card(&card, 6).is_ok());
    assert!(validate_card(&card, 5).is_err());

    let token_spell = ObjectPredicate {
        zones: vec![Zone::Stack],
        types_all: vec![CardType::Creature],
        token: Some(true),
        ..ObjectPredicate::default()
    };
    assert!(validate_card(&make_card(token_spell), 6).is_err());
}

#[test]
fn v6_allows_multiple_modifies_entry_counters_rules_without_relaxing_other_axes() {
    use np_program_mechanics::artifacts::entry::{
        CounterReplacementCondition, EntryCounterEffectScope, EntryCounterRelation,
        EntryCounterTargetKind,
    };

    let make_rule = |placing_player_relation: EntryCounterRelation,
                     multiplier: u32,
                     additional: u32| EntryRule::ModifiesEntryCounters {
        condition: CounterReplacementCondition {
            effect_scope: EntryCounterEffectScope::Any,
            placing_player_relation,
            target_controller_relation: EntryCounterRelation::SourceController,
            target_kinds: vec![EntryCounterTargetKind::Permanent],
            counter_names: vec![CounterKind::PlusOnePlusOne],
            target_types_all: Vec::new(),
            target_types_any: Vec::new(),
            exclude_source: false,
            only_source: false,
            instruction_order_version: None,
        },
        multiplier,
        additional: additional as i32,
        halve_round_down: false,
    };

    let mut card = base_card(vec![CardType::Creature]);
    card.power = Some(2);
    card.toughness = Some(2);
    card.abilities = vec![
        AbilityDefinition {
            id: format!("{CARD_A}:spell:front"),
            kind: AbilityKind::Spell,
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        },
        AbilityDefinition {
            id: format!("{CARD_A}:static:front:0"),
            kind: AbilityKind::Entry {
                rule: make_rule(EntryCounterRelation::SourceController, 2, 0),
            },
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        },
        AbilityDefinition {
            id: format!("{CARD_A}:static:front:1"),
            kind: AbilityKind::Entry {
                rule: make_rule(EntryCounterRelation::Opponent, 1, 1),
            },
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        },
    ];
    assert!(validate_card(&card, 6).is_ok());
    assert!(validate_card(&card, 5).is_err());

    // Other entry axes remain strictly unique on v6.
    let mut dup_tapped = base_card(vec![CardType::Artifact]);
    dup_tapped.abilities = vec![
        AbilityDefinition {
            id: format!("{CARD_A}:spell:front"),
            kind: AbilityKind::Spell,
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        },
        AbilityDefinition {
            id: format!("{CARD_A}:static:front:0"),
            kind: AbilityKind::Entry {
                rule: EntryRule::Tapped,
            },
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        },
        AbilityDefinition {
            id: format!("{CARD_A}:static:front:1"),
            kind: AbilityKind::Entry {
                rule: EntryRule::Tapped,
            },
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        },
    ];
    assert!(validate_card(&dup_tapped, 6).is_err());
}
