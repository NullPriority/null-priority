use super::card_checks::{is_v6_non_creature_keyword_allowed, validate_keyword_gating};
use super::ability_checks::validate_groups;
use super::*;
use crate::test_support::{fixture_ability, fixture_catalog, fixture_catalog_v6, fixture_catalog_v6_with_tokens};
use np_program_mechanics::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};
use np_program_mechanics::artifacts::continuous::EquipGrant;
use np_program_mechanics::artifacts::entry::{EntryRule, IntrinsicCounterType};
use np_program_mechanics::artifacts::quantity::{
    ConditionSubject, PublicCondition, QueryDomain, QueryQuantity, QueryReduction,
};
use np_program_mechanics::artifacts::{
    AbilityDefinition, ActivationCost, ActivationRequirements, ActivationSpec,
    CounterKind, ModeDefinition, ModeId,
};
use np_program_mechanics::combat_spec::creature_damage::CreatureDamageMode;

use crate::test_support::{
    VALIDATION_CARD_ID as CARD_A, validation_base_card as base_card, validation_zero_mana as zero_mana,
};



#[test]
fn awaken_additional_slot_requires_the_exact_paired_land_program() {
    use np_program_mechanics::artifacts::awaken;
    let mut card = base_card(vec![CardType::Sorcery]);
    let ordinary = fixture_ability(
        format!("{CARD_A}:spell:front"), AbilityKind::Spell,
        vec![TargetRequirement::Creature], vec![Operation::AddCounters {
            target: 0, kind: CounterKind::PlusOnePlusOne, count: 2,
        }],
    );
    let paid = awaken::paid_program(
        &ordinary, format!("{CARD_A}:spell:front:awaken"),
        ManaCost { generic: 3, ..zero_mana() }, 3,
    ).unwrap();
    card.abilities = vec![ordinary, paid];
    fixture_catalog_v6(vec![card.clone()]).unwrap();
    let mut wrong_land = card.clone();
    wrong_land.abilities[1].targets[1] = TargetRequirement::Creature;
    assert!(fixture_catalog_v6(vec![wrong_land]).is_err());
    let mut wrong_body = card.clone();
    wrong_body.abilities[1].instructions.remove(0);
    assert!(fixture_catalog_v6(vec![wrong_body]).is_err());
    card.abilities[1].targets.push(TargetRequirement::Creature);
    assert!(fixture_catalog_v6(vec![card]).is_err());
}


pub(super) fn equip_target_predicate() -> ObjectPredicate {
    ObjectPredicate {
        zones: vec![Zone::Battlefield],
        controller: ControllerRelation::ContextController,
        types_all: vec![CardType::Creature],
        ..ObjectPredicate::default()
    }
}

fn puresteel_equip_grant(ability_id: String, minimum: i32) -> EquipGrant {
    let controlled_artifacts = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        controller: ControllerRelation::ContextController,
        types_all: vec![CardType::Artifact],
        ..ObjectPredicate::default()
    };
    EquipGrant {
        recipients: ObjectPredicate {
            subtypes_any: vec!["equipment".into()],
            ..controlled_artifacts.clone()
        },
        condition: PublicCondition::QuantityAtLeast {
            subject: ConditionSubject::Source,
            quantity: QueryQuantity {
                domain: QueryDomain::Battlefield,
                predicate: controlled_artifacts,
                reduction: QueryReduction::Count,
            },
            minimum,
        },
        ability: ability_id,
    }
}

fn granted_equip_activation(mana: ManaCost) -> ActivationSpec {
    ActivationSpec {
        access: np_program_mechanics::artifacts::ActivationAccess::BattlefieldController,
        timing: ActivationTiming::Sorcery,
        cost: ActivationCost {
            mana,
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
    }
}

fn puresteel_fixture(mana: ManaCost) -> CardDefinition {
    let granted_id = format!("{CARD_A}:granted:front:equip0");
    let mut card = base_card(vec![CardType::Creature]);
    card.subtypes = vec!["human".into(), "knight".into()];
    card.power = Some(2);
    card.toughness = Some(2);
    card.colors = vec![ManaColor::White];
    card.color_identity = vec![ManaColor::White];
    card.mana_cost = Some(ManaCost {
        generic: 0,
        colored: [2, 0, 0, 0, 0, 0],
    });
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
            id: format!("{CARD_A}:static:front:equip-grant"),
            kind: AbilityKind::EquipGrant {
                grant: puresteel_equip_grant(granted_id.clone(), 3),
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
            id: granted_id,
            kind: AbilityKind::GrantedEquip {
                activation: granted_equip_activation(mana),
            },
            targets: vec![TargetRequirement::Object {
                predicate: equip_target_predicate(),
            }],
            instructions: vec![Operation::AttachSource { target: 0 }],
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
}

pub(super) fn mana_ability(id: &str, color: ManaColor) -> AbilityDefinition {
    let mut bundle = [0; 6];
    bundle[color.index()] = 1;
    AbilityDefinition {
        id: id.into(),
        kind: AbilityKind::Activated {
            activation: ActivationSpec {
                access: np_program_mechanics::artifacts::ActivationAccess::BattlefieldController,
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
                result: ActivationResult::Mana(np_program_mechanics::artifacts::ManaOutput::FixedBundle(bundle)),
                spend_restriction: None,
                requirements: ActivationRequirements::default(),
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
    }
}

#[test]
fn equip_grant_and_granted_equip_validate_strictly() {
    let valid_zero = puresteel_fixture(zero_mana());
    assert!(validate_card(&valid_zero, 6).is_ok());
    assert!(validate_card(&valid_zero, 5).is_err());

    let valid_bounded = puresteel_fixture(ManaCost {
        generic: 1,
        colored: [0; 6],
    });
    assert!(validate_card(&valid_bounded, 6).is_ok());

    // Rejects excessive mana cost.
    let unbounded = puresteel_fixture(ManaCost {
        generic: MAX_GRANTED_EQUIP_MANA_VALUE as u16 + 1,
        colored: [0; 6],
    });
    assert!(validate_card(&unbounded, 6).is_err());

    // Rejects off-identity colored cost.
    let off_color = puresteel_fixture(ManaCost {
        generic: 0,
        colored: [0, 0, 1, 0, 0, 0],
    });
    assert!(validate_card(&off_color, 6).is_err());

    // Rejects missing sibling GrantedEquip.
    let mut missing_sibling = puresteel_fixture(zero_mana());
    missing_sibling.abilities.pop();
    assert!(validate_card(&missing_sibling, 6).is_err());

    // Rejects orphan GrantedEquip with no EquipGrant.
    let mut orphan = puresteel_fixture(zero_mana());
    orphan.abilities.remove(1);
    assert!(validate_card(&orphan, 6).is_err());

    // Rejects non-equipment recipient predicate.
    let mut wrong_recipient = puresteel_fixture(zero_mana());
    if let AbilityKind::EquipGrant { grant } = &mut wrong_recipient.abilities[1].kind {
        grant.recipients.subtypes_any.clear();
    }
    assert!(validate_card(&wrong_recipient, 6).is_err());

    // Rejects zero-minimum metalcraft condition.
    let mut empty_cond = puresteel_fixture(zero_mana());
    if let AbilityKind::EquipGrant { grant } = &mut empty_cond.abilities[1].kind {
        if let PublicCondition::QuantityAtLeast { minimum, .. } = &mut grant.condition {
            *minimum = 0;
        }
    }
    assert!(validate_card(&empty_cond, 6).is_err());
}

#[test]
fn card_type_matrix_accepts_valid_combos_and_rejects_invalid_ones() {
    // Artifact Creature Enchantment (non-Aura).
    let mut ace = base_card(vec![
        CardType::Artifact,
        CardType::Creature,
        CardType::Enchantment,
    ]);
    ace.power = Some(3);
    ace.toughness = Some(3);
    ace.abilities.push(AbilityDefinition {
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
    });
    assert!(validate_card(&ace, 6).is_ok());

    // Snow Land (v5+).
    let mut snow_land = base_card(vec![CardType::Land]);
    snow_land.snow = true;
    snow_land.basic = true;
    snow_land.mana_cost = None;
    snow_land.subtypes = vec!["plains".into()];
    snow_land
        .abilities
        .push(mana_ability(&format!("{CARD_A}:mana:0"), ManaColor::White));
    assert!(validate_card(&snow_land, 5).is_ok());
    assert!(validate_card(&snow_land, 4).is_err());

    // World Enchantment (v6+).
    let mut world_enchant = base_card(vec![CardType::Enchantment]);
    world_enchant.world = true;
    world_enchant.abilities.push(AbilityDefinition {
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
    });
    assert!(validate_card(&world_enchant, 6).is_ok());
    assert!(validate_card(&world_enchant, 5).is_err());

    // Planeswalker with matching intrinsic loyalty counter (v6+).
    let mut pw = base_card(vec![CardType::Planeswalker]);
    pw.legendary = true;
    pw.abilities = vec![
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
            id: format!("{CARD_A}:entry:loyalty"),
            kind: AbilityKind::Entry {
                rule: EntryRule::IntrinsicCounter {
                    counter: CounterKind::Loyalty,
                    amount: 3,
                    required_type: Some(IntrinsicCounterType::Planeswalker),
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
    assert!(validate_card(&pw, 6).is_ok());
    assert!(validate_card(&pw, 5).is_err());

    // Mismatched intrinsic counter type fails closed.
    let mut bad_battle = base_card(vec![CardType::Battle]);
    bad_battle.abilities = vec![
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
            id: format!("{CARD_A}:entry:wrong"),
            kind: AbilityKind::Entry {
                rule: EntryRule::IntrinsicCounter {
                    counter: CounterKind::Loyalty,
                    amount: 3,
                    required_type: Some(IntrinsicCounterType::Planeswalker),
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
    assert!(validate_card(&bad_battle, 6).is_err());

    // Enchantment Land Saga (v6+) valid, rejected under v5 and if basic.
    let mut saga_land = base_card(vec![CardType::Enchantment, CardType::Land]);
    saga_land.mana_cost = None;
    saga_land.subtypes = vec!["saga".into()];
    saga_land.abilities = vec![
        mana_ability(&format!("{CARD_A}:mana:0"), ManaColor::Colorless),
        AbilityDefinition {
            id: format!("{CARD_A}:entry:lore"),
            kind: AbilityKind::Entry {
                rule: EntryRule::IntrinsicCounter {
                    counter: CounterKind::Lore,
                    amount: 1,
                    required_type: Some(IntrinsicCounterType::Saga),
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
    assert!(validate_card(&saga_land, 6).is_ok());
    assert!(validate_card(&saga_land, 5).is_err());
    saga_land.basic = true;
    assert!(validate_card(&saga_land, 6).is_err());
}

#[test]
fn multi_mode_creature_power_damage_and_target_groups_validate_strictly() {
    let controller_creature = TargetRequirement::Object {
        predicate: equip_target_predicate(),
    };
    let opponent_creature = TargetRequirement::Object {
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::Opponent,
            types_all: vec![CardType::Creature],
            ..ObjectPredicate::default()
        },
    };
    let mut modal_spell = base_card(vec![CardType::Instant]);
    modal_spell.abilities.push(AbilityDefinition {
        id: format!("{CARD_A}:spell:front"),
        kind: AbilityKind::Spell,
        targets: Vec::new(),
        instructions: Vec::new(),
        costs: None,
        modes: vec![
            ModeDefinition {
                id: ModeId(0),
                targets: vec![controller_creature.clone(), opponent_creature.clone()],
                instructions: vec![Operation::CreaturePowerDamage {
                    source: 0,
                    recipient: 1,
                    mode: CreatureDamageMode::Fight,
                }],
                target_groups: Vec::new(),
                distinct_this_turn: false,
            },
            ModeDefinition {
                id: ModeId(1),
                targets: Vec::new(),
                instructions: vec![Operation::Draw { amount: 1 }],
                target_groups: Vec::new(),
                distinct_this_turn: false,
            },
        ],
        mode_count: Some(2),
        min_modes: None,
        max_modes: None,
        allow_repeat_modes: false,
        target_groups: Vec::new(),
    });
    assert!(validate_card(&modal_spell, 6).is_ok());
    assert!(validate_card(&modal_spell, 5).is_err());

    // Mode count exceeding mode inventory fails closed.
    let mut over_count = modal_spell.clone();
    over_count.abilities[0].mode_count = Some(3);
    assert!(validate_card(&over_count, 6).is_err());

    // Swapped CreaturePowerDamage target indices fail closed.
    let mut swapped = modal_spell.clone();
    swapped.abilities[0].modes[0].instructions = vec![Operation::CreaturePowerDamage {
        source: 1,
        recipient: 0,
        mode: CreatureDamageMode::Fight,
    }];
    assert!(validate_card(&swapped, 6).is_err());

    // Up-to + distinct_controllers target group on a modal branch.
    let mut grouped_modal = modal_spell;
    grouped_modal.abilities[0].modes[1] = ModeDefinition {
        id: ModeId(1),
        targets: Vec::new(),
        instructions: vec![Operation::Draw { amount: 1 }],
        target_groups: vec![TargetGroup {
            id: TargetGroupId(0),
            requirement: TargetRequirement::Object {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    ..ObjectPredicate::default()
                },
            },
            count: TargetCount::up_to(2),
            division: None,
            division_spec: None,
            distinct_controllers: true,
            same_owner: false,
            globally_distinct: false,
            different_from_groups: Vec::new(),
            same_player_group: None,
            shared_permanent_type_group: None,
            activation_opponent_comparison: None,
        }],
        distinct_this_turn: false,
    };
    assert!(validate_card(&grouped_modal, 6).is_ok());

    let mut comparison_spell = grouped_modal.clone();
    let group = &mut comparison_spell.abilities[0].modes[1].target_groups[0];
    *group = TargetGroup::new(
        TargetGroupId(0),
        TargetRequirement::OpponentPlayer,
        TargetCount::Fixed(1),
    );
    group.activation_opponent_comparison =
        Some(np_program_mechanics::artifacts::ActivationOpponentComparison::MoreLife);
    assert!(group.validate().is_ok());
    assert!(validate_card(&comparison_spell, 6).is_err());

    // distinct_controllers on graveyard target fails closed.
    grouped_modal.abilities[0].modes[1].target_groups[0].requirement =
        TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                ..ObjectPredicate::default()
            },
        };
    assert!(validate_card(&grouped_modal, 6).is_err());
}

#[test]
fn validate_ability_modes_variable_repeat_and_invalid_bounds() {
    let mode = |id: u16| ModeDefinition {
        id: ModeId(id),
        targets: Vec::new(),
        instructions: vec![Operation::Draw { amount: 1 }],
        target_groups: Vec::new(),
        distinct_this_turn: false,
    };
    let modal_card = |mode_count, min_modes, max_modes, allow_repeat_modes, num_modes| {
        let mut card = base_card(vec![CardType::Enchantment]);
        card.abilities.push(AbilityDefinition {
            id: format!("{CARD_A}:spell"),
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
        });
        card.abilities.push(AbilityDefinition {
            id: format!("{CARD_A}:trigger:front:n1"),
            kind: AbilityKind::Triggered {
                event: TriggerEvent::SelfEnteredBattlefield,
            },
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: (0..num_modes).map(mode).collect(),
            mode_count,
            min_modes,
            max_modes,
            allow_repeat_modes,
            target_groups: Vec::new(),
        });
        card
    };

    // Black Market Connections (1..=3 of 3) & Flash Thompson (1..=2 of 2).
    let bmc = modal_card(None, Some(1), Some(3), false, 3);
    assert!(validate_card(&bmc, 6).is_ok());
    assert!(validate_card(&bmc, 5).is_err());
    let flash = modal_card(None, Some(1), Some(2), false, 2);
    assert!(validate_card(&flash, 6).is_ok());
    assert!(validate_card(&flash, 5).is_err());

    // Repeatable modes allowing max_modes > available modes up to 16.
    let repeat_3 = modal_card(None, Some(1), Some(3), true, 2);
    assert!(validate_card(&repeat_3, 6).is_ok());
    assert!(validate_card(&repeat_3, 5).is_err());
    let repeat_exact = modal_card(Some(3), None, None, true, 2);
    assert!(validate_card(&repeat_exact, 6).is_ok());

    // Matching exact mode_count + min == max == mode_count stays valid.
    let exact_match = modal_card(Some(2), Some(2), Some(2), false, 3);
    assert!(validate_card(&exact_match, 6).is_ok());

    // A V6 trigger may choose no modes if modes cannot repeat.
    let optional = modal_card(None, Some(0), Some(2), false, 3);
    assert!(validate_card(&optional, 6).is_ok());
    assert!(validate_card(&optional, 5).is_err());

    // Reject partial, conflicting, empty, inverted or excessive bounds.
    assert!(validate_card(&modal_card(None, Some(1), None, false, 3), 6).is_err());
    assert!(validate_card(&modal_card(None, None, Some(2), false, 3), 6).is_err());
    assert!(validate_card(&modal_card(Some(2), Some(1), Some(3), false, 3), 6).is_err());
    assert!(validate_card(&modal_card(None, Some(0), Some(2), true, 3), 6).is_err());
    assert!(validate_card(&modal_card(None, Some(0), Some(0), false, 3), 6).is_err());
    assert!(validate_card(&modal_card(None, Some(3), Some(2), false, 3), 6).is_err());
    assert!(validate_card(&modal_card(None, Some(1), Some(4), false, 3), 6).is_err());
    assert!(validate_card(&modal_card(None, Some(1), Some(17), true, 2), 6).is_err());
}

#[test]
fn v6_damage_rules_groups_amounts_kindred_and_saga_final_chapter_validate() {
    // Widened AddAmount accepted on v6, rejected on v5.
    let mut dmg = base_card(vec![CardType::Enchantment]);
    dmg.abilities = vec![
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
            id: format!("{CARD_A}:static:damage"),
            kind: AbilityKind::DamageRule {
                rule: np_program_mechanics::artifacts::DamageRule::AddAmount {
                    source: ObjectPredicate {
                        controller: ControllerRelation::ContextController,
                        types_any: vec![CardType::Instant, CardType::Sorcery],
                        ..ObjectPredicate::default()
                    },
                    recipient: np_program_mechanics::artifacts::damage_rules::DamageRecipientPredicate::Opponent,
                    combat: Some(false),
                    amount: 2,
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
    assert!(validate_card(&dmg, 6).is_ok());
    assert!(validate_card(&dmg, 5).is_err());

    // Undeclared different_from_groups reference fails closed.
    let bad_ref = vec![TargetGroup {
        different_from_groups: vec![TargetGroupId(3)],
        ..TargetGroup::new(
            TargetGroupId(0),
            TargetRequirement::Creature,
            TargetCount::Fixed(1),
        )
    }];
    assert!(validate_groups(6, &[], &bad_ref, None).is_err());

    // AmountExpr::Adjusted validated and version-gated.
    let mut adjusted_spell = base_card(vec![CardType::Sorcery]);
    adjusted_spell.abilities.push(AbilityDefinition {
        id: format!("{CARD_A}:spell:front"),
        kind: AbilityKind::Spell,
        targets: Vec::new(),
        instructions: vec![Operation::GainLifeAmount {
            amount: np_program_mechanics::artifacts::quantity::AmountExpr::Adjusted {
                expr: Box::new(np_program_mechanics::artifacts::quantity::AmountExpr::Fixed(5)),
                arithmetic: np_program_mechanics::artifacts::quantity::AmountArithmetic {
                    divisor: Some(2),
                    rounding: Some(np_program_mechanics::artifacts::quantity::RoundingMode::Up),
                    ..np_program_mechanics::artifacts::quantity::AmountArithmetic::default()
                },
            },
            recipient: np_program_mechanics::artifacts::RecipientRef::Controller,
        }],
        costs: None,
        modes: Vec::new(),
        mode_count: None,
        min_modes: None,
        max_modes: None,
        allow_repeat_modes: false,
        target_groups: Vec::new(),
    });
    assert!(validate_card(&adjusted_spell, 6).is_ok());
    assert!(validate_card(&adjusted_spell, 5).is_err());

    // Saga final_chapter validation.
    let mut saga = base_card(vec![CardType::Enchantment]);
    saga.subtypes = vec!["saga".into()];
    saga.abilities = vec![AbilityDefinition {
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
    }];
    assert!(validate_saga_final_chapter(&saga, Some(3), 6).is_ok());
    assert!(validate_saga_final_chapter(&saga, Some(0), 6).is_err());
    assert!(validate_saga_final_chapter(&saga, Some(3), 5).is_err());
    let non_saga = base_card(vec![CardType::Creature]);
    assert!(validate_saga_final_chapter(&non_saga, Some(3), 6).is_err());
    saga.saga_final_chapter = Some(3);
    assert!(validate_card(&saga, 6).is_ok());
    assert!(validate_card(&saga, 5).is_err());
    saga.saga_final_chapter = Some(0);
    assert!(validate_card(&saga, 6).is_err());

    // KindredTypeFilter inside AnyGraveyard target predicate validated on v6.
    let mut kindred_spell = base_card(vec![CardType::Sorcery]);
    kindred_spell.abilities.push(AbilityDefinition {
        id: format!("{CARD_A}:spell:front"),
        kind: AbilityKind::Spell,
        targets: vec![TargetRequirement::AnyGraveyard {
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                kindred: np_program_mechanics::artifacts::object_predicate::KindredTypeFilter {
                    required: true,
                    allowed_in_any: false,
                    excluded: false,
                },
                ..ObjectPredicate::default()
            },
            maximum_mana_value: None,
        }],
        instructions: vec![Operation::Draw { amount: 1 }],
        costs: None,
        modes: Vec::new(),
        mode_count: None,
        min_modes: None,
        max_modes: None,
        allow_repeat_modes: false,
        target_groups: Vec::new(),
    });
    assert!(validate_card(&kindred_spell, 6).is_ok());
    assert!(validate_card(&kindred_spell, 5).is_err());

    // CardType::Kindred Instant / Sorcery combos (CR 308) require schema-v6.
    let mut kindred_instant = base_card(vec![CardType::Kindred, CardType::Instant]);
    kindred_instant.subtypes = vec!["faerie".into()];
    kindred_instant.abilities.push(AbilityDefinition {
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
    assert!(validate_card(&kindred_instant, 6).is_ok());
    assert!(validate_card(&kindred_instant, 5).is_err());

    let mut standalone_kindred = base_card(vec![CardType::Kindred]);
    standalone_kindred.abilities.push(AbilityDefinition {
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
    });
    assert!(validate_card(&standalone_kindred, 6).is_err());

    let mut instant_sorcery = base_card(vec![CardType::Instant, CardType::Sorcery]);
    instant_sorcery.abilities.push(AbilityDefinition {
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
    assert!(validate_card(&instant_sorcery, 6).is_err());

    // Order-independent CardType::Kindred combos (CR 308) on schema-v6.
    for paired in [
        CardType::Instant,
        CardType::Sorcery,
        CardType::Enchantment,
        CardType::Artifact,
        CardType::Creature,
        CardType::Land,
    ] {
        for card_types in [
            vec![CardType::Kindred, paired],
            vec![paired, CardType::Kindred],
        ] {
            let mut kindred_card = base_card(card_types);
            kindred_card.subtypes = vec!["elf".into()];
            if paired == CardType::Land {
                kindred_card.mana_cost = None;
                kindred_card
                    .abilities
                    .push(mana_ability(&format!("{CARD_A}:mana:0"), ManaColor::Colorless));
            } else {
                if paired == CardType::Creature {
                    kindred_card.power = Some(1);
                    kindred_card.toughness = Some(1);
                }
                let instructions =
                    if matches!(paired, CardType::Instant | CardType::Sorcery) {
                        vec![Operation::Draw { amount: 1 }]
                    } else {
                        Vec::new()
                    };
                kindred_card.abilities.push(AbilityDefinition {
                    id: format!("{CARD_A}:spell:front"),
                    kind: AbilityKind::Spell,
                    targets: Vec::new(),
                    instructions,
                    costs: None,
                    modes: Vec::new(),
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: Vec::new(),
                });
            }
            assert!(validate_card(&kindred_card, 6).is_ok());
            assert!(validate_card(&kindred_card, 5).is_err());
        }
    }

    // Non-creature v6 keyword allowlist vs creature-only combat keywords.
    let invalid = |reason: &str| ArtifactError::new(reason);
    let allowed_non_creature = [
        np_program_mechanics::artifacts::Keyword::Flash,
        np_program_mechanics::artifacts::Keyword::SplitSecond,
        np_program_mechanics::artifacts::Keyword::Cascade,
        np_program_mechanics::artifacts::Keyword::Storm,
        np_program_mechanics::artifacts::Keyword::Rebound,
        np_program_mechanics::artifacts::Keyword::Changeling,
        np_program_mechanics::artifacts::Keyword::Devoid,
        np_program_mechanics::artifacts::Keyword::Extort,
        np_program_mechanics::artifacts::Keyword::Prowess,
        np_program_mechanics::artifacts::Keyword::Convoke,
        np_program_mechanics::artifacts::Keyword::Delve,
        np_program_mechanics::artifacts::Keyword::Protection,
        np_program_mechanics::artifacts::Keyword::Ward,
        np_program_mechanics::artifacts::Keyword::Hexproof,
        np_program_mechanics::artifacts::Keyword::Shroud,
        np_program_mechanics::artifacts::Keyword::Indestructible,
        np_program_mechanics::artifacts::Keyword::Phasing,
        np_program_mechanics::artifacts::Keyword::Banding,
        np_program_mechanics::artifacts::Keyword::Modular,
        np_program_mechanics::artifacts::Keyword::Sunburst,
        np_program_mechanics::artifacts::Keyword::Persist,
        np_program_mechanics::artifacts::Keyword::Undying,
    ];
    for keyword in allowed_non_creature {
        let mut non_creature = base_card(vec![CardType::Enchantment]);
        non_creature.keywords = vec![keyword];
        assert!(validate_keyword_gating(&non_creature, false, 6, &invalid).is_ok());
        assert!(validate_keyword_gating(&non_creature, false, 5, &invalid).is_err());
    }
    let mut artifact_indestructible = base_card(vec![CardType::Artifact]);
    artifact_indestructible.keywords = vec![np_program_mechanics::artifacts::Keyword::Indestructible];
    assert!(validate_keyword_gating(&artifact_indestructible, false, 4, &invalid).is_ok());
    assert!(validate_keyword_gating(&artifact_indestructible, false, 3, &invalid).is_err());

    for keyword in [
        np_program_mechanics::artifacts::Keyword::Flying,
        np_program_mechanics::artifacts::Keyword::Trample,
        np_program_mechanics::artifacts::Keyword::Deathtouch,
        np_program_mechanics::artifacts::Keyword::Menace,
        np_program_mechanics::artifacts::Keyword::Infect,
    ] {
        let mut non_creature = base_card(vec![CardType::Enchantment]);
        non_creature.keywords = vec![keyword];
        assert!(validate_keyword_gating(&non_creature, false, 6, &invalid).is_err());
    }
}

#[test]
fn dormant_combat_keywords_require_their_permanent_and_animation_scope() {
    use np_program_mechanics::artifacts::Keyword;
    let land = base_card(vec![CardType::Land]);
    assert!(is_v6_non_creature_keyword_allowed(&land,Keyword::Vigilance));
    assert!(!is_v6_non_creature_keyword_allowed(&land,Keyword::Flying));
    let mut artifact = base_card(vec![CardType::Artifact]);
    assert!(!is_v6_non_creature_keyword_allowed(&artifact,Keyword::Flying));
    let mut activation = np_program_mechanics::artifacts::ActivationSpec::from_v1(np_program_mechanics::artifacts::ManaColor::Blue);
    activation.result = np_program_mechanics::artifacts::ActivationResult::Stack;
    artifact.abilities.push(crate::test_support::fixture_ability("animate",
        AbilityKind::Activated {activation},vec![],vec![
        serde_json::from_value::<np_program_mechanics::artifacts::Operation>(serde_json::json!({
            "op":"modify_source_characteristics","card_types":["artifact","creature"],
            "base_power":1,"base_toughness":1
        })).unwrap()
    ]));
    assert!(is_v6_non_creature_keyword_allowed(&artifact,Keyword::Flying));
    assert!(!is_v6_non_creature_keyword_allowed(&artifact,Keyword::Vigilance));
}

#[test]
fn v6_stat_definitions_vehicles_and_scoped_keywords_validate_strictly() {
    use np_program_mechanics::artifacts::Keyword;
    use np_program_mechanics::artifacts::quantity::DefinedStat;

    let battlefield_creatures = QueryQuantity {
        domain: QueryDomain::Battlefield,
        predicate: equip_target_predicate(),
        reduction: QueryReduction::Count,
    };
    let stat_ability = |id: &str, characteristic: EffectiveStat, offset: i32| {
        AbilityDefinition {
            id: id.into(),
            kind: AbilityKind::StatDefinition {
                definition: DefinedStat {
                    characteristic,
                    quantity: battlefield_creatures.clone(),
                    offset,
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
        }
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

    // Per-axis StatDefinition uniqueness: */* allowed on v6, rejected on v5.
    let mut star_star = base_card(vec![CardType::Creature]);
    star_star.abilities = vec![
        empty_spell(),
        stat_ability(&format!("{CARD_A}:stat:power"), EffectiveStat::Power, 0),
        stat_ability(
            &format!("{CARD_A}:stat:toughness"),
            EffectiveStat::Toughness,
            0,
        ),
    ];
    assert!(validate_card(&star_star, 6).is_ok());
    assert!(validate_card(&star_star, 5).is_err());

    // Duplicate Power StatDefinition fails even on v6.
    let mut dup_power = base_card(vec![CardType::Creature]);
    dup_power.toughness = Some(2);
    dup_power.abilities = vec![
        empty_spell(),
        stat_ability(&format!("{CARD_A}:stat:p0"), EffectiveStat::Power, 0),
        stat_ability(&format!("{CARD_A}:stat:p1"), EffectiveStat::Power, 0),
    ];
    assert!(validate_card(&dup_power, 6).is_err());

    // Non-zero offset requires v6; v6-only QueryDomain requires v6.
    let mut offset_stat = base_card(vec![CardType::Creature]);
    offset_stat.toughness = Some(2);
    offset_stat.abilities = vec![
        empty_spell(),
        stat_ability(&format!("{CARD_A}:stat:power"), EffectiveStat::Power, 1),
    ];
    assert!(validate_card(&offset_stat, 6).is_ok());
    assert!(validate_card(&offset_stat, 5).is_err());

    let mut v6_domain_stat = base_card(vec![CardType::Creature]);
    v6_domain_stat.toughness = Some(2);
    v6_domain_stat.abilities = vec![
        empty_spell(),
        AbilityDefinition {
            id: format!("{CARD_A}:stat:power"),
            kind: AbilityKind::StatDefinition {
                definition: DefinedStat {
                    characteristic: EffectiveStat::Power,
                    quantity: QueryQuantity {
                        domain: QueryDomain::ControllerDevotion(ManaColor::Red),
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            ..ObjectPredicate::default()
                        },
                        reduction: QueryReduction::Count,
                    },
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
        },
    ];
    assert!(validate_card(&v6_domain_stat, 6).is_ok());
    assert!(validate_card(&v6_domain_stat, 5).is_err());

    // Vehicle printed P/T (CR 301.7b) allowed on v6, rejected on v5 and non-vehicles.
    let mut vehicle = base_card(vec![CardType::Artifact]);
    vehicle.subtypes = vec!["vehicle".into()];
    vehicle.power = Some(3);
    vehicle.toughness = Some(3);
    vehicle.abilities = vec![empty_spell()];
    assert!(validate_card(&vehicle, 6).is_ok());
    assert!(validate_card(&vehicle, 5).is_err());

    let mut non_vehicle = vehicle.clone();
    non_vehicle.subtypes.clear();
    assert!(validate_card(&non_vehicle, 6).is_err());

    let mut partial_vehicle = vehicle.clone();
    partial_vehicle.toughness = None;
    assert!(validate_card(&partial_vehicle, 6).is_err());

    // Vehicle combat keywords allowed only on Artifact Vehicles under v6
    // (exact 17-keyword parity with `lowering::battles_vehicles::is_v6_vehicle_keyword_allowed`).
    let invalid = |reason: &str| ArtifactError::new(reason);
    for keyword in [
        Keyword::Flying,
        Keyword::Vigilance,
        Keyword::Menace,
        Keyword::Trample,
        Keyword::Reach,
        Keyword::Haste,
        Keyword::FirstStrike,
        Keyword::DoubleStrike,
        Keyword::Lifelink,
        Keyword::Deathtouch,
        Keyword::Defender,
        Keyword::Skulk,
        Keyword::Shadow,
        Keyword::Horsemanship,
        Keyword::Infect,
        Keyword::Wither,
        Keyword::Toxic,
    ] {
        let mut kw_vehicle = vehicle.clone();
        kw_vehicle.keywords = vec![keyword];
        assert!(validate_keyword_gating(&kw_vehicle, false, 6, &invalid).is_ok());
        assert!(validate_keyword_gating(&kw_vehicle, false, 5, &invalid).is_err());

        let mut kw_artifact = base_card(vec![CardType::Artifact]);
        kw_artifact.keywords = vec![keyword];
        assert!(validate_keyword_gating(&kw_artifact, false, 6, &invalid).is_err());
    }
    let mut vehicle_annihilator = vehicle.clone();
    vehicle_annihilator.keywords = vec![Keyword::Annihilator];
    assert!(validate_keyword_gating(&vehicle_annihilator, false, 6, &invalid).is_err());

    // Bestow grants attachment form on schema-v6+ (CR 702.103).
    let mut bestow_card = base_card(vec![CardType::Enchantment, CardType::Creature]);
    bestow_card.power = Some(2);
    bestow_card.toughness = Some(2);
    bestow_card.abilities = vec![
        empty_spell(),
        AbilityDefinition {
            id: format!("{CARD_A}:cast:bestow"),
            kind: AbilityKind::CastPermission {
                permission: np_program_mechanics::artifacts::CastPermission::Bestow {
                    mana: ManaCost {
                        generic: 3,
                        colored: [1, 0, 0, 0, 0, 0],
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
        },
    ];
    assert!(validate_card(&bestow_card, 6).is_ok());
    assert!(validate_card(&bestow_card, 5).is_err());

    // Wither allowed on Instant/Sorcery under v6 (CR 702.80a), rejected elsewhere / < v6.
    for spell_type in [CardType::Instant, CardType::Sorcery] {
        let mut wither_spell = base_card(vec![spell_type]);
        wither_spell.keywords = vec![Keyword::Wither];
        assert!(validate_keyword_gating(&wither_spell, false, 6, &invalid).is_ok());
        assert!(validate_keyword_gating(&wither_spell, false, 5, &invalid).is_err());
    }
    let mut wither_enchant = base_card(vec![CardType::Enchantment]);
    wither_enchant.keywords = vec![Keyword::Wither];
    assert!(validate_keyword_gating(&wither_enchant, false, 6, &invalid).is_err());
}

#[test]
fn v6_target_keywords_all_allows_non_defender_keywords_and_keeps_token_gated() {
    use np_program_mechanics::artifacts::Keyword;

    let mut destroy_flying = base_card(vec![CardType::Instant]);
    destroy_flying.abilities.push(AbilityDefinition {
        id: format!("{CARD_A}:spell:front"),
        kind: AbilityKind::Spell,
        targets: vec![TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                keywords_all: vec![Keyword::Flying],
                ..ObjectPredicate::default()
            },
        }],
        instructions: vec![Operation::Destroy { target: 0 }],
        costs: None,
        modes: Vec::new(),
        mode_count: None,
        min_modes: None,
        max_modes: None,
        allow_repeat_modes: false,
        target_groups: Vec::new(),
    });
    assert!(validate_card(&destroy_flying, 6).is_ok());
    assert!(validate_card(&destroy_flying, 5).is_err());

    // Defender remains allowed on v4+.
    let mut destroy_defender = destroy_flying.clone();
    if let TargetRequirement::Object { predicate } =
        &mut destroy_defender.abilities[0].targets[0]
    {
        predicate.keywords_all = vec![Keyword::Defender];
    }
    assert!(validate_card(&destroy_defender, 4).is_ok());

    // Token predicate on battlefield Object target passes on v6 (evaluated by actions::targets)
    // and stays gated on v5, OwnGraveyard, and non-battlefield zones.
    let mut token_target = destroy_flying;
    if let TargetRequirement::Object { predicate } = &mut token_target.abilities[0].targets[0]
    {
        predicate.keywords_all.clear();
        predicate.token = Some(true);
    }
    assert!(validate_card(&token_target, 6).is_ok());
    assert!(validate_card(&token_target, 5).is_err());

    let mut gy_token_target = token_target.clone();
    if let TargetRequirement::Object { predicate } =
        &mut gy_token_target.abilities[0].targets[0]
    {
        predicate.zones = vec![Zone::Graveyard];
    }
    assert!(validate_card(&gy_token_target, 6).is_err());

    let mut own_gy_token_target = token_target;
    own_gy_token_target.abilities[0].targets[0] = TargetRequirement::OwnGraveyard {
        predicate: ObjectPredicate {
            zones: vec![Zone::Graveyard],
            token: Some(true),
            ..ObjectPredicate::default()
        },
        maximum_mana_value: None,
    };
    assert!(validate_card(&own_gy_token_target, 6).is_err());
}

#[test]
fn delayed_trigger_schedule_requires_v6_delayed_boundary_companion() {
    use np_program_mechanics::artifacts::instruction::DelayedScheduleTiming;

    let companion_id = format!("{CARD_A}:trigger:front:delayed:0");
    let make_card = |companion: Option<AbilityDefinition>, target_id: &str| {
        let mut card = base_card(vec![CardType::Sorcery]);
        card.abilities.push(AbilityDefinition {
            id: format!("{CARD_A}:spell:front"),
            kind: AbilityKind::Spell,
            targets: Vec::new(),
            instructions: vec![Operation::ScheduleDelayedTrigger {
                timing: DelayedScheduleTiming::NextAnyUpkeep,
                ability_id: target_id.into(),
                bind_source: false,
                object_binding: None,
            }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        });
        if let Some(comp) = companion {
            card.abilities.push(comp);
        }
        card
    };

    let valid_companion = AbilityDefinition {
        id: companion_id.clone(),
        kind: AbilityKind::Triggered {
            event: TriggerEvent::DelayedBoundary,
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
    };

    // Valid v6 DelayedBoundary companion.
    let valid = make_card(Some(valid_companion.clone()), &companion_id);
    assert!(validate_card(&valid, 6).is_ok());
    assert!(validate_card(&valid, 5).is_err());

    // Missing companion fails closed.
    let missing = make_card(None, &companion_id);
    assert!(validate_card(&missing, 6).is_err());

    // Self-reference fails closed.
    let self_ref_id = format!("{CARD_A}:spell:front");
    let self_ref = make_card(Some(valid_companion.clone()), &self_ref_id);
    assert!(validate_card(&self_ref, 6).is_err());

    // Non-DelayedBoundary triggered companion fails closed.
    let mut wrong_event = valid_companion;
    wrong_event.kind = AbilityKind::Triggered {
        event: TriggerEvent::SelfEnteredBattlefield,
    };
    let bad_event_card = make_card(Some(wrong_event), &companion_id);
    assert!(validate_card(&bad_event_card, 6).is_err());
}

#[test]
fn untap_step_rule_requires_v6_and_validates_descriptor() {
    use np_program_mechanics::artifacts::{UntapStepRule, UntapStepRuleKind};

    let make_card = |rule: UntapStepRule| {
        let mut card = base_card(vec![CardType::Enchantment]);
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
                id: format!("{CARD_A}:static:front:untap"),
                kind: AbilityKind::UntapStepRule { rule },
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

    let valid = make_card(UntapStepRule::new(UntapStepRuleKind::ProhibitSource {
        source_must_be_untapped: false,
    }));
    assert!(validate_card(&valid, 6).is_ok());
    assert!(validate_card(&valid, 5).is_err());

    let invalid = make_card(UntapStepRule::new(
        UntapStepRuleKind::FixedSelectionLimit {
            max: 0,
            predicate: None,
            source_must_be_untapped: false,
        },
    ));
    assert!(validate_card(&invalid, 6).is_err());
}

#[test]
fn v6_admits_a_nonmana_land_with_its_exact_legendary_banding_grant() {
    use np_program_mechanics::combat_spec::BandQuality;
    let mut card = base_card(vec![CardType::Land]);
    card.mana_cost = None;
    let grant = |legendary| AbilityKind::BandsWithOther {
        recipients: RecipientBinding::Battlefield {
            predicate: np_program_mechanics::artifacts::ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                types_all: vec![CardType::Creature],
                colors_all: vec![ManaColor::White],
                legendary,
                ..Default::default()
            },
        },
        quality: BandQuality::Legendary,
    };
    card.abilities = vec![AbilityDefinition {
        id: format!("{CARD_A}:static:front:n1"),
        kind: grant(Some(true)),
        targets: Vec::new(),
        instructions: Vec::new(),
        costs: None,
        modes: Vec::new(),
        mode_count: None,
        min_modes: None,
        max_modes: None,
        allow_repeat_modes: false,
        target_groups: Vec::new(),
    }];
    assert!(validate_card(&card, 6).is_ok());
    assert!(validate_card(&card, 5).is_err());

    let mut basic = card.clone();
    basic.basic = true;
    assert!(validate_card(&basic, 6).is_err());

    let mut missing_legendary_filter = card.clone();
    missing_legendary_filter.abilities[0].kind = grant(None);
    assert!(validate_card(&missing_legendary_filter, 6).is_err());

    card.abilities.clear();
    assert!(validate_card(&card, 6).is_err());
}

#[test]
fn v6_allows_multi_ability_nonmana_search_land_without_weakening_v5() {
    use np_program_mechanics::artifacts::activation_requirements::ActivationRequirements;
    use np_program_mechanics::artifacts::library::{BasicLandDestination, LibraryInstruction};
    use np_program_mechanics::artifacts::{ActivationAccess, ActivationCost};

    let fetch_ability = AbilityDefinition {
        id: format!("{CARD_A}:activated:front:0"),
        kind: AbilityKind::Activated {
            activation: ActivationSpec {
                access: ActivationAccess::BattlefieldController,
                timing: ActivationTiming::Priority,
                cost: ActivationCost {
                    mana: zero_mana(),
                    tap_source: true,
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
        instructions: vec![Operation::Library {
            instruction: LibraryInstruction::SearchBasicLand {
                destination: BasicLandDestination::BattlefieldTapped,
            },
        }],
        costs: None,
        modes: Vec::new(),
        mode_count: None,
        min_modes: None,
        max_modes: None,
        allow_repeat_modes: false,
        target_groups: Vec::new(),
    };
    let utility_ability = AbilityDefinition {
        id: format!("{CARD_A}:activated:front:1"),
        kind: AbilityKind::Activated {
            activation: ActivationSpec {
                access: ActivationAccess::BattlefieldController,
                timing: ActivationTiming::Priority,
                cost: ActivationCost {
                    mana: ManaCost {
                        generic: 1,
                        colored: [0; 6],
                    },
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
    };

    let mut card = base_card(vec![CardType::Land]);
    card.mana_cost = None;
    card.abilities = vec![fetch_ability, utility_ability.clone()];
    assert!(validate_card(&card, 6).is_ok());
    assert!(validate_card(&card, 5).is_err());

    // Under schema-v6, non-basic lands with non-empty abilities in the
    // allowlist pass even without a search ability; v5 stays gated.
    let mut no_search = base_card(vec![CardType::Land]);
    no_search.mana_cost = None;
    no_search.abilities = vec![utility_ability.clone()];
    assert!(validate_card(&no_search, 6).is_ok());
    assert!(validate_card(&no_search, 5).is_err());

    // Empty non-basic lands, basic lands without mana, and lands with
    // disallowed ability kinds (such as Spell) still fail closed on v6.
    let mut empty_land = base_card(vec![CardType::Land]);
    empty_land.mana_cost = None;
    assert!(validate_card(&empty_land, 6).is_err());

    let mut basic_nonmana = no_search.clone();
    basic_nonmana.basic = true;
    assert!(validate_card(&basic_nonmana, 6).is_err());

    let mut spell_land = base_card(vec![CardType::Land]);
    spell_land.mana_cost = None;
    spell_land.abilities = vec![AbilityDefinition {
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
    }];
    assert!(validate_card(&spell_land, 6).is_err());
}

#[test]
fn v6_allows_nonland_absent_mana_cost_and_keeps_v5_strict() {
    let mut card = base_card(vec![CardType::Sorcery]);
    card.mana_cost = None;
    card.abilities = vec![AbilityDefinition {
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
    }];
    assert!(validate_card(&card, 6).is_ok());
    assert!(validate_card(&card, 5).is_err());

    // Lands and tokens must still never carry a printed mana cost on v6.
    let mut land_with_cost = base_card(vec![CardType::Land]);
    land_with_cost.abilities = vec![mana_ability(&format!("{CARD_A}:mana:0"), ManaColor::Colorless)];
    assert!(validate_card(&land_with_cost, 6).is_err());
}

#[test]
fn v6_accepts_search_library_fetchlands_multi_mana_lands_madness_and_equipment_attach() {
    use np_program_mechanics::artifacts::activation_requirements::ActivationRequirements;
    use np_program_mechanics::artifacts::library::LibraryInstruction;
    use np_program_mechanics::artifacts::private_selection::{
        LibraryCardFilter, LibrarySearchDestination, LibrarySelection,
    };
    use np_program_mechanics::artifacts::{ActivationAccess, ActivationCost, ManaOutput};

    let make_fetch_land = |filter: LibraryCardFilter, destination: LibrarySearchDestination| {
        let mut card = base_card(vec![CardType::Land]);
        card.mana_cost = None;
        card.abilities = vec![AbilityDefinition {
            id: format!("{CARD_A}:activated:front:0"),
            kind: AbilityKind::Activated {
                activation: ActivationSpec {
                    access: ActivationAccess::BattlefieldController,
                    timing: ActivationTiming::Priority,
                    cost: ActivationCost {
                        mana: zero_mana(),
                        tap_source: true,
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
            instructions: vec![Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::SearchLibrary {
                        filter,
                        max_count: 1,
                        destination,
                        reveal: false,
                        max_count_expr: None,
                        ordered: false,
                        exile_free_cast_this_turn: false,
                    },
                },
            }],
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

    // Prismatic Vista (basic land search to battlefield untapped) passes v6, rejected on v5.
    let vista = make_fetch_land(
        LibraryCardFilter {
            types_all: vec![CardType::Land],
            supertypes_all: vec!["basic".into()],
            ..LibraryCardFilter::default()
        },
        LibrarySearchDestination::Battlefield,
    );
    assert!(validate_card(&vista, 6).is_ok());
    assert!(validate_card(&vista, 5).is_err());

    // Non-land or Hand destination search lands (e.g. Eye of Ugin) pass v6, remain rejected on v5.
    let non_land = make_fetch_land(
        LibraryCardFilter {
            types_all: vec![CardType::Creature],
            ..LibraryCardFilter::default()
        },
        LibrarySearchDestination::Battlefield,
    );
    assert!(validate_card(&non_land, 6).is_ok());
    assert!(validate_card(&non_land, 5).is_err());
    let to_hand = make_fetch_land(
        LibraryCardFilter {
            types_all: vec![CardType::Land],
            ..LibraryCardFilter::default()
        },
        LibrarySearchDestination::Hand,
    );
    assert!(validate_card(&to_hand, 6).is_ok());
    assert!(validate_card(&to_hand, 5).is_err());

    // Multi-mana land with non-unit bundle (e.g. Crystal Vein / Havenwood Battleground).
    let mut sac_mana_land = base_card(vec![CardType::Land]);
    sac_mana_land.mana_cost = None;
    sac_mana_land.abilities = vec![
        mana_ability(&format!("{CARD_A}:mana:0"), ManaColor::Colorless),
        AbilityDefinition {
            id: format!("{CARD_A}:mana:1"),
            kind: AbilityKind::Activated {
                activation: ActivationSpec {
                    access: ActivationAccess::BattlefieldController,
                    timing: ActivationTiming::Priority,
                    cost: ActivationCost {
                        mana: zero_mana(),
                        tap_source: true,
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
                    result: ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 0, 0, 0, 2])),
                    spend_restriction: None,
                    requirements: ActivationRequirements::default(),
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
    assert!(validate_card(&sac_mana_land, 6).is_ok());
    assert!(validate_card(&sac_mana_land, 5).is_err());

    // Madness instant/sorcery SelfCardDiscarded trigger passes v6, rejected on v5.
    let mut madness_spell = base_card(vec![CardType::Sorcery]);
    madness_spell.abilities = vec![
        AbilityDefinition {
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
        },
        AbilityDefinition {
            id: format!("{CARD_A}:trigger:front:madness"),
            kind: AbilityKind::Triggered {
                event: TriggerEvent::SelfCardDiscarded,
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
        },
    ];
    assert!(validate_card(&madness_spell, 6).is_ok());
    assert!(validate_card(&madness_spell, 5).is_err());

    // Equipment with ordinary Equip may also carry instant-speed or non-ETB triggered attach under v6.
    let mut equipment = base_card(vec![CardType::Artifact]);
    equipment.subtypes = vec!["equipment".into()];
    let equip_target = vec![TargetRequirement::Object {
        predicate: equip_target_predicate(),
    }];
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
        AbilityDefinition {
            id: format!("{CARD_A}:activated:equip"),
            kind: AbilityKind::Activated {
                activation: ActivationSpec {
                    access: ActivationAccess::BattlefieldController,
                    timing: ActivationTiming::Sorcery,
                    cost: ActivationCost {
                        mana: ManaCost {
                            generic: 1,
                            colored: [0; 6],
                        },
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
            targets: equip_target.clone(),
            instructions: vec![Operation::AttachSource { target: 0 }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        },
        AbilityDefinition {
            id: format!("{CARD_A}:activated:instant_attach"),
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
            targets: equip_target.clone(),
            instructions: vec![Operation::AttachSource { target: 0 }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        },
        AbilityDefinition {
            id: format!("{CARD_A}:trigger:face_up_attach"),
            kind: AbilityKind::Triggered {
                event: TriggerEvent::SelfAttacked,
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
        },
    ];
    assert!(validate_card(&equipment, 6).is_ok());
    assert!(validate_card(&equipment, 5).is_err());
}
