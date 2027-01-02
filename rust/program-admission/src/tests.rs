use crate::test_support::TestCatalog as Catalog;
use super::*;
use np_program_mechanics::artifacts::quantity::{AmountExpr, QueryDomain, QueryQuantity, QueryReduction};
use crate::test_support::{fixture_catalog_v6, fixture_catalog_v6_with_tokens};
use np_program_mechanics::artifacts::{
    CardDefinition, CardProvenance, ManaColor, ManaCost, TokenDefinition,
};

const SPELL_ID: &str = "30000000-0000-0000-0000-000000000001";

#[test]
fn cleaved_counter_requires_one_other_spell_and_plain_counter_result() {
    use crate::test_support::fixture_ability;
use np_program_mechanics::artifacts::{instruction::CounterTargetDestination};
    let build = |target, destination, sibling| {
        let mut card = spell_card(vec![], vec![Operation::GainLife { amount: 1 }]);
        let mut instructions = vec![Operation::CounterStackTarget { target: 0, destination }];
        if sibling {
            instructions.push(Operation::GainLife { amount: 1 });
        }
        card.abilities.push(fixture_ability(
            format!("{SPELL_ID}:spell:cleave"),
            AbilityKind::CleavedSpell { mana: ManaCost { generic: 3, colored: [0; 6] } },
            vec![target], instructions,
        ));
        fixture_catalog_v6(vec![card])
    };
    let stack_spell = |exclude_self| TargetRequirement::StackSpell { exclude_self, predicate: None };
    assert!(build(stack_spell(true), CounterTargetDestination::Graveyard, false).is_ok());
    assert!(build(stack_spell(false), CounterTargetDestination::Graveyard, false).is_err());
    assert!(build(TargetRequirement::StackSpellOrAbility { exclude_self: true, predicate: None },
        CounterTargetDestination::Graveyard, false).is_err());
    assert!(build(stack_spell(true), CounterTargetDestination::Exile, false).is_err());
    assert!(build(stack_spell(true), CounterTargetDestination::Graveyard, true).is_err());
}

#[test]
fn grouped_draw_loss_and_counter_requires_one_player_and_optional_creature() {
    use np_program_mechanics::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};
    use np_program_mechanics::artifacts::instruction::CreatureClauseAction;
    use np_program_mechanics::artifacts::recipient::{CompanionGain, LifeBatch};
    let build = |player, count, slot, creature| {
        let mut card = spell_card(vec![], vec![
            Operation::DrawFor { amount: 2, recipient: RecipientRef::AnnouncedTarget { slot: 0 } },
            Operation::LifeBatch { batch: LifeBatch {
                amount: AmountExpr::Fixed(2),
                losers: RecipientRef::AnnouncedTarget { slot },
                gain: CompanionGain::None,
            }},
            Operation::ApplyCreatureClause {
                group: 1, action: CreatureClauseAction::PlacePlusOneCounters { amount: 1 },
            },
        ]);
        card.abilities[0].target_groups = vec![
            TargetGroup::new(TargetGroupId(0), player, count),
            TargetGroup::new(TargetGroupId(1), creature, TargetCount::up_to(1)),
        ];
        fixture_catalog_v6(vec![card])
    };
    assert!(build(TargetRequirement::Player, TargetCount::Fixed(1), 0, TargetRequirement::Creature).is_ok());
    assert!(build(TargetRequirement::Player, TargetCount::Fixed(1), 1, TargetRequirement::Creature).is_err());
    assert!(build(TargetRequirement::Player, TargetCount::up_to(1), 0, TargetRequirement::Creature).is_err());
    assert!(build(TargetRequirement::OpponentPlayer, TargetCount::Fixed(1), 0, TargetRequirement::Creature).is_err());
    assert!(build(TargetRequirement::Player, TargetCount::Fixed(1), 0, TargetRequirement::Player).is_err());
}

#[test]
fn search_partition_targets_only_the_cast_forms_with_an_announced_opponent() {
    use np_program_mechanics::artifacts::{LibraryInstruction, RevealedSearchPartition};
    let op = |partition| Operation::Library { instruction: LibraryInstruction::SearchAndPartition { partition } };
    let optional = op(RevealedSearchPartition::OptionalTwoOtherNamesChooseOneForHand);
    let targeted = op(RevealedSearchPartition::ThreeChooseOneForHand);
    assert_eq!(optional.target_slot(), None);
    assert_eq!(targeted.target_slot(), Some(0));
    let entry = |targets, operation| fixture_catalog_v6(vec![permanent_card_with_ability(
        AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield },
        targets, vec![operation],
    )]);
    assert!(entry(vec![], optional.clone()).is_ok());
    assert!(entry(vec![TargetRequirement::OpponentPlayer], optional.clone()).is_err());
    assert!(fixture_catalog_v6(vec![spell_card(vec![], vec![optional])]).is_err());
    assert!(fixture_catalog_v6(vec![spell_card(vec![], vec![targeted.clone()])]).is_err());
    assert!(fixture_catalog_v6(vec![spell_card(vec![TargetRequirement::OpponentPlayer], vec![targeted])]).is_ok());
}

#[test]
fn group_life_gain_requires_exact_announced_player_cohort() {
    use np_program_mechanics::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};
    let op = Operation::GainLifeAmount {
        amount: AmountExpr::Fixed(6), recipient: RecipientRef::AnnouncedPlayerSet { group: 0 },
    };
    let build = |requirement, count, id| {
        let mut card = spell_card(vec![], vec![op.clone()]);
        card.abilities[0].target_groups = vec![TargetGroup::new(TargetGroupId(id), requirement, count)];
        fixture_catalog_v6(vec![card])
    };
    assert!(build(TargetRequirement::Player, TargetCount::AnyNumber { minimum: 0 }, 0).is_ok());
    assert!(build(TargetRequirement::OpponentPlayer, TargetCount::AnyNumber { minimum: 0 }, 0).is_err());
    assert!(build(TargetRequirement::Player, TargetCount::Fixed(1), 0).is_err());
    assert!(build(TargetRequirement::Player, TargetCount::AnyNumber { minimum: 0 }, 1).is_err());
}

#[test]
fn opponent_life_gain_reads_only_its_own_received_damage() {
    use np_program_mechanics::artifacts::quantity::BoundAmountRef;
    let gain = Operation::GainLifeAmount {
        amount: AmountExpr::Captured(BoundAmountRef::CommittedEventAmount), recipient: RecipientRef::Opponents,
    };
    let build = |event| fixture_catalog_v6(vec![permanent_card_with_ability(
        AbilityKind::Triggered { event }, vec![], vec![gain.clone()],
    )]);
    assert!(build(TriggerEvent::DamageDealtToSelf { combat: None }).is_ok());
    assert!(build(TriggerEvent::DamageDealtToSelf { combat: Some(true) }).is_err());
    assert!(build(TriggerEvent::SelfEnteredBattlefield).is_err());
}

#[test]
fn optional_entrant_damage_requires_the_opponent_or_planeswalker_role() {
    use np_program_mechanics::artifacts::recipient::OptionalControlled;
    let hit = Operation::DamageFromOccurrence { amount: AmountExpr::Fixed(4), target: 0 };
    let may = Operation::OptionalControlled { optional: OptionalControlled {
        actor: RecipientRef::Controller, body: vec![hit.clone()],
    }};
    let kind = |controller| AbilityKind::Triggered { event: TriggerEvent::Subscription(events::Subscription {
        source: events::SourceRoster::Battlefield,
        timing: events::Timing::Zone {
            transition: events::ZoneTiming::Enter, subject: events::SubjectRelation::Any,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield], controller, subtypes_any: vec!["beast".into()],
                ..Default::default()
            },
            token: None, mana_value_at_most: None, equipped: None,
        },
        cardinality: events::Cardinality::EachMember, limit: None, intervening: None,
    }) };
    let build = |controller, target, body| fixture_catalog_v6(vec![permanent_card_with_ability(
        kind(controller), vec![target], vec![body],
    )]);
    assert!(build(ControllerRelation::ContextController, TargetRequirement::OpponentPlayerOrPlaneswalker, may.clone()).is_ok());
    assert!(build(ControllerRelation::Opponent, TargetRequirement::OpponentPlayerOrPlaneswalker, may.clone()).is_err());
    assert!(build(ControllerRelation::ContextController, TargetRequirement::AnyTarget, may).is_err());
    assert!(build(ControllerRelation::ContextController, TargetRequirement::OpponentPlayerOrPlaneswalker, hit).is_err());
}


#[test]
fn source_power_damage_is_bound_only_to_an_opposing_noncreature_spell() {
    use np_program_mechanics::artifacts::quantity::{EffectiveStat,ObjectRead};
    let check=|controller, forbidden| {
        let ability=AbilityKind::Triggered { event:TriggerEvent::SpellCast { predicate:ObjectPredicate {
            zones:vec![Zone::Stack],controller,types_none:forbidden,..Default::default()
        }}};
        fixture_catalog_v6(vec![permanent_card_with_ability(ability,vec![],vec![Operation::DamageToAmount {
            amount:AmountExpr::SourceStat { characteristic:EffectiveStat::Power,read:ObjectRead::CurrentOrDeparture },
            recipient:RecipientRef::ContextPlayer,
        }])])
    };
    assert!(check(ControllerRelation::Opponent,vec![CardType::Creature]).is_ok());
    assert!(check(ControllerRelation::ContextController,vec![CardType::Creature]).is_err());
    assert!(check(ControllerRelation::Opponent,vec![]).is_err());
}

#[test]
fn attack_flying_accepts_only_the_exact_up_to_seven_attacker_group() {
    use np_program_mechanics::artifacts::action_targets::{TargetCount,TargetGroup,TargetGroupId};
    use np_program_mechanics::artifacts::object_predicate::CombatStateFilter;
    let check=|count,state| {
        let mut card=permanent_card_with_ability(
            AbilityKind::Triggered { event:TriggerEvent::SelfAttacked },
            vec![],vec![Operation::GrantFlyingToAnnouncedAttackers],
        );
        card.abilities[1].target_groups=vec![TargetGroup::new(TargetGroupId(0),TargetRequirement::Object {
            predicate:ObjectPredicate { zones:vec![Zone::Battlefield],types_any:vec![CardType::Creature],
                combat_state:Some(state),..Default::default() },
        },count)];
        fixture_catalog_v6(vec![card])
    };
    assert!(check(TargetCount::up_to(7),CombatStateFilter::Attacking).is_ok());
    assert!(check(TargetCount::up_to(7),CombatStateFilter::Blocking).is_err());
    assert!(check(TargetCount::Fixed(7),CombatStateFilter::Attacking).is_err());
}

#[test]
fn creature_controller_damage_accepts_only_a_self_dealt_creature_occurrence() {
    let build = |recipient| fixture_catalog_v6(vec![permanent_card_with_ability(
        AbilityKind::Triggered { event: TriggerEvent::Subscription(events::Subscription {
            source: events::SourceRoster::Battlefield,
            timing: events::Timing::SelfDamageDealt { recipient, combat: None, opponents_only: false },
            cardinality: events::Cardinality::EachMember, limit: None, intervening: None,
        }) },
        vec![],
        vec![Operation::DamageToDamagedCreatureController {
            amount: AmountExpr::Fixed(3), include_ability_controller: true,
        }],
    )]);
    assert!(build(events::DamageRecipientKind::Creature).is_ok());
    assert!(build(events::DamageRecipientKind::Player).is_err());
}

#[test]
fn target_players_creature_combat_prevention_rejects_nonopponent_targets() {
    use crate::test_support::fixture_catalog_v6;
    let operation = Operation::PreventCombatDamageFromTargetPlayersCreatures;
    for (target, admitted) in [
        (TargetRequirement::OpponentPlayer, true),
        (TargetRequirement::Player, false),
        (TargetRequirement::Creature, false),
    ] {
        assert_eq!(fixture_catalog_v6(vec![spell_card(vec![target], vec![operation.clone()])]).is_ok(), admitted);
    }
    assert!(fixture_catalog_v6(vec![spell_card(vec![], vec![operation])]).is_err());
}

#[test]
fn temporary_bounce_grant_requires_the_spells_exact_creature_target() {
    let mut card = spell_card(vec![TargetRequirement::Creature], vec![]);
    let spell = &mut card.abilities[0];
    spell.id = format!("{}:spell:front", card.id);
    let child_id = format!("{}:ability:granted:front:n1", card.id);
    spell.instructions = vec![Operation::GrantTemporaryBounceActivation {
        ability: Box::new(np_program_mechanics::artifacts::temporary_activation::bounce(child_id)),
    }];
    assert!(fixture_catalog_v6(vec![card.clone()]).is_ok());

    let mut missing_target = card.clone();
    missing_target.abilities[0].targets.clear();
    assert!(fixture_catalog_v6(vec![missing_target]).is_err());

    let mut player_target = card.clone();
    player_target.abilities[0].targets = vec![TargetRequirement::Player];
    assert!(fixture_catalog_v6(vec![player_target]).is_err());

    let mut extra_target = card.clone();
    extra_target.abilities[0].targets.push(TargetRequirement::Creature);
    assert!(fixture_catalog_v6(vec![extra_target]).is_err());

    let Operation::GrantTemporaryBounceActivation { ability } =
        &mut card.abilities[0].instructions[0]
    else {
        unreachable!();
    };
    ability.instructions = vec![Operation::ReturnToHand { target: 1 }];
    assert!(fixture_catalog_v6(vec![card]).is_err());
}

#[test]
fn departed_name_search_requires_the_same_battlefield_target_as_its_exile() {
    use np_program_mechanics::artifacts::ManaColor;
    let predicate = |card_type, colors_none, supertypes_none| ObjectPredicate {
        zones: vec![Zone::Battlefield],
        types_any: vec![card_type],
        colors_none,
        supertypes_none,
        ..ObjectPredicate::default()
    };
    let variants = [
        (predicate(CardType::Land, vec![], vec!["basic".into()]), true),
        (predicate(CardType::Land, vec![], vec!["basic".into()]), false),
        (predicate(CardType::Creature, vec![ManaColor::Black], vec![]), true),
        (predicate(CardType::Artifact, vec![], vec![]), true),
        (predicate(CardType::Enchantment, vec![], vec![]), true),
    ];
    for (predicate, all_matches) in variants {
        let target = TargetRequirement::Object { predicate };
        let operation = Operation::Sequence { body: vec![
            Operation::Exile { target: 0 },
            Operation::SearchDepartedNameAcrossZones { all_matches },
        ] };
        let check = |targets, operations| fixture_catalog_v6(vec![spell_card(targets, operations)]);
        assert!(check(vec![target.clone()], vec![operation.clone()]).is_ok());
        assert!(check(vec![], vec![operation.clone()]).is_err());
        assert!(check(vec![TargetRequirement::Player], vec![operation.clone()]).is_err());
        assert!(check(vec![target.clone(), TargetRequirement::Player], vec![operation]).is_err());
        assert!(check(vec![target.clone()], vec![Operation::Sequence { body: vec![
            Operation::Exile { target: 1 },
            Operation::SearchDepartedNameAcrossZones { all_matches },
        ] }]).is_err());
        assert!(check(vec![target], vec![Operation::SearchDepartedNameAcrossZones { all_matches }]).is_err());
    }
}

#[test]
fn attached_received_damage_admits_unrestricted_target_or_its_controller() {
    use np_program_mechanics::artifacts::{DamageDealtFilter, DamageRecipientFilter};
    use np_program_mechanics::artifacts::quantity::BoundAmountRef;

    let make = |recipient, targets, body| fixture_catalog_v6(vec![permanent_card_with_ability(
        AbilityKind::Triggered { event: TriggerEvent::DamageDealtFiltered {
            filter: DamageDealtFilter { recipient, ..Default::default() },
            batch: false, limit: None, intervening: None,
        } },
        targets, vec![body],
    )]);
    let amount = AmountExpr::Captured(BoundAmountRef::CommittedEventAmount);
    let aimed = Operation::DamageFromOccurrence { target: 0, amount: amount.clone() };
    let controller = Operation::DamageToAmount { recipient: RecipientRef::OccurrenceController, amount };
    assert!(make(DamageRecipientFilter::SourceAttachedCreature, vec![TargetRequirement::AnyTarget], aimed.clone()).is_ok());
    assert!(make(DamageRecipientFilter::SourceAttachedCreature, vec![], controller.clone()).is_ok());
    assert!(make(DamageRecipientFilter::SourceAttachedCreature, vec![TargetRequirement::Player], aimed.clone()).is_err());
    assert!(make(DamageRecipientFilter::Player, vec![TargetRequirement::AnyTarget], aimed).is_err());
    assert!(make(DamageRecipientFilter::Player, vec![], controller).is_err());
}


fn spell_card(targets: Vec<TargetRequirement>, instructions: Vec<Operation>) -> CardDefinition {
    let pin = "1".repeat(64);
    CardDefinition {
        layout: Default::default(),
        secondary_face: None,
        snow: false,
        world: false,
        id: SPELL_ID.into(),
        name: "Admission Spell".into(),
        card_types: vec![CardType::Instant],
        legendary: false,
        basic: false,
        token: false,
        subtypes: vec![],
        power: None,
        toughness: None,
        keywords: vec![],
        colors: vec![ManaColor::Green],
        color_identity: vec![ManaColor::Green],
        mana_cost: Some(ManaCost {
            generic: 1,
            colored: [0; 6],
        }),
        aura_enchant: None,
        abilities: vec![AbilityDefinition {
            id: format!("{SPELL_ID}:spell"),
            kind: AbilityKind::Spell,
            targets,
            instructions,
            costs: None,
            modes: vec![],
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: vec![],
        }],
        source: CardProvenance {
            oracle_source_hash: pin.clone(),
            rulings_source_hash: pin.clone(),
            card_program_fingerprint: pin,
            commander_legal: true,
        },
            saga_final_chapter: None,
    }
}

#[test]
#[ignore = "requires np-card-program Catalog::validate_operation / Operation::requires_v4/v5/v6"]
fn source_sacrifice_land_search_is_a_closed_entry_trigger() {
    let op = Operation::SacrificeSourceForLandSearch {
        subtypes: vec!["forest".into(), "island".into(), "plains".into()],
    };
    let mut card = permanent_card_with_ability(
        AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield },
        vec![], vec![op.clone()],
    );
    assert!(fixture_catalog_v6(vec![card.clone()]).is_ok());
    card.abilities[1].instructions = vec![Operation::SacrificeSourceForLandSearch {
        subtypes: vec!["forest".into(), "forest".into(), "plains".into()],
    }];
    assert!(fixture_catalog_v6(vec![card]).is_err());
    assert!(fixture_catalog_v6(vec![spell_card(vec![], vec![op])]).is_err());
}

#[test]
fn all_players_life_gain_preserves_the_independent_exile_followup() {
    let op = Operation::GainLifeAmount {
        amount: AmountExpr::Fixed(3),
        recipient: RecipientRef::AllPlayers,
    };
    assert!(fixture_catalog_v6(vec![spell_card(
        vec![TargetRequirement::Creature],
        vec![Operation::Exile { target: 0 }, op.clone()],
    )]).is_ok());
    assert!(fixture_catalog_v6(vec![spell_card(
        vec![TargetRequirement::Creature],
        vec![op, Operation::Exile { target: 0 }],
    )]).is_err());
}

#[test]
fn battlefield_then_graveyard_return_requires_distinct_ordered_roles() {
    use np_program_mechanics::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};
    let battlefield = TargetGroup::new(TargetGroupId(0), TargetRequirement::Object {
        predicate: ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() },
    }, TargetCount::Range { minimum: 1, maximum: 1 });
    let graveyard = TargetGroup::new(TargetGroupId(1), TargetRequirement::OwnGraveyard {
        predicate: ObjectPredicate {
            zones: vec![Zone::Graveyard],
            types_any: vec![CardType::Artifact, CardType::Battle, CardType::Creature,
                CardType::Enchantment, CardType::Land, CardType::Planeswalker],
            ..Default::default()
        },
        maximum_mana_value: None,
    }, TargetCount::Range { minimum: 1, maximum: 1 });
    let mut card = spell_card(vec![], vec![Operation::ReturnToHand { target: 0 }, Operation::ReturnToHand { target: 1 }]);
    card.abilities[0].target_groups = vec![battlefield, graveyard];
    assert!(fixture_catalog_v6(vec![card.clone()]).is_ok());
    card.abilities[0].instructions.swap(0, 1);
    assert!(fixture_catalog_v6(vec![card]).is_err());
}

#[test]
fn linked_sacrifice_return_requires_the_exact_opponent_nontoken_trigger() {
    use np_program_mechanics::artifacts::trigger::PlayerRelation;
    use np_program_mechanics::event_spec::{Cardinality, SourceRoster, SubjectRelation, Subscription, Timing};
    let ability = |previous_controller, token| AbilityKind::Triggered {
        event: TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Sacrificed {
                subject: SubjectRelation::Any,
                predicate: ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() },
                previous_controller,
                token,
                during_own_turn: false,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        }),
    };
    let build = |kind| fixture_catalog_v6(vec![permanent_card_with_ability(
        kind, vec![], vec![Operation::ReanimateDepartedPermanent],
    )]);
    assert!(build(ability(PlayerRelation::Opponent, Some(false))).is_ok());
    assert!(build(ability(PlayerRelation::Controller, Some(false))).is_err());
    assert!(build(ability(PlayerRelation::Opponent, None)).is_err());
}

#[test]
fn kicked_destruction_requires_the_source_entry_trigger() {
    use np_program_mechanics::artifacts::recipient::{DestructionBatch, RegenerationPolicy};
    let op = Operation::DestructionBatch {
        batch: DestructionBatch {
            recipients: RecipientRef::BattlefieldExpandIfKicked {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    controller: ControllerRelation::ContextController,
                    exclude_source: true,
                    ..Default::default()
                },
            },
            regeneration: RegenerationPolicy::Allowed,
        },
    };
    assert!(fixture_catalog_v6(vec![permanent_card_with_ability(
        AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield },
        vec![],
        vec![op.clone()],
    )]).is_ok());
    assert!(fixture_catalog_v6(vec![spell_card(vec![], vec![op])]).is_err());
}

#[test]
fn anchored_destruction_requires_the_exact_announced_role() {
    use np_program_mechanics::artifacts::recipient::{DestructionBatch, RegenerationPolicy};

    let destruction = |recipients| Operation::DestructionBatch {
        batch: DestructionBatch {
            recipients,
            regeneration: RegenerationPolicy::Allowed,
        },
    };
    let artifact = TargetRequirement::Object {
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_any: vec![CardType::Artifact],
            ..Default::default()
        },
    };
    let artifact_cohort = destruction(RecipientRef::BattlefieldSameName {
        slot: 0,
        permanent_type: Some(CardType::Artifact),
    });
    assert!(fixture_catalog_v6(vec![spell_card(
        vec![artifact.clone()],
        vec![artifact_cohort.clone()],
    )]).is_ok());
    assert!(fixture_catalog_v6(vec![spell_card(
        vec![TargetRequirement::Creature],
        vec![artifact_cohort.clone()],
    )]).is_err());
    assert!(fixture_catalog_v6(vec![spell_card(
        vec![artifact],
        vec![destruction(RecipientRef::BattlefieldSameName {
            slot: 1,
            permanent_type: Some(CardType::Artifact),
        })],
    )]).is_err());

    let controlled = destruction(RecipientRef::BattlefieldControlledByTarget {
        slot: 0,
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Enchantment],
            ..Default::default()
        },
    });
    assert!(fixture_catalog_v6(vec![spell_card(
        vec![TargetRequirement::Player],
        vec![controlled.clone()],
    )]).is_ok());
    assert!(fixture_catalog_v6(vec![spell_card(
        vec![TargetRequirement::Creature],
        vec![controlled],
    )]).is_err());
}

#[test]
fn upkeep_creature_return_requires_precise_optional_power_bound_group() {
    use np_program_mechanics::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};
    use np_program_mechanics::artifacts::object_predicate::PowerBound;
    use np_program_mechanics::artifacts::trigger::PlayerRelation;
    use np_program_mechanics::event_spec::{Cardinality, SourceRoster, StepPlayer, Subscription, Timing};
    use np_game_types::turn::Step;
    let kind = AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
        source: SourceRoster::Battlefield,
        timing: Timing::Step {
            step: Step::Upkeep, player: StepPlayer::Controller(PlayerRelation::Controller),
            only_first_postcombat_main: false,
        },
        cardinality: Cardinality::EachMember, limit: None, intervening: None,
    })};
    let mut card = permanent_card_with_ability(kind, vec![], vec![Operation::ReanimateSmallGraveyardCreaturesThenCounter]);
    card.abilities[1].target_groups.push(TargetGroup::new(TargetGroupId(0), TargetRequirement::OwnGraveyard {
        predicate: ObjectPredicate {
            zones: vec![Zone::Graveyard], types_any: vec![CardType::Creature],
            power: Some(PowerBound::AtMost(2)), ..Default::default()
        },
        maximum_mana_value: None,
    }, TargetCount::Range { minimum: 0, maximum: 2 }));
    assert!(fixture_catalog_v6(vec![card.clone()]).is_ok());
    card.abilities[1].target_groups[0].count = TargetCount::Range { minimum: 1, maximum: 2 };
    assert!(fixture_catalog_v6(vec![card]).is_err());
}

#[test]
fn death_equipment_return_requires_paid_own_nontoken_death() {
    use np_program_mechanics::event_spec::death_observers::{DiesObserverFilter, DiesOwnerRelation};
    let filter = DiesObserverFilter {
        owner: DiesOwnerRelation::SourceController, non_token_only: true, ..Default::default()
    };
    let kind = AbilityKind::Triggered { event: TriggerEvent::DiesObserverFiltered {
        source: events::SourceRoster::Battlefield, filter, intervening: None,
    }};
    let mut card = permanent_card_with_ability(kind, vec![], vec![
        Operation::OfferOptionalManaPayment {
            payer: RecipientRef::Controller,
            price: np_program_mechanics::artifacts::ManaCost { generic: 4, colored: [0; 6] },
            then_body: vec![Operation::ReanimateDeathArrivalAndAttachEquipment], else_body: vec![],
        },
    ]);
    card.card_types = vec![CardType::Artifact];
    card.subtypes = vec!["equipment".into()];
    card.power = None;
    card.toughness = None;
    assert!(fixture_catalog_v6(vec![card.clone()]).is_ok());
    let Operation::OfferOptionalManaPayment { price, .. } = &mut card.abilities[1].instructions[0]
    else { panic!("missing fixture payment") };
    price.generic = 3;
    assert!(fixture_catalog_v6(vec![card]).is_err());
}

#[test]
fn graveyard_artifact_haste_requires_the_exact_arrivals() {
    use np_program_mechanics::artifacts::instruction::{
        PublicZoneFollowup, PublicZoneFollowupAction, PublicZoneRelationAxis, PublicZoneSeatScope, PublicZoneSelection,
    };
    let operation = |scope| Operation::MovePublicZoneSetWithFollowup {
        selection: PublicZoneSelection::Filtered {
            origin: Zone::Graveyard, destination: Zone::Battlefield,
            axis: PublicZoneRelationAxis::Owner, scope, exclude_source: false,
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard], types_all: vec![CardType::Artifact], token: Some(false),
                ..Default::default()
            },
            battlefield_controller: Some(RecipientRef::Controller), battlefield_tapped: false,
        },
        followup: PublicZoneFollowup {
            predicate: ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() },
            action: PublicZoneFollowupAction::GrantHasteToArrivals,
        },
    };
    assert!(fixture_catalog_v6(vec![spell_card(vec![], vec![operation(PublicZoneSeatScope::Actor)])]).is_ok());
    assert!(fixture_catalog_v6(vec![spell_card(vec![], vec![operation(PublicZoneSeatScope::Any)])]).is_err());
}

#[test]
fn return_draw_needs_its_exact_preceding_return_and_target() {
    use np_program_mechanics::artifacts::instruction_path::{EffectCondition, ReturnToHandCheck};
    let draw = |check| Operation::Conditional {
        condition: EffectCondition::ReturnToHandResult { slot: 0, check },
        then_body: vec![Operation::Draw { amount: 1 }], else_body: vec![],
    };
    let bounce = TargetRequirement::Object { predicate: ObjectPredicate {
        zones: vec![Zone::Battlefield], types_none: vec![CardType::Land], ..Default::default()
    }};
    let creature_card = TargetRequirement::OwnGraveyard {
        predicate: ObjectPredicate {
            zones: vec![Zone::Graveyard], types_any: vec![CardType::Creature], ..Default::default()
        },
        maximum_mana_value: None,
    };
    let sequence = |child| Operation::Sequence { body: vec![Operation::ReturnToHand { target: 0 }, child] };
    assert!(fixture_catalog_v6(vec![spell_card(
        vec![bounce.clone()], vec![sequence(draw(ReturnToHandCheck::ControlledByActor))],
    )]).is_ok());
    let subtype = draw(ReturnToHandCheck::GraveyardCardSubtype { subtype: "zombie".into() });
    assert!(fixture_catalog_v6(vec![spell_card(
        vec![creature_card], vec![sequence(subtype.clone())],
    )]).is_ok());
    assert!(fixture_catalog_v6(vec![spell_card(vec![bounce.clone()], vec![sequence(subtype)])]).is_err());
    assert!(fixture_catalog_v6(vec![spell_card(vec![bounce], vec![draw(ReturnToHandCheck::ControlledByActor)])]).is_err());
}

#[test]
fn optional_reanimation_target_requires_exact_nonland_group_and_combat_roles() {
    use np_program_mechanics::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};
    use np_program_mechanics::event_spec::{Cardinality, SelfCombatDamageRecipient, SourceRoster, Subscription, Timing};
    let combat_trigger = |recipient| AbilityKind::Triggered {
        event: TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::SelfCombatDamage { recipient, opponents_only: false },
            cardinality: Cardinality::EachMember, limit: None, intervening: None,
        }),
    };
    let mut card = permanent_card_with_ability(combat_trigger(SelfCombatDamageRecipient::PlayerOrBattle),
        vec![], vec![Operation::ReanimateTargetToOwner { target: 0 }]);
    let group = TargetGroup::new(TargetGroupId(0), TargetRequirement::AnyGraveyard {
        predicate: ObjectPredicate { zones: vec![Zone::Graveyard],
            types_any: vec![CardType::Creature, CardType::Artifact, CardType::Enchantment,
                CardType::Planeswalker, CardType::Battle],
            types_none: vec![CardType::Land], ..Default::default() },
        maximum_mana_value: Some(3),
    }, TargetCount::Range { minimum: 0, maximum: 1 });
    card.abilities[1].target_groups.push(group);
    assert!(fixture_catalog_v6(vec![card.clone()]).is_ok());
    let mut prior_order = card.clone();
    let TargetRequirement::AnyGraveyard { predicate, .. } =
        &mut prior_order.abilities[1].target_groups[0].requirement else { panic!("wrong target"); };
    predicate.types_any = vec![CardType::Artifact, CardType::Battle, CardType::Creature,
        CardType::Enchantment, CardType::Planeswalker];
    assert!(fixture_catalog_v6(vec![prior_order]).is_ok());
    let mut includes_land = card.clone();
    let TargetRequirement::AnyGraveyard { predicate, .. } =
        &mut includes_land.abilities[1].target_groups[0].requirement else { panic!("wrong target"); };
    predicate.types_none.clear();
    assert!(fixture_catalog_v6(vec![includes_land]).is_err());
    card.abilities[1].kind = combat_trigger(SelfCombatDamageRecipient::PlayerOrPlaneswalker);
    assert!(fixture_catalog_v6(vec![card]).is_err());
}

#[test]
#[ignore = "requires np-card-program Catalog::validate_operation / Operation::requires_v4/v5/v6"]
fn base_x_cohort_admission_requires_the_announced_spell_price_and_no_targets() {
    use np_program_mechanics::artifacts::cost::CostSpec;
    use np_program_mechanics::artifacts::quantity::{AmountExpr, BoundAmountRef};
    let operation = Operation::SetControlledCreatureBaseToX {
        all_creature_types: false,
        amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
    };
    let mut card = spell_card(vec![], vec![operation.clone()]);
    assert!(fixture_catalog_v6(vec![card.clone()]).is_err());
    card.abilities[0].costs = Some(CostSpec { x_units: 1, ..Default::default() });
    assert!(fixture_catalog_v6(vec![card.clone()]).is_ok());
    card.abilities[0].targets = vec![TargetRequirement::Creature];
    assert!(fixture_catalog_v6(vec![card.clone()]).is_err());
    card.abilities[0].targets.clear();
    card.abilities[0].instructions = vec![Operation::SetControlledCreatureBaseToX {
        all_creature_types: false,
        amount: AmountExpr::Fixed(2),
    }];
    assert!(fixture_catalog_v6(vec![card]).is_err());
}

#[test]
fn artifact_mana_life_requires_matching_unregenerable_destruction() {
    use np_program_mechanics::artifacts::recipient::{DestructionBatch, RegenerationPolicy};
    use np_program_mechanics::artifacts::quantity::PaidObjectCharacteristic;
    let target = TargetRequirement::Object { predicate: ObjectPredicate {
        zones: vec![Zone::Battlefield], types_any: vec![CardType::Artifact], ..Default::default()
    }};
    let life = Operation::GainLifeAmount {
        recipient: RecipientRef::TargetController { slot: 0 },
        amount: AmountExpr::Captured(BoundAmountRef::TargetCharacteristic {
            slot: 0, characteristic: PaidObjectCharacteristic::ManaValue,
        }),
    };
    let build = |regeneration| fixture_catalog_v6(vec![spell_card(
        vec![target.clone()], vec![Operation::DestructionBatch {
            batch: DestructionBatch { recipients: RecipientRef::AnnouncedTarget { slot: 0 }, regeneration }
        }, life.clone()],
    )]);
    assert!(build(RegenerationPolicy::Prohibited).is_ok());
    assert!(build(RegenerationPolicy::Allowed).is_err());
}

#[test]
fn committed_sliver_life_requires_unbatched_damage_dealer_scope() {
    let filter = np_program_mechanics::artifacts::DamageDealtFilter {
        source_predicate: Some(ObjectPredicate {
            zones: vec![Zone::Battlefield], subtypes_any: vec!["sliver".into()], ..Default::default()
        }),
        ..Default::default()
    };
    let build = |batch, filter| fixture_catalog_v6(vec![permanent_card_with_ability(
        AbilityKind::Triggered { event: TriggerEvent::DamageDealtFiltered {
            filter, batch, limit: None, intervening: None,
        }},
        vec![], vec![Operation::GainLifeForSliverDamageDealer],
    )]);
    assert!(build(false, filter.clone()).is_ok());
    let mut normalized = filter.clone();
    let predicate = normalized.source_predicate.as_mut().unwrap();
    predicate.subtypes_all = std::mem::take(&mut predicate.subtypes_any);
    assert!(build(false, normalized.clone()).is_ok());
    normalized.source_predicate.as_mut().unwrap().subtypes_all.push("elf".into());
    assert!(build(false, normalized).is_err());
    assert!(build(true, filter).is_err());
    assert!(build(false, np_program_mechanics::artifacts::DamageDealtFilter::default()).is_err());
}

#[test]
fn controlled_death_flying_counter_requires_nonflying_creature_receipt() {
    use np_program_mechanics::event_spec::death_observers::{DiesControllerRelation, DiesObserverFilter};
    let trigger = |excluded_keywords_any| AbilityKind::Triggered {
        event: TriggerEvent::DiesObserverFiltered {
            source: events::SourceRoster::Battlefield,
            filter: DiesObserverFilter { controller: DiesControllerRelation::SourceController,
                excluded_keywords_any, ..Default::default() },
            intervening: None,
        },
    };
    let build = |kind| fixture_catalog_v6(vec![permanent_card_with_ability(
        kind, vec![], vec![Operation::ReturnControlledDeathWithFlyingCounter],
    )]);
    assert!(build(trigger(vec!["flying".into()])).is_ok());
    assert!(build(trigger(vec![])).is_err());
}

#[test]
fn attack_damage_results_require_the_exact_goad_or_power_cohort() {
    use np_program_mechanics::artifacts::object_predicate::{ObjectStatePredicate, PowerBound};
    use np_program_mechanics::event_spec::{AttackSubject, Cardinality, SourceRoster, Subscription, Timing};
    let goad = AttackSubject::QualifiedBatch {
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield], state_predicate: Some(ObjectStatePredicate {
                goaded: Some(true), ..Default::default()
            }), ..Default::default()
        },
        controller_only: false,
    };
    let low_power = AttackSubject::QualifiedControlled { predicate: ObjectPredicate {
        zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature], power: Some(PowerBound::AtMost(1)),
        ..Default::default()
    }};
    let check = |subject, operation| fixture_catalog_v6(vec![permanent_card_with_ability(
        AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield, timing: Timing::Attack { subject },
            cardinality: Cardinality::EachMember, limit: None, intervening: None,
        })}, vec![], vec![operation],
    )]);
    assert!(check(goad.clone(), Operation::GoadedAttackerDamagesItsController).is_ok());
    assert!(check(low_power.clone(), Operation::DamageAttackedPlayerOrPlaneswalker).is_ok());
    assert!(check(goad, Operation::DamageAttackedPlayerOrPlaneswalker).is_err());
    assert!(check(low_power, Operation::GoadedAttackerDamagesItsController).is_err());
}

#[test]
fn unblocked_draw_suppression_requires_the_self_unblocked_occurrence() {
    use np_program_mechanics::artifacts::recipient::OptionalControlled;
    use np_program_mechanics::event_spec::{AttackSubject, Cardinality, SourceRoster, Subscription, Timing};
    let check = |timing| fixture_catalog_v6(vec![permanent_card_with_ability(
        AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield, timing, cardinality: Cardinality::EachMember,
            limit: None, intervening: None,
        })}, vec![], vec![Operation::OptionalControlled { optional: OptionalControlled {
            actor:RecipientRef::Controller,
            body:vec![Operation::Draw { amount:1 }, Operation::SuppressOccurrenceCombatDamage],
        }}],
    )]);
    assert!(check(Timing::Unblocked { subject: AttackSubject::Source }).is_ok());
    assert!(check(Timing::Attack { subject: AttackSubject::Source }).is_err());
}

#[test]
fn blocked_attacker_power_and_suppression_require_the_exact_optional_trigger_body() {
    use np_program_mechanics::artifacts::recipient::OptionalControlled;
    use np_program_mechanics::event_spec::{BecomesBlockedSubject, Cardinality, SourceRoster, Subscription, Timing};
    let trigger = |subject| AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
        source: SourceRoster::Battlefield,
        timing: Timing::BecomesBlocked { subject },
        cardinality: Cardinality::EachMember, limit: None, intervening: None,
    })};
    let operation = Operation::OptionalControlled { optional: OptionalControlled {
        actor: RecipientRef::Controller,
        body: vec![Operation::DamageFromBlockedAttacker { target: 0 }, Operation::SuppressOccurrenceCombatDamage],
    }};
    let build = |subject, operation| fixture_catalog_v6(vec![permanent_card_with_ability(
        trigger(subject), vec![TargetRequirement::Creature], vec![operation],
    )]);
    assert!(build(BecomesBlockedSubject::Source, operation.clone()).is_ok());
    assert!(build(BecomesBlockedSubject::AttachedCreature, operation.clone()).is_ok());
    assert!(build(BecomesBlockedSubject::Controlled, operation).is_err());
    assert!(build(BecomesBlockedSubject::Source, Operation::SuppressOccurrenceCombatDamage).is_err());
}

fn permanent_card_with_ability(
    kind: AbilityKind,
    targets: Vec<TargetRequirement>,
    instructions: Vec<Operation>,
) -> CardDefinition {
    let mut card = spell_card(vec![], vec![]);
    card.card_types = vec![CardType::Creature];
    card.power = Some(2);
    card.toughness = Some(2);
    card.abilities.push(AbilityDefinition {
        id: format!("{SPELL_ID}:ab1"),
        kind,
        targets,
        instructions,
        costs: None,
        modes: vec![],
        mode_count: None,
        min_modes: None,
        max_modes: None,
        allow_repeat_modes: false,
        target_groups: vec![],
    });
    card
}

#[test]
fn optional_graveyard_history_and_private_arrival_choices_bind_their_trigger() {
    use np_program_mechanics::artifacts::instruction::{CurrentTurnGraveyardReturn, PublicZoneSelection};
    use np_program_mechanics::artifacts::recipient::OptionalControlled;
    use np_program_mechanics::artifacts::{HandSelection, TriggerEvent};
    use np_program_mechanics::event_spec::{Cardinality, SelfCombatDamageRecipient, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming};

    let trigger = |timing| AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
        source:SourceRoster::Battlefield, cardinality:Cardinality::EachMember,
        limit:None, intervening:None, timing,
    }) };
    let body = Operation::OptionalControlled { optional: OptionalControlled {
        actor:RecipientRef::Controller,
        body:vec![Operation::MovePublicZoneSet {
            selection:PublicZoneSelection::CurrentTurnGraveyard { scope:CurrentTurnGraveyardReturn::OwnCreaturesToHand },
        }],
    } };
    let accept = |kind, effects| fixture_catalog_v6(vec![permanent_card_with_ability(kind,vec![],effects)]).is_ok();
    assert!(accept(trigger(Timing::SelfCombatDamage {
        recipient:SelfCombatDamageRecipient::Player, opponents_only:false,
    }),vec![body.clone()]));
    assert!(!accept(AbilityKind::Triggered { event:TriggerEvent::SelfEnteredBattlefield },vec![body]));
    let departure = trigger(Timing::Zone {
        transition:ZoneTiming::Leave, subject:SubjectRelation::Source,
        predicate:ObjectPredicate { zones:vec![Zone::Battlefield], ..Default::default() },
        token:None, mana_value_at_most:None, equipped:None,
    });
    let bound = Operation::SelectFromHand { instruction:HandSelection::PutLandCountBoundedPermanentTapped };
    assert!(accept(departure.clone(),vec![Operation::Draw { amount:1 },bound.clone()]));
    assert!(!accept(departure,vec![Operation::Draw { amount:2 },bound.clone()]));
    let entry = AbilityKind::Triggered { event:TriggerEvent::SelfEnteredBattlefield };
    assert!(!accept(entry.clone(),vec![Operation::Draw { amount:1 },bound]));
    let life = Operation::SelectFromHand { instruction:HandSelection::PutLandWithSubtypeLife {
        subtype:"cave".into(),amount:4,
    } };
    assert!(accept(entry.clone(),vec![Operation::Draw {amount:1},life.clone()]));
    assert!(!accept(entry,vec![life]));
}

#[test]
fn artifact_conversion_and_stat_bonus_admit_only_one_nonartifact_creature() {
    use np_program_mechanics::layer_spec::Modifier;
    let activation = AbilityKind::Activated { activation: tapped_stack_activation(ActivationTiming::Priority) };
    let artifact = Operation::ModifyTargetCharacteristics {
        until_controller_next_turn:false, target:0, derived_base:None,persistent:false,
        base_power:None,base_toughness:None,card_types:Some(vec![CardType::Artifact]),
        colors:None,subtypes:None,keywords:vec![],retain_types:true,retain_creature_subtypes:false,remove_all_abilities:false,
    };
    let plus = Operation::ModifyTarget { target:0,condition:None,modifier:Modifier {power:1,..Default::default()} };
    let body = Operation::Sequence { body:vec![artifact,plus] };
    let exact = TargetRequirement::Object { predicate:ObjectPredicate {
        zones:vec![Zone::Battlefield],types_all:vec![CardType::Creature],types_none:vec![CardType::Artifact],
        ..Default::default()
    } };
    let test = |target| fixture_catalog_v6(vec![permanent_card_with_ability(activation.clone(),vec![target],vec![body.clone()])]);
    assert!(test(exact).is_ok());
    assert!(test(TargetRequirement::Creature).is_err());
}

#[test]
fn death_combat_results_require_the_exact_observer_and_paid_reflexive_body() {
    use np_program_mechanics::artifacts::{TriggerEvent, RecipientRef};
    use np_program_mechanics::artifacts::instruction::OptionalPaymentCost;
    use np_program_mechanics::event_spec::{Cardinality, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming};
    use np_program_mechanics::event_spec::death_observers::{DiesObserverFilter, DiesControllerRelation};

    let another = AbilityKind::Triggered { event: TriggerEvent::DiesObserverFiltered {
        source: SourceRoster::Battlefield, intervening: None,
        filter: DiesObserverFilter { require_creature: true, exclude_self: true,
            controller: DiesControllerRelation::SourceController, ..Default::default() },
    } };
    let result = Operation::DrawIfAnotherCreatureDiedAttacking { otherwise_damage: 1 };
    let accepts = |kind, body| fixture_catalog_v6(vec![permanent_card_with_ability(kind, vec![], vec![body])]).is_ok();
    assert!(accepts(another.clone(), result.clone()));
    assert!(!accepts(AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield }, result));
    let self_death = AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
        source:SourceRoster::Battlefield, cardinality:Cardinality::EachMember, limit:None, intervening:None,
        timing:Timing::Zone { transition:ZoneTiming::Dies, subject:SubjectRelation::Source,
            predicate:ObjectPredicate { zones:vec![Zone::Battlefield], types_all:vec![CardType::Creature], ..Default::default() },
            token:None, mana_value_at_most:None, equipped:None },
    }) };
    let payment = |amount| Operation::OfferOptionalPayment {
        payer:RecipientRef::Controller, cost:OptionalPaymentCost::PayEnergy { amount }, mandatory:false,
        then_body:vec![Operation::ReflexiveTrigger {
            controller:RecipientRef::Controller, target_schema_present:true, targets:vec![TargetRequirement::AnyTarget],
            target_groups:vec![],body:vec![Operation::ReflexiveOwnDeathPowerDamage { target:0 }],
            paid_x_binding:false,mechanic_ids:vec![],
        }],
        else_body:Vec::new(),
    };
    assert!(accepts(self_death.clone(), payment(3)));
    assert!(!accepts(self_death, payment(2)));
    assert!(!accepts(another, payment(3)));
}

#[test]
fn persistent_death_land_conversion_requires_the_same_self_death_exile_body() {
    use np_program_mechanics::artifacts::{entry::BasicLandType, TriggerEvent};
    use np_program_mechanics::event_spec::{Cardinality, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming};
    let death = |subject| AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
        source:SourceRoster::Battlefield, cardinality:Cardinality::EachMember, limit:None, intervening:None,
        timing:Timing::Zone { transition:ZoneTiming::Dies, subject,
            predicate:ObjectPredicate { zones:vec![Zone::Battlefield], types_all:vec![CardType::Creature], ..Default::default() },
            token:None, mana_value_at_most:None, equipped:None },
    }) };
    let land = TargetRequirement::Object { predicate:ObjectPredicate {
        zones:vec![Zone::Battlefield], types_all:vec![CardType::Land], ..Default::default()
    } };
    let swamp = Operation::SetTargetBasicLandType { target:0,basic:BasicLandType::Swamp,
        duration:np_program_mechanics::layer_spec::Duration::ZoneObject };
    let accept = |event, body| fixture_catalog_v6(vec![permanent_card_with_ability(event,vec![land.clone()],body)]).is_ok();
    let both = vec![swamp.clone(),Operation::ExileDeathArrivals];
    assert!(accept(death(SubjectRelation::Source),both.clone()));
    assert!(!accept(death(SubjectRelation::Other),both));
    assert!(!accept(death(SubjectRelation::Source),vec![swamp]));
}

fn tapped_stack_activation(timing: ActivationTiming) -> np_program_mechanics::artifacts::ActivationSpec {
    let mut activation = np_program_mechanics::artifacts::ActivationSpec::from_v1(ManaColor::Green);
    activation.timing = timing;
    activation.result = ActivationResult::Stack;
    activation.cost.mana = ManaCost { generic: 0, colored: [0; 6] };
    activation
}

#[test]
fn post_creation_counters_admit_the_exact_tapped_announced_x_activation() {
    use np_program_mechanics::artifacts::CostSpec;
    use np_program_mechanics::artifacts::quantity::BoundAmountRef;

    let parent = format!("{SPELL_ID}:ab1");
    let token = TokenDefinition {
        id: format!("token:{parent}:0"), parent_card: SPELL_ID.into(), parent_ability: parent,
        instruction_path: None, definition_sha256: String::new(),
        name: "Fractal Token".into(), card_types: vec![CardType::Creature],
        subtypes: vec!["fractal".into()], colors: vec![ManaColor::Blue, ManaColor::Green],
        power: Some(0), toughness: Some(0), keywords: vec![], abilities: vec![], legendary: false,
    };
    let card = permanent_card_with_ability(
        AbilityKind::Activated { activation: tapped_stack_activation(ActivationTiming::Priority) },
        vec![],
        vec![Operation::CreateTokenThenCounters {
            token: token.clone(), amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
        }],
    );
    let admits = |card| fixture_catalog_v6_with_tokens(vec![card], vec![token.clone()]).is_ok();
    assert!(!admits(card.clone()));
    let mut exact = card;
    exact.abilities[1].costs = Some(CostSpec { x_units: 1, ..Default::default() });
    assert!(admits(exact.clone()));
    let mut doubled = exact.clone();
    doubled.abilities[1].costs.as_mut().unwrap().x_units = 2;
    assert!(!admits(doubled));
    let AbilityKind::Activated { activation } = &mut exact.abilities[1].kind else { unreachable!() };
    activation.cost.tap_source = false;
    assert!(!admits(exact));
}

#[test]
#[ignore = "requires np-card-program Catalog::validate_operation / Operation::requires_v4/v5/v6"]
fn gate_count_animation_requires_exact_count_controller_and_sorcery_tap() {
    use np_program_mechanics::artifacts::quantity::{AmountArithmetic, ObjectRead};
    use np_program_mechanics::artifacts::{ControllerRelation, Keyword, ObjectPredicate};

    let target = TargetRequirement::Object { predicate: ObjectPredicate {
        zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController,
        types_any: vec![CardType::Land], ..Default::default()
    }};
    let body = Operation::ModifyTargetCharacteristics {
        target: 0, until_controller_next_turn: false, persistent: false,
        base_power: None, base_toughness: None, card_types: Some(vec![CardType::Creature]),
        colors: None, subtypes: Some(vec!["citizen".into()]), keywords: vec![Keyword::Haste],
        retain_types: true, retain_creature_subtypes: true, remove_all_abilities: false,
        derived_base: Some(AmountExpr::Adjusted {
            expr: Box::new(AmountExpr::PublicQuery {
                quantity: QueryQuantity {
                    domain: QueryDomain::Battlefield,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController,
                        subtypes_all: vec!["gate".into()], ..Default::default()
                    },
                    reduction: QueryReduction::Count,
                },
                read: ObjectRead::Current,
            }),
            arithmetic: AmountArithmetic { multiplier: 2, ..Default::default() },
        }),
    };
    let exact = permanent_card_with_ability(
        AbilityKind::Activated { activation: tapped_stack_activation(ActivationTiming::Sorcery) },
        vec![target],
        vec![body],
    );
    assert!(fixture_catalog_v6(vec![exact.clone()]).is_ok());
    let mut wrong_side = exact.clone();
    let TargetRequirement::Object { predicate } = &mut wrong_side.abilities[1].targets[0] else { unreachable!() };
    predicate.controller = ControllerRelation::Opponent;
    assert!(fixture_catalog_v6(vec![wrong_side]).is_err());
    let mut wrong_timing = exact.clone();
    let AbilityKind::Activated { activation } = &mut wrong_timing.abilities[1].kind else { unreachable!() };
    activation.timing = ActivationTiming::Priority;
    assert!(fixture_catalog_v6(vec![wrong_timing]).is_err());
    let mut wrong_factor = exact;
    let Operation::ModifyTargetCharacteristics {
        derived_base: Some(AmountExpr::Adjusted { arithmetic, .. }), ..
    } = &mut wrong_factor.abilities[1].instructions[0] else { unreachable!() };
    arithmetic.multiplier = 3;
    assert!(fixture_catalog_v6(vec![wrong_factor]).is_err());
}

#[test]
fn controlled_tap_requires_exact_group_and_entry_source() {
    use np_program_mechanics::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};
    let mut card = permanent_card_with_ability(
        AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield },
        vec![], vec![Operation::TapWhileSourceControlled { optional: true }],
    );
    card.abilities[1].target_groups.push(TargetGroup::new(
        TargetGroupId(0), TargetRequirement::Creature, TargetCount::UpTo(1),
    ));
    let catalog = fixture_catalog_v6(vec![card.clone()]).unwrap();
    let mut ability = card.abilities[1].clone();
    validate_ability_operations(&catalog, &ability).unwrap();
    ability.target_groups[0].count = TargetCount::up_to(1);
    validate_ability_operations(&catalog, &ability).unwrap();
    ability.target_groups[0].count = TargetCount::Fixed(1);
    assert!(validate_ability_operations(&catalog, &ability).is_err());
    ability.target_groups[0].count = TargetCount::UpTo(2);
    assert!(validate_ability_operations(&catalog, &ability).is_err());
    ability.target_groups.clear();
    ability.targets.push(TargetRequirement::Creature);
    assert!(validate_ability_operations(&catalog, &ability).is_err());
    ability.instructions = vec![Operation::TapWhileSourceControlled { optional: false }];
    assert!(validate_ability_operations(&catalog, &ability).is_err());
    ability.targets[0] = TargetRequirement::Object {
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_any: vec![CardType::Creature],
            controller: ControllerRelation::Opponent,
            ..ObjectPredicate::default()
        },
    };
    validate_ability_operations(&catalog, &ability).unwrap();
    ability.kind = AbilityKind::Spell;
    assert!(validate_ability_operations(&catalog, &ability).is_err());
}

#[test]
fn original_caster_discard_requires_the_exact_opponent_cast_observer() {
    use np_program_mechanics::artifacts::{ApnapAction, ApnapSelection, ApnapZone};

    let caster = |controller| AbilityKind::Triggered {
        event: TriggerEvent::SpellCast { predicate: ObjectPredicate {
            zones: vec![Zone::Stack], controller, ..ObjectPredicate::default()
        } },
    };
    let card = permanent_card_with_ability(caster(ControllerRelation::Opponent), vec![], vec![
        Operation::ChooseCardsApnap { selection: ApnapSelection {
            players: RecipientRef::ContextPlayer,
            zone: ApnapZone::Hand,
            predicate: ObjectPredicate { zones: vec![Zone::Hand], ..ObjectPredicate::default() },
            count: 1,
            count_expr: None,
            alternative_discard: None,
            minimum: None,
            hidden: true,
            action: ApnapAction::DiscardOrLoseLife { loss: 5 },
        } },
    ]);
    let catalog = fixture_catalog_v6(vec![card.clone()]).unwrap();
    let mut ability = card.abilities[1].clone();
    validate_ability_operations(&catalog, &ability).unwrap();
    for relation in [ControllerRelation::Any, ControllerRelation::ContextController] {
        ability.kind = caster(relation);
        assert!(validate_ability_operations(&catalog, &ability).unwrap_err().to_string()
            .contains("object payment lacks its occurrence binding"));
    }
}

#[test]
fn entry_attachment_requires_a_per_member_trigger_and_one_optional_equipment_group() {
    use np_program_mechanics::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};
    use np_program_mechanics::event_spec::{
        Cardinality, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming,
    };

    let mut card = permanent_card_with_ability(
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Zone {
                    transition: ZoneTiming::Enter,
                    subject: SubjectRelation::Source,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        ..ObjectPredicate::default()
                    },
                    token: None,
                    mana_value_at_most: None,
                    equipped: None,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        },
        vec![],
        vec![Operation::AttachTargetToEntry { target: 0 }],
    );
    let requirement = TargetRequirement::Object {
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::ContextController,
            subtypes_any: vec!["equipment".to_owned()],
            ..ObjectPredicate::default()
        },
    };
    card.abilities[1].target_groups.push(TargetGroup::new(
        TargetGroupId(0),
        requirement.clone(),
        TargetCount::UpTo(1),
    ));
    let catalog = fixture_catalog_v6(vec![card.clone()]).unwrap();
    let good = &card.abilities[1];
    validate_ability_operations(&catalog, good).unwrap();
    let rejected = |ability: AbilityDefinition| {
        assert!(validate_ability_operations(&catalog, &ability).is_err());
    };

    let mut flat = good.clone();
    flat.target_groups.clear();
    flat.targets.push(requirement);
    rejected(flat);
    for count in [TargetCount::Fixed(1), TargetCount::UpTo(2)] {
        let mut wrong_count = good.clone();
        wrong_count.target_groups[0].count = count;
        rejected(wrong_count);
    }
    let mut foreign = good.clone();
    let TargetRequirement::Object { predicate } = &mut foreign.target_groups[0].requirement else {
        unreachable!();
    };
    predicate.controller = ControllerRelation::Any;
    rejected(foreign);
    let mut wrong_slot = good.clone();
    wrong_slot.instructions = vec![Operation::AttachTargetToEntry { target: 1 }];
    rejected(wrong_slot);
    let mut wrong_timing = good.clone();
    wrong_timing.kind = AbilityKind::Triggered { event: TriggerEvent::SelfAttacked };
    rejected(wrong_timing);
    let mut grouped = good.clone();
    let AbilityKind::Triggered { event: TriggerEvent::Subscription(subscription) } =
        &mut grouped.kind else {
        unreachable!();
    };
    subscription.cardinality = Cardinality::OneOrMore;
    rejected(grouped);
    let mut mixed = good.clone();
    mixed.instructions.push(Operation::AttachTargetToEntry { target: 0 });
    rejected(mixed);
}
#[test]
fn cleave_search_and_damage_validate_distinct_alt_spell_slots() {
    use np_program_mechanics::artifacts::CapabilityProfile;
    use np_program_mechanics::artifacts::private_selection::{
        LibraryCardFilter, LibrarySearchDestination, LibrarySelection,
    };
    let search = |filter, reveal, max_count| Operation::Library {
        instruction: LibraryInstruction::Selection {
            selection: LibrarySelection::SearchLibrary {
                filter, max_count, max_count_expr: None,
                destination: LibrarySearchDestination::Hand, reveal,
                ordered: false, exile_free_cast_this_turn: false,
            },
        },
    };
    let with_alternate = |mut card: CardDefinition, targets, instructions| {
        let mut alternate = card.abilities[0].clone();
        alternate.id = format!("{SPELL_ID}:spell:cleave");
        alternate.kind = AbilityKind::CleavedSpell {
            mana: ManaCost { generic: 3, colored: [0; 6] },
        };
        alternate.targets = targets;
        alternate.instructions = instructions;
        card.abilities.push(alternate);
        card
    };
    let base = spell_card(vec![], vec![search(LibraryCardFilter {
        types_all: vec![CardType::Land], supertypes_all: vec!["basic".into()],
        ..Default::default()
    }, true, 1)]);
    let private_search = with_alternate(base.clone(), vec![],
        vec![search(LibraryCardFilter::default(), false, 1)]);
    fixture_catalog_v6(vec![private_search.clone()]).unwrap();
    assert!(Catalog::from_lowered_card(private_search, vec![], 5,
        CapabilityProfile::CommanderReview).is_err());
    for (reveal, count) in [(true, 1), (false, 2)] {
        let invalid = with_alternate(base.clone(), vec![],
            vec![search(LibraryCardFilter::default(), reveal, count)]);
        assert!(fixture_catalog_v6(vec![invalid]).is_err());
    }
    let body = vec![
        Operation::Damage { target: 0, amount: 3 },
        Operation::GainLife { amount: 3 },
    ];
    let human = TargetRequirement::Object {
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
            subtypes_any: vec!["human".into()], ..Default::default()
        },
    };
    let normal = spell_card(vec![human], body.clone());
    let damage = with_alternate(normal.clone(), vec![TargetRequirement::Creature], body.clone());
    fixture_catalog_v6(vec![damage.clone()]).unwrap();
    assert!(Catalog::from_lowered_card(damage, vec![], 5,
        CapabilityProfile::CommanderReview).is_err());
    let mut wrong_slot = body;
    wrong_slot[0] = Operation::Damage { amount: 3, target: 1 };
    assert!(fixture_catalog_v6(vec![with_alternate(normal, vec![TargetRequirement::Creature],
        wrong_slot)]).is_err());
}

#[test]
fn triggered_equipment_requires_exact_group_roles_and_timing() {
    use np_program_mechanics::artifacts::trigger::PlayerRelation;
    use np_program_mechanics::event_spec::{Cardinality, SourceRoster, StepPlayer, Subscription, Timing};
    use np_game_types::turn::Step;
    for (to_source, self_entry) in [(true,false), (false,false), (false,true)] {
        let event = if self_entry { TriggerEvent::SelfEnteredBattlefield } else {
            TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Step {
                    step: Step::BeginningCombat, player: StepPlayer::Controller(PlayerRelation::Controller),
                    only_first_postcombat_main: false,
                },
                cardinality: Cardinality::EachMember, limit: None, intervening: None,
            })
        };
        let mut card = permanent_card_with_ability(
            AbilityKind::Triggered { event }, vec![], vec![Operation::AttachTargetEquipment { to_source }],
        );
        card.abilities[1].target_groups = Operation::triggered_equipment_groups(to_source, self_entry);
        let catalog = fixture_catalog_v6(vec![card.clone()]).unwrap();
        let good = &card.abilities[1];
        validate_ability_operations(&catalog, good).unwrap();
        let mut bad = good.clone();
        bad.target_groups[0].count = np_program_mechanics::artifacts::action_targets::TargetCount::UpTo(2);
        assert!(validate_ability_operations(&catalog, &bad).is_err());
        let mut bad = good.clone();
        bad.kind = AbilityKind::Spell;
        assert!(validate_ability_operations(&catalog, &bad).is_err());
    }
}

#[test]
fn optional_entry_groups_admit_only_their_own_arity_and_controller() {
    use np_program_mechanics::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};
    use np_program_mechanics::artifacts::recipient::OptionalControlled;

    let attachment = Operation::AttachTargetEquipment { to_source: false };
    let bounce = Operation::ReturnToHandTargets { targets: vec![0, 1] };
    for (child, groups) in [
        (attachment, Operation::optional_entry_equipment_groups()),
        (bounce, vec![TargetGroup::new(
            TargetGroupId(0), TargetRequirement::Creature, TargetCount::up_to(2),
        )]),
    ] {
        let make = |actor, target_groups| {
            let mut card = permanent_card_with_ability(
                AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield },
                vec![],
                vec![Operation::OptionalControlled {
                    optional: OptionalControlled { actor, body: vec![child.clone()] },
                }],
            );
            card.abilities[1].target_groups = target_groups;
            card
        };
        assert!(fixture_catalog_v6(vec![make(RecipientRef::Controller, groups.clone())]).is_ok());
        assert!(fixture_catalog_v6(vec![make(RecipientRef::AnnouncedTarget { slot: 0 }, groups.clone())]).is_err());
        let mut wrong = groups;
        wrong[0].count = TargetCount::up_to(3);
        assert!(fixture_catalog_v6(vec![make(RecipientRef::Controller, wrong)]).is_err());
    }
}

#[test]
fn optional_creature_counter_removal_needs_its_entry_group() {
    use np_program_mechanics::artifacts::action_targets::{TargetCount, TargetGroup};
    let mut card = permanent_card_with_ability(
        AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield },
        vec![], vec![Operation::RemoveAllTargetCounters { target: 0, counter: None }],
    );
    card.abilities[1].target_groups = vec![TargetGroup::optional_creature_counter_removal()];
    assert!(fixture_catalog_v6(vec![card.clone()]).is_ok());
    card.abilities[1].target_groups[0].count = TargetCount::up_to(2);
    assert!(fixture_catalog_v6(vec![card]).is_err());
}

#[test]
fn haste_populate_uses_only_the_controller_combat_trigger() {
    use np_program_mechanics::artifacts::trigger::PlayerRelation;
    use np_program_mechanics::event_spec::{Cardinality, SourceRoster, StepPlayer, Subscription, Timing};
    use np_game_types::turn::Step;

    let mut card = permanent_card_with_ability(
        AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield,
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
            timing: Timing::Step {
                step: Step::BeginningCombat,
                player: StepPlayer::Controller(PlayerRelation::Controller),
                only_first_postcombat_main: false,
            },
        })},
        vec![], vec![Operation::PopulateWithHasteAndCleanup],
    );
    assert!(fixture_catalog_v6(vec![card.clone()]).is_err());
    let companion = format!("{}:delayed:0", card.abilities[1].id);
    card.abilities.push(crate::test_support::fixture_ability(
        companion, AbilityKind::Triggered { event: TriggerEvent::DelayedBoundary }, vec![],
        vec![Operation::ApplyDelayedReferredObject {
            action: np_program_mechanics::artifacts::instruction::DelayedFixedObjectAction::SacrificeCreatedTokenGroup,
        }],
    ));
    assert!(fixture_catalog_v6(vec![card.clone()]).is_ok());
    card.abilities[1].kind = AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield };
    assert!(fixture_catalog_v6(vec![card]).is_err());
}

#[test]
fn fixed_equipment_attachment_requires_exact_spell_domains_and_both_slots() {
    let equipment = TargetRequirement::Object {
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::Any,
            subtypes_any: vec!["equipment".to_owned()],
            ..ObjectPredicate::default()
        },
    };
    let pair = Operation::AttachTargetEquipment { to_source: false };
    assert_eq!(pair.target_slots(), vec![0, 1]);
    let card = spell_card(vec![equipment.clone(), TargetRequirement::Creature], vec![pair]);
    let catalog = fixture_catalog_v6(vec![card.clone()]).unwrap();
    let valid = &card.abilities[0];
    validate_ability_operations(&catalog, valid).unwrap();
    let mut reversed = valid.clone();
    reversed.targets.swap(0, 1);
    assert!(validate_ability_operations(&catalog, &reversed).is_err());
    let mut missing = valid.clone();
    missing.targets.pop();
    assert!(validate_ability_operations(&catalog, &missing).is_err());
    missing.instructions = vec![Operation::AttachTargetEquipment { to_source: true }];
    assert!(validate_ability_operations(&catalog, &missing).is_err());
    let mut mixed = valid.clone();
    mixed.instructions.push(Operation::Destroy { target: 0 });
    assert!(validate_ability_operations(&catalog, &mixed).is_err());
}

#[test]
fn destroyed_land_search_requires_an_exact_controller_and_preceding_destroy() {
    use np_program_mechanics::artifacts::recipient::{DestructionBatch, OptionalControlled, RegenerationPolicy};
    let land = TargetRequirement::Object { predicate: ObjectPredicate {
        zones: vec![Zone::Battlefield], types_any: vec![CardType::Land], ..Default::default()
    }};
    let destroy = Operation::DestructionBatch { batch: DestructionBatch {
        recipients: RecipientRef::AnnouncedTarget { slot: 0 },
        regeneration: RegenerationPolicy::Allowed,
    }};
    let search = Operation::OptionalControlled { optional: OptionalControlled {
        actor: RecipientRef::TargetController { slot: 0 },
        body: vec![Operation::Library {
            instruction: LibraryInstruction::SearchTargetControllerBasic { slot: 0, normal_entry: false },
        }],
    }};
    let make = |target, body| permanent_card_with_ability(AbilityKind::Triggered {
        event: TriggerEvent::SelfEnteredBattlefield,
    }, vec![target], body);
    let mut activation = np_program_mechanics::artifacts::ActivationSpec::from_v1(ManaColor::Green);
    activation.result = ActivationResult::Stack;
    activation.cost.sacrifice_source = true;
    let activated = permanent_card_with_ability(AbilityKind::Activated { activation: activation.clone() },
        vec![land.clone()], vec![destroy.clone(), search.clone()]);
    fixture_catalog_v6(vec![activated]).unwrap();
    activation.cost.sacrifice_source = false;
    let wrong_source = permanent_card_with_ability(AbilityKind::Activated { activation },
        vec![land.clone()], vec![destroy.clone(), search.clone()]);
    assert!(fixture_catalog_v6(vec![wrong_source]).is_err());
    fixture_catalog_v6(vec![make(land.clone(), vec![destroy.clone(), search.clone()])]).unwrap();
    assert!(fixture_catalog_v6(vec![make(land, vec![search.clone(), destroy.clone()])]).is_err());
    assert!(fixture_catalog_v6(vec![make(TargetRequirement::Creature,
        vec![destroy, search])]).is_err());
}

#[test]
fn hand_counter_requires_a_paid_discard_and_single_stack_role() {
    use np_program_mechanics::artifacts::{ActivationAccess, ActivationSpec};
    let mut activation = ActivationSpec::from_v1(ManaColor::Green);
    activation.access = ActivationAccess::HandOwner;
    activation.result = ActivationResult::Stack;
    activation.cost.tap_source = false;
    activation.cost.discard_source = true;
    activation.cost.mana.generic = 2;
    let target = TargetRequirement::StackSpellOrAbility { exclude_self: true, predicate: None };
    let counter = Operation::CounterUnlessPaid {
        target: 0, price: ManaCost { generic: 3, colored: [0; 6] },
    };
    let hand = permanent_card_with_ability(
        AbilityKind::Activated { activation: activation.clone() },
        vec![target.clone()], vec![counter.clone()]);
    assert_eq!(hand.abilities[1].hand_counter_price().unwrap().generic, 3);
    fixture_catalog_v6(vec![hand]).unwrap();
    activation.access = ActivationAccess::BattlefieldController;
    activation.cost.discard_source = false;
    let wrong = permanent_card_with_ability(
        AbilityKind::Activated { activation }, vec![target], vec![counter]);
    assert!(fixture_catalog_v6(vec![wrong]).is_err());
}

#[test]
fn announced_x_discard_needs_a_price_and_single_player() {
    use np_program_mechanics::artifacts::cost::CostSpec;
    use np_program_mechanics::artifacts::quantity::BoundAmountRef;
    let op = Operation::DiscardRandomAmount {
        amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX)
    };
    let mut card = spell_card(vec![TargetRequirement::Player], vec![op]);
    assert!(fixture_catalog_v6(vec![card.clone()]).is_err());
    card.abilities[0].costs = Some(CostSpec { x_units: 1, ..Default::default() });
    assert!(fixture_catalog_v6(vec![card.clone()]).is_ok());
    card.abilities[0].targets = vec![TargetRequirement::Creature];
    assert!(fixture_catalog_v6(vec![card]).is_err());
}

// NOTE: `next_turn_creature_change_requires_the_exact_room_and_target_slot` stays in
// `np-card-program` because it requires `Catalog::install_dungeon_test_programs` and
// `Operation::requires_v6`.

#[test]
fn destroy_accepts_noncreature_permanent_targets() {
    let permanent = TargetRequirement::Object {
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_any: vec![CardType::Artifact],
            ..ObjectPredicate::default()
        },
    };
    let card = spell_card(vec![permanent], vec![Operation::Destroy { target: 0 }]);
    assert!(fixture_catalog_v6(vec![card]).is_ok());
}

#[test]
fn zero_count_tokens_and_draws_are_rejected_explicitly() {
    let zero_draw = spell_card(vec![], vec![Operation::DrawEachPlayer { amount: 0 }]);
    let err = fixture_catalog_v6(vec![zero_draw]).unwrap_err().to_string();
    assert!(err.contains("draw-each-player amount must be positive"), "{err}");

    let token_id = format!("token:{SPELL_ID}:spell:0");
    let token = TokenDefinition {
        id: token_id.clone(),
        parent_card: SPELL_ID.into(),
        parent_ability: format!("{SPELL_ID}:spell"),
        instruction_path: None,
        definition_sha256: String::new(),
        name: "Bear".into(),
        card_types: vec![CardType::Creature],
        subtypes: vec!["bear".into()],
        colors: vec![ManaColor::Green],
        power: Some(2),
        toughness: Some(2),
        keywords: vec![],
        abilities: vec![],
        legendary: false,
    };
    let zero_token = spell_card(
        vec![],
        vec![Operation::CreateToken {
            token: token_id,
            count: 0,
            recipient: None,
            tapped: false,
            attacking: false,
            cleanup: None,
        }],
    );
    let err = fixture_catalog_v6_with_tokens(vec![zero_token], vec![token])
        .unwrap_err()
        .to_string();
    assert!(err.contains("token creation count must be positive"), "{err}");
}

#[test]
fn paid_x_target_then_source_requires_exact_signed_pair() {
    use np_program_mechanics::artifacts::activation::{ActivationAccess, ActivationCost, ActivationSpec};
    use np_program_mechanics::artifacts::activation_requirements::ActivationRequirements;
    use np_program_mechanics::artifacts::quantity::{AmountArithmetic, BoundAmountRef};
    use np_program_mechanics::artifacts::cost::CostSpec;
    let stack_activation = ActivationSpec {
        access: ActivationAccess::BattlefieldController,
        timing: ActivationTiming::Priority,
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
            loyalty_delta: None,
            crew_power: None,
            energy_payment: 0,
            selected_cost: None,
            station: None,
        },
        result: ActivationResult::Stack,
        spend_restriction: None,
        requirements: ActivationRequirements::default(),
    };
    let x = AmountExpr::Captured(BoundAmountRef::AnnouncedX);
    let mut card = permanent_card_with_ability(
        AbilityKind::Activated { activation: stack_activation },
        vec![TargetRequirement::Creature],
        vec![
            Operation::ModifyTargetDynamic {
                target: 0, power: AmountExpr::Fixed(0),
                toughness: AmountExpr::Adjusted {
                    expr: Box::new(x.clone()),
                    arithmetic: AmountArithmetic { multiplier: -1, ..AmountArithmetic::default() },
                },
                keywords: vec![], condition: None, up_to: None,
            },
            Operation::ModifySourceDynamic { power: x, toughness: AmountExpr::Fixed(0), keywords: vec![] },
        ],
    );
    assert!(fixture_catalog_v6(vec![card.clone()]).is_err());
    card.abilities[1].costs = Some(CostSpec { x_units: 1, ..CostSpec::default() });
    assert!(fixture_catalog_v6(vec![card.clone()]).is_ok());
    card.abilities[1].instructions.swap(0, 1);
    assert!(fixture_catalog_v6(vec![card]).is_err());
}

#[test]
fn dynamic_modifier_rejects_duplicate_keywords() {
    let predicate = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        types_all: vec![CardType::Creature],
        ..ObjectPredicate::default()
    };
    let card = spell_card(
        vec![],
        vec![Operation::ModifySelectionDynamic {
            predicate: predicate.clone(),
            amount: AmountExpr::PublicQuery {
                quantity: QueryQuantity {
                    domain: QueryDomain::Battlefield,
                    predicate,
                    reduction: QueryReduction::Count,
                },
                read: np_program_mechanics::artifacts::quantity::ObjectRead::Current,
            },
            keywords: vec![Keyword::Trample, Keyword::Trample],
        }],
    );
    let err = fixture_catalog_v6(vec![card]).unwrap_err().to_string();
    assert!(err.contains("invalid dynamic creature selection modifier"), "{err}");
}

#[test]
fn explore_and_attack_this_combat_token_reject_wrong_frames() {
    let explore_spell = spell_card(vec![], vec![Operation::Explore]);
    assert!(fixture_catalog_v6(vec![explore_spell]).is_err());

    let token_id = format!("token:{SPELL_ID}:spell:0");
    let token = TokenDefinition {
        id: token_id.clone(),
        parent_card: SPELL_ID.into(),
        parent_ability: format!("{SPELL_ID}:spell"),
        instruction_path: None,
        definition_sha256: String::new(),
        name: "Goblin".into(),
        card_types: vec![CardType::Creature],
        subtypes: vec!["goblin".into()],
        colors: vec![ManaColor::Red],
        power: Some(1),
        toughness: Some(1),
        keywords: vec![],
        abilities: vec![],
        legendary: false,
    };
    let wrong_attack_token = spell_card(
        vec![],
        vec![Operation::CreateTokenAttackThisCombat { token: token_id }],
    );
    let err = fixture_catalog_v6_with_tokens(vec![wrong_attack_token], vec![token])
        .unwrap_err()
        .to_string();
    assert!(err.contains("beginning-combat trigger"), "{err}");
}

#[test]
fn granted_equip_and_equip_grant_pass_admission_and_reject_bad_shells() {
    use np_program_mechanics::artifacts::activation::{
        ActivationAccess, ActivationCost, ActivationSpec,
    };
    use np_program_mechanics::artifacts::activation_requirements::ActivationRequirements;
    use np_program_mechanics::artifacts::continuous::EquipGrant;
    use np_program_mechanics::artifacts::quantity::{ConditionSubject, PublicCondition};

    let equip_target = TargetRequirement::Object {
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::ContextController,
            types_all: vec![CardType::Creature],
            ..ObjectPredicate::default()
        },
    };
    let granted_id = format!("{SPELL_ID}:granted:equip0");
    let controlled_artifacts = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        controller: ControllerRelation::ContextController,
        types_all: vec![CardType::Artifact],
        ..ObjectPredicate::default()
    };
    let mut card = spell_card(vec![], vec![]);
    card.card_types = vec![CardType::Creature];
    card.subtypes = vec!["human".into(), "knight".into()];
    card.power = Some(2);
    card.toughness = Some(2);
    card.abilities = vec![
        AbilityDefinition {
            id: format!("{SPELL_ID}:spell"),
            kind: AbilityKind::Spell,
            targets: vec![],
            instructions: vec![],
            costs: None,
            modes: vec![],
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: vec![],
        },
        AbilityDefinition {
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            id: format!("{SPELL_ID}:static:equip-grant"),
            kind: AbilityKind::EquipGrant {
                grant: EquipGrant {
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
                        minimum: 3,
                    },
                    ability: granted_id.clone(),
                },
            },
            targets: vec![],
            instructions: vec![],
            costs: None,
            modes: vec![],
            mode_count: None,
            target_groups: vec![],
        },
        AbilityDefinition {
            id: granted_id,
            kind: AbilityKind::GrantedEquip {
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
                        life_payment: 0,
                        loyalty_delta: None,
                        crew_power: None,
                        energy_payment: 0,
                        selected_cost: None,
                        station: None,
                    },
                    result: ActivationResult::Stack,
                    spend_restriction: None,
                    requirements: ActivationRequirements::default(),
                },
            },
            targets: vec![equip_target],
            instructions: vec![Operation::AttachSource { target: 0 }],
            costs: None,
            modes: vec![],
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: vec![],
        },
    ];
    assert!(fixture_catalog_v6(vec![card.clone()]).is_ok());

    let mut bad_timing = card.clone();
    if let AbilityKind::GrantedEquip { activation } = &mut bad_timing.abilities[2].kind {
        activation.timing = ActivationTiming::Priority;
    }
    assert!(fixture_catalog_v6(vec![bad_timing]).is_err());

    let mut bad_target = card;
    bad_target.abilities[2].targets = vec![TargetRequirement::Player];
    assert!(fixture_catalog_v6(vec![bad_target]).is_err());
}

#[test]
fn controlled_phase_out_group_is_optional_and_source_specific() {
    use np_program_mechanics::artifacts::action_targets::{TargetCount, TargetGroup};
    let mut spell = spell_card(vec![], vec![Operation::PhaseOutTargets {}]);
    spell.abilities[0].target_groups = vec![TargetGroup::controlled_phase_out_group(false)];
    assert!(fixture_catalog_v6(vec![spell.clone()]).is_ok());
    let mut wrong = spell.clone();
    wrong.abilities[0].target_groups[0].count = TargetCount::AnyNumber { minimum: 1 };
    assert!(fixture_catalog_v6(vec![wrong]).is_err());
    spell.abilities[0].target_groups[0] = TargetGroup::controlled_phase_out_group(true);
    assert!(fixture_catalog_v6(vec![spell]).is_err());
}

#[test]
#[ignore = "requires np-card-program Catalog::validate_operation / Operation::requires_v4/v5/v6"]
fn color_group_requires_one_or_more_creatures_and_a_color() {
    use np_program_mechanics::artifacts::ManaColor;
    use np_program_mechanics::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};
    let mut spell = spell_card(vec![], vec![
        Operation::SetTargetGroupColorUntilEndOfTurn { color: ManaColor::Blue },
    ]);
    spell.abilities[0].target_groups = vec![TargetGroup::new(
        TargetGroupId(0), TargetRequirement::Creature, TargetCount::AnyNumber { minimum: 1 },
    )];
    assert!(fixture_catalog_v6(vec![spell.clone()]).is_ok());
    let mut wrong = spell.clone();
    wrong.abilities[0].target_groups[0].count = TargetCount::AnyNumber { minimum: 0 };
    assert!(fixture_catalog_v6(vec![wrong]).is_err());
    let mut wrong = spell.clone();
    wrong.abilities[0].target_groups[0].requirement = TargetRequirement::Player;
    assert!(fixture_catalog_v6(vec![wrong]).is_err());
    spell.abilities[0].instructions[0] = Operation::SetTargetGroupColorUntilEndOfTurn {
        color: ManaColor::Colorless,
    };
    assert!(fixture_catalog_v6(vec![spell]).is_err());
}

#[test]
fn announced_graveyard_return_requires_own_group_and_paid_x() {
    use np_program_mechanics::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};
    use np_program_mechanics::artifacts::{CostSpec, ObjectPredicate};
    let mut card = spell_card(vec![], vec![Operation::ReturnAnnouncedGraveyardTargetsToHand]);
    let predicate = ObjectPredicate { zones: vec![Zone::Graveyard], ..Default::default() };
    card.abilities[0].target_groups = vec![TargetGroup::new(
        TargetGroupId(0), TargetRequirement::OwnGraveyard { predicate: predicate.clone(), maximum_mana_value: None },
        TargetCount::AnnouncedX { minimum: 0, coefficient: 1, up_to: false },
    )];
    assert!(fixture_catalog_v6(vec![card.clone()]).is_err());
    card.abilities[0].costs = Some(CostSpec { x_units: 2, ..Default::default() });
    assert!(fixture_catalog_v6(vec![card.clone()]).is_ok());
    card.abilities[0].instructions.push(Operation::MoveSourceToOwnerZone {
        destination: Zone::Exile,
        position: None,
    });
    assert!(fixture_catalog_v6(vec![card.clone()]).is_ok());
    let mut swapped = card.clone();
    swapped.abilities[0].instructions.swap(0, 1);
    assert!(fixture_catalog_v6(vec![swapped]).is_err());
    card.abilities[0].target_groups[0].requirement =
        TargetRequirement::AnyGraveyard { predicate, maximum_mana_value: None };
    assert!(fixture_catalog_v6(vec![card]).is_err());
}

#[test]
fn opposing_graveyard_return_admits_reanimate_at_its_independent_slot() {
    use np_program_mechanics::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};
    use np_program_mechanics::artifacts::object_predicate::SeatRelation;
    use np_program_mechanics::artifacts::ActivationSpec;

    let mut activation = ActivationSpec::from_v1(ManaColor::Green);
    activation.result = ActivationResult::Stack;
    let mut card = permanent_card_with_ability(AbilityKind::Activated { activation },
        vec![], vec![
            Operation::ReturnToHandTargets { targets: vec![0, 1, 2] },
            Operation::Reanimate { target: 3, entry_counter: None },
        ]);
    let mut graveyard = TargetGroup::new(TargetGroupId(0), TargetRequirement::AnyGraveyard {
        predicate: ObjectPredicate {
            zones: vec![Zone::Graveyard],
            owner: Some(SeatRelation::Opponent),
            ..Default::default()
        },
        maximum_mana_value: None,
    }, TargetCount::Fixed(3));
    graveyard.same_owner = true;
    card.abilities[1].target_groups = vec![graveyard, TargetGroup::new(
        TargetGroupId(1), TargetRequirement::OwnGraveyard {
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                types_any: vec![CardType::Creature],
                ..Default::default()
            },
            maximum_mana_value: None,
        },
        TargetCount::Fixed(1),
    )];
    assert!(fixture_catalog_v6(vec![card.clone()]).is_ok());
    card.abilities[1].instructions[1] = Operation::Reanimate { target: 2, entry_counter: None };
    assert!(fixture_catalog_v6(vec![card]).is_err());
}

#[test]
fn destruction_and_player_counters_keep_distinct_target_roles() {
    use np_program_mechanics::artifacts::recipient::{DestructionBatch, RegenerationPolicy};
    let permanent = TargetRequirement::Object { predicate: ObjectPredicate {
        zones: vec![Zone::Battlefield],
        types_none: vec![CardType::Land],
        ..Default::default()
    }};
    let mut card = spell_card(vec![permanent.clone(), TargetRequirement::Player], vec![
        Operation::DestructionBatch { batch: DestructionBatch {
            recipients: RecipientRef::AnnouncedTarget { slot: 0 },
            regeneration: RegenerationPolicy::Allowed,
        }},
        Operation::PlaceCountersOnTargetPlayerSet {
            target: 1,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                ..Default::default()
            },
            kind: CounterKind::PlusOnePlusOne,
            count: 1,
        },
    ]);
    assert!(fixture_catalog_v6(vec![card.clone()]).is_ok());
    let mut swapped = card.clone();
    swapped.abilities[0].instructions.swap(0, 1);
    assert!(fixture_catalog_v6(vec![swapped]).is_err());
    card.abilities[0].targets[1] = permanent;
    assert!(fixture_catalog_v6(vec![card]).is_err());
}

#[test]
#[ignore = "requires np-card-program Catalog::validate_operation / Operation::requires_v4/v5/v6"]
fn target_groups_and_v6_operations_validate_strictly() {
    use np_program_mechanics::artifacts::action_targets::{
        TargetCount, TargetDivision, TargetDivisionKind, TargetDivisionTotal, TargetGroup,
        TargetGroupId,
    };
    use np_program_mechanics::artifacts::allocated_damage::AllocatedDamage;
    use np_program_mechanics::artifacts::recipient::{CompanionGain, LifeBatch};
    use np_game_types::object::ExileLinkLifetime;

    let mut tap = permanent_card_with_ability(
        AbilityKind::Triggered { event: TriggerEvent::SelfAttacked },
        vec![],
        vec![Operation::SetAnnouncedTargetsTapped { tapped: true }],
    );
    let mut group = TargetGroup::new(TargetGroupId(0), TargetRequirement::Creature,
        TargetCount::AnyNumber { minimum: 0 });
    group.distinct_controllers = true;
    tap.abilities.last_mut().unwrap().target_groups = vec![group];
    assert!(fixture_catalog_v6(vec![tap.clone()]).is_ok());
    tap.abilities.last_mut().unwrap().target_groups[0].distinct_controllers = false;
    assert!(fixture_catalog_v6(vec![tap]).is_err());

    let mut split_spell = spell_card(
        vec![],
        vec![Operation::AllocatedDamage {
            allocation: AllocatedDamage::Split {
                group: TargetGroupId(0),
                total: 4,
            },
        }],
    );
    split_spell.abilities[0].target_groups = vec![TargetGroup {
        id: TargetGroupId(0),
        requirement: TargetRequirement::AnyTarget,
        count: TargetCount::Range {
            minimum: 1,
            maximum: 2,
        },
        division: None,
        division_spec: Some(TargetDivision {
            kind: TargetDivisionKind::Damage,
            total: TargetDivisionTotal::Fixed(4),
            min_per_target: 1,
        }),
        distinct_controllers: false,
        same_owner: false,
        globally_distinct: false,
        different_from_groups: vec![],
        same_player_group: None,
        shared_permanent_type_group: None,
        activation_opponent_comparison: None,
    }];
    assert!(fixture_catalog_v6(vec![split_spell.clone()]).is_ok());

    let mut mixed_targets = split_spell;
    mixed_targets.abilities[0].targets = vec![TargetRequirement::Player];
    assert!(fixture_catalog_v6(vec![mixed_targets]).is_err());

    let life_opponent = spell_card(
        vec![TargetRequirement::OpponentPlayer],
        vec![Operation::LifeBatch {
            batch: LifeBatch {
                amount: AmountExpr::Fixed(3),
                losers: RecipientRef::AnnouncedTarget { slot: 0 },
                gain: CompanionGain::None,
            },
        }],
    );
    assert!(fixture_catalog_v6(vec![life_opponent]).is_ok());

    let empty_reanimate = spell_card(
        vec![],
        vec![Operation::ReanimateTargets {
            targets: vec![],
            tapped: false,
            entry_counter: None,
        }],
    );
    assert!(fixture_catalog_v6(vec![empty_reanimate]).is_err());

    let spell_self_transform = spell_card(vec![], vec![Operation::Transform { target: None }]);
    assert!(fixture_catalog_v6(vec![spell_self_transform]).is_err());

    let spell_madness = spell_card(
        vec![],
        vec![Operation::MadnessCastChoice {
            mana: ManaCost {
                generic: 0,
                colored: [0; 6],
            },
        }],
    );
    assert!(fixture_catalog_v6(vec![spell_madness]).is_err());

    let tapped_to_hand = spell_card(
        vec![],
        vec![Operation::ReturnLinkedExiled {
            lifetime: ExileLinkLifetime::LinkedSourceEffect,
            destination: np_program_mechanics::artifacts::instruction::LinkedReturnDestination::Hand,
            tapped: true,
            delayed_next_end_step: false,
            entry_counters: Vec::new(),
            transformed: false,
        }],
    );
    assert!(fixture_catalog_v6(vec![tapped_to_hand]).is_err());
}

#[test]
fn tapped_source_modifier_requires_tap_cost_and_one_creature_target() {
    use np_program_mechanics::artifacts::activation::{ActivationAccess, ActivationCost, ActivationSpec};
    use np_program_mechanics::artifacts::activation_requirements::ActivationRequirements;
    use np_program_mechanics::layer_spec::Modifier;

    let effect = Operation::ModifyCreatureWhileSourceTapped {
        target: 0,
        modifier: Modifier { power: 1, ..Default::default() },
    };
    let build = |tap_source, target, effect: Operation| {
        permanent_card_with_ability(
            AbilityKind::Activated { activation: ActivationSpec {
                access: ActivationAccess::BattlefieldController,
                timing: ActivationTiming::Priority,
                cost: ActivationCost {
                    mana: ManaCost { generic: 1, colored: [0; 6] },
                    tap_source,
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
            } },
            vec![target], vec![effect],
        )
    };
    let card = build(true, TargetRequirement::Creature, effect.clone());
    let catalog = fixture_catalog_v6(vec![card.clone()]).unwrap();
    assert!(validate_ability_operations(&catalog, &card.abilities[0]).is_ok());
    assert!(fixture_catalog_v6(vec![build(false, TargetRequirement::Creature, effect.clone())]).is_err());
    assert!(fixture_catalog_v6(vec![build(true, TargetRequirement::Player, effect.clone())]).is_err());
    let spell = spell_card(vec![TargetRequirement::Creature], vec![effect]);
    assert!(fixture_catalog_v6(vec![spell]).is_err());
}

#[test]
fn untap_and_modify_requires_one_creature_group_with_its_exact_range() {
    use np_program_mechanics::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};
    let mut card = spell_card(vec![], vec![
        Operation::UntapAndModifyAnnouncedCreatures { power: 2, toughness: 2 },
    ]);
    card.abilities[0].target_groups = vec![TargetGroup::new(
        TargetGroupId(0), TargetRequirement::Creature, TargetCount::UpTo(2),
    )];
    let catalog = fixture_catalog_v6(vec![card.clone()]).unwrap();
    assert!(validate_ability_operations(&catalog, &card.abilities[0]).is_ok());
    for minimum in [0, 1] {
        card.abilities[0].target_groups[0].count = TargetCount::Range { minimum, maximum: 2 };
        assert!(validate_ability_operations(&catalog, &card.abilities[0]).is_ok());
    }
    card.abilities[0].target_groups[0].count = TargetCount::Range { minimum: 1, maximum: 3 };
    assert!(validate_ability_operations(&catalog, &card.abilities[0]).is_err());
    card.abilities[0].target_groups[0].count = TargetCount::Fixed(2);
    assert!(validate_ability_operations(&catalog, &card.abilities[0]).is_err());
    card.abilities[0].target_groups[0].count = TargetCount::UpTo(2);
    card.abilities[0].target_groups[0].requirement = TargetRequirement::Player;
    assert!(validate_ability_operations(&catalog, &card.abilities[0]).is_err());
}

#[test]
fn tap_and_stun_requires_the_same_up_to_two_permanent_group() {
    use np_program_mechanics::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};
    use np_program_mechanics::artifacts::instruction::MultiTargetCounterAmount;
    let mut card = spell_card(vec![], vec![
        Operation::SetAnnouncedTargetsTapped { tapped: true },
        Operation::AddCountersToTargets {
            targets: vec![0, 1],
            kind: CounterKind::Stun,
            count: MultiTargetCounterAmount::Fixed(1),
            up_to: Some(2),
            support_source_context: None,
            announced_target_count: false,
        },
    ]);
    card.abilities[0].target_groups = vec![TargetGroup::new(
        TargetGroupId(0), TargetRequirement::Creature, TargetCount::UpTo(2),
    )];
    let catalog = fixture_catalog_v6(vec![card.clone()]).unwrap();
    assert!(validate_ability_operations(&catalog, &card.abilities[0]).is_ok());
    card.abilities[0].target_groups[0].count = TargetCount::up_to(2);
    assert!(validate_ability_operations(&catalog, &card.abilities[0]).is_ok());
    let body = card.abilities[0].instructions.clone();
    let mut triggered = permanent_card_with_ability(
        AbilityKind::Triggered { event: TriggerEvent::SelfSpellCast },
        vec![],
        body,
    );
    triggered.abilities[1].target_groups = card.abilities[0].target_groups.clone();
    assert!(fixture_catalog_v6(vec![triggered.clone()]).is_ok());
    triggered.abilities[1].kind = AbilityKind::Triggered { event: TriggerEvent::SelfAttacked };
    assert!(fixture_catalog_v6(vec![triggered]).is_err());

    card.abilities[0].target_groups[0].count = TargetCount::Range { minimum: 1, maximum: 2 };
    assert!(validate_ability_operations(&catalog, &card.abilities[0]).is_ok());
    card.abilities[0].target_groups[0].count = TargetCount::Range { minimum: 1, maximum: 3 };
    assert!(validate_ability_operations(&catalog, &card.abilities[0]).is_err());
    card.abilities[0].target_groups[0].count = TargetCount::UpTo(1);
    assert!(validate_ability_operations(&catalog, &card.abilities[0]).is_err());
    card.abilities[0].target_groups[0].count = TargetCount::UpTo(2);
    card.abilities[0].target_groups[0].requirement = TargetRequirement::Player;
    assert!(validate_ability_operations(&catalog, &card.abilities[0]).is_err());
}

#[test]
fn signed_creature_sweep_requires_its_announced_life_price() {
    use np_program_mechanics::artifacts::cost::{CostSpec,ObjectCost};
    use np_program_mechanics::artifacts::quantity::AmountArithmetic;
    let negative = AmountExpr::Adjusted {
        expr: Box::new(AmountExpr::Captured(BoundAmountRef::AnnouncedX)),
        arithmetic: AmountArithmetic { multiplier:-1,..Default::default() },
    };
    let mut card = spell_card(vec![],vec![Operation::ModifySelectionAsymmetric {
        predicate:ObjectPredicate { zones:vec![Zone::Battlefield], types_all:vec![CardType::Creature],..Default::default() },
        power:negative.clone(),toughness:negative,keywords:vec![],
    }]);
    assert!(fixture_catalog_v6(vec![card.clone()]).is_err());
    card.abilities[0].costs = Some(CostSpec { objects:vec![ObjectCost::AnnouncedXLife],..Default::default() });
    assert!(fixture_catalog_v6(vec![card.clone()]).is_ok());
    let Operation::ModifySelectionAsymmetric { predicate, .. } = &mut card.abilities[0].instructions[0] else {
        panic!("missing signed modifier");
    };
    predicate.controller = ControllerRelation::ContextController;
    assert!(fixture_catalog_v6(vec![card]).is_err());
}

#[test]
fn paid_x_mana_sweep_rejects_an_unfunded_spell() {
    use np_program_mechanics::artifacts::cost::{CostSpec, ObjectCost};
    use np_program_mechanics::artifacts::instruction::SweepManaValue;
    let mut card = spell_card(vec![], vec![Operation::DestroyByManaValue {
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
            ..ObjectPredicate::default()
        },
        bound: SweepManaValue::AtMostPaidX,
    }]);
    assert!(fixture_catalog_v6(vec![card.clone()]).is_err());
    for cost in [
        CostSpec { x_units: 1, ..Default::default() },
        CostSpec { objects: vec![ObjectCost::AnnouncedXLife], ..Default::default() },
    ] {
        card.abilities[0].costs = Some(cost);
        assert!(fixture_catalog_v6(vec![card.clone()]).is_ok());
    }
}

#[test]
fn tap_target_admits_resolving_sources_and_permanent_targets_only() {
    use np_program_mechanics::artifacts::activation::{
        ActivationAccess, ActivationCost, ActivationSpec,
    };
    use np_program_mechanics::artifacts::activation_requirements::ActivationRequirements;

    let tap_op = || vec![Operation::TapTarget { target: 0 }];
    let artifact_target = TargetRequirement::Object {
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_any: vec![CardType::Artifact],
            ..ObjectPredicate::default()
        },
    };
    let own_creature = TargetRequirement::Object {
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::ContextController,
            types_all: vec![CardType::Creature],
            ..ObjectPredicate::default()
        },
    };
    let opponent_creature = TargetRequirement::Object {
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::Opponent,
            types_all: vec![CardType::Creature],
            ..ObjectPredicate::default()
        },
    };

    // Positive: spell targeting any creature or non-creature permanent.
    let spell_creature = spell_card(vec![TargetRequirement::Creature], tap_op());
    assert!(fixture_catalog_v6(vec![spell_creature]).is_ok());

    let spell_artifact = spell_card(vec![artifact_target], tap_op());
    assert!(fixture_catalog_v6(vec![spell_artifact]).is_ok());

    // Positive: triggered ability targeting opponent creature.
    let etb_card = permanent_card_with_ability(
        AbilityKind::Triggered {
            event: TriggerEvent::SelfEnteredBattlefield,
        },
        vec![opponent_creature],
        tap_op(),
    );
    assert!(fixture_catalog_v6(vec![etb_card]).is_ok());

    // Positive: stack-resolving activated ability targeting own creature.
    let stack_activation = ActivationSpec {
        access: ActivationAccess::BattlefieldController,
        timing: ActivationTiming::Priority,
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
            loyalty_delta: None,
            crew_power: None,
            energy_payment: 0,
            selected_cost: None,
            station: None,
        },
        result: ActivationResult::Stack,
        spend_restriction: None,
        requirements: ActivationRequirements::default(),
    };
    {
        use np_program_mechanics::artifacts::instruction::SweepManaValue;
        let mut activation = stack_activation.clone();
        activation.cost.sacrifice_source = true;
        let sweep = |activation: ActivationSpec, bound| {
            permanent_card_with_ability(AbilityKind::Activated { activation }, vec![],
                vec![Operation::DestroyByManaValue {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_none: vec![CardType::Land],
                        ..ObjectPredicate::default()
                    },
                    bound,
                }])
        };
        for bound in [SweepManaValue::ChargeCounters, SweepManaValue::FuseCounters] {
            assert!(fixture_catalog_v6(vec![sweep(activation.clone(), bound)]).is_ok());
            assert!(fixture_catalog_v6(vec![sweep(stack_activation.clone(), bound)]).is_err());
        }
        assert!(fixture_catalog_v6(vec![sweep(activation.clone(), SweepManaValue::CastSpell)]).is_err());
        let mut variable = sweep(activation, SweepManaValue::AtMostPaidX);
        assert!(fixture_catalog_v6(vec![variable.clone()]).is_err());
        variable.abilities.last_mut().unwrap().costs = Some(np_program_mechanics::artifacts::cost::CostSpec {
            x_units: 1, ..Default::default()
        });
        assert!(fixture_catalog_v6(vec![variable]).is_ok());
    }

    let activated_card = permanent_card_with_ability(
        AbilityKind::Activated {
            activation: stack_activation.clone(),
        },
        vec![own_creature],
        tap_op(),
    );
    assert!(fixture_catalog_v6(vec![activated_card]).is_ok());

    // Both exact-X Synod Artificer activations target noncreature artifacts.
    use np_program_mechanics::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};
    use np_program_mechanics::artifacts::cost::CostSpec;
    for tapped in [true, false] {
        let mut card = permanent_card_with_ability(
            AbilityKind::Activated { activation: stack_activation.clone() },
            vec![],
            vec![Operation::SetAnnouncedTargetsTapped { tapped }],
        );
        let activated = card.abilities.last_mut().unwrap();
        activated.costs = Some(CostSpec { x_units: 1, ..CostSpec::default() });
        activated.target_groups.push(TargetGroup::new(
            TargetGroupId(0),
            TargetRequirement::Object { predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_any: vec![CardType::Artifact],
                types_none: vec![CardType::Creature],
                ..ObjectPredicate::default()
            }},
            TargetCount::AnnouncedX { minimum: 0, coefficient: 1, up_to: false },
        ));
        let catalog = fixture_catalog_v6(vec![card.clone()]).unwrap();
        validate_ability_operations(&catalog, card.abilities.last().unwrap()).unwrap();
        let mut missing_cost = card.clone();
        missing_cost.abilities.last_mut().unwrap().costs = None;
        assert!(fixture_catalog_v6(vec![missing_cost]).is_err());
        let mut wrong_count = card.clone();
        wrong_count.abilities.last_mut().unwrap().target_groups[0].count = TargetCount::UpTo(2);
        assert!(fixture_catalog_v6(vec![wrong_count]).is_err());
        card.abilities.last_mut().unwrap().target_groups[0].requirement = TargetRequirement::Player;
        assert!(fixture_catalog_v6(vec![card]).is_err());
    }



    for sacrifice in [true, false] {
        let mut activation = stack_activation.clone();
        activation.cost.sacrifice_source = sacrifice;
        activation.cost.exile_source = !sacrifice;
        let shuffle = permanent_card_with_ability(
            AbilityKind::Activated { activation },
            vec![TargetRequirement::Creature],
            vec![Operation::ShuffleTargetIntoOwnerLibrary { target: 0 }],
        );
        assert!(fixture_catalog_v6(vec![shuffle]).is_ok());
    }

    // Rejected: non-permanent / non-battlefield targets.
    let tap_player = spell_card(vec![TargetRequirement::Player], tap_op());
    assert!(fixture_catalog_v6(vec![tap_player]).is_err());

    let tap_perm_or_player =
        spell_card(vec![TargetRequirement::PermanentOrPlayer], tap_op());
    assert!(fixture_catalog_v6(vec![tap_perm_or_player]).is_err());

    let graveyard_target = TargetRequirement::Object {
        predicate: ObjectPredicate {
            zones: vec![Zone::Graveyard],
            types_all: vec![CardType::Creature],
            ..ObjectPredicate::default()
        },
    };
    let tap_graveyard = spell_card(vec![graveyard_target], tap_op());
    assert!(fixture_catalog_v6(vec![tap_graveyard]).is_err());

    // Rejected: non-resolving ability kind (GrantedEquip).
    let mut non_resolving = spell_card(vec![TargetRequirement::Creature], tap_op());
    non_resolving.abilities[0].kind = AbilityKind::GrantedEquip {
        activation: ActivationSpec {
            timing: ActivationTiming::Sorcery,
            ..stack_activation
        },
    };
    assert!(fixture_catalog_v6(vec![non_resolving]).is_err());
}

#[test]
fn v6_widened_targets_and_sources_preserve_v5_strictness() {
    use np_program_mechanics::artifacts::activation::{
        ActivationAccess, ActivationCost, ActivationSpec,
    };
    use np_program_mechanics::artifacts::activation_requirements::ActivationRequirements;
    use np_program_mechanics::artifacts::instruction::EntryCounterOperand;
    use np_program_mechanics::artifacts::private_selection::{
        ApnapAction, ApnapSelection, ApnapZone, HandSelection,
    };
    use np_program_mechanics::artifacts::CounterKind;
    use np_program_mechanics::combat_spec::DeclarationRestriction;
    use np_program_mechanics::layer_spec::Modifier;

    let artifact = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        types_any: vec![CardType::Artifact],
        ..ObjectPredicate::default()
    };
    let forest = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        subtypes_any: vec!["forest".into()],
        ..ObjectPredicate::default()
    };
    let subtype_only = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        subtypes_any: vec!["golem".into()],
        ..ObjectPredicate::default()
    };
    let creature_or_pw = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        types_any: vec![CardType::Creature, CardType::Planeswalker],
        ..ObjectPredicate::default()
    };
    let graveyard_creature_or_artifact = TargetRequirement::OwnGraveyard {
        predicate: ObjectPredicate {
            zones: vec![Zone::Graveyard],
            types_any: vec![CardType::Creature, CardType::Artifact],
            ..ObjectPredicate::default()
        },
        maximum_mana_value: Some(3),
    };
    let graveyard_instant = TargetRequirement::OwnGraveyard {
        predicate: ObjectPredicate {
            zones: vec![Zone::Graveyard],
            types_any: vec![CardType::Instant],
            ..ObjectPredicate::default()
        },
        maximum_mana_value: None,
    };
    let graveyard_creature = TargetRequirement::OwnGraveyard {
        predicate: ObjectPredicate {
            zones: vec![Zone::Graveyard],
            types_any: vec![CardType::Creature],
            ..ObjectPredicate::default()
        },
        maximum_mana_value: None,
    };
    let bf_alts = TargetRequirement::ObjectAlternatives {
        predicates: vec![artifact.clone(), forest.clone()],
    };
    let mixed_alts = TargetRequirement::ObjectAlternatives {
        predicates: vec![
            artifact.clone(),
            ObjectPredicate {
                zones: vec![Zone::Graveyard],
                types_any: vec![CardType::Artifact],
                ..ObjectPredicate::default()
            },
        ],
    };

    // 1. UntapTarget: v6 accepts any permanent; v5 stays forest-only.
    let untap = Operation::UntapTarget { target: 0 };
    let artifact_req = TargetRequirement::Object {
        predicate: artifact.clone(),
    };
    let forest_req = TargetRequirement::Object { predicate: forest };
    assert!(operation_target_is_supported(&untap, &artifact_req, 6, true));
    assert!(!operation_target_is_supported(&untap, &artifact_req, 5, true));
    assert!(operation_target_is_supported(&untap, &forest_req, 5, true));

    // 2. AddCounters +1/+1 count 1: v6 accepts non-creature permanent; v5 rejects.
    let plus_one = Operation::AddCounters {
        target: 0,
        kind: CounterKind::PlusOnePlusOne,
        count: 1,
    };
    assert!(operation_target_is_supported(&plus_one, &artifact_req, 6, true));
    assert!(!operation_target_is_supported(&plus_one, &artifact_req, 5, true));
    assert!(operation_target_is_supported(
        &plus_one,
        &TargetRequirement::MentorAttackingCreature,
        6,
        true
    ));

    // 3. Reanimate: sorted [Creature, Artifact] for entry_counter; v6 permanent types.
    let reanimate_with_counter = Operation::Reanimate {
        target: 0,
        entry_counter: Some(EntryCounterOperand {
            kind: CounterKind::PlusOnePlusOne,
            count: 1,
            required_type: CardType::Creature,
        }),
    };
    assert!(operation_target_is_supported(
        &reanimate_with_counter,
        &graveyard_creature_or_artifact,
        6,
        true
    ));
    let reanimate_plain = Operation::Reanimate {
        target: 0,
        entry_counter: None,
    };
    assert!(operation_target_is_supported(
        &reanimate_plain,
        &graveyard_creature,
        6,
        true
    ));
    assert!(!operation_target_is_supported(
        &reanimate_plain,
        &graveyard_creature,
        5,
        true
    ));
    assert!(!operation_target_is_supported(
        &reanimate_plain,
        &graveyard_instant,
        6,
        true
    ));

    // 4. Exile: v6 permanent accepts CreatureOrPlaneswalker / Battle / battlefield ObjectAlternatives.
    let exile = Operation::Exile { target: 0 };
    assert!(operation_target_is_supported(
        &exile,
        &TargetRequirement::CreatureOrPlaneswalker,
        6,
        true
    ));
    assert!(!operation_target_is_supported(
        &exile,
        &TargetRequirement::CreatureOrPlaneswalker,
        5,
        true
    ));
    assert!(operation_target_is_supported(&exile, &bf_alts, 6, true));
    assert!(!operation_target_is_supported(&exile, &mixed_alts, 6, true));

    // 5. Damage: v6 accepts battlefield Object with types_any in {Creature, Planeswalker, Battle}.
    let damage = Operation::Damage {
        target: 0,
        amount: 3,
    };
    let dmg_req = TargetRequirement::Object {
        predicate: creature_or_pw,
    };
    assert!(operation_target_is_supported(&damage, &dmg_req, 6, true));
    assert!(!operation_target_is_supported(&damage, &dmg_req, 5, true));
    assert!(!operation_target_is_supported(&damage, &artifact_req, 6, true));

    // 6. ChooseCardsApnap: v6 accepts Player / OpponentPlayer; v5 rejects.
    let apnap = Operation::ChooseCardsApnap {
        selection: ApnapSelection {
            players: RecipientRef::AnnouncedTarget { slot: 0 },
            zone: ApnapZone::Hand,
            predicate: ObjectPredicate {
                zones: vec![Zone::Hand],
                ..ObjectPredicate::default()
            },
            count: 1,
            count_expr: None,
            alternative_discard: None,
            minimum: None,
            hidden: false,
            action: ApnapAction::Discard,
        },
    };
    assert!(operation_target_is_supported(
        &apnap,
        &TargetRequirement::OpponentPlayer,
        6,
        true
    ));
    assert!(!operation_target_is_supported(
        &apnap,
        &TargetRequirement::OpponentPlayer,
        5,
        true
    ));
    let apnap_target_controller = Operation::ChooseCardsApnap {
        selection: ApnapSelection {
            players: RecipientRef::TargetController { slot: 0 },
            zone: ApnapZone::Hand,
            predicate: ObjectPredicate {
                zones: vec![Zone::Hand],
                ..ObjectPredicate::default()
            },
            count: 1,
            count_expr: None,
            alternative_discard: None,
            minimum: None,
            hidden: false,
            action: ApnapAction::Discard,
        },
    };
    let apnap_target_owner = Operation::ChooseCardsApnap {
        selection: ApnapSelection {
            players: RecipientRef::TargetOwner { slot: 0 },
            zone: ApnapZone::Hand,
            predicate: ObjectPredicate {
                zones: vec![Zone::Hand],
                ..ObjectPredicate::default()
            },
            count: 1,
            count_expr: None,
            alternative_discard: None,
            minimum: None,
            hidden: false,
            action: ApnapAction::Discard,
        },
    };
    assert!(operation_target_is_supported(
        &apnap_target_controller,
        &TargetRequirement::Creature,
        6,
        true
    ));
    assert!(!operation_target_is_supported(
        &apnap_target_controller,
        &TargetRequirement::Creature,
        5,
        true
    ));
    assert!(!operation_target_is_supported(
        &apnap_target_controller,
        &TargetRequirement::OpponentPlayer,
        6,
        true
    ));
    assert!(operation_target_is_supported(
        &apnap_target_owner,
        &artifact_req,
        6,
        true
    ));
    assert!(!operation_target_is_supported(
        &apnap_target_owner,
        &artifact_req,
        5,
        true
    ));

    // 7. ModifyTarget: keyword-only ObjectAlternatives + v6 subtype-only +P/+T.
    let kw_mod = Operation::ModifyTarget {
        target: 0,
        modifier: Modifier {
            granted_abilities: Vec::new(),
            power: 0,
            toughness: 0,
            keywords: vec![Keyword::Flying],
            remove_keywords: Vec::new(),
            protection: Vec::new(),
        },
        condition: None,
    };
    assert!(operation_target_is_supported(&kw_mod, &bf_alts, 6, true));
    assert!(!operation_target_is_supported(&kw_mod, &bf_alts, 5, true));

    let pt_mod = Operation::ModifyTarget {
        target: 0,
        modifier: Modifier {
            granted_abilities: Vec::new(),
            power: 1,
            toughness: 1,
            keywords: vec![],
            remove_keywords: Vec::new(),
            protection: Vec::new(),
        },
        condition: None,
    };
    let subtype_req = TargetRequirement::Object {
        predicate: subtype_only,
    };
    assert!(operation_target_is_supported(&pt_mod, &subtype_req, 6, true));
    assert!(!operation_target_is_supported(&pt_mod, &subtype_req, 5, true));

    // 8. V6 source kind widenings.
    let stack_activation = ActivationSpec {
        access: ActivationAccess::BattlefieldController,
        timing: ActivationTiming::Priority,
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
            loyalty_delta: None,
            crew_power: None,
            energy_payment: 0,
            selected_cost: None,
            station: None,
        },
        result: ActivationResult::Stack,
        spend_restriction: None,
        requirements: ActivationRequirements::default(),
    };

    let untap_src = permanent_card_with_ability(
        AbilityKind::Activated {
            activation: stack_activation.clone(),
        },
        vec![],
        vec![Operation::UntapSource],
    );
    assert!(fixture_catalog_v6(vec![untap_src]).is_ok());

    let select_hand = permanent_card_with_ability(
        AbilityKind::Activated {
            activation: stack_activation,
        },
        vec![],
        vec![Operation::SelectFromHand {
            instruction: HandSelection::PutLand,
        }],
    );
    assert!(fixture_catalog_v6(vec![select_hand]).is_ok());

    let cant_block = spell_card(
        vec![TargetRequirement::Creature],
        vec![Operation::GrantDeclarationRestriction {
            target: 0,
            restriction: DeclarationRestriction::CantBlock,
        }],
    );
    assert!(fixture_catalog_v6(vec![cant_block]).is_ok());

    let cant_block_multi = spell_card(
        vec![TargetRequirement::Creature, TargetRequirement::Creature],
        vec![Operation::Sequence {
            body: vec![
                Operation::GrantDeclarationRestriction {
                    target: 0,
                    restriction: DeclarationRestriction::CantBlock,
                },
                Operation::GrantDeclarationRestriction {
                    target: 1,
                    restriction: DeclarationRestriction::CantBlock,
                },
            ],
        }],
    );
    assert!(fixture_catalog_v6(vec![cant_block_multi]).is_ok());

    let cant_block_oob = spell_card(
        vec![TargetRequirement::Creature, TargetRequirement::Creature],
        vec![Operation::Sequence {
            body: vec![
                Operation::GrantDeclarationRestriction {
                    target: 0,
                    restriction: DeclarationRestriction::CantBlock,
                },
                Operation::GrantDeclarationRestriction {
                    target: 2,
                    restriction: DeclarationRestriction::CantBlock,
                },
            ],
        }],
    );
    assert!(fixture_catalog_v6(vec![cant_block_oob]).is_err());
}

#[test]
fn wave4_regenerate_library_public_condition_reanimate_graveyard_exile_and_counter() {
    use np_program_mechanics::artifacts::activation::{
        ActivationAccess, ActivationCost, ActivationSpec,
    };
    use np_program_mechanics::artifacts::activation_requirements::ActivationRequirements;
    use np_program_mechanics::artifacts::instruction_path::EffectCondition;
    use np_program_mechanics::artifacts::library::{ImpulseDuration, MillPlayer};
    use np_program_mechanics::artifacts::private_selection::{
        HandSelection, LibraryCardFilter, LibrarySearchDestination, LibrarySelection,
    };
    use np_program_mechanics::artifacts::quantity::{ConditionSubject, PublicCondition};
    use np_program_mechanics::event_spec::{Cardinality, SourceRoster, Subscription, Timing, ZoneTiming};

    let stack_activation = |tap_source, sacrifice_source, mana_generic, life_payment| {
        ActivationSpec {
            access: ActivationAccess::BattlefieldController,
            timing: ActivationTiming::Priority,
            cost: ActivationCost {
                mana: ManaCost {
                    generic: mana_generic,
                    colored: [0; 6],
                },
                tap_source,
                untap_source: false,
                sacrifice_source,
                exile_source: false,
                discard_source: false,
                life_payment,
                loyalty_delta: None,
                crew_power: None,
                energy_payment: 0,
                selected_cost: None,
                station: None,
            },
            result: ActivationResult::Stack,
            spend_restriction: None,
            requirements: ActivationRequirements::default(),
        }
    };

    // 1. RegenerateSource without mana (life payment) & Regenerate with mana+tap / mana+sac-self.
    let regen_self_life = permanent_card_with_ability(
        AbilityKind::Activated {
            activation: stack_activation(false, false, 0, 2),
        },
        vec![],
        vec![Operation::RegenerateSource],
    );
    assert!(fixture_catalog_v6(vec![regen_self_life]).is_ok());

    let regen_target_tap = permanent_card_with_ability(
        AbilityKind::Activated {
            activation: stack_activation(true, false, 1, 0),
        },
        vec![TargetRequirement::Creature],
        vec![Operation::Regenerate { target: 0 }],
    );
    assert!(fixture_catalog_v6(vec![regen_target_tap]).is_ok());

    let regen_target_sac = permanent_card_with_ability(
        AbilityKind::Activated {
            activation: stack_activation(false, true, 3, 0),
        },
        vec![TargetRequirement::Creature],
        vec![Operation::Regenerate { target: 0 }],
    );
    assert!(fixture_catalog_v6(vec![regen_target_sac]).is_ok());

    // 2. V6 SearchLibrary, Mill with MillPlayer, non-spell ExileTopAndPermit.
    let search_lib = permanent_card_with_ability(
        AbilityKind::Triggered {
            event: TriggerEvent::SelfEnteredBattlefield,
        },
        vec![],
        vec![Operation::Library {
            instruction: LibraryInstruction::Selection {
                selection: LibrarySelection::SearchLibrary {
                    filter: LibraryCardFilter {
                        types_all: vec![CardType::Creature],
                        ..LibraryCardFilter::default()
                    },
                    max_count: 1,
                    destination: LibrarySearchDestination::Hand,
                    reveal: true,
                    max_count_expr: None,
                    ordered: false,
                    exile_free_cast_this_turn: false,
                },
            },
        }],
    );
    assert!(fixture_catalog_v6(vec![search_lib]).is_ok());

    let transmute_spec = ActivationSpec {
        access: ActivationAccess::HandOwner,
        timing: ActivationTiming::Sorcery,
        cost: ActivationCost {
            mana: ManaCost {
                generic: 1,
                colored: [0, 2, 0, 0, 0, 0],
            },
            tap_source: false,
            untap_source: false,
            sacrifice_source: false,
            exile_source: false,
            discard_source: true,
            life_payment: 0,
            loyalty_delta: None,
            crew_power: None,
            energy_payment: 0,
            selected_cost: None,
            station: None,
        },
        result: ActivationResult::Stack,
        spend_restriction: None,
        requirements: ActivationRequirements::default(),
    };
    let hand_damage = |discard_source| {
        let mut spec = transmute_spec.clone();
        spec.timing = ActivationTiming::Priority;
        spec.cost.discard_source = discard_source;
        permanent_card_with_ability(
            AbilityKind::Activated { activation: spec },
            vec![TargetRequirement::Creature],
            vec![Operation::Damage { target: 0, amount: 3 }],
        )
    };
    assert!(fixture_catalog_v6(vec![hand_damage(true)]).is_ok());
    assert!(fixture_catalog_v6(vec![hand_damage(false)]).is_err());
    let hand_damage_with_gain = |discard_source| {
        let mut card = hand_damage(discard_source);
        card.abilities[1].instructions.push(Operation::GainLife { amount: 2 });
        card
    };
    fixture_catalog_v6(vec![hand_damage_with_gain(true)]).unwrap();
    assert!(fixture_catalog_v6(vec![hand_damage_with_gain(false)]).is_err());

    let mut wrong_target = hand_damage_with_gain(true);
    wrong_target.abilities[1].targets[0] = TargetRequirement::AnyTarget;
    assert!(fixture_catalog_v6(vec![wrong_target]).is_err());

    let mut reversed = hand_damage_with_gain(true);
    reversed.abilities[1].instructions.swap(0, 1);
    assert!(fixture_catalog_v6(vec![reversed]).is_err());
    let transmute_search = Operation::Library {
        instruction: LibraryInstruction::Selection {
            selection: LibrarySelection::SearchLibrary {
                filter: LibraryCardFilter {
                    mana_value_equal_discarded_source: true,
                    ..LibraryCardFilter::default()
                },
                max_count: 1,
                destination: LibrarySearchDestination::Hand,
                reveal: true,
                max_count_expr: None,
                ordered: false,
                exile_free_cast_this_turn: false,
            },
        },
    };
    let transmute_ok = permanent_card_with_ability(
        AbilityKind::Activated {
            activation: transmute_spec,
        },
        vec![],
        vec![transmute_search.clone()],
    );
    assert!(fixture_catalog_v6(vec![transmute_ok]).is_ok());
    let transmute_bad_spell = spell_card(vec![], vec![transmute_search]);
    assert!(fixture_catalog_v6(vec![transmute_bad_spell]).is_err());

    let mill_target = spell_card(
        vec![TargetRequirement::Player],
        vec![Operation::Library {
            instruction: LibraryInstruction::Mill {
                count: 3,
                player: MillPlayer::Target { slot: 0 },
            },
        }],
    );
    assert!(fixture_catalog_v6(vec![mill_target]).is_ok());

    let mill_bad_target = spell_card(
        vec![TargetRequirement::Creature],
        vec![Operation::Library {
            instruction: LibraryInstruction::Mill {
                count: 3,
                player: MillPlayer::Target { slot: 0 },
            },
        }],
    );
    assert!(fixture_catalog_v6(vec![mill_bad_target]).is_err());

    let mill_opponents = permanent_card_with_ability(
        AbilityKind::Activated {
            activation: stack_activation(false, false, 1, 0),
        },
        vec![],
        vec![Operation::Library {
            instruction: LibraryInstruction::Mill {
                count: 2,
                player: MillPlayer::Opponents,
            },
        }],
    );
    assert!(fixture_catalog_v6(vec![mill_opponents]).is_ok());

    let mill_followup_ok = spell_card(
        vec![],
        vec![Operation::Library {
            instruction: LibraryInstruction::MillAndFollowup {
                count: 3,
                player: MillPlayer::Controller,
                followup: np_program_mechanics::artifacts::library::MillFollowup::FilteredMilledToHand {
                    minimum: 0,
                    maximum: 1,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Graveyard],
                        types_any: vec![CardType::Creature],
                        ..ObjectPredicate::default()
                    },
                },
            },
        }],
    );
    assert!(fixture_catalog_v6(vec![mill_followup_ok]).is_ok());

    let mill_followup_target_ok = spell_card(
        vec![TargetRequirement::Player],
        vec![Operation::Library {
            instruction: LibraryInstruction::MillAndFollowup {
                count: 3,
                player: MillPlayer::Target { slot: 0 },
                followup: np_program_mechanics::artifacts::library::MillFollowup::FilteredMilledToHand {
                    minimum: 0,
                    maximum: 1,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Graveyard],
                        ..ObjectPredicate::default()
                    },
                },
            },
        }],
    );
    assert!(fixture_catalog_v6(vec![mill_followup_target_ok]).is_ok());

    let mill_followup_bad_target = spell_card(
        vec![TargetRequirement::Creature],
        vec![Operation::Library {
            instruction: LibraryInstruction::MillAndFollowup {
                count: 3,
                player: MillPlayer::Target { slot: 0 },
                followup: np_program_mechanics::artifacts::library::MillFollowup::FilteredMilledToHand {
                    minimum: 0,
                    maximum: 1,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Graveyard],
                        ..ObjectPredicate::default()
                    },
                },
            },
        }],
    );
    assert!(fixture_catalog_v6(vec![mill_followup_bad_target]).is_err());

    let impulse_etb = permanent_card_with_ability(
        AbilityKind::Triggered {
            event: TriggerEvent::SelfEnteredBattlefield,
        },
        vec![],
        vec![Operation::Library {
            instruction: LibraryInstruction::ExileTopAndPermit {
                count: 1,
                graveyard_free: false,
                duration: ImpulseDuration::ThisTurn,
            },
        }],
    );
    assert!(fixture_catalog_v6(vec![impulse_etb]).is_ok());

    // 3. PublicCondition with target usage (Galvanic Blast) and activation (Zimone and Dina).
    let artifact_count_ge_3 = PublicCondition::QuantityAtLeast {
        subject: ConditionSubject::Source,
        quantity: QueryQuantity {
            domain: QueryDomain::Battlefield,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                types_all: vec![CardType::Artifact],
                ..ObjectPredicate::default()
            },
            reduction: QueryReduction::Count,
        },
        minimum: 3,
    };
    let galvanic_blast = spell_card(
        vec![TargetRequirement::AnyTarget],
        vec![Operation::Conditional {
            condition: EffectCondition::PublicCondition(artifact_count_ge_3.clone()),
            then_body: vec![Operation::Damage {
                target: 0,
                amount: 4,
            }],
            else_body: vec![Operation::Damage {
                target: 0,
                amount: 2,
            }],
        }],
    );
    assert!(fixture_catalog_v6(vec![galvanic_blast]).is_ok());

    let unused_target_cond = spell_card(
        vec![TargetRequirement::AnyTarget],
        vec![Operation::Conditional {
            condition: EffectCondition::PublicCondition(artifact_count_ge_3.clone()),
            then_body: vec![Operation::Draw { amount: 1 }],
            else_body: vec![],
        }],
    );
    assert!(fixture_catalog_v6(vec![unused_target_cond]).is_err());

    let nested_cond = spell_card(
        vec![],
        vec![Operation::Conditional {
            condition: EffectCondition::PublicCondition(artifact_count_ge_3.clone()),
            then_body: vec![Operation::Conditional {
                condition: EffectCondition::PublicCondition(artifact_count_ge_3.clone()),
                then_body: vec![Operation::Draw { amount: 1 }],
                else_body: vec![],
            }],
            else_body: vec![],
        }],
    );
    assert!(fixture_catalog_v6(vec![nested_cond]).is_err());

    let zimone_cond = permanent_card_with_ability(
        AbilityKind::Activated {
            activation: stack_activation(true, false, 0, 0),
        },
        vec![],
        vec![Operation::Conditional {
            condition: EffectCondition::PublicCondition(artifact_count_ge_3),
            then_body: vec![
                Operation::Draw { amount: 1 },
                Operation::SelectFromHand {
                    instruction: HandSelection::PutLandTapped,
                },
            ],
            else_body: vec![],
        }],
    );
    assert!(fixture_catalog_v6(vec![zimone_cond]).is_ok());

    // 4. V6 Reanimate on resolving triggered/activated with AnyGraveyard / Object graveyard target.
    let any_gy_creature = TargetRequirement::AnyGraveyard {
        predicate: ObjectPredicate {
            zones: vec![Zone::Graveyard],
            types_any: vec![CardType::Creature],
            ..ObjectPredicate::default()
        },
        maximum_mana_value: None,
    };
    let reanimate_etb = permanent_card_with_ability(
        AbilityKind::Triggered {
            event: TriggerEvent::SelfEnteredBattlefield,
        },
        vec![any_gy_creature.clone()],
        vec![Operation::Reanimate {
            target: 0,
            entry_counter: None,
        }],
    );
    assert!(fixture_catalog_v6(vec![reanimate_etb]).is_ok());

    let reanimate_act = permanent_card_with_ability(
        AbilityKind::Activated {
            activation: stack_activation(false, false, 2, 0),
        },
        vec![TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                types_any: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
        }],
        vec![Operation::Reanimate {
            target: 0,
            entry_counter: None,
        }],
    );
    assert!(fixture_catalog_v6(vec![reanimate_act]).is_ok());

    // 5. V6 graveyard exile allowed on Activated + SelfTapped / SelfDied / SelfAttacked / SelfLeftBattlefield.
    let gy_object = TargetRequirement::Object {
        predicate: ObjectPredicate {
            zones: vec![Zone::Graveyard],
            ..ObjectPredicate::default()
        },
    };
    let gy_exile_act = permanent_card_with_ability(
        AbilityKind::Activated {
            activation: stack_activation(false, false, 1, 0),
        },
        vec![gy_object.clone()],
        vec![Operation::Exile { target: 0 }],
    );
    assert!(fixture_catalog_v6(vec![gy_exile_act]).is_ok());

    for event in [
        TriggerEvent::SelfAttacked,
        TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Tap {
                subject: events::SubjectRelation::Source,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    ..ObjectPredicate::default()
                },
                becomes_tapped: true,
                mana_scope: events::TapManaScope::AnyTap,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        }),
        TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Zone {
                transition: ZoneTiming::Dies,
                subject: events::SubjectRelation::Source,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    ..ObjectPredicate::default()
                },
                token: None,
                mana_value_at_most: None,
                equipped: None,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        }),
        TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Zone {
                transition: ZoneTiming::Leave,
                subject: events::SubjectRelation::Source,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    ..ObjectPredicate::default()
                },
                token: None,
                mana_value_at_most: None,
                equipped: None,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        }),
    ] {
        let card = permanent_card_with_ability(
            AbilityKind::Triggered { event },
            vec![gy_object.clone()],
            vec![Operation::Exile { target: 0 }],
        );
        assert!(fixture_catalog_v6(vec![card]).is_ok());
    }

    // 6. V6 CounterStackTarget on ETB trigger & battlefield activation (including exclude_self: false).
    let stack_target = TargetRequirement::StackSpell {
        exclude_self: false,
        predicate: None,
    };
    let mystic_snake = permanent_card_with_ability(
        AbilityKind::Triggered {
            event: TriggerEvent::SelfEnteredBattlefield,
        },
        vec![stack_target.clone()],
        vec![Operation::CounterStackTarget {
            target: 0,
            destination:
                np_program_mechanics::artifacts::instruction::CounterTargetDestination::Graveyard,
        }],
    );
    assert!(fixture_catalog_v6(vec![mystic_snake]).is_ok());

    let stronghold_machinist = permanent_card_with_ability(
        AbilityKind::Activated {
            activation: stack_activation(true, false, 2, 0),
        },
        vec![stack_target.clone()],
        vec![Operation::CounterStackTarget {
            target: 0,
            destination:
                np_program_mechanics::artifacts::instruction::CounterTargetDestination::Graveyard,
        }],
    );
    assert!(fixture_catalog_v6(vec![stronghold_machinist]).is_ok());

    let spell_exclude_self_false = spell_card(
        vec![stack_target],
        vec![Operation::CounterStackTarget {
            target: 0,
            destination:
                np_program_mechanics::artifacts::instruction::CounterTargetDestination::Graveyard,
        }],
    );
    assert!(fixture_catalog_v6(vec![spell_exclude_self_false]).is_err());
}

#[test]
#[ignore = "requires np-card-program Catalog::validate_operation / Operation::requires_v4/v5/v6"]
fn wave4_wave5_operations_admit_in_v6_and_reject_bad_targets() {
    use np_program_mechanics::artifacts::instruction::{
        DamagePreventionKind, DamagePreventionMode, DamagePreventionSubject,
        DelayedScheduleTiming, LinkedExileSubject, OptionalPaymentCost,
    };
    use np_program_mechanics::artifacts::CounterKind;
    use np_program_mechanics::layer_spec::Duration;
    use np_game_types::counter::PlayerCounterName;
    use np_game_types::object::{ExileLinkLifetime, LibraryPosition};

    let artifact = TargetRequirement::Object {
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_any: vec![CardType::Artifact],
            ..ObjectPredicate::default()
        },
    };
    let stack_spell = TargetRequirement::StackSpell {
        exclude_self: true,
        predicate: None,
    };
    let gy_object = TargetRequirement::Object {
        predicate: ObjectPredicate {
            zones: vec![Zone::Graveyard],
            ..ObjectPredicate::default()
        },
    };

    // Untargeted V6 ops admit cleanly on a spell frame.
    let untargeted_ops = vec![
        Operation::AddMana {
            color: ManaColor::Green,
            amount: AmountExpr::Fixed(1),
            retain_until: np_program_mechanics::artifacts::ManaRetention::EndOfStep,
            spend_restriction: None,
            recipient: None,
        },
        Operation::ChooseMana {
            amount: 1,
            combination: false,
            colors: [true, true, false, false, false],
        },
        Operation::SearchNamedLibraryOrGraveyard {
            name: "Forest".into(),
            optional: true,
        },
        Operation::MoveSourceToOwnerZone {
            destination: Zone::Hand,
            position: None,
        },
        Operation::Exploit,
        Operation::TemptWithTheRing,
        Operation::Proliferate,
        Operation::CumulativeUpkeep {
            cost_per_counter: ManaCost {
                generic: 1,
                colored: [0; 6],
            },
        },
        Operation::ScheduleDelayedTrigger {
            timing: DelayedScheduleTiming::NextEndStep,
            ability_id: format!("{SPELL_ID}:ab1"),
            bind_source: true,
            object_binding: None,
        },
        Operation::PlaceCountersOnSet {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
            kind: CounterKind::PlusOnePlusOne,
            count: 1,
        },
        Operation::SetPublicTapState {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
            tapped: true,
            exclude_source: false,
            target_player: None,
        },
        Operation::DiscardHands {
            players: RecipientRef::AllPlayers,
            random_count: None,
        },
    ];
    let err = fixture_catalog_v6(vec![spell_card(vec![], vec![Operation::VentureIntoDungeon])]).unwrap_err();
    assert!(err.to_string().contains("dungeon progression requires complete admission"));
    for op in [Operation::VentureIntoUndercity, Operation::DungeonThroneOfTheDeadThree] {
        assert!(fixture_catalog_v6(vec![spell_card(vec![], vec![op])]).is_err());
    }
    for op in untargeted_ops {
        let mut card = spell_card(vec![], vec![op.clone()]);
        if matches!(op, Operation::ScheduleDelayedTrigger { .. }) {
            card.abilities.push(AbilityDefinition {
                id: format!("{SPELL_ID}:ab1"),
                kind: AbilityKind::Triggered {
                    event: TriggerEvent::DelayedBoundary,
                },
                targets: vec![],
                instructions: vec![Operation::Draw { amount: 1 }],
                costs: None,
                modes: vec![],
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: vec![],
            });
        }
        assert!(fixture_catalog_v6(vec![card]).is_ok(), "expected ok for {op:?}");
    }

    // Targeted V6 ops accept their declared target roles (not just creature).
    let targeted_ok = vec![
        (
            TargetRequirement::Player,
            Operation::SearchTargetNamedLibrary {
                slot: 0,
                name: "Forest".into(),
                optional: true,
            },
        ),
        (
            TargetRequirement::OpponentPlayer,
            Operation::SetPublicTapState {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    ..ObjectPredicate::default()
                },
                tapped: true,
                exclude_source: false,
                target_player: Some(0),
            },
        ),
        (
            TargetRequirement::Player,
            Operation::CreateDamagePreventionShield {
                subject: DamagePreventionSubject::Target { slot: 0 },
                mode: DamagePreventionMode::All,
                damage_kind: DamagePreventionKind::Combat,
                application_group: None,
                scope: None,
                aftermath: None,
            },
        ),
        (
            TargetRequirement::OpponentPlayer,
            Operation::OfferOptionalPayment {
                payer: RecipientRef::AnnouncedTarget { slot: 0 },
                cost: OptionalPaymentCost::PayLife { amount: 2 },
                then_body: vec![Operation::Draw { amount: 1 }],
                else_body: vec![],
                mandatory: false,
            },
        ),
        (
            TargetRequirement::OpponentPlayer,
            Operation::DiscardHands {
                players: RecipientRef::AnnouncedTarget { slot: 0 },
                random_count: Some(1),
            },
        ),
        (
            TargetRequirement::OpponentPlayer,
            Operation::PlacePlayerCounters {
                recipient: RecipientRef::AnnouncedTarget { slot: 0 },
                counter: PlayerCounterName::poison(),
                amount: 1,
            },
        ),
        (
            artifact.clone(),
            Operation::GainControl {
                target: 0,
                duration: Duration::UntilEndOfTurn,
                source_bound: false,
            },
        ),
        (
            gy_object,
            Operation::MoveToOwnerLibrary {
                target: 0,
                position: LibraryPosition::Top,
            },
        ),
        (
            artifact.clone(),
            Operation::LinkedExileSetup {
                lifetime: ExileLinkLifetime::LinkedSourceEffect,
                subject: LinkedExileSubject::Targets { slots: vec![0] },
            },
        ),
        (
            stack_spell,
            Operation::CounterStackFollowup {
                guard: None,
                follow_if_uncounterable: false,
                target: 0,
                body: vec![Operation::Draw { amount: 1 }],
                destination:
                    np_program_mechanics::artifacts::instruction::CounterTargetDestination::Graveyard,
            },
        ),
        (
            TargetRequirement::Player,
            Operation::ChooseOption {
                player: RecipientRef::AnnouncedTarget { slot: 0 },
                options: vec![vec![Operation::Draw { amount: 1 }]],
                target: None,
            },
        ),
    ];
    for (req, op) in targeted_ok {
        let card = spell_card(vec![req], vec![op.clone()]);
        assert!(fixture_catalog_v6(vec![card]).is_ok(), "expected ok for {op:?}");
    }

    // Validation catches invalid operands and wrong target categories.
    let bad_gain_control = spell_card(
        vec![TargetRequirement::Player],
        vec![Operation::GainControl {
            target: 0,
            duration: Duration::UntilEndOfTurn,
            source_bound: false,
        }],
    );
    assert!(fixture_catalog_v6(vec![bad_gain_control]).is_err());

    let bad_zero_mana = spell_card(
        vec![],
        vec![Operation::AddMana {
            color: ManaColor::Green,
            amount: AmountExpr::Fixed(0),
            retain_until: np_program_mechanics::artifacts::ManaRetention::EndOfStep,
            spend_restriction: None,
            recipient: None,
        }],
    );
    assert!(fixture_catalog_v6(vec![bad_zero_mana]).is_err());

    let bad_followup_self = spell_card(
        vec![TargetRequirement::StackSpell {
            exclude_self: false,
            predicate: None,
        }],
        vec![Operation::CounterStackFollowup {
            guard: None,
            follow_if_uncounterable: false,
            target: 0,
            body: vec![Operation::Draw { amount: 1 }],
            destination:
                np_program_mechanics::artifacts::instruction::CounterTargetDestination::Graveyard,
        }],
    );
    assert!(fixture_catalog_v6(vec![bad_followup_self]).is_err());

    let bad_place_set_non_bf = spell_card(
        vec![],
        vec![Operation::PlaceCountersOnSet {
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                ..ObjectPredicate::default()
            },
            kind: CounterKind::PlusOnePlusOne,
            count: 1,
        }],
    );
    assert!(fixture_catalog_v6(vec![bad_place_set_non_bf]).is_err());
}

#[test]
#[ignore = "requires np-card-program Catalog::validate_operation / Operation::requires_v4/v5/v6"]
fn counter_snapshot_children_require_the_correct_guard_and_stack_target() {
    use np_program_mechanics::artifacts::instruction::{CounterSpellGuard, CounterTargetDestination};
    use np_program_mechanics::artifacts::quantity::{AmountExpr, BoundAmountRef};
    let followup = |guard, operation| Operation::CounterStackFollowup {
        target: 0, guard, follow_if_uncounterable: true, body: vec![operation],
        destination: CounterTargetDestination::Graveyard,
    };
    let card = |operation| spell_card(vec![TargetRequirement::StackSpell {
        exclude_self: true, predicate: None,
    }], vec![operation]);
    let guarded = followup(Some(CounterSpellGuard::ManaValueAtMostThree), Operation::Proliferate);
    assert!(fixture_catalog_v6(vec![card(guarded)]).is_ok());
    let wrong = followup(Some(CounterSpellGuard::LegendaryCreature), Operation::Proliferate);
    assert!(fixture_catalog_v6(vec![card(wrong)]).is_err());
    let draw = Operation::DrawAmount { amount: AmountExpr::Captured(BoundAmountRef::CounterTargetManaValue) };
    assert!(fixture_catalog_v6(vec![spell_card(vec![], vec![draw.clone()])]).is_err());
    assert!(fixture_catalog_v6(vec![card(followup(None,draw))]).is_ok());

    let gain = Operation::GainLifeAmount {
        amount: AmountExpr::Captured(BoundAmountRef::CounterTargetManaValue),
        recipient: RecipientRef::TargetController { slot: 0 },
    };
    let permanent_spell = TargetRequirement::StackSpell {
        exclude_self: true,
        predicate: Some(ObjectPredicate {
            zones: vec![Zone::Stack],
            types_any: vec![CardType::Artifact, CardType::Enchantment],
            ..Default::default()
        }),
    };
    let counter_and_gain = followup(None, gain.clone());
    fixture_catalog_v6(vec![spell_card(vec![permanent_spell.clone()], vec![counter_and_gain.clone()])])
        .unwrap();
    assert!(fixture_catalog_v6(vec![spell_card(vec![permanent_spell], vec![gain])]).is_err());
    assert!(fixture_catalog_v6(vec![spell_card(vec![TargetRequirement::StackSpellOrAbility {
        exclude_self: true,
        predicate: None,
    }], vec![counter_and_gain])]).is_err());
}

#[test]
fn player_history_life_loss_requires_exact_battlefield_activation() {
    use np_program_mechanics::artifacts::recipient::{CompanionGain, LifeBatch};
    use np_program_mechanics::artifacts::{ActivationAccess, ActivationSpec};

    let mut activation = ActivationSpec::from_v1(ManaColor::Black);
    activation.access = ActivationAccess::BattlefieldController;
    activation.result = ActivationResult::Stack;
    activation.cost.tap_source = false;
    activation.cost.mana.generic = 1;
    let ability = AbilityKind::Activated { activation };
    for target in [
        TargetRequirement::PlayerLostLifeThisTurn,
        TargetRequirement::PlayerDamagedBySourceThisTurn,
    ] {
        let life_loss = |amount| Operation::LifeBatch {
            batch: LifeBatch {
                losers: RecipientRef::AnnouncedTarget { slot: 0 },
                amount: AmountExpr::Fixed(amount),
                gain: CompanionGain::None,
            },
        };
        fixture_catalog_v6(vec![permanent_card_with_ability(
            ability.clone(), vec![target.clone()], vec![life_loss(1)],
        )]).unwrap();
        assert!(fixture_catalog_v6(vec![permanent_card_with_ability(
            ability.clone(), vec![target.clone()], vec![life_loss(2)],
        )]).is_err());
        assert!(fixture_catalog_v6(vec![spell_card(vec![target], vec![life_loss(1)])]).is_err());
    }
}

#[test]
fn wave6_admission_widenings_preserve_v5_and_reject_invalid_targets() {
    use np_program_mechanics::artifacts::activation::{
        ActivationAccess, ActivationCost, ActivationSpec,
    };
    use np_program_mechanics::artifacts::activation_requirements::ActivationRequirements;
    use np_program_mechanics::artifacts::quantity::ObjectRead;
    use np_program_mechanics::artifacts::recipient::OptionalControlled;
    use np_program_mechanics::artifacts::{CapabilityProfile, CounterKind};
    use np_program_mechanics::combat_spec::CreatureDamageMode;

    let catalog_at_version = |card: CardDefinition, version: u16| {
        Catalog::from_lowered_card(card, Vec::new(), version, CapabilityProfile::CommanderReview)
    };

    let bf_activation = |timing, mana_generic, tap_source, sacrifice_source| ActivationSpec {
        access: ActivationAccess::BattlefieldController,
        timing,
        cost: ActivationCost {
            mana: ManaCost {
                generic: mana_generic,
                colored: [0; 6],
            },
            tap_source,
            untap_source: false,
            sacrifice_source,
            exile_source: false,
            discard_source: false,
            life_payment: 0,
            loyalty_delta: None,
            crew_power: None,
            energy_payment: 0,
            selected_cost: None,
            station: None,
        },
        result: ActivationResult::Stack,
        spend_restriction: None,
        requirements: ActivationRequirements::default(),
    };

    // 1. UntapTarget: V6 admits spells and triggers; V5 stays activation-only.
    let untap_spell = spell_card(
        vec![TargetRequirement::Creature],
        vec![Operation::UntapTarget { target: 0 }],
    );
    assert!(fixture_catalog_v6(vec![untap_spell.clone()]).is_ok());
    let untap_etb = permanent_card_with_ability(
        AbilityKind::Triggered {
            event: TriggerEvent::SelfEnteredBattlefield,
        },
        vec![TargetRequirement::Creature],
        vec![Operation::UntapTarget { target: 0 }],
    );
    assert!(fixture_catalog_v6(vec![untap_etb]).is_ok());
    let forest_req = TargetRequirement::Object {
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            subtypes_any: vec!["forest".into()],
            ..ObjectPredicate::default()
        },
    };
    let untap_spell_v5 = spell_card(
        vec![forest_req],
        vec![Operation::UntapTarget { target: 0 }],
    );
    assert!(catalog_at_version(untap_spell_v5, 5).is_err());
    let untap_player = spell_card(
        vec![TargetRequirement::Player],
        vec![Operation::UntapTarget { target: 0 }],
    );
    assert!(fixture_catalog_v6(vec![untap_player]).is_err());

    // 2. CreaturePowerDamage: V6 admits Fight [Creature, Creature] and self-bite (0, 0).
    let clash_of_titans = spell_card(
        vec![TargetRequirement::Creature, TargetRequirement::Creature],
        vec![Operation::CreaturePowerDamage {
            source: 0,
            recipient: 1,
            mode: CreatureDamageMode::Fight,
        }],
    );
    assert!(fixture_catalog_v6(vec![clash_of_titans.clone()]).is_ok());
    assert!(catalog_at_version(clash_of_titans, 5).is_err());
    let self_bite = spell_card(
        vec![TargetRequirement::Creature],
        vec![Operation::CreaturePowerDamage {
            source: 0,
            recipient: 0,
            mode: CreatureDamageMode::OneSided,
        }],
    );
    assert!(fixture_catalog_v6(vec![self_bite]).is_ok());
    let bite_player = spell_card(
        vec![TargetRequirement::Creature, TargetRequirement::Player],
        vec![Operation::CreaturePowerDamage {
            source: 0,
            recipient: 1,
            mode: CreatureDamageMode::OneSided,
        }],
    );
    assert!(fixture_catalog_v6(vec![bite_player]).is_ok());

    // 3. Targeted damage frame: V6 admits battlefield stack activations (mana, tap, loyalty).
    let shivan_hellkite = permanent_card_with_ability(
        AbilityKind::Activated {
            activation: bf_activation(ActivationTiming::Priority, 2, false, false),
        },
        vec![TargetRequirement::AnyTarget],
        vec![Operation::Damage {
            amount: 1,
            target: 0,
        }],
    );
    assert!(fixture_catalog_v6(vec![shivan_hellkite.clone()]).is_ok());
    assert!(catalog_at_version(shivan_hellkite, 5).is_err());
    let mut planeswalker_ping = permanent_card_with_ability(
        AbilityKind::Activated {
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
                    life_payment: 0,
                    loyalty_delta: Some(-2),
                    crew_power: None,
                    energy_payment: 0,
                    selected_cost: None,
                    station: None,
                },
                result: ActivationResult::Stack,
                spend_restriction: None,
                requirements: ActivationRequirements::default(),
            },
        },
        vec![TargetRequirement::AnyTarget],
        vec![Operation::Damage {
            amount: 2,
            target: 0,
        }],
    );
    planeswalker_ping.card_types = vec![CardType::Planeswalker];
    planeswalker_ping.power = None;
    planeswalker_ping.toughness = None;
    assert!(fixture_catalog_v6(vec![planeswalker_ping]).is_ok());

    // 4. Targeted damage / DamageAmount accept PlayerOrPlaneswalker and OpponentPlayerOrPlaneswalker in V6 only.
    for req in [
        TargetRequirement::PlayerOrPlaneswalker,
        TargetRequirement::OpponentPlayerOrPlaneswalker,
    ] {
        let dmg = spell_card(
            vec![req.clone()],
            vec![Operation::Damage {
                amount: 4,
                target: 0,
            }],
        );
        assert!(fixture_catalog_v6(vec![dmg.clone()]).is_ok());
        assert!(catalog_at_version(dmg, 5).is_err());
        let dmg_amt = spell_card(
            vec![req],
            vec![Operation::DamageAmount {
                amount: AmountExpr::Fixed(3),
                target: 0,
            }],
        );
        assert!(fixture_catalog_v6(vec![dmg_amt]).is_ok());
    }
    let dmg_artifact = spell_card(
        vec![TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_any: vec![CardType::Artifact],
                ..ObjectPredicate::default()
            },
        }],
        vec![Operation::Damage {
            amount: 2,
            target: 0,
        }],
    );
    assert!(fixture_catalog_v6(vec![dmg_artifact]).is_err());

    // 5. MentorAttackingCreature AddCounters works in V6 (not just == 5) and still rejects V4.
    let mentor = permanent_card_with_ability(
        AbilityKind::Triggered {
            event: TriggerEvent::SelfAttacked,
        },
        vec![TargetRequirement::MentorAttackingCreature],
        vec![Operation::AddCounters {
            target: 0,
            kind: CounterKind::PlusOnePlusOne,
            count: 1,
        }],
    );
    assert!(fixture_catalog_v6(vec![mentor.clone()]).is_ok());
    assert!(catalog_at_version(mentor.clone(), 5).is_ok());
    assert!(catalog_at_version(mentor, 4).is_err());

    // 6. OptionalControlled targeted closed body accepts resolving kinds in V6.
    let optional_bounce_act = permanent_card_with_ability(
        AbilityKind::Activated {
            activation: bf_activation(ActivationTiming::Priority, 1, false, false),
        },
        vec![TargetRequirement::Creature],
        vec![Operation::OptionalControlled {
            optional: OptionalControlled {
                actor: RecipientRef::Controller,
                body: vec![Operation::ReturnToHand { target: 0 }],
            },
        }],
    );
    assert!(fixture_catalog_v6(vec![optional_bounce_act]).is_ok());

    // 7. Nested target use in OfferOptionalManaPayment / ChooseOption counts as using the target.
    let ruthless_sniper = permanent_card_with_ability(
        AbilityKind::Triggered {
            event: TriggerEvent::SelfEnteredBattlefield,
        },
        vec![TargetRequirement::Creature],
        vec![Operation::OfferOptionalManaPayment {
            payer: RecipientRef::Controller,
            price: ManaCost {
                generic: 1,
                colored: [0; 6],
            },
            then_body: vec![Operation::AddCounters {
                target: 0,
                kind: CounterKind::MinusOneMinusOne,
                count: 1,
            }],
            else_body: vec![],
        }],
    );
    assert!(fixture_catalog_v6(vec![ruthless_sniper]).is_ok());

    let unused_in_optional_mana = permanent_card_with_ability(
        AbilityKind::Triggered {
            event: TriggerEvent::SelfEnteredBattlefield,
        },
        vec![TargetRequirement::Creature],
        vec![Operation::OfferOptionalManaPayment {
            payer: RecipientRef::Controller,
            price: ManaCost {
                generic: 1,
                colored: [0; 6],
            },
            then_body: vec![Operation::Draw { amount: 1 }],
            else_body: vec![],
        }],
    );
    assert!(fixture_catalog_v6(vec![unused_in_optional_mana]).is_err());

    let choose_option_tap = permanent_card_with_ability(
        AbilityKind::Activated {
            activation: bf_activation(ActivationTiming::Priority, 1, true, false),
        },
        vec![TargetRequirement::Creature],
        vec![Operation::ChooseOption {
            player: RecipientRef::Controller,
            options: vec![
                vec![Operation::TapTarget { target: 0 }],
                vec![Operation::UntapTarget { target: 0 }],
            ],
            target: None,
        }],
    );
    assert!(fixture_catalog_v6(vec![choose_option_tap]).is_ok());

    // 8. General V6 GainLifeAmount on Controller with AmountExpr (preserving Swords restriction).
    let creature_count = AmountExpr::PublicQuery {
        quantity: QueryQuantity {
            domain: QueryDomain::Battlefield,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
            reduction: QueryReduction::Count,
        },
        read: ObjectRead::Current,
    };
    let general_life = spell_card(
        vec![],
        vec![Operation::GainLifeAmount {
            amount: creature_count,
            recipient: RecipientRef::Controller,
        }],
    );
    assert!(fixture_catalog_v6(vec![general_life.clone()]).is_ok());
    assert!(catalog_at_version(general_life, 5).is_err());
    let bad_prior_stat_ctrl = spell_card(
        vec![TargetRequirement::Creature],
        vec![
            Operation::Exile { target: 0 },
            Operation::GainLifeAmount {
                amount: AmountExpr::Captured(BoundAmountRef::PriorZoneTargetStat {
                    slot: 0,
                    characteristic: np_program_mechanics::artifacts::quantity::EffectiveStat::Power,
                }),
                recipient: RecipientRef::Controller,
            },
        ],
    );
    assert!(fixture_catalog_v6(vec![bad_prior_stat_ctrl]).is_err());
}

#[test]
#[ignore = "requires np-card-program Catalog::validate_operation / Operation::requires_v4/v5/v6"]
fn bolster_positive_amount_and_sequence_counters_and_apnap_tokens_admission() {
    use np_program_mechanics::artifacts::CounterKind;

    // Bolster requires positive amount via operation.validate().
    assert!(fixture_catalog_v6(vec![spell_card(vec![], vec![Operation::Bolster { amount: 2 }])]).is_ok());
    assert!(fixture_catalog_v6(vec![spell_card(vec![], vec![Operation::Bolster { amount: 0 }])]).is_err());

    // Sequence containing AddCounters / AddSourceCounters with count > 0 is admitted.
    let seq_counters = spell_card(
        vec![TargetRequirement::Creature],
        vec![Operation::Sequence {
            body: vec![
                Operation::AddCounters {
                    target: 0,
                    kind: CounterKind::PlusOnePlusOne,
                    count: 1,
                },
                Operation::AddSourceCounters {
                    kind: CounterKind::PlusOnePlusOne,
                    count: 1,
                },
            ],
        }],
    );
    assert!(fixture_catalog_v6(vec![seq_counters]).is_ok());
    let seq_zero = spell_card(
        vec![TargetRequirement::Creature],
        vec![Operation::Sequence {
            body: vec![Operation::AddCounters {
                target: 0,
                kind: CounterKind::PlusOnePlusOne,
                count: 0,
            }],
        }],
    );
    assert!(fixture_catalog_v6(vec![seq_zero]).is_err());

    // CreateToken accepts AllPlayers / Opponents, rejects non-player recipients.
    let token_id = format!("token:{SPELL_ID}:spell:0");
    let token = TokenDefinition {
        id: token_id.clone(),
        parent_card: SPELL_ID.into(),
        parent_ability: format!("{SPELL_ID}:spell"),
        instruction_path: None,
        definition_sha256: String::new(),
        name: "Bear".into(),
        card_types: vec![CardType::Creature],
        subtypes: vec!["bear".into()],
        colors: vec![ManaColor::Green],
        power: Some(2),
        toughness: Some(2),
        keywords: vec![],
        abilities: vec![],
        legendary: false,
    };
    let make_token_spell = |recipient| {
        spell_card(
            vec![],
            vec![Operation::CreateToken {
                token: token_id.clone(),
                count: 1,
                recipient: Some(recipient),
                tapped: false,
                attacking: false,
                cleanup: None,
            }],
        )
    };
    assert!(fixture_catalog_v6_with_tokens(
        vec![make_token_spell(RecipientRef::AllPlayers)],
        vec![token.clone()],
    )
    .is_ok());
    assert!(fixture_catalog_v6_with_tokens(
        vec![make_token_spell(RecipientRef::Opponents)],
        vec![token.clone()],
    )
    .is_ok());
    assert!(fixture_catalog_v6_with_tokens(
        vec![make_token_spell(RecipientRef::DeclaredAttack)],
        vec![token],
    )
    .is_err());
}

#[test]
#[ignore = "requires np-card-program Catalog::validate_operation / Operation::requires_v4/v5/v6"]
fn wave7_ordered_v4_and_modifier_widenings_preserve_v5() {
    use np_program_mechanics::artifacts::activation::{
        ActivationAccess, ActivationCost, ActivationSpec,
    };
    use np_program_mechanics::artifacts::activation_requirements::{
        ActivationRequirements, SourceCounterCost,
    };
    use np_program_mechanics::artifacts::private_selection::{
        LandPlacement, LandSearch, LandSelector, LibraryRestDestination, LibrarySelection,
    };
    use np_program_mechanics::artifacts::{CapabilityProfile, CounterKind};
    use np_program_mechanics::layer_spec::Modifier;

    let catalog_at_version = |card: CardDefinition, version: u16| {
        Catalog::from_lowered_card(card, Vec::new(), version, CapabilityProfile::CommanderReview)
    };

    // 1. Ordered library selections in V6 (V5 stays rejected).
    let top_filtered = spell_card(
        vec![],
        vec![Operation::Library {
            instruction: LibraryInstruction::Selection {
                selection: LibrarySelection::TopFilteredToHandAndRest {
                    look_count: 5,
                    minimum: 0,
                    maximum: 1,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Library],
                        types_any: vec![CardType::Creature],
                        ..ObjectPredicate::default()
                    },
                    rest: LibraryRestDestination::Graveyard,
                    random_remainder: false,
                    selected_reveal: true,
                    public_reveal: false,
                },
            },
        }],
    );
    assert!(fixture_catalog_v6(vec![top_filtered.clone()]).is_ok());
    assert!(catalog_at_version(top_filtered, 5).is_err());

    let order_top_4 = spell_card(
        vec![],
        vec![Operation::Library {
            instruction: LibraryInstruction::Selection {
                selection: LibrarySelection::OrderTop { count: 4 },
            },
        }],
    );
    assert!(fixture_catalog_v6(vec![order_top_4.clone()]).is_ok());
    assert!(catalog_at_version(order_top_4, 5).is_err());

    let search_any_land = spell_card(
        vec![],
        vec![Operation::Library {
            instruction: LibraryInstruction::Selection {
                selection: LibrarySelection::SearchLand {
                    search: LandSearch {
                        selector: LandSelector::AnyLand,
                        placement: LandPlacement::HandRevealed,
                    },
                },
            },
        }],
    );
    assert!(fixture_catalog_v6(vec![search_any_land.clone()]).is_ok());
    assert!(catalog_at_version(search_any_land, 5).is_err());

    // 2. Sequence with DrawFor validates and marks target used in V6.
    let draw_each_targeted = spell_card(
        vec![TargetRequirement::OpponentPlayer],
        vec![Operation::Sequence {
            body: vec![
                Operation::Draw { amount: 2 },
                Operation::DrawFor {
                    amount: 2,
                    recipient: RecipientRef::AnnouncedTarget { slot: 0 },
                },
            ],
        }],
    );
    assert!(fixture_catalog_v6(vec![draw_each_targeted.clone()]).is_ok());
    assert!(catalog_at_version(draw_each_targeted, 5).is_err());

    // 3. Sequence with GainLife rejects zero amount.
    let bad_gain_seq = spell_card(
        vec![],
        vec![Operation::Sequence {
            body: vec![Operation::GainLife { amount: 0 }],
        }],
    );
    assert!(fixture_catalog_v6(vec![bad_gain_seq]).is_err());

    // 4. ModifySelection accepts subtype-only battlefield predicate in V6 only.
    let hamlet_captain = permanent_card_with_ability(
        AbilityKind::Triggered {
            event: TriggerEvent::SelfAttacked,
        },
        vec![],
        vec![Operation::ModifySelection {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                subtypes_all: vec!["human".into()],
                exclude_source: true,
                ..ObjectPredicate::default()
            },
            modifier: Modifier {
                granted_abilities: Vec::new(),
                power: 1,
                toughness: 1,
                keywords: vec![],
                remove_keywords: Vec::new(),
                protection: Vec::new(),
            },
        }],
    );
    assert!(fixture_catalog_v6(vec![hamlet_captain.clone()]).is_ok());
    assert!(catalog_at_version(hamlet_captain, 5).is_err());

    // 5. ExtraTurn supports Controller and repeated AnnouncedTarget in V6 only.
    let time_walk = spell_card(
        vec![],
        vec![Operation::ExtraTurn {
            recipient: RecipientRef::Controller,
        }],
    );
    assert!(fixture_catalog_v6(vec![time_walk.clone()]).is_ok());
    assert!(catalog_at_version(time_walk, 5).is_err());

    let time_stretch = spell_card(
        vec![TargetRequirement::Player],
        vec![
            Operation::ExtraTurn {
                recipient: RecipientRef::AnnouncedTarget { slot: 0 },
            },
            Operation::ExtraTurn {
                recipient: RecipientRef::AnnouncedTarget { slot: 0 },
            },
        ],
    );
    assert!(fixture_catalog_v6(vec![time_stretch.clone()]).is_ok());
    assert!(catalog_at_version(time_stretch, 5).is_err());

    // 6. RegenerateSource with activation requirements admits in V6 only.
    let regen_counter = permanent_card_with_ability(
        AbilityKind::Activated {
            activation: ActivationSpec {
                access: ActivationAccess::BattlefieldController,
                timing: ActivationTiming::Priority,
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
                    life_payment: 0,
                    loyalty_delta: None,
                    crew_power: None,
                    energy_payment: 0,
                    selected_cost: None,
                    station: None,
                },
                result: ActivationResult::Stack,
                spend_restriction: None,
                requirements: ActivationRequirements {
                    source_counter: Some(SourceCounterCost {
                        counter: CounterKind::PlusOnePlusOne,
                        amount: 1,
                        any_kind: false,
                    }),
                    class_level_equals: None,
                    ..ActivationRequirements::default()
                },
            },
        },
        vec![],
        vec![Operation::RegenerateSource],
    );
    assert!(fixture_catalog_v6(vec![regen_counter.clone()]).is_ok());
    assert!(catalog_at_version(regen_counter, 5).is_err());

    // 7. AddSourceTypesUntilEndOfTurn admits on resolving permanent abilities in V6 only.
    let crew_like = permanent_card_with_ability(
        AbilityKind::Triggered {
            event: TriggerEvent::SelfEnteredBattlefield,
        },
        vec![],
        vec![Operation::AddSourceTypesUntilEndOfTurn {
            types: vec![CardType::Artifact, CardType::Creature],
        }],
    );
    assert!(fixture_catalog_v6(vec![crew_like.clone()]).is_ok());
    assert!(catalog_at_version(crew_like, 5).is_err());
    let empty_types = permanent_card_with_ability(
        AbilityKind::Triggered {
            event: TriggerEvent::SelfEnteredBattlefield,
        },
        vec![],
        vec![Operation::AddSourceTypesUntilEndOfTurn { types: vec![] }],
    );
    assert!(fixture_catalog_v6(vec![empty_types]).is_err());

    // 8. ExileTargets validates every announced slot in V6.
    let exile_two = spell_card(
        vec![TargetRequirement::Creature, TargetRequirement::Creature],
        vec![Operation::ExileTargets {
            targets: vec![0, 1],
        }],
    );
    assert!(fixture_catalog_v6(vec![exile_two]).is_ok());
    let exile_bad_slot = spell_card(
        vec![TargetRequirement::Creature, TargetRequirement::Player],
        vec![Operation::ExileTargets {
            targets: vec![0, 1],
        }],
    );
    assert!(fixture_catalog_v6(vec![exile_bad_slot]).is_err());
}

#[test]
fn graveyard_exile_token_admits_only_the_bound_creature_result() {
    use np_program_mechanics::artifacts::instruction_path::{EffectCondition, InstructionBranch};
    use np_program_mechanics::artifacts::object_predicate::SeatRelation;

    let token_path = InstructionPath::flat(0).unwrap()
        .child(InstructionBranch::Sequence, 1).unwrap()
        .child(InstructionBranch::Then, 0).unwrap();
    let ability_id = format!("{SPELL_ID}:ab1");
    let token = np_program_mechanics::artifacts::derivative_address::derivative_id(&ability_id, &token_path).unwrap();
    let definition = TokenDefinition {
        id: token.clone(), parent_card: SPELL_ID.into(), parent_ability: ability_id,
        instruction_path: Some(token_path), definition_sha256: String::new(),
        name: "Spirit".into(), card_types: vec![CardType::Creature], legendary: false,
        subtypes: vec!["spirit".into()], colors: vec![ManaColor::White],
        power: Some(1), toughness: Some(1), keywords: vec![Keyword::Flying], abilities: vec![],
    };
    let body = vec![
        Operation::Exile { target: 0 },
        Operation::Conditional {
            condition: EffectCondition::PriorZoneCardType {
                slot: 0, origin: Zone::Graveyard, card_type: CardType::Creature,
            },
            then_body: vec![Operation::CreateToken {
                token, count: 1, recipient: None, tapped: false, attacking: false, cleanup: None,
            }],
            else_body: vec![],
        },
    ];
    let any = ObjectPredicate { zones: vec![Zone::Graveyard], ..Default::default() };
    let opponent = ObjectPredicate { owner: Some(SeatRelation::Opponent), ..any.clone() };
    let make_card = |target, body| permanent_card_with_ability(
        AbilityKind::Activated {
            activation: np_program_mechanics::artifacts::ActivationSpec {
                access: np_program_mechanics::artifacts::ActivationAccess::BattlefieldController,
                timing: ActivationTiming::Priority,
                cost: np_program_mechanics::artifacts::ActivationCost {
                    mana: ManaCost { generic: 2, colored: [0; 6] },
                    tap_source: false, untap_source: false, sacrifice_source: false,
                    exile_source: false, discard_source: false, life_payment: 0,
                    loyalty_delta: None, crew_power: None, energy_payment: 0,
                    selected_cost: None, station: None,
                },
                result: ActivationResult::Stack, spend_restriction: None,
                requirements: Default::default(),
            },
        },
        vec![target], vec![Operation::Sequence { body }],
    );
    let admits = |card| fixture_catalog_v6_with_tokens(vec![card], vec![definition.clone()]).is_ok();
    let any_target = TargetRequirement::Object { predicate: any };
    assert!(admits(make_card(any_target.clone(), body.clone())));
    assert!(admits(make_card(TargetRequirement::AnyGraveyard {
        predicate: opponent.clone(), maximum_mana_value: None,
    }, body.clone())));
    assert!(!admits(make_card(TargetRequirement::AnyGraveyard {
        predicate: opponent, maximum_mana_value: Some(2),
    }, body.clone())));
    let mut wrong_order = body.clone();
    wrong_order.swap(0, 1);
    assert!(!admits(make_card(any_target.clone(), wrong_order)));
    assert!(!admits(make_card(TargetRequirement::Creature, body)));
}

#[test]
fn stats_and_block_capacity_admission_requires_one_shared_creature_target() {
    use np_program_mechanics::layer_spec::Modifier;
    use np_program_mechanics::combat_spec::DeclarationRestriction;
    let make = |modifier_target, grant_target, targets| spell_card(targets, vec![
        Operation::UntapTarget { target: 0 },
        Operation::Sequence { body: vec![
            Operation::ModifyTarget {
                target: modifier_target, condition: None,
                modifier: Modifier { power: 2, toughness: 2, keywords: vec![], remove_keywords: vec![],
                    protection: vec![], granted_abilities: vec![] },
            },
            Operation::GrantDeclarationRestriction {
                target: grant_target, restriction: DeclarationRestriction::AdditionalBlockCapacity { count: 1 },
            },
        ] },
    ]);
    assert!(fixture_catalog_v6(vec![make(0, 0, vec![TargetRequirement::Creature])]).is_ok());
    assert!(fixture_catalog_v6(vec![make(0, 1, vec![TargetRequirement::Creature])]).is_err());
    assert!(fixture_catalog_v6(vec![make(0, 0, vec![TargetRequirement::Player])]).is_err());
}

#[test]
fn exile_then_explore_requires_two_cards_from_the_same_opposing_graveyard() {
    use np_program_mechanics::artifacts::{ActivationAccess, ActivationCost, ActivationSpec, LibraryInstruction};
    use np_program_mechanics::artifacts::action_targets::{TargetCount, TargetGroup};
    let exile = Operation::ExileTargets { targets: vec![0, 1] };
    let explore = Operation::Library { instruction: LibraryInstruction::Explore { target: None } };
    let make = |group, body| {
        let mut card = permanent_card_with_ability(AbilityKind::Activated {
            activation: ActivationSpec {
                access: ActivationAccess::BattlefieldController,
                timing: ActivationTiming::Priority,
                cost: ActivationCost {
                    mana: ManaCost { generic: 1, colored: [0, 0, 1, 0, 0, 0] },
                    tap_source: true, untap_source: false, sacrifice_source: false,
                    exile_source: false, discard_source: false, life_payment: 0,
                    loyalty_delta: None, crew_power: None, energy_payment: 0,
                    selected_cost: None, station: None,
                },
                result: ActivationResult::Stack, spend_restriction: None,
                requirements: Default::default(),
            },
        }, vec![], body);
        card.abilities[1].target_groups = vec![group];
        card
    };
    let exact = TargetGroup::opposing_graveyard_pair();
    let body = vec![exile.clone(), explore.clone()];
    assert!(fixture_catalog_v6(vec![make(exact.clone(), body.clone())]).is_ok());
    let mut mixed_owners = exact.clone();
    mixed_owners.same_owner = false;
    assert!(fixture_catalog_v6(vec![make(mixed_owners, body.clone())]).is_err());
    let mut optional = exact.clone();
    optional.count = TargetCount::UpTo(2);
    assert!(fixture_catalog_v6(vec![make(optional, body)]).is_err());
    assert!(fixture_catalog_v6(vec![make(exact, vec![explore, exile])]).is_err());
}

#[test]
fn each_kind_counter_adjustment_requires_a_targeted_self_arrival() {
    use np_program_mechanics::event_spec::{Cardinality, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming};
    let predicate = ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() };
    let make = |subject, target| permanent_card_with_ability(
        AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Zone {
                transition: ZoneTiming::Enter, subject, predicate: predicate.clone(),
                token: None, mana_value_at_most: None, equipped: None,
            },
            cardinality: Cardinality::EachMember, limit: None, intervening: None,
        })},
        vec![target], vec![Operation::AdjustTargetCounterKinds],
    );
    let target = TargetRequirement::Object { predicate: predicate.clone() };
    assert!(fixture_catalog_v6(vec![make(SubjectRelation::Source, target.clone())]).is_ok());
    assert!(fixture_catalog_v6(vec![make(SubjectRelation::Any, target)]).is_err());
    assert!(fixture_catalog_v6(vec![make(SubjectRelation::Source, TargetRequirement::Player)]).is_err());
}

#[test]
fn legacy_self_attack_admits_only_the_exact_defending_creature_untap() {
    use np_program_mechanics::artifacts::ControllerSeatBinding;
    let predicate = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        types_all: vec![CardType::Creature],
        controller_seat: Some(ControllerSeatBinding::DefendingPlayer),
        ..Default::default()
    };
    let make = |event, tapped, target_player, predicate| permanent_card_with_ability(
        AbilityKind::Triggered { event }, vec![], vec![Operation::SetPublicTapState {
            predicate, tapped, exclude_source: false, target_player,
        }],
    );
    assert!(fixture_catalog_v6(vec![make(TriggerEvent::SelfAttacked, false, None, predicate.clone())]).is_ok());
    assert!(fixture_catalog_v6(vec![make(TriggerEvent::SelfEnteredBattlefield, false, None, predicate.clone())]).is_err());
    assert!(fixture_catalog_v6(vec![make(TriggerEvent::SelfAttacked, true, None, predicate.clone())]).is_err());
    assert!(fixture_catalog_v6(vec![make(TriggerEvent::SelfAttacked, false, Some(0), predicate.clone())]).is_err());
    let mut land = predicate;
    land.types_all = vec![CardType::Land];
    assert!(fixture_catalog_v6(vec![make(TriggerEvent::SelfAttacked, false, None, land)]).is_err());
}

#[test]
fn own_graveyard_per_color_returns_require_five_distinct_optional_roles() {
    use np_program_mechanics::artifacts::action_targets::{TargetCount,TargetGroup,TargetGroupId};
    let mut groups: Vec<_> = ManaColor::ALL.into_iter().filter(|&color| color != ManaColor::Colorless)
        .enumerate().map(|(index,color)| TargetGroup {
            globally_distinct:true,
            ..TargetGroup::new(TargetGroupId(index as u16),TargetRequirement::OwnGraveyard {
                predicate:ObjectPredicate {
                    zones:vec![Zone::Graveyard], colors_any:vec![color], ..Default::default()
                },
                maximum_mana_value:None,
            },TargetCount::UpTo(1))
        }).collect();
    assert!(TargetGroup::own_graveyard_per_color(&groups));
    let mut card = spell_card(vec![], vec![
        Operation::ReturnAnnouncedGraveyardTargetsToHand,
        Operation::MoveSourceToOwnerZone { destination: Zone::Exile, position: None },
    ]);
    card.abilities[0].target_groups = groups.clone();
    assert!(fixture_catalog_v6(vec![card.clone()]).is_ok());
    let mut reversed = card.clone();
    reversed.abilities[0].instructions.swap(0, 1);
    assert!(fixture_catalog_v6(vec![reversed]).is_err());
    let mut hand = card.clone();
    hand.abilities[0].instructions[1] = Operation::MoveSourceToOwnerZone {
        destination: Zone::Hand, position: None,
    };
    assert!(fixture_catalog_v6(vec![hand]).is_err());
    groups[1].globally_distinct = false;
    card.abilities[0].target_groups = groups.clone();
    assert!(fixture_catalog_v6(vec![card]).is_err());
    assert!(!TargetGroup::own_graveyard_per_color(&groups));
    groups[1].globally_distinct = true;
    groups[1].requirement = groups[0].requirement.clone();
    assert!(!TargetGroup::own_graveyard_per_color(&groups));
}

#[test]
fn two_card_graveyard_exile_requires_self_entry_or_activation() {
    use np_program_mechanics::artifacts::action_targets::TargetGroup;
    let make = |event, maximum| {
        let mut card = permanent_card_with_ability(
            AbilityKind::Triggered { event }, vec![],
            vec![Operation::ExileTargets { targets: vec![0, 1] }],
        );
        card.abilities[1].target_groups = vec![TargetGroup::same_owner_graveyard_cards(maximum)];
        card
    };
    assert!(fixture_catalog_v6(vec![make(TriggerEvent::SelfEnteredBattlefield, 2)]).is_ok());
    assert!(fixture_catalog_v6(vec![make(TriggerEvent::SelfEnteredBattlefield, 3)]).is_err());
    assert!(fixture_catalog_v6(vec![make(TriggerEvent::SelfAttacked, 2)]).is_err());
}

#[test]
fn grouped_graveyard_exile_rejects_broken_slot_and_owner_contracts() {
    use np_program_mechanics::artifacts::action_targets::TargetGroup;
    let make = |slots, maximum, same_owner| {
        let mut spell = spell_card(Vec::new(), vec![Operation::ExileTargets { targets: slots }]);
        let mut group = TargetGroup::same_owner_graveyard_cards(maximum);
        group.same_owner = same_owner;
        spell.abilities[0].target_groups = vec![group];
        spell
    };
    assert!(fixture_catalog_v6(vec![make(vec![0, 1, 2], 3, true)]).is_ok());
    assert!(fixture_catalog_v6(vec![make(vec![0, 1, 2, 3], 4, true)]).is_ok());
    assert!(fixture_catalog_v6(vec![make(vec![0, 1, 2, 3], 4, false)]).is_err());
    assert!(fixture_catalog_v6(vec![make(vec![0, 1, 2], 4, true)]).is_err());
    assert!(fixture_catalog_v6(vec![make(vec![0, 1, 2], 3, false)]).is_err());
    assert!(fixture_catalog_v6(vec![make(vec![0, 1], 3, true)]).is_err());
    assert!(fixture_catalog_v6(vec![make(vec![0, 1, 3], 3, true)]).is_err());
}

#[test]
fn copy_stack_item_and_phase_out_permanent_admission_v6_gates() {
    use np_program_mechanics::artifacts::CapabilityProfile;
    use np_program_mechanics::artifacts::instruction::{StackCopySource, StackCopyTargetMode};

    let catalog_at_version = |card: CardDefinition, version: u16| {
        Catalog::from_lowered_card(card, Vec::new(), version, CapabilityProfile::CommanderReview)
    };

    let stack_spell = TargetRequirement::StackSpell {
        predicate: None,
        exclude_self: true,
    };
    let stack_spell_or_ability = TargetRequirement::StackSpellOrAbility {
        predicate: None,
        exclude_self: true,
    };

    let copy_spell = spell_card(
        vec![stack_spell.clone()],
        vec![Operation::CopyStackItem {
            source: StackCopySource::Target { slot: 0 },
            target_mode: StackCopyTargetMode::Retarget,
        }],
    );
    assert!(fixture_catalog_v6(vec![copy_spell.clone()]).is_ok());
    assert!(catalog_at_version(copy_spell, 5).is_err());

    let copy_ability = spell_card(
        vec![stack_spell_or_ability],
        vec![Operation::CopyStackItem {
            source: StackCopySource::Target { slot: 0 },
            target_mode: StackCopyTargetMode::RetainTargetsOnly,
        }],
    );
    assert!(fixture_catalog_v6(vec![copy_ability]).is_ok());

    let copy_wrong_target = spell_card(
        vec![TargetRequirement::Creature],
        vec![Operation::CopyStackItem {
            source: StackCopySource::Target { slot: 0 },
            target_mode: StackCopyTargetMode::Retarget,
        }],
    );
    assert!(fixture_catalog_v6(vec![copy_wrong_target]).is_err());

    let phase_out = spell_card(
        vec![TargetRequirement::Creature],
        vec![Operation::PhaseOutPermanent { target: 0 }],
    );
    assert!(fixture_catalog_v6(vec![phase_out.clone()]).is_ok());
    assert!(catalog_at_version(phase_out, 5).is_err());

    let phase_out_wrong_target = spell_card(
        vec![stack_spell],
        vec![Operation::PhaseOutPermanent { target: 0 }],
    );
    assert!(fixture_catalog_v6(vec![phase_out_wrong_target]).is_err());
}

#[test]
fn unblocked_discard_requires_its_untargeted_private_hand_and_payment_body() {
    use np_program_mechanics::artifacts::instruction::OptionalPaymentCost;
    use np_program_mechanics::artifacts::{ApnapAction, ApnapSelection, ApnapZone};
    use np_program_mechanics::event_spec::{AttackSubject, Cardinality, SourceRoster, Subscription, Timing};

    let unblocked = AbilityKind::Triggered {
        event: TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Unblocked { subject: AttackSubject::Source },
            cardinality: Cardinality::EachMember,
            intervening: None,
            limit: None,
        }),
    };
    let selection = |count, hidden| Operation::ChooseCardsApnap { selection: ApnapSelection {
        players: RecipientRef::DeclaredAttack,
        zone: ApnapZone::Hand,
        predicate: ObjectPredicate { zones: vec![Zone::Hand], ..ObjectPredicate::default() },
        count, count_expr: None, minimum: None, alternative_discard: None,
        hidden, action: ApnapAction::Discard,
    }};
    let wrapped = |count, mandatory| Operation::OfferOptionalPayment {
        payer: RecipientRef::Controller, cost: OptionalPaymentCost::SacrificeSource,
        mandatory, then_body: vec![selection(count, true)], else_body: vec![],
    };
    let card = |operation| permanent_card_with_ability(unblocked.clone(), vec![], vec![operation]);
    assert!(fixture_catalog_v6(vec![card(selection(1, true))]).is_ok());
    assert!(fixture_catalog_v6(vec![card(wrapped(3, false))]).is_ok());
    for bad in [selection(1, false), selection(3, true), wrapped(1, false), wrapped(3, true)] {
        assert!(fixture_catalog_v6(vec![card(bad)]).is_err());
    }
}

#[test]
fn goad_detain_suspect_manifest_top_admission_v6_gates() {
    use np_program_mechanics::artifacts::CapabilityProfile;

    let catalog_at_version = |card: CardDefinition, version: u16| {
        Catalog::from_lowered_card(card, Vec::new(), version, CapabilityProfile::CommanderReview)
    };
    let artifact_perm = TargetRequirement::Object {
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_any: vec![CardType::Artifact],
            ..ObjectPredicate::default()
        },
    };
    let stack_spell = TargetRequirement::StackSpell {
        predicate: None,
        exclude_self: true,
    };

    use np_program_mechanics::artifacts::instruction::GoadCreatureScope;
    use np_program_mechanics::artifacts::{DamageDealtFilter, DamageRecipientFilter, DamageSourceRelation, TriggerEvent};
    use np_program_mechanics::event_spec::{Cardinality, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming};
    let set = |scope| Operation::GoadCreatures { scope };
    let spell = spell_card(vec![], vec![set(GoadCreatureScope::Opponents)]);
    assert!(fixture_catalog_v6(vec![spell.clone()]).is_ok());
    assert!(catalog_at_version(spell, 5).is_err());
    for scope in [GoadCreatureScope::TargetPlayer, GoadCreatureScope::CombatDamageRecipient] {
        assert!(fixture_catalog_v6(vec![spell_card(vec![], vec![set(scope)])]).is_err());
    }
    let landfall = AbilityKind::Triggered {
        event: TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield, cardinality: Cardinality::EachMember,
            limit: None, intervening: None,
            timing: Timing::Zone {
                transition: ZoneTiming::Enter, subject: SubjectRelation::Any,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield], types_all: vec![CardType::Land],
                    controller: ControllerRelation::ContextController, ..ObjectPredicate::default()
                },
                token: None, mana_value_at_most: None, equipped: None,
            },
        }),
    };
    let player_set = |target| permanent_card_with_ability(
        landfall.clone(), vec![target], vec![set(GoadCreatureScope::TargetPlayer)],
    );
    assert!(fixture_catalog_v6(vec![player_set(TargetRequirement::Player)]).is_ok());
    assert!(fixture_catalog_v6(vec![player_set(TargetRequirement::Creature)]).is_err());
    let damage_set = |batch, source_relation| permanent_card_with_ability(AbilityKind::Triggered {
        event: TriggerEvent::DamageDealtFiltered {
            filter: DamageDealtFilter {
                combat_only: Some(true),
                source_relation,
                source_predicate: Some(ObjectPredicate {
                    zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                }),
                recipient: DamageRecipientFilter::Player,
                ..DamageDealtFilter::default()
            },
            batch, limit: None, intervening: None,
        },
    }, vec![], vec![set(GoadCreatureScope::CombatDamageRecipient)]);
    for source in [DamageSourceRelation::ControlledBySourceController, DamageSourceRelation::SourceOrAttached] {
        assert!(fixture_catalog_v6(vec![damage_set(false, source)]).is_ok());
        assert!(fixture_catalog_v6(vec![damage_set(true, source)]).is_err());
    }
    assert!(fixture_catalog_v6(vec![damage_set(false, DamageSourceRelation::Any)]).is_err());

    // Goad: v6 accept (default + rest_of_game), v5 reject, non-creature reject.
    let goad = spell_card(
        vec![TargetRequirement::Creature],
        vec![Operation::Goad {
            target: 0,
            rest_of_game: false,
        }],
    );
    assert!(fixture_catalog_v6(vec![goad.clone()]).is_ok());
    assert!(catalog_at_version(goad, 5).is_err());

    let goad_rest = spell_card(
        vec![TargetRequirement::Creature],
        vec![Operation::Goad {
            target: 0,
            rest_of_game: true,
        }],
    );
    assert!(fixture_catalog_v6(vec![goad_rest]).is_ok());

    let goad_wrong_target = spell_card(
        vec![artifact_perm.clone()],
        vec![Operation::Goad {
            target: 0,
            rest_of_game: false,
        }],
    );
    assert!(fixture_catalog_v6(vec![goad_wrong_target]).is_err());

    // Detain: v6 accept (non-creature permanent), v5 reject, non-permanent reject.
    let detain = spell_card(
        vec![artifact_perm.clone()],
        vec![Operation::Detain { target: 0 }],
    );
    assert!(fixture_catalog_v6(vec![detain.clone()]).is_ok());
    assert!(catalog_at_version(detain, 5).is_err());

    let detain_wrong_target = spell_card(
        vec![stack_spell],
        vec![Operation::Detain { target: 0 }],
    );
    assert!(fixture_catalog_v6(vec![detain_wrong_target]).is_err());

    // Suspect: v6 accept (creature), v5 reject, non-creature reject.
    let suspect = spell_card(
        vec![TargetRequirement::Creature],
        vec![Operation::Suspect { target: 0 }],
    );
    assert!(fixture_catalog_v6(vec![suspect.clone()]).is_ok());
    assert!(catalog_at_version(suspect, 5).is_err());

    let suspect_wrong_target = spell_card(
        vec![artifact_perm],
        vec![Operation::Suspect { target: 0 }],
    );
    assert!(fixture_catalog_v6(vec![suspect_wrong_target]).is_err());

    // ManifestTop: v6 accept (untargeted), v5 reject.
    let manifest = spell_card(vec![], vec![Operation::ManifestTop]);
    assert!(fixture_catalog_v6(vec![manifest.clone()]).is_ok());
    assert!(catalog_at_version(manifest, 5).is_err());

    // ManifestDread: v6 accept (untargeted), v5 reject.
    let manifest_dread = spell_card(vec![], vec![Operation::ManifestDread]);
    assert!(fixture_catalog_v6(vec![manifest_dread.clone()]).is_ok());
    assert!(catalog_at_version(manifest_dread, 5).is_err());

    // ManifestTopAttachSourceAsAura: v6 accept (untargeted), v5 reject.
    let manifest_aura = spell_card(vec![], vec![Operation::ManifestTopAttachSourceAsAura]);
    assert!(fixture_catalog_v6(vec![manifest_aura.clone()]).is_ok());
    assert!(catalog_at_version(manifest_aura, 5).is_err());
}

#[test]
fn block_untap_prohibition_rejects_unrelated_receipts_and_extra_steps() {
    use np_program_mechanics::artifacts::instruction::EventObjectRef;
    use np_program_mechanics::event_spec::{Cardinality, SourceRoster, Subscription, Timing};
    let card = |timing, steps| permanent_card_with_ability(
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield, timing,
                cardinality: Cardinality::EachMember, limit: None, intervening: None,
            }),
        }, vec![],
        vec![Operation::TapEventObject { source: EventObjectRef::BlockCounterpart },
            Operation::ProhibitNextUntapEventObject { source: EventObjectRef::BlockCounterpart, steps }],
    );
    let pair = Timing::BlockPair { attacker: Some(ObjectPredicate {
        zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
        ..ObjectPredicate::default()
    }) };
    assert!(fixture_catalog_v6(vec![card(pair.clone(), 1)]).is_ok());
    assert!(fixture_catalog_v6(vec![card(pair, 2)]).is_err());
    assert!(fixture_catalog_v6(vec![card(Timing::BlockPair { attacker: None }, 1)]).is_err());
}

#[test]
fn attack_group_requires_the_bound_controller_and_trigger_cardinality() {
    use np_program_mechanics::artifacts::action_targets::TargetGroup;
    use np_program_mechanics::artifacts::instruction::MultiTargetCounterAmount;
    use np_program_mechanics::event_spec::{AttackSubject,Cardinality,SourceRoster,Subscription,Timing};
    let mut goad = permanent_card_with_ability(AbilityKind::Triggered {
        event:TriggerEvent::SelfAttacked,
    },vec![],vec![Operation::GoadAttackTargets]);
    goad.abilities[1].target_groups = vec![TargetGroup::attack_history_creatures(false)];
    assert!(fixture_catalog_v6(vec![goad.clone()]).is_ok());
    goad.abilities[1].target_groups = vec![TargetGroup::attack_history_creatures(true)];
    assert!(fixture_catalog_v6(vec![goad]).is_err());
    let counter = |cardinality| {
        let mut card = permanent_card_with_ability(AbilityKind::Triggered {
            event:TriggerEvent::Subscription(Subscription {
                source:SourceRoster::Battlefield, timing:Timing::Attack {subject:AttackSubject::Controlled},
                cardinality, limit:None, intervening:None,
            }),
        },vec![],vec![Operation::AddCountersToTargets {
            targets:vec![],kind:CounterKind::PlusOnePlusOne,count:MultiTargetCounterAmount::Fixed(1),
            support_source_context:None,up_to:None,announced_target_count:true,
        }]);
        card.abilities[1].target_groups=vec![TargetGroup::attack_history_creatures(true)];
        card
    };
    assert!(fixture_catalog_v6(vec![counter(Cardinality::OneOrMore)]).is_ok());
    assert!(fixture_catalog_v6(vec![counter(Cardinality::EachMember)]).is_err());
}

#[test]
fn combat_event_damage_requires_matching_trigger_and_opponents() {
    use np_program_mechanics::event_spec::{Cardinality, SelfCombatDamageRecipient, SourceRoster, Subscription, Timing};
    let triggered = |event, op| permanent_card_with_ability(AbilityKind::Triggered { event }, vec![], vec![op]);
    let hit = |opponents_only| TriggerEvent::Subscription(Subscription {
        source: SourceRoster::Battlefield,
        timing: Timing::SelfCombatDamage { recipient: SelfCombatDamageRecipient::Player, opponents_only },
        cardinality: Cardinality::EachMember, intervening: None, limit: None,
    });
    let repeat = Operation::RepeatCombatDamageToOtherOpponents;
    let attack = Operation::AttackerDamageEachOpponent { amount: 1 };
    assert!(fixture_catalog_v6(vec![triggered(hit(true), repeat.clone())]).is_ok());
    assert!(fixture_catalog_v6(vec![triggered(hit(false), repeat.clone())]).is_err());
    assert!(fixture_catalog_v6(vec![triggered(TriggerEvent::SelfAttacked, repeat)]).is_err());
    assert!(fixture_catalog_v6(vec![triggered(hit(true), attack.clone())]).is_err());
    assert!(fixture_catalog_v6(vec![triggered(TriggerEvent::SelfAttacked, attack)]).is_ok());
}

#[test]
#[ignore = "requires np-card-program Catalog::validate_operation / Operation::requires_v4/v5/v6"]
fn block_counterpart_damage_admits_only_single_pair_subscriptions() {
    use np_program_mechanics::artifacts::CapabilityProfile;
    use np_program_mechanics::event_spec::{Cardinality, SourceRoster, Subscription, Timing};
    let card = |timing, amount| permanent_card_with_ability(
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing,
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        },
        vec![],
        vec![Operation::DamageBlockCounterpart { amount }],
    );
    let mut destroy = card(Timing::BlockPair { attacker: Some(ObjectPredicate {
        zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature], ..Default::default()
    }) }, 1);
    destroy.abilities[1].instructions = vec![Operation::DestroyBlockingPair];
    assert!(fixture_catalog_v6(vec![destroy.clone()]).is_ok());
    destroy.abilities[1].instructions.push(Operation::Draw { amount: 1 });
    assert!(fixture_catalog_v6(vec![destroy]).is_err());
    assert!(fixture_catalog_v6(vec![spell_card(vec![],vec![Operation::DestroyBlockingPair])]).is_err());
    let pair = Timing::BlockCounterpartPair { counterpart: None };
    assert!(fixture_catalog_v6(vec![card(pair.clone(), 3)]).is_ok());
    assert!(fixture_catalog_v6(vec![card(Timing::BecomesBlockedBy {
        blocker: Some(ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Creature],
            ..Default::default()
        }),
    }, 1)]).is_ok());
    assert!(fixture_catalog_v6(vec![card(pair.clone(), 0)]).is_err());
    assert!(fixture_catalog_v6(vec![card(Timing::BecomesBlockedBy { blocker: None }, 1)]).is_err());
    assert!(fixture_catalog_v6(vec![spell_card(vec![], vec![
        Operation::DamageBlockCounterpart { amount: 1 },
    ])]).is_err());
    assert!(Catalog::from_lowered_card(card(pair, 3), vec![], 5, CapabilityProfile::CommanderReview).is_err());
}

#[test]
#[ignore = "requires np-card-program Catalog::validate_operation / Operation::requires_v4/v5/v6"]
fn life_batch_declared_attack_requires_attack_trigger() {
    use np_program_mechanics::artifacts::recipient::{CompanionGain, LifeBatch};

    // Agate-Blade Assassin shape: SelfAttacked with DeclaredAttack loss + controller gain.
    let agate_blade = permanent_card_with_ability(
        AbilityKind::Triggered {
            event: TriggerEvent::SelfAttacked,
        },
        vec![],
        vec![
            Operation::LifeBatch {
                batch: LifeBatch {
                    amount: AmountExpr::Fixed(1),
                    losers: RecipientRef::DeclaredAttack,
                    gain: CompanionGain::None,
                },
            },
            Operation::GainLife { amount: 1 },
        ],
    );
    assert!(fixture_catalog_v6(vec![agate_blade]).is_ok());

    let drain_attack = permanent_card_with_ability(
        AbilityKind::Triggered {
            event: TriggerEvent::SelfAttacked,
        },
        vec![],
        vec![Operation::LifeBatch {
            batch: LifeBatch {
                amount: AmountExpr::Fixed(2),
                losers: RecipientRef::DeclaredAttack,
                gain: CompanionGain::Simultaneous {
                    amount: AmountExpr::Fixed(2),
                    recipient: RecipientRef::Controller,
                },
            },
        }],
    );
    assert!(fixture_catalog_v6(vec![drain_attack]).is_ok());

    // Afflict shape: v6 BecomesBlocked subscription with DeclaredAttack loss.
    let becomes_blocked_loss = permanent_card_with_ability(
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(np_program_mechanics::event_spec::Subscription {
                source: np_program_mechanics::event_spec::SourceRoster::Battlefield,
                timing: np_program_mechanics::event_spec::Timing::BecomesBlocked {
                    subject: np_program_mechanics::event_spec::BecomesBlockedSubject::Controlled,
                },
                cardinality: np_program_mechanics::event_spec::Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        },
        vec![],
        vec![Operation::LifeBatch {
            batch: LifeBatch {
                amount: AmountExpr::Fixed(3),
                losers: RecipientRef::DeclaredAttack,
                gain: CompanionGain::None,
            },
        }],
    );
    assert!(fixture_catalog_v6(vec![becomes_blocked_loss]).is_ok());

    // Legacy self-afflict shape: Timing::Block { subject: SourceBecomesBlocked }.
    let self_becomes_blocked_loss = permanent_card_with_ability(
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(np_program_mechanics::event_spec::Subscription {
                source: np_program_mechanics::event_spec::SourceRoster::Battlefield,
                timing: np_program_mechanics::event_spec::Timing::Block {
                    subject: np_program_mechanics::event_spec::BlockSubject::SourceBecomesBlocked,
                },
                cardinality: np_program_mechanics::event_spec::Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        },
        vec![],
        vec![Operation::LifeBatch {
            batch: LifeBatch {
                amount: AmountExpr::Fixed(2),
                losers: RecipientRef::DeclaredAttack,
                gain: CompanionGain::None,
            },
        }],
    );
    assert!(fixture_catalog_v6(vec![self_becomes_blocked_loss]).is_ok());

    // Per-blocker CR 509.1h shape: Timing::BecomesBlockedBy (Evil Eye / Phyrexian Reaper / Tel-Jilad Wolf).
    let becomes_blocked_by_unfiltered = np_program_mechanics::event_spec::Subscription {
        source: np_program_mechanics::event_spec::SourceRoster::Battlefield,
        timing: np_program_mechanics::event_spec::Timing::BecomesBlockedBy { blocker: None },
        cardinality: np_program_mechanics::event_spec::Cardinality::EachMember,
        limit: None,
        intervening: None,
    };
    assert!(TriggerEvent::Subscription(becomes_blocked_by_unfiltered.clone()).is_closed());
    let evil_eye = permanent_card_with_ability(
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(becomes_blocked_by_unfiltered.clone()),
        },
        vec![],
        vec![Operation::DestroyEventObject {
            ref_kind: np_program_mechanics::artifacts::instruction::EventObjectRef::BlockCounterpart,
            regeneration: np_program_mechanics::artifacts::recipient::RegenerationPolicy::Allowed,
        }],
    );
    assert!(fixture_catalog_v6(vec![evil_eye]).is_ok());

    let green_blocker = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        types_all: vec![CardType::Creature],
        colors_any: vec![ManaColor::Green],
        ..ObjectPredicate::default()
    };
    let becomes_blocked_by_green = np_program_mechanics::event_spec::Subscription {
        source: np_program_mechanics::event_spec::SourceRoster::Battlefield,
        timing: np_program_mechanics::event_spec::Timing::BecomesBlockedBy {
            blocker: Some(green_blocker),
        },
        cardinality: np_program_mechanics::event_spec::Cardinality::EachMember,
        limit: None,
        intervening: None,
    };
    assert!(TriggerEvent::Subscription(becomes_blocked_by_green.clone()).is_closed());
    let phyrexian_reaper = permanent_card_with_ability(
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(becomes_blocked_by_green),
        },
        vec![],
        vec![Operation::DestroyEventObject {
            ref_kind: np_program_mechanics::artifacts::instruction::EventObjectRef::BlockCounterpart,
            regeneration: np_program_mechanics::artifacts::recipient::RegenerationPolicy::Prohibited,
        }],
    );
    assert!(fixture_catalog_v6(vec![phyrexian_reaper]).is_ok());

    let artifact_blocker = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        types_all: vec![CardType::Artifact, CardType::Creature],
        ..ObjectPredicate::default()
    };
    let becomes_blocked_by_artifact = np_program_mechanics::event_spec::Subscription {
        source: np_program_mechanics::event_spec::SourceRoster::Battlefield,
        timing: np_program_mechanics::event_spec::Timing::BecomesBlockedBy {
            blocker: Some(artifact_blocker),
        },
        cardinality: np_program_mechanics::event_spec::Cardinality::EachMember,
        limit: None,
        intervening: None,
    };
    let tel_jilad_wolf = permanent_card_with_ability(
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(becomes_blocked_by_artifact),
        },
        vec![],
        vec![Operation::ModifySource {
            modifier: np_program_mechanics::layer_spec::Modifier {
                power: 3,
                toughness: 3,
                keywords: vec![],
                remove_keywords: vec![],
                protection: vec![],
                granted_abilities: vec![],
            },
        }],
    );
    assert!(fixture_catalog_v6(vec![tel_jilad_wolf]).is_ok());

    // TriggerEvent::Subscriptions admits Block + BecomesBlockedBy as distinct stages.
    let blocks_sub = np_program_mechanics::event_spec::Subscription {
        source: np_program_mechanics::event_spec::SourceRoster::Battlefield,
        timing: np_program_mechanics::event_spec::Timing::Block {
            subject: np_program_mechanics::event_spec::BlockSubject::Source,
        },
        cardinality: np_program_mechanics::event_spec::Cardinality::EachMember,
        limit: None,
        intervening: None,
    };
    assert!(TriggerEvent::Subscriptions(vec![blocks_sub, becomes_blocked_by_unfiltered]).is_closed());

    // Reject non-battlefield blocker predicate.
    let bad_becomes_blocked_by = TriggerEvent::Subscription(np_program_mechanics::event_spec::Subscription {
        source: np_program_mechanics::event_spec::SourceRoster::Battlefield,
        timing: np_program_mechanics::event_spec::Timing::BecomesBlockedBy {
            blocker: Some(ObjectPredicate {
                zones: vec![Zone::Graveyard],
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            }),
        },
        cardinality: np_program_mechanics::event_spec::Cardinality::EachMember,
        limit: None,
        intervening: None,
    });
    assert!(!bad_becomes_blocked_by.is_closed());
    let bad_card = permanent_card_with_ability(
        AbilityKind::Triggered {
            event: bad_becomes_blocked_by,
        },
        vec![],
        vec![Operation::Draw { amount: 1 }],
    );
    assert!(fixture_catalog_v6(vec![bad_card]).is_err());

    // Adjacent reject: non-attack trigger lacks an attack occurrence binding.
    let etb_reject = permanent_card_with_ability(
        AbilityKind::Triggered {
            event: TriggerEvent::SelfEnteredBattlefield,
        },
        vec![],
        vec![Operation::LifeBatch {
            batch: LifeBatch {
                amount: AmountExpr::Fixed(1),
                losers: RecipientRef::DeclaredAttack,
                gain: CompanionGain::None,
            },
        }],
    );
    assert!(fixture_catalog_v6(vec![etb_reject]).is_err());

    // Adjacent reject: spell lacks an attack occurrence binding.
    let spell_reject = spell_card(
        vec![],
        vec![Operation::LifeBatch {
            batch: LifeBatch {
                amount: AmountExpr::Fixed(1),
                losers: RecipientRef::DeclaredAttack,
                gain: CompanionGain::None,
            },
        }],
    );
    assert!(fixture_catalog_v6(vec![spell_reject]).is_err());

    // Adjacent reject: DeclaredAttack is not an admitted companion gain recipient.
    let bad_gain_reject = permanent_card_with_ability(
        AbilityKind::Triggered {
            event: TriggerEvent::SelfAttacked,
        },
        vec![],
        vec![Operation::LifeBatch {
            batch: LifeBatch {
                amount: AmountExpr::Fixed(1),
                losers: RecipientRef::DeclaredAttack,
                gain: CompanionGain::CommittedLoss {
                    recipient: RecipientRef::DeclaredAttack,
                },
            },
        }],
    );
    assert!(fixture_catalog_v6(vec![bad_gain_reject]).is_err());
}

#[test]
fn damage_tap_and_untap_contract_admits_both_independent_slots() {
    let land = TargetRequirement::Object { predicate: ObjectPredicate {
        zones: vec![Zone::Battlefield], types_any: vec![CardType::Land], ..Default::default()
    }};
    let body = vec![Operation::Damage { amount: 4, target: 0 },
        Operation::TapTarget { target: 1 }, Operation::ProhibitNextUntap { target: 1, steps: 1 }];
    let admits = |targets, instructions| fixture_catalog_v6(vec![spell_card(targets, instructions)]).is_ok();
    assert!(admits(vec![TargetRequirement::Creature, land.clone()], body.clone()));
    assert!(!admits(vec![TargetRequirement::Creature, TargetRequirement::Creature], body.clone()));
    let mut wrong = body;
    wrong[2] = Operation::ProhibitNextUntap { target: 0, steps: 1 };
    assert!(!admits(vec![TargetRequirement::Creature, land], wrong));
}

#[test]
fn independent_combat_shields_need_both_creature_targets() {
    use np_program_mechanics::artifacts::instruction::{DamagePreventionKind as Kind, DamagePreventionMode as Mode,
        DamagePreventionSubject as Subject};
    use np_program_mechanics::artifacts::prevention_scope::{DamagePreventionScope, ScopeObjectRef};
    let shield = |subject, scope| Operation::CreateDamagePreventionShield {
        subject, mode: Mode::All, damage_kind: Kind::Combat,
        application_group: None, scope, aftermath: None,
    };
    let outgoing = shield(Subject::Any, Some(DamagePreventionScope {
        source_ref: Some(ScopeObjectRef::Target { slot: 0 }),
        source_characteristics_all: vec!["creature".into()],
        ..Default::default()
    }));
    let body = vec![outgoing.clone(), shield(Subject::Target { slot: 1 }, None)];
    let admits = |targets, instructions| fixture_catalog_v6(vec![spell_card(targets, instructions)]).is_ok();
    let targets = vec![TargetRequirement::Creature, TargetRequirement::Creature];
    assert!(admits(targets.clone(), body.clone()));
    assert!(!admits(vec![TargetRequirement::Creature, TargetRequirement::Player], body));
    assert!(!admits(targets, vec![outgoing, shield(Subject::Target { slot: 0 }, None)]));
}

#[test]
fn counter_then_independent_permanent_clause_requires_two_distinct_slots() {
    use np_program_mechanics::artifacts::instruction::CounterTargetDestination;
    use np_program_mechanics::artifacts::library::{LibraryInstruction, MillPlayer};

    let stack = TargetRequirement::StackSpell { exclude_self: true, predicate: None };
    let land = TargetRequirement::Object { predicate: ObjectPredicate {
        zones: vec![Zone::Battlefield], types_any: vec![CardType::Land],
        ..ObjectPredicate::default()
    }};
    let counter = Operation::CounterStackTarget {
        target: 0, destination: CounterTargetDestination::Graveyard,
    };
    let admits = |targets, operations| {
        fixture_catalog_v6(vec![spell_card(targets, operations)]).is_ok()
    };
    for (domain, tail) in [
        (TargetRequirement::Creature, vec![Operation::ReturnToHand { target: 1 }]),
        (land, vec![
            Operation::Draw { amount: 1 },
            Operation::Library { instruction: LibraryInstruction::Mill {
                count: 3, player: MillPlayer::Controller,
            }},
            Operation::UntapTarget { target: 1 },
        ]),
    ] {
        let body = [vec![counter.clone()], tail].concat();
        assert!(admits(vec![stack.clone(), domain.clone()], body.clone()));
        assert!(!admits(vec![stack.clone(), TargetRequirement::Player], body.clone()));
        assert!(!admits(vec![stack.clone(), domain.clone(), domain.clone()], body.clone()));
        let mut same_slot = body;
        match same_slot.last_mut().unwrap() {
            Operation::ReturnToHand { target } | Operation::UntapTarget { target } => *target = 0,
            _ => unreachable!("fixture ends with a permanent clause"),
        }
        assert!(!admits(vec![stack.clone(), domain], same_slot));
    }
}

#[test]
fn sequence_tap_detain_suspect_admits_multi_target_and_rejects_bad_targets() {
    use np_program_mechanics::artifacts::CapabilityProfile;

    let catalog_at_version = |card: CardDefinition, version: u16| {
        Catalog::from_lowered_card(card, Vec::new(), version, CapabilityProfile::CommanderReview)
    };
    let artifact_perm = TargetRequirement::Object {
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_any: vec![CardType::Artifact],
            ..ObjectPredicate::default()
        },
    };
    let stack_spell = TargetRequirement::StackSpell {
        exclude_self: true,
        predicate: None,
    };

    // TapTarget sequence: 2 permanent targets accepted in v6, rejected in v5.
    let tap_two = spell_card(
        vec![artifact_perm.clone(), TargetRequirement::Creature],
        vec![Operation::Sequence {
            body: vec![
                Operation::TapTarget { target: 0 },
                Operation::TapTarget { target: 1 },
            ],
        }],
    );
    assert!(fixture_catalog_v6(vec![tap_two.clone()]).is_ok());
    assert!(catalog_at_version(tap_two, 5).is_err());

    // Adjacent reject: TapTarget sequence with missing target slot or stack target.
    let tap_missing = spell_card(
        vec![TargetRequirement::Creature],
        vec![Operation::Sequence {
            body: vec![
                Operation::TapTarget { target: 0 },
                Operation::TapTarget { target: 1 },
            ],
        }],
    );
    assert!(fixture_catalog_v6(vec![tap_missing]).is_err());

    let tap_stack = spell_card(
        vec![stack_spell.clone()],
        vec![Operation::Sequence {
            body: vec![Operation::TapTarget { target: 0 }],
        }],
    );
    assert!(fixture_catalog_v6(vec![tap_stack]).is_err());

    // Detain sequence: 2 permanent targets accepted in v6, rejected for stack spell.
    let detain_two = spell_card(
        vec![artifact_perm.clone(), TargetRequirement::Creature],
        vec![Operation::Sequence {
            body: vec![
                Operation::Detain { target: 0 },
                Operation::Detain { target: 1 },
            ],
        }],
    );
    assert!(fixture_catalog_v6(vec![detain_two]).is_ok());

    let detain_stack = spell_card(
        vec![artifact_perm.clone(), stack_spell],
        vec![Operation::Sequence {
            body: vec![
                Operation::Detain { target: 0 },
                Operation::Detain { target: 1 },
            ],
        }],
    );
    assert!(fixture_catalog_v6(vec![detain_stack]).is_err());

    // Suspect sequence: 2 creatures accepted in v6, non-creature rejected.
    let suspect_two = spell_card(
        vec![TargetRequirement::Creature, TargetRequirement::Creature],
        vec![Operation::Sequence {
            body: vec![
                Operation::Suspect { target: 0 },
                Operation::Suspect { target: 1 },
            ],
        }],
    );
    assert!(fixture_catalog_v6(vec![suspect_two]).is_ok());

    let suspect_artifact = spell_card(
        vec![TargetRequirement::Creature, artifact_perm],
        vec![Operation::Sequence {
            body: vec![
                Operation::Suspect { target: 0 },
                Operation::Suspect { target: 1 },
            ],
        }],
    );
    assert!(fixture_catalog_v6(vec![suspect_artifact]).is_err());
}

#[test]
fn prohibit_next_untap_accepts_permanents_and_rejects_invalid_targets_or_steps() {
    use np_program_mechanics::artifacts::CapabilityProfile;

    let catalog_at_version = |card: CardDefinition, version: u16| {
        Catalog::from_lowered_card(card, Vec::new(), version, CapabilityProfile::CommanderReview)
    };
    let land_perm = TargetRequirement::Object {
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_any: vec![CardType::Land],
            ..ObjectPredicate::default()
        },
    };
    let nonland_perm = TargetRequirement::Object {
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_none: vec![CardType::Land],
            ..ObjectPredicate::default()
        },
    };

    // Stensia Innkeeper shape: ETB trigger on opponent land.
    let innkeeper = permanent_card_with_ability(
        AbilityKind::Triggered {
            event: TriggerEvent::SelfEnteredBattlefield,
        },
        vec![land_perm.clone()],
        vec![
            Operation::TapTarget { target: 0 },
            Operation::ProhibitNextUntap {
                target: 0,
                steps: 1,
            },
        ],
    );
    assert!(fixture_catalog_v6(vec![innkeeper.clone()]).is_ok());
    assert!(catalog_at_version(innkeeper, 5).is_err());

    // Ojutai shape: nonland permanent with steps = 2 also admitted in v6.
    let ojutai = permanent_card_with_ability(
        AbilityKind::Triggered {
            event: TriggerEvent::SelfAttacked,
        },
        vec![nonland_perm],
        vec![
            Operation::TapTarget { target: 0 },
            Operation::ProhibitNextUntap {
                target: 0,
                steps: 2,
            },
        ],
    );
    assert!(fixture_catalog_v6(vec![ojutai]).is_ok());

    // Adjacent rejects: player target and unsupported step count (3).
    let player_target = spell_card(
        vec![TargetRequirement::OpponentPlayer],
        vec![Operation::ProhibitNextUntap {
            target: 0,
            steps: 1,
        }],
    );
    assert!(fixture_catalog_v6(vec![player_target]).is_err());

    let bad_steps = spell_card(
        vec![land_perm],
        vec![Operation::ProhibitNextUntap {
            target: 0,
            steps: 3,
        }],
    );
    assert!(fixture_catalog_v6(vec![bad_steps]).is_err());
}

#[test]
fn sequence_tap_and_prohibit_next_untap_admits_multi_target_and_rejects_bad_shapes() {
    use np_program_mechanics::artifacts::CapabilityProfile;

    let catalog_at_version = |card: CardDefinition, version: u16| {
        Catalog::from_lowered_card(card, Vec::new(), version, CapabilityProfile::CommanderReview)
    };
    let land_perm = TargetRequirement::Object {
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_any: vec![CardType::Land],
            ..ObjectPredicate::default()
        },
    };

    // Two-target Snow Day / tap_targets[prohibit_next_untap] shape in Sequence.
    let tap_and_freeze_two = spell_card(
        vec![land_perm, TargetRequirement::Creature],
        vec![Operation::Sequence {
            body: vec![
                Operation::TapTarget { target: 0 },
                Operation::ProhibitNextUntap {
                    target: 0,
                    steps: 1,
                },
                Operation::TapTarget { target: 1 },
                Operation::ProhibitNextUntap {
                    target: 1,
                    steps: 1,
                },
            ],
        }],
    );
    assert!(fixture_catalog_v6(vec![tap_and_freeze_two.clone()]).is_ok());
    assert!(catalog_at_version(tap_and_freeze_two, 5).is_err());

    // Single-target Sequence with steps = 2 also admitted in v6.
    let freeze_two_steps = spell_card(
        vec![TargetRequirement::Creature],
        vec![Operation::Sequence {
            body: vec![
                Operation::TapTarget { target: 0 },
                Operation::ProhibitNextUntap {
                    target: 0,
                    steps: 2,
                },
            ],
        }],
    );
    assert!(fixture_catalog_v6(vec![freeze_two_steps]).is_ok());

    // Adjacent rejects: invalid step counts (0 and 3), player target, missing slot, 5 targets.
    for bad_steps in [0, 3] {
        let bad = spell_card(
            vec![TargetRequirement::Creature],
            vec![Operation::Sequence {
                body: vec![
                    Operation::TapTarget { target: 0 },
                    Operation::ProhibitNextUntap {
                        target: 0,
                        steps: bad_steps,
                    },
                ],
            }],
        );
        assert!(fixture_catalog_v6(vec![bad]).is_err());
    }

    let player_target = spell_card(
        vec![TargetRequirement::OpponentPlayer],
        vec![Operation::Sequence {
            body: vec![Operation::ProhibitNextUntap {
                target: 0,
                steps: 1,
            }],
        }],
    );
    assert!(fixture_catalog_v6(vec![player_target]).is_err());

    let missing_slot = spell_card(
        vec![TargetRequirement::Creature],
        vec![Operation::Sequence {
            body: vec![
                Operation::TapTarget { target: 0 },
                Operation::ProhibitNextUntap {
                    target: 1,
                    steps: 1,
                },
            ],
        }],
    );
    assert!(fixture_catalog_v6(vec![missing_slot]).is_err());

    let five_targets = spell_card(
        vec![
            TargetRequirement::Creature,
            TargetRequirement::Creature,
            TargetRequirement::Creature,
            TargetRequirement::Creature,
            TargetRequirement::Creature,
        ],
        vec![Operation::Sequence {
            body: vec![
                Operation::ProhibitNextUntap {
                    target: 0,
                    steps: 1,
                },
                Operation::ProhibitNextUntap {
                    target: 1,
                    steps: 1,
                },
                Operation::ProhibitNextUntap {
                    target: 2,
                    steps: 1,
                },
                Operation::ProhibitNextUntap {
                    target: 3,
                    steps: 1,
                },
                Operation::ProhibitNextUntap {
                    target: 4,
                    steps: 1,
                },
            ],
        }],
    );
    assert!(fixture_catalog_v6(vec![five_targets]).is_err());
}

#[test]
fn create_token_variants_admit_announced_player_target_and_reject_adjacent() {
    use np_program_mechanics::artifacts::CapabilityProfile;
    use np_program_mechanics::artifacts::instruction::CopySpecOrigin;

    let catalog_at_version = |card: CardDefinition, tokens: Vec<TokenDefinition>, version: u16| {
        Catalog::from_lowered_card(card, tokens, version, CapabilityProfile::CommanderReview)
    };
    let token_id = format!("token:{SPELL_ID}:spell:0");
    let token = TokenDefinition {
        id: token_id.clone(),
        parent_card: SPELL_ID.into(),
        parent_ability: format!("{SPELL_ID}:spell"),
        instruction_path: None,
        definition_sha256: String::new(),
        name: "Bear".into(),
        card_types: vec![CardType::Creature],
        subtypes: vec!["bear".into()],
        colors: vec![],
        power: Some(2),
        toughness: Some(2),
        keywords: vec![],
        abilities: vec![],
        legendary: false,
    };

    // CreateToken -> AnnouncedTarget { slot: 0 } (v6 ok, v5 err, creature target err).
    let token_for_opp = spell_card(
        vec![TargetRequirement::OpponentPlayer],
        vec![Operation::CreateToken {
            token: token_id.clone(),
            count: 1,
            recipient: Some(RecipientRef::AnnouncedTarget { slot: 0 }),
            tapped: false,
            attacking: false,
            cleanup: None,
        }],
    );
    assert!(fixture_catalog_v6_with_tokens(vec![token_for_opp.clone()], vec![token.clone()]).is_ok());
    assert!(catalog_at_version(token_for_opp, vec![token.clone()], 5).is_err());

    let token_for_creature = spell_card(
        vec![TargetRequirement::Creature],
        vec![Operation::CreateToken {
            token: token_id.clone(),
            count: 1,
            recipient: Some(RecipientRef::AnnouncedTarget { slot: 0 }),
            tapped: false,
            attacking: false,
            cleanup: None,
        }],
    );
    assert!(fixture_catalog_v6_with_tokens(vec![token_for_creature], vec![token.clone()]).is_err());

    // CreateToken inside Sequence with AnnouncedTarget { slot: 0 }.
    let seq_path = np_program_mechanics::artifacts::instruction_path::InstructionPath::flat(0)
        .unwrap()
        .child(
            np_program_mechanics::artifacts::instruction_path::InstructionBranch::Sequence,
            0,
        )
        .unwrap();
    let mut seq_token = token.clone();
    seq_token.id =
        np_program_mechanics::artifacts::derivative_address::derivative_id(&format!("{SPELL_ID}:spell"), &seq_path).unwrap();
    seq_token.instruction_path = Some(seq_path);
    let token_in_seq = spell_card(
        vec![TargetRequirement::Player],
        vec![Operation::Sequence {
            body: vec![Operation::CreateToken {
                token: seq_token.id.clone(),
                count: 1,
                recipient: Some(RecipientRef::AnnouncedTarget { slot: 0 }),
                tapped: false,
                attacking: false,
                cleanup: None,
            }],
        }],
    );
    assert!(fixture_catalog_v6_with_tokens(vec![token_in_seq], vec![seq_token]).is_ok());

    // CreateTokenAmount -> AnnouncedTarget { slot: 0 } (ok) and missing slot (err).
    let token_amount_ok = spell_card(
        vec![TargetRequirement::Player],
        vec![Operation::CreateTokenAmount {
            token: token_id.clone(),
            amount: AmountExpr::Fixed(2),
            recipient: Some(RecipientRef::AnnouncedTarget { slot: 0 }),
            tapped: false,
            attacking: false,
            cleanup: None,
        }],
    );
    assert!(fixture_catalog_v6_with_tokens(vec![token_amount_ok], vec![token.clone()]).is_ok());

    let token_amount_missing = spell_card(
        vec![TargetRequirement::Player],
        vec![Operation::CreateTokenAmount {
            token: token_id,
            amount: AmountExpr::Fixed(2),
            recipient: Some(RecipientRef::AnnouncedTarget { slot: 1 }),
            tapped: false,
            attacking: false,
            cleanup: None,
        }],
    );
    assert!(fixture_catalog_v6_with_tokens(vec![token_amount_missing], vec![token]).is_err());

    // CreateTokenCopy: target creature at slot 0, recipient player at slot 1 (ok).
    let copy_to_player = spell_card(
        vec![TargetRequirement::Creature, TargetRequirement::OpponentPlayer],
        vec![Operation::CreateTokenCopy {
            target: 0,
            amount: AmountExpr::Fixed(1),
            recipient: Some(RecipientRef::AnnouncedTarget { slot: 1 }),
            tapped: false,
            attacking: false,
            cleanup: None,
            origin: CopySpecOrigin::Target,
            copy_exception: None,
            temporary_keywords: vec![],
            keyword_duration: None,
        }],
    );
    assert!(fixture_catalog_v6(vec![copy_to_player]).is_ok());

    // Adjacent reject: CreateTokenCopy with same slot for permanent and player recipient.
    let copy_same_slot = spell_card(
        vec![TargetRequirement::Creature],
        vec![Operation::CreateTokenCopy {
            target: 0,
            amount: AmountExpr::Fixed(1),
            recipient: Some(RecipientRef::AnnouncedTarget { slot: 0 }),
            tapped: false,
            attacking: false,
            cleanup: None,
            origin: CopySpecOrigin::Target,
            copy_exception: None,
            temporary_keywords: vec![],
            keyword_duration: None,
        }],
    );
    assert!(fixture_catalog_v6(vec![copy_same_slot]).is_err());
}

#[test]
fn wave7f_life_batch_target_controller_shuffle_and_destroy_owner_life() {
    use np_program_mechanics::artifacts::CapabilityProfile;
    use np_program_mechanics::artifacts::instruction::CounterTargetDestination;
    use np_program_mechanics::artifacts::recipient::{CompanionGain, LifeBatch};

    let catalog_at_version = |card: CardDefinition, version: u16| {
        Catalog::from_lowered_card(card, Vec::new(), version, CapabilityProfile::CommanderReview)
    };
    let stack_spell = TargetRequirement::StackSpell {
        exclude_self: true,
        predicate: None,
    };
    let artifact_or_enchantment = TargetRequirement::Object {
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_any: vec![CardType::Artifact, CardType::Enchantment],
            ..ObjectPredicate::default()
        },
    };
    let graveyard_creature = TargetRequirement::Object {
        predicate: ObjectPredicate {
            zones: vec![Zone::Graveyard],
            types_any: vec![CardType::Creature],
            ..ObjectPredicate::default()
        },
    };

    // 1. LifeBatch with TargetController after Destroy (v6 ok, v5 err).
    let destroy_then_lose = spell_card(
        vec![TargetRequirement::Creature],
        vec![
            Operation::Destroy { target: 0 },
            Operation::LifeBatch {
                batch: LifeBatch {
                    amount: AmountExpr::Fixed(2),
                    losers: RecipientRef::TargetController { slot: 0 },
                    gain: CompanionGain::None,
                },
            },
        ],
    );
    assert!(fixture_catalog_v6(vec![destroy_then_lose.clone()]).is_ok());
    assert!(catalog_at_version(destroy_then_lose, 5).is_err());

    // LifeBatch with TargetController after CounterStackTarget (Undermine / Countersquall shape).
    let counter_then_lose = spell_card(
        vec![stack_spell.clone()],
        vec![
            Operation::CounterStackTarget {
                target: 0,
                destination: CounterTargetDestination::Graveyard,
            },
            Operation::LifeBatch {
                batch: LifeBatch {
                    amount: AmountExpr::Fixed(3),
                    losers: RecipientRef::TargetController { slot: 0 },
                    gain: CompanionGain::None,
                },
            },
        ],
    );
    assert!(fixture_catalog_v6(vec![counter_then_lose]).is_ok());

    // Adjacent reject: standalone TargetController LifeBatch without preceding destroy/exile/counter.
    let standalone_tc_life = spell_card(
        vec![TargetRequirement::Creature],
        vec![Operation::LifeBatch {
            batch: LifeBatch {
                amount: AmountExpr::Fixed(2),
                losers: RecipientRef::TargetController { slot: 0 },
                gain: CompanionGain::None,
            },
        }],
    );
    assert!(fixture_catalog_v6(vec![standalone_tc_life]).is_err());

    // Adjacent reject: TargetController LifeBatch must not target a player.
    let player_tc_life = spell_card(
        vec![TargetRequirement::OpponentPlayer],
        vec![Operation::LifeBatch {
            batch: LifeBatch {
                amount: AmountExpr::Fixed(2),
                losers: RecipientRef::TargetController { slot: 0 },
                gain: CompanionGain::None,
            },
        }],
    );
    assert!(fixture_catalog_v6(vec![player_tc_life]).is_err());

    // Adjacent reject: AnnouncedTarget LifeBatch still rejects permanent and stack targets.
    let announced_on_creature = spell_card(
        vec![TargetRequirement::Creature],
        vec![Operation::LifeBatch {
            batch: LifeBatch {
                amount: AmountExpr::Fixed(2),
                losers: RecipientRef::AnnouncedTarget { slot: 0 },
                gain: CompanionGain::None,
            },
        }],
    );
    assert!(fixture_catalog_v6(vec![announced_on_creature]).is_err());

    let announced_on_stack = spell_card(
        vec![stack_spell],
        vec![Operation::LifeBatch {
            batch: LifeBatch {
                amount: AmountExpr::Fixed(2),
                losers: RecipientRef::AnnouncedTarget { slot: 0 },
                gain: CompanionGain::None,
            },
        }],
    );
    assert!(fixture_catalog_v6(vec![announced_on_stack]).is_err());

    // 2. Standalone ShuffleTargetIntoOwnerLibrary (Deglamer shape: v6 spell/trigger ok, v5 err, graveyard err).
    let deglamer = spell_card(
        vec![artifact_or_enchantment.clone()],
        vec![Operation::ShuffleTargetIntoOwnerLibrary { target: 0 }],
    );
    assert!(fixture_catalog_v6(vec![deglamer.clone()]).is_ok());
    assert!(catalog_at_version(deglamer, 5).is_err());

    let trigger_shuffle = permanent_card_with_ability(
        AbilityKind::Triggered {
            event: TriggerEvent::SelfEnteredBattlefield,
        },
        vec![artifact_or_enchantment.clone()],
        vec![Operation::ShuffleTargetIntoOwnerLibrary { target: 0 }],
    );
    assert!(fixture_catalog_v6(vec![trigger_shuffle]).is_ok());

    let exiled = TargetRequirement::face_up_exiled_card();
    let make_exile_shuffle = |event, target| permanent_card_with_ability(
        AbilityKind::Triggered { event },
        vec![exiled.clone()],
        vec![Operation::ShuffleTargetIntoOwnerLibrary { target }],
    );
    assert!(fixture_catalog_v6(vec![
        make_exile_shuffle(TriggerEvent::SelfEnteredBattlefield, 0),
    ]).is_ok());
    assert!(fixture_catalog_v6(vec![
        make_exile_shuffle(TriggerEvent::SelfAttacked, 0),
    ]).is_err());
    assert!(fixture_catalog_v6(vec![
        make_exile_shuffle(TriggerEvent::SelfEnteredBattlefield, 1),
    ]).is_err());

    let graveyard_shuffle = spell_card(
        vec![graveyard_creature],
        vec![Operation::ShuffleTargetIntoOwnerLibrary { target: 0 }],
    );
    assert!(fixture_catalog_v6(vec![graveyard_shuffle]).is_err());

    let shuffle_bad_followup = spell_card(
        vec![artifact_or_enchantment],
        vec![
            Operation::ShuffleTargetIntoOwnerLibrary { target: 0 },
            Operation::GainLife { amount: 2 },
        ],
    );
    assert!(fixture_catalog_v6(vec![shuffle_bad_followup]).is_err());

    for (amount, valid) in [(2, true), (1, false)] {
        let owner_draw = spell_card(
            vec![TargetRequirement::Object {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_none: vec![CardType::Land],
                    ..ObjectPredicate::default()
                },
            }],
            vec![
                Operation::ShuffleTargetIntoOwnerLibrary { target: 0 },
                Operation::DrawFor { amount, recipient: RecipientRef::TargetOwner { slot: 0 } },
            ],
        );
        assert_eq!(fixture_catalog_v6(vec![owner_draw]).is_ok(), valid);
    }

    // 3. Destroy + GainLifeAmount { Fixed, TargetOwner } (Misfortune's Gain / Path of Peace shape).
    let path_of_peace = spell_card(
        vec![TargetRequirement::Creature],
        vec![
            Operation::Destroy { target: 0 },
            Operation::GainLifeAmount {
                amount: AmountExpr::Fixed(4),
                recipient: RecipientRef::TargetOwner { slot: 0 },
            },
        ],
    );
    assert!(fixture_catalog_v6(vec![path_of_peace.clone()]).is_ok());
    assert!(catalog_at_version(path_of_peace, 5).is_err());

    // Adjacent reject: zero fixed amount and mismatched slot.
    let zero_life_destroy = spell_card(
        vec![TargetRequirement::Creature],
        vec![
            Operation::Destroy { target: 0 },
            Operation::GainLifeAmount {
                amount: AmountExpr::Fixed(0),
                recipient: RecipientRef::TargetOwner { slot: 0 },
            },
        ],
    );
    assert!(fixture_catalog_v6(vec![zero_life_destroy]).is_err());

    let wrong_slot_destroy = spell_card(
        vec![TargetRequirement::Creature],
        vec![
            Operation::Destroy { target: 0 },
            Operation::GainLifeAmount {
                amount: AmountExpr::Fixed(4),
                recipient: RecipientRef::TargetOwner { slot: 1 },
            },
        ],
    );
    assert!(fixture_catalog_v6(vec![wrong_slot_destroy]).is_err());
}

#[test]
fn wave8_admission_widenings_positive_reject_and_prev6_gates() {
    use np_program_mechanics::artifacts::CapabilityProfile;
    use np_program_mechanics::artifacts::CombatStateFilter;
    use np_program_mechanics::artifacts::action_targets::{
        TargetCount, TargetDivision, TargetDivisionKind, TargetDivisionTotal, TargetGroup,
        TargetGroupId,
    };
    use np_program_mechanics::artifacts::activation::{ActivationAccess, ActivationCost, ActivationSpec};
    use np_program_mechanics::artifacts::activation_requirements::ActivationRequirements;
    use np_program_mechanics::artifacts::allocated_damage::AllocatedDamage;
    use np_program_mechanics::artifacts::cost::CostSpec;
    use np_program_mechanics::artifacts::instruction::{
        CopySpecOrigin, CounterTargetDestination, DamagePreventionKind, DamagePreventionMode,
        DamagePreventionSubject, PublicZoneRelationAxis, PublicZoneSeatScope,
        PublicZoneSelection, TokenCleanup, TokenCopyException, TokenKeywordDuration,
    };
    use np_program_mechanics::artifacts::instruction_path::EffectCondition;
    use np_program_mechanics::artifacts::recipient::{CompanionGain, LifeBatch};
    use np_program_mechanics::artifacts::trigger::PlayerRelation;
    use np_program_mechanics::event_spec::{AttackSubject, Cardinality, SourceRoster, Subscription, Timing};

    let catalog_at_version = |card: CardDefinition, version: u16| {
        Catalog::from_lowered_card(card, Vec::new(), version, CapabilityProfile::CommanderReview)
    };
    let controlled_creature = TargetRequirement::Object {
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::ContextController,
            types_all: vec![CardType::Creature],
            ..ObjectPredicate::default()
        },
    };
    let priority_equip = |access: ActivationAccess, timing: ActivationTiming, tap_source: bool| {
        AbilityKind::Activated {
            activation: ActivationSpec {
                access,
                timing,
                cost: ActivationCost {
                    mana: ManaCost {
                        generic: 0,
                        colored: [0, 0, 0, 2, 0, 0],
                    },
                    tap_source,
                    untap_source: false,
                    sacrifice_source: false,
                    exile_source: false,
                    discard_source: false,
                    life_payment: 0,
                    loyalty_delta: None,
                    crew_power: None,
                    energy_payment: 0,
                    selected_cost: None,
                    station: None,
                },
                result: ActivationResult::Stack,
                spend_restriction: None,
                requirements: ActivationRequirements::default(),
            },
        }
    };

    // 1. AttachSource: instant-speed equip + non-ETB trigger (V6 ok, V5 err, bad tap/access err).
    let equipment_with = |kind: AbilityKind,
                          targets: Vec<TargetRequirement>,
                          instructions: Vec<Operation>| {
        let mut card = permanent_card_with_ability(kind, targets.clone(), instructions);
        card.card_types = vec![CardType::Artifact];
        card.subtypes = vec!["equipment".to_string()];
        card.power = None;
        card.toughness = None;
        card.abilities.push(AbilityDefinition {
            id: format!("{SPELL_ID}:equip"),
            kind: AbilityKind::Activated {
                activation: ActivationSpec {
                    access: ActivationAccess::BattlefieldController,
                    timing: ActivationTiming::Sorcery,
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
                        loyalty_delta: None,
                        crew_power: None,
                        energy_payment: 0,
                        selected_cost: None,
                        station: None,
                    },
                    result: ActivationResult::Stack,
                    spend_restriction: None,
                    requirements: ActivationRequirements::default(),
                },
            },
            targets: vec![controlled_creature.clone()],
            instructions: vec![Operation::AttachSource { target: 0 }],
            costs: None,
            modes: vec![],
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: vec![],
        });
        card
    };
    let instant_equip = equipment_with(
        priority_equip(
            ActivationAccess::BattlefieldController,
            ActivationTiming::Priority,
            false,
        ),
        vec![controlled_creature.clone()],
        vec![Operation::AttachSource { target: 0 }],
    );
    assert!(fixture_catalog_v6(vec![instant_equip.clone()]).is_ok());
    assert!(catalog_at_version(instant_equip, 5).is_err());

    let controlled_planeswalker = TargetRequirement::Object {
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Planeswalker],
            controller: ControllerRelation::ContextController,
            ..ObjectPredicate::default()
        },
    };
    let equip_planeswalker = equipment_with(
        priority_equip(
            ActivationAccess::BattlefieldController,
            ActivationTiming::Sorcery,
            false,
        ),
        vec![controlled_planeswalker],
        vec![Operation::AttachSource { target: 0 }],
    );
    assert!(fixture_catalog_v6(vec![equip_planeswalker.clone()]).is_ok());
    assert!(catalog_at_version(equip_planeswalker, 5).is_err());

    let tap_instant_equip = equipment_with(
        priority_equip(
            ActivationAccess::BattlefieldController,
            ActivationTiming::Priority,
            true,
        ),
        vec![controlled_creature.clone()],
        vec![Operation::AttachSource { target: 0 }],
    );
    assert!(fixture_catalog_v6(vec![tap_instant_equip]).is_err());

    let hand_instant_equip = equipment_with(
        priority_equip(
            ActivationAccess::HandOwner,
            ActivationTiming::Priority,
            false,
        ),
        vec![controlled_creature.clone()],
        vec![Operation::AttachSource { target: 0 }],
    );
    assert!(fixture_catalog_v6(vec![hand_instant_equip]).is_err());

    let trigger_attach = equipment_with(
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Attack {
                    subject: AttackSubject::Controlled,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        },
        vec![controlled_creature.clone()],
        vec![Operation::AttachSource { target: 0 }],
    );
    assert!(fixture_catalog_v6(vec![trigger_attach.clone()]).is_ok());
    assert!(catalog_at_version(trigger_attach, 5).is_err());

    // 2. MovePublicZoneSet::Filtered Graveyard -> Hand with Owner axis (V6 ok, V5 err, exclude_source/controller err).
    let gy_to_hand = |axis: PublicZoneRelationAxis, exclude_source: bool| {
        spell_card(
            vec![],
            vec![Operation::MovePublicZoneSet {
                selection: PublicZoneSelection::Filtered {
                    origin: Zone::Graveyard,
                    destination: Zone::Hand,
                    axis,
                    scope: PublicZoneSeatScope::Actor,
                    exclude_source,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Graveyard],
                        types_all: vec![CardType::Enchantment],
                        ..ObjectPredicate::default()
                    },
                    battlefield_controller: None,
                    battlefield_tapped: false,
                },
            }],
        )
    };
    let chimes = gy_to_hand(PublicZoneRelationAxis::Owner, false);
    assert!(fixture_catalog_v6(vec![chimes.clone()]).is_ok());
    assert!(catalog_at_version(chimes, 5).is_err());
    assert!(fixture_catalog_v6(vec![gy_to_hand(PublicZoneRelationAxis::Owner, true)]).is_err());
    assert!(fixture_catalog_v6(vec![gy_to_hand(PublicZoneRelationAxis::Controller, false)]).is_err());

    // 3. AllocatedDamage with battlefield_creature Object target group (V6 ok, V5 err, noncreature Object err).
    let alloc_card = |predicate: ObjectPredicate| {
        let mut card = spell_card(
            vec![],
            vec![Operation::AllocatedDamage {
                allocation: AllocatedDamage::Split {
                    group: TargetGroupId(0),
                    total: 3,
                },
            }],
        );
        card.abilities[0].target_groups = vec![TargetGroup {
            id: TargetGroupId(0),
            requirement: TargetRequirement::Object { predicate },
            count: TargetCount::Range {
                minimum: 1,
                maximum: 3,
            },
            division: None,
            division_spec: Some(TargetDivision {
                kind: TargetDivisionKind::Damage,
                total: TargetDivisionTotal::Fixed(3),
                min_per_target: 1,
            }),
            distinct_controllers: false,
            same_owner: false,
            globally_distinct: false,
            different_from_groups: vec![],
            same_player_group: None,
            shared_permanent_type_group: None,
            activation_opponent_comparison: None,
        }];
        card
    };
    let flying_creatures = alloc_card(ObjectPredicate {
        zones: vec![Zone::Battlefield],
        types_all: vec![CardType::Creature],
        keywords_all: vec![Keyword::Flying],
        ..ObjectPredicate::default()
    });
    assert!(fixture_catalog_v6(vec![flying_creatures.clone()]).is_ok());
    assert!(catalog_at_version(flying_creatures, 5).is_err());
    let noncreature_group = alloc_card(ObjectPredicate {
        zones: vec![Zone::Battlefield],
        types_any: vec![CardType::Artifact],
        ..ObjectPredicate::default()
    });
    assert!(fixture_catalog_v6(vec![noncreature_group]).is_err());

    // 4. PaidKicker V6 child operations + Sequence PlaceCountersOnSet (V6 ok, V5 err, nested cond err).
    let kicker_damage = |then_body: Vec<Operation>, else_body: Vec<Operation>| {
        let mut card = spell_card(
            vec![TargetRequirement::AnyTarget],
            vec![Operation::Conditional {
                condition: EffectCondition::PaidKicker,
                then_body,
                else_body,
            }],
        );
        card.abilities[0].costs = Some(CostSpec {
            objects: vec![],
            x_units: 0,
            kicker: Some(ManaCost {
                generic: 2,
                colored: [0; 6],
            }),
            addons: vec![],
            payment_modifiers: vec![],
            extended_mana: None,
            ..Default::default()
        });
        card
    };
    let roil = kicker_damage(
        vec![Operation::Damage {
            amount: 5,
            target: 0,
        }],
        vec![Operation::Damage {
            amount: 3,
            target: 0,
        }],
    );
    assert!(fixture_catalog_v6(vec![roil.clone()]).is_ok());
    assert!(catalog_at_version(roil, 5).is_err());
    let nested_kicker = kicker_damage(
        vec![Operation::Conditional {
            condition: EffectCondition::PaidKicker,
            then_body: vec![Operation::Draw { amount: 1 }],
            else_body: vec![],
        }],
        vec![],
    );
    assert!(fixture_catalog_v6(vec![nested_kicker]).is_err());

    let seq_counters = spell_card(
        vec![],
        vec![Operation::Sequence {
            body: vec![
                Operation::PlaceCountersOnSet {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_all: vec![CardType::Creature],
                        ..ObjectPredicate::default()
                    },
                    kind: CounterKind::PlusOnePlusOne,
                    count: 1,
                },
                Operation::PlaceCountersOnSet {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_all: vec![CardType::Planeswalker],
                        ..ObjectPredicate::default()
                    },
                    kind: CounterKind::Loyalty,
                    count: 1,
                },
            ],
        }],
    );
    assert!(fixture_catalog_v6(vec![seq_counters.clone()]).is_ok());
    assert!(catalog_at_version(seq_counters, 5).is_err());

    // 5. TargetController after Damage (Rakdos Ickspitter ok V6, V5 err; ReturnToHand stays rejected).
    let ickspitter = permanent_card_with_ability(
        AbilityKind::Activated {
            activation: ActivationSpec {
                access: ActivationAccess::BattlefieldController,
                timing: ActivationTiming::Priority,
                cost: ActivationCost {
                    mana: ManaCost {
                        generic: 0,
                        colored: [0; 6],
                    },
                    tap_source: true,
                    untap_source: false,
                    sacrifice_source: false,
                    exile_source: false,
                    discard_source: false,
                    life_payment: 0,
                    loyalty_delta: None,
                    crew_power: None,
                    energy_payment: 0,
                    selected_cost: None,
                    station: None,
                },
                result: ActivationResult::Stack,
                spend_restriction: None,
                requirements: ActivationRequirements::default(),
            },
        },
        vec![TargetRequirement::Creature],
        vec![
            Operation::Damage {
                amount: 1,
                target: 0,
            },
            Operation::LifeBatch {
                batch: LifeBatch {
                    amount: AmountExpr::Fixed(1),
                    losers: RecipientRef::TargetController { slot: 0 },
                    gain: CompanionGain::None,
                },
            },
        ],
    );
    assert!(fixture_catalog_v6(vec![ickspitter.clone()]).is_ok());
    assert!(catalog_at_version(ickspitter, 5).is_err());
    let vapor_snag = spell_card(
        vec![TargetRequirement::Creature],
        vec![
            Operation::ReturnToHand { target: 0 },
            Operation::LifeBatch {
                batch: LifeBatch {
                    amount: AmountExpr::Fixed(1),
                    losers: RecipientRef::TargetController { slot: 0 },
                    gain: CompanionGain::None,
                },
            },
        ],
    );
    assert!(fixture_catalog_v6(vec![vapor_snag.clone()]).is_ok());
    assert!(catalog_at_version(vapor_snag, 5).is_err());

    // 6. Attack occurrence binding via Timing::Attack EachMember (V6 ok, V5 err, OneOrMore/Step err).
    let attack_life = |timing: Timing, cardinality: Cardinality| {
        permanent_card_with_ability(
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing,
                    cardinality,
                    limit: None,
                    intervening: None,
                }),
            },
            vec![],
            vec![Operation::LifeBatch {
                batch: LifeBatch {
                    amount: AmountExpr::Fixed(1),
                    losers: RecipientRef::DeclaredAttack,
                    gain: CompanionGain::Simultaneous {
                        amount: AmountExpr::Fixed(1),
                        recipient: RecipientRef::Controller,
                    },
                },
            }],
        )
    };
    let campaign = attack_life(
        Timing::Attack {
            subject: AttackSubject::Controlled,
        },
        Cardinality::EachMember,
    );
    assert!(fixture_catalog_v6(vec![campaign.clone()]).is_ok());
    assert!(catalog_at_version(campaign, 5).is_err());
    assert!(fixture_catalog_v6(vec![attack_life(
        Timing::Attack {
            subject: AttackSubject::Controlled,
        },
        Cardinality::OneOrMore,
    )])
    .is_err());
    assert!(fixture_catalog_v6(vec![attack_life(
        Timing::Step {
            step: np_game_types::turn::Step::Upkeep,
            player: np_program_mechanics::event_spec::StepPlayer::Controller(PlayerRelation::Controller),
            only_first_postcombat_main: false,
        },
        Cardinality::EachMember,
    )])
    .is_err());

    // 7. Singletons: Noble Vestige, Feldon of the Third Path, Takeno's Cavalry, Deny the Witch.
    let vestige = permanent_card_with_ability(
        AbilityKind::Activated {
            activation: ActivationSpec {
                access: ActivationAccess::BattlefieldController,
                timing: ActivationTiming::Priority,
                cost: ActivationCost {
                    mana: ManaCost {
                        generic: 0,
                        colored: [0; 6],
                    },
                    tap_source: true,
                    untap_source: false,
                    sacrifice_source: false,
                    exile_source: false,
                    discard_source: false,
                    life_payment: 0,
                    loyalty_delta: None,
                    crew_power: None,
                    energy_payment: 0,
                    selected_cost: None,
                    station: None,
                },
                result: ActivationResult::Stack,
                spend_restriction: None,
                requirements: ActivationRequirements::default(),
            },
        },
        vec![TargetRequirement::PlayerOrPlaneswalker],
        vec![Operation::CreateDamagePreventionShield {
            subject: DamagePreventionSubject::Target { slot: 0 },
            mode: DamagePreventionMode::Amount {
                amount: AmountExpr::Fixed(1),
            },
            damage_kind: DamagePreventionKind::Any,
            application_group: None,
            scope: None,
            aftermath: None,
        }],
    );
    assert!(fixture_catalog_v6(vec![vestige.clone()]).is_ok());
    assert!(catalog_at_version(vestige, 5).is_err());

    let feldon = permanent_card_with_ability(
        AbilityKind::Activated {
            activation: ActivationSpec {
                access: ActivationAccess::BattlefieldController,
                timing: ActivationTiming::Priority,
                cost: ActivationCost {
                    mana: ManaCost {
                        generic: 2,
                        colored: [0, 0, 0, 1, 0, 0],
                    },
                    tap_source: true,
                    untap_source: false,
                    sacrifice_source: false,
                    exile_source: false,
                    discard_source: false,
                    life_payment: 0,
                    loyalty_delta: None,
                    crew_power: None,
                    energy_payment: 0,
                    selected_cost: None,
                    station: None,
                },
                result: ActivationResult::Stack,
                spend_restriction: None,
                requirements: ActivationRequirements::default(),
            },
        },
        vec![TargetRequirement::OwnGraveyard {
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                types_any: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
            maximum_mana_value: None,
        }],
        vec![Operation::CreateTokenCopy {
            target: 0,
            amount: AmountExpr::Fixed(1),
            recipient: None,
            tapped: false,
            attacking: false,
            cleanup: Some(TokenCleanup::SacrificeAtEndStep),
            origin: CopySpecOrigin::GraveyardTarget,
            copy_exception: Some(TokenCopyException {
                add_card_types: vec![CardType::Artifact],
                ..TokenCopyException::default()
            }),
            temporary_keywords: vec![Keyword::Haste],
            keyword_duration: Some(TokenKeywordDuration::ZoneObject),
        }],
    );
    assert!(fixture_catalog_v6(vec![feldon.clone()]).is_ok());
    assert!(catalog_at_version(feldon, 5).is_err());

    let cavalry = |combat_state: Option<CombatStateFilter>| {
        permanent_card_with_ability(
            AbilityKind::Activated {
                activation: ActivationSpec {
                    access: ActivationAccess::BattlefieldController,
                    timing: ActivationTiming::Priority,
                    cost: ActivationCost {
                        mana: ManaCost {
                            generic: 0,
                            colored: [0; 6],
                        },
                        tap_source: true,
                        untap_source: false,
                        sacrifice_source: false,
                        exile_source: false,
                        discard_source: false,
                        life_payment: 0,
                        loyalty_delta: None,
                        crew_power: None,
                        energy_payment: 0,
                        selected_cost: None,
                        station: None,
                    },
                    result: ActivationResult::Stack,
                    spend_restriction: None,
                    requirements: ActivationRequirements::default(),
                },
            },
            vec![TargetRequirement::Object {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    subtypes_any: vec!["spirit".into()],
                    combat_state,
                    ..ObjectPredicate::default()
                },
            }],
            vec![Operation::Damage {
                amount: 1,
                target: 0,
            }],
        )
    };
    let takenos = cavalry(Some(CombatStateFilter::AttackingOrBlocking));
    assert!(fixture_catalog_v6(vec![takenos.clone()]).is_ok());
    assert!(catalog_at_version(takenos, 5).is_err());
    assert!(fixture_catalog_v6(vec![cavalry(Some(CombatStateFilter::AttackingOrTapped))]).is_err());
    assert!(fixture_catalog_v6(vec![cavalry(None)]).is_err());

    let deny = spell_card(
        vec![TargetRequirement::StackSpellOrAbility {
            exclude_self: true,
            predicate: None,
        }],
        vec![Operation::CounterStackFollowup {
            guard: None,
            follow_if_uncounterable: false,
            target: 0,
            body: vec![Operation::LifeBatch {
                batch: LifeBatch {
                    amount: AmountExpr::Fixed(2),
                    losers: RecipientRef::TargetController { slot: 0 },
                    gain: CompanionGain::None,
                },
            }],
            destination: CounterTargetDestination::Graveyard,
        }],
    );
    assert!(fixture_catalog_v6(vec![deny.clone()]).is_ok());
    assert!(catalog_at_version(deny, 5).is_err());
}

#[test]
fn loyalty_destruction_draw_requires_one_creature_and_its_controller() {
    use np_program_mechanics::artifacts::activation::{ActivationCost, ActivationSpec};
    use np_program_mechanics::artifacts::recipient::{DestructionBatch, RegenerationPolicy};

    let make = |target_type, count, controller_slot, regeneration| {
        let mut card = permanent_card_with_ability(
            AbilityKind::Activated {
                activation: ActivationSpec {
                    access: Default::default(),
                    timing: ActivationTiming::Sorcery,
                    cost: ActivationCost {
                        mana: ManaCost { generic: 0, colored: [0; 6] },
                        tap_source: false,
                        untap_source: false,
                        sacrifice_source: false,
                        exile_source: false,
                        discard_source: false,
                        life_payment: 0,
                        energy_payment: 0,
                        loyalty_delta: Some(-2),
                        crew_power: None,
                        selected_cost: None,
                        station: None,
                    },
                    result: ActivationResult::Stack,
                    spend_restriction: None,
                    requirements: Default::default(),
                },
            },
            vec![TargetRequirement::Object {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![target_type],
                    ..Default::default()
                },
            }],
            vec![
                Operation::DestructionBatch {
                    batch: DestructionBatch {
                        recipients: RecipientRef::AnnouncedTarget { slot: 0 },
                        regeneration,
                    },
                },
                Operation::DrawFor {
                    amount: count,
                    recipient: RecipientRef::TargetController { slot: controller_slot },
                },
            ],
        );
        card.card_types = vec![CardType::Planeswalker];
        card.power = None;
        card.toughness = None;
        card
    };

    let allowed = RegenerationPolicy::Allowed;
    let valid = make(CardType::Creature, 2, 0, allowed);
    assert!(fixture_catalog_v6(vec![valid.clone()]).is_ok());
    assert!(fixture_catalog_v6(vec![make(CardType::Artifact, 2, 0, allowed)]).is_err());
    assert!(fixture_catalog_v6(vec![make(CardType::Creature, 1, 0, allowed)]).is_err());
    assert!(fixture_catalog_v6(vec![make(CardType::Creature, 2, 1, allowed)]).is_err());
    let mut reversed = valid;
    reversed.abilities[1].instructions.swap(0, 1);
    assert!(fixture_catalog_v6(vec![reversed]).is_err());
}

#[test]
fn source_bound_return_accepts_the_canonical_single_creature_filter() {
    use np_program_mechanics::artifacts::instruction::{
        DelayedFixedObjectAction, DelayedObjectBinding, DelayedScheduleTiming,
    };
    use np_program_mechanics::artifacts::object_predicate::{PowerBound, SeatRelation};
    use np_program_mechanics::artifacts::recipient::OptionalControlled;

    let companion_id = format!("{SPELL_ID}:delayed");
    let make = |predicate, bind_source| {
        let mut card = permanent_card_with_ability(
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(events::Subscription {
                    source: events::SourceRoster::Battlefield,
                    timing: events::Timing::Zone {
                        transition: events::ZoneTiming::PutIntoGraveyard,
                        subject: events::SubjectRelation::Any,
                        predicate,
                        token: None,
                        mana_value_at_most: None,
                        equipped: None,
                    },
                    cardinality: events::Cardinality::EachMember,
                    limit: None,
                    intervening: None,
                }),
            },
            vec![],
            vec![Operation::ScheduleDelayedTrigger {
                timing: DelayedScheduleTiming::NextEndStep,
                ability_id: companion_id.clone(),
                bind_source,
                object_binding: Some(DelayedObjectBinding::SmallOwnedDeathArrival),
            }],
        );
        let mut companion = card.abilities[1].clone();
        companion.id = companion_id.clone();
        companion.kind = AbilityKind::Triggered { event: TriggerEvent::DelayedBoundary };
        companion.instructions = vec![Operation::OptionalControlled {
            optional: OptionalControlled {
                actor: RecipientRef::Controller,
                body: vec![Operation::ApplyDelayedReferredObject {
                    action: DelayedFixedObjectAction::ReturnWhileSourcePresent,
                }],
            },
        }];
        card.abilities.push(companion);
        card
    };

    let mut predicate = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        types_all: vec![CardType::Creature],
        power: Some(PowerBound::AtMost(1)),
        owner: Some(SeatRelation::ContextController),
        ..Default::default()
    };
    assert!(fixture_catalog_v6(vec![make(predicate.clone(), true)]).is_ok());
    assert!(fixture_catalog_v6(vec![make(predicate.clone(), false)]).is_err());
    predicate.types_any = std::mem::take(&mut predicate.types_all);
    assert!(fixture_catalog_v6(vec![make(predicate.clone(), true)]).is_ok());
    predicate.power = Some(PowerBound::AtMost(2));
    assert!(fixture_catalog_v6(vec![make(predicate, true)]).is_err());
}

#[test]
fn destruction_batch_life_requires_the_same_single_permanent_controller() {
    use np_program_mechanics::artifacts::recipient::{DestructionBatch, RegenerationPolicy};
    let make = |target, recipient, amount| spell_card(
        vec![TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_any: vec![CardType::Artifact, CardType::Enchantment],
                ..Default::default()
            },
        }],
        vec![
            Operation::DestructionBatch {
                batch: DestructionBatch {
                    recipients: RecipientRef::AnnouncedTarget { slot: target },
                    regeneration: RegenerationPolicy::Allowed,
                },
            },
            Operation::GainLifeAmount {
                amount: AmountExpr::Fixed(amount),
                recipient: RecipientRef::TargetController { slot: recipient },
            },
        ],
    );
    assert!(fixture_catalog_v6(vec![make(0, 0, 4)]).is_ok());
    assert!(fixture_catalog_v6(vec![make(1, 0, 4)]).is_err());
    assert!(fixture_catalog_v6(vec![make(0, 1, 4)]).is_err());
    assert!(fixture_catalog_v6(vec![make(0, 0, 0)]).is_err());
}

#[test]
fn reflexive_mill_returns_only_its_own_targeted_land_tapped() {
    use np_program_mechanics::artifacts::library::{MillFollowup, MillPlayer};
    let make = |card_type, tapped, slot| permanent_card_with_ability(
        AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield },
        vec![],
        vec![Operation::Library {
            instruction: LibraryInstruction::MillAndFollowup {
                count: 4,
                player: MillPlayer::Controller,
                followup: MillFollowup::ReflexiveWhenMilled {
                    trigger: Box::new(Operation::ReflexiveTrigger {
                        controller: RecipientRef::Controller,
                        target_schema_present: true,
                        targets: vec![TargetRequirement::OwnGraveyard {
                            predicate: ObjectPredicate {
                                zones: vec![Zone::Graveyard],
                                types_any: vec![card_type],
                                ..Default::default()
                            },
                            maximum_mana_value: None,
                        }],
                        target_groups: vec![],
                        body: vec![Operation::ReanimateTargets {
                            targets: vec![slot],
                            tapped,
                            entry_counter: None,
                        }],
                        paid_x_binding: false,
                        mechanic_ids: vec!["fixed-target-reanimation".into(), "cr-115-targets".into()],
                    }),
                },
            },
        }],
    );
    assert!(fixture_catalog_v6(vec![make(CardType::Land, true, 0)]).is_ok());
    assert!(fixture_catalog_v6(vec![make(CardType::Creature, true, 0)]).is_err());
    assert!(fixture_catalog_v6(vec![make(CardType::Land, false, 0)]).is_err());
    assert!(fixture_catalog_v6(vec![make(CardType::Land, true, 1)]).is_err());
}

#[test]
#[ignore = "requires np-card-program Catalog::validate_operation / Operation::requires_v4/v5/v6"]
fn wave8_batch3_return_source_destruction_batch_owner_life_and_stack_ability() {
    use np_program_mechanics::artifacts::action_targets::StackAbilityKind;
    use np_program_mechanics::artifacts::activation::{ActivationAccess, ActivationCost, ActivationSpec};
    use np_program_mechanics::artifacts::activation_requirements::ActivationRequirements;
    use np_program_mechanics::artifacts::instruction::{
        CounterTargetDestination, StackCopySource, StackCopyTargetMode,
    };
    use np_program_mechanics::artifacts::recipient::{DestructionBatch, RegenerationPolicy};
    use np_program_mechanics::artifacts::{AuraEnchant, CapabilityProfile};

    let catalog_at_version = |card: CardDefinition, version: u16| {
        Catalog::from_lowered_card(card, Vec::new(), version, CapabilityProfile::CommanderReview)
    };

    // 1. ReturnSourceToHand on schema-v6 Aura activated abilities (top-level + ordered leaf).
    let aura_enchant = AuraEnchant {
        ability: format!("{SPELL_ID}:static:front:n1"),
        predicate: Some(ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Creature],
            exclude_source: true,
            ..ObjectPredicate::default()
        }),
        player: None,
    };
    let make_aura = |targets: Vec<TargetRequirement>, instructions: Vec<Operation>| {
        let mut card = spell_card(vec![aura_enchant.target_requirement()], vec![]);
        card.card_types = vec![CardType::Enchantment];
        card.subtypes = vec!["aura".into()];
        card.aura_enchant = Some(aura_enchant.clone());
        card.abilities.push(AbilityDefinition {
            id: format!("{SPELL_ID}:ab1"),
            kind: AbilityKind::Activated {
                activation: ActivationSpec {
                    access: ActivationAccess::BattlefieldController,
                    timing: ActivationTiming::Priority,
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
                        loyalty_delta: None,
                        crew_power: None,
                        energy_payment: 0,
                        selected_cost: None,
                        station: None,
                    },
                    result: ActivationResult::Stack,
                    spend_restriction: None,
                    requirements: ActivationRequirements::default(),
                },
            },
            targets,
            instructions,
            costs: None,
            modes: vec![],
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: vec![],
        });
        card
    };
    let aura_bounce = make_aura(vec![], vec![Operation::ReturnSourceToHand]);
    assert!(fixture_catalog_v6(vec![aura_bounce.clone()]).is_ok());
    assert!(catalog_at_version(aura_bounce, 5).is_err());

    let aura_seq_bounce = make_aura(
        vec![],
        vec![Operation::Sequence {
            body: vec![Operation::ReturnSourceToHand],
        }],
    );
    assert!(fixture_catalog_v6(vec![aura_seq_bounce.clone()]).is_ok());
    assert!(catalog_at_version(aura_seq_bounce, 5).is_err());

    let aura_seq_targeted_reject = make_aura(
        vec![TargetRequirement::Creature],
        vec![Operation::Sequence {
            body: vec![Operation::ReturnSourceToHand],
        }],
    );
    assert!(fixture_catalog_v6(vec![aura_seq_targeted_reject]).is_err());

    // 2. DestructionBatch + GainLifeAmount { Fixed, TargetOwner } (Misfortune's Gain / Path of Peace).
    let destroy_batch_owner = |recipients: RecipientRef,
                               regeneration: RegenerationPolicy,
                               amount: i32,
                               life_slot: u8| {
        spell_card(
            vec![TargetRequirement::Creature],
            vec![
                Operation::DestructionBatch {
                    batch: DestructionBatch {
                        recipients,
                        regeneration,
                    },
                },
                Operation::GainLifeAmount {
                    amount: AmountExpr::Fixed(amount),
                    recipient: RecipientRef::TargetOwner { slot: life_slot },
                },
            ],
        )
    };
    let misfortunes_gain = destroy_batch_owner(
        RecipientRef::AnnouncedTarget { slot: 0 },
        RegenerationPolicy::Allowed,
        4,
        0,
    );
    assert!(fixture_catalog_v6(vec![misfortunes_gain.clone()]).is_ok());
    assert!(catalog_at_version(misfortunes_gain, 5).is_err());

    let no_regen_owner = destroy_batch_owner(
        RecipientRef::AnnouncedTarget { slot: 0 },
        RegenerationPolicy::Prohibited,
        4,
        0,
    );
    assert!(fixture_catalog_v6(vec![no_regen_owner]).is_ok());

    let batch_zero_life = destroy_batch_owner(
        RecipientRef::AnnouncedTarget { slot: 0 },
        RegenerationPolicy::Allowed,
        0,
        0,
    );
    assert!(fixture_catalog_v6(vec![batch_zero_life]).is_err());

    let batch_wrong_slot = destroy_batch_owner(
        RecipientRef::AnnouncedTarget { slot: 0 },
        RegenerationPolicy::Allowed,
        4,
        1,
    );
    assert!(fixture_catalog_v6(vec![batch_wrong_slot]).is_err());

    let batch_sweep_reject = destroy_batch_owner(
        RecipientRef::Battlefield {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
        },
        RegenerationPolicy::Allowed,
        4,
        0,
    );
    assert!(fixture_catalog_v6(vec![batch_sweep_reject]).is_err());

    // 3. CounterStackTarget / CounterStackFollowup / CopyStackItem with StackAbility on schema-v6.
    let stack_ability = TargetRequirement::StackAbility {
        kind: StackAbilityKind::Any,
        source_predicate: None,
    };
    let stack_activated = TargetRequirement::StackAbility {
        kind: StackAbilityKind::Activated,
        source_predicate: None,
    };
    let counter_ability = spell_card(
        vec![stack_ability.clone()],
        vec![Operation::CounterStackTarget {
            target: 0,
            destination: CounterTargetDestination::Graveyard,
        }],
    );
    assert!(fixture_catalog_v6(vec![counter_ability.clone()]).is_ok());
    assert!(catalog_at_version(counter_ability, 5).is_err());

    let counter_followup_ability = spell_card(
        vec![stack_activated],
        vec![Operation::CounterStackFollowup {
            guard: None,
            follow_if_uncounterable: false,
            target: 0,
            body: vec![Operation::Draw { amount: 1 }],
            destination: CounterTargetDestination::Graveyard,
        }],
    );
    assert!(fixture_catalog_v6(vec![counter_followup_ability.clone()]).is_ok());
    assert!(catalog_at_version(counter_followup_ability, 5).is_err());

    let copy_ability = spell_card(
        vec![stack_ability],
        vec![Operation::CopyStackItem {
            source: StackCopySource::Target { slot: 0 },
            target_mode: StackCopyTargetMode::RetainTargetsOnly,
        }],
    );
    assert!(fixture_catalog_v6(vec![copy_ability.clone()]).is_ok());
    assert!(catalog_at_version(copy_ability, 5).is_err());
}

#[test]
fn optional_controller_trigger_strict_catalog_checks_children_and_targets() {
    use np_program_mechanics::artifacts::instruction::SetLifeTotalValue;
    use np_program_mechanics::artifacts::private_selection::HandSelection;
    use np_program_mechanics::artifacts::recipient::{CompanionGain, LifeBatch, OptionalControlled};
    use np_program_mechanics::artifacts::{CapabilityProfile, CounterKind};
    use np_program_mechanics::layer_spec::{Duration, Modifier};
    let optional = |body| Operation::OptionalControlled {
        optional: OptionalControlled { actor: RecipientRef::Controller, body },
    };
    let permanent = TargetRequirement::Object {
        predicate: ObjectPredicate { zones: vec![Zone::Battlefield], ..ObjectPredicate::default() },
    };
    let loss = optional(vec![
        Operation::LifeBatch { batch: LifeBatch {
            amount: AmountExpr::Fixed(3),
            losers: RecipientRef::AnnouncedTarget { slot: 0 },
            gain: CompanionGain::None,
        }},
        Operation::AddSourceCounters { kind: CounterKind::PlusOnePlusOne, count: 3 },
    ]);
    let control = optional(vec![
        Operation::GainControl { target: 0, duration: Duration::UntilEndOfTurn, source_bound: false },
        Operation::UntapTarget { target: 0 },
        Operation::ModifyTarget {
            target: 0, condition: None,
            modifier: Modifier { keywords: vec![Keyword::Haste], ..Modifier::default() },
        },
    ]);
    let discard = optional(vec![Operation::SelectFromHand {
        instruction: HandSelection::Discard { count: 1 },
    }]);
    let set = optional(vec![Operation::SetLifeTotal {
        recipient: RecipientRef::Controller,
        value: SetLifeTotalValue::ControlledCreatureTotalToughness,
    }]);
    let trigger = |targets, operation| permanent_card_with_ability(
        AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield },
        targets,
        vec![operation],
    );
    for (targets, operation) in [
        (vec![TargetRequirement::Player], loss.clone()),
        (vec![permanent.clone()], control.clone()),
        (vec![], discard.clone()),
        (vec![], set),
    ] {
        let card = trigger(targets, operation);
        fixture_catalog_v6(vec![card.clone()]).unwrap();
        assert!(Catalog::from_lowered_card(card, vec![], 5, CapabilityProfile::CommanderReview).is_err());
    }
    for invalid in [
        trigger(vec![], loss.clone()),
        trigger(vec![permanent], loss),
        trigger(vec![TargetRequirement::Player], control),
        trigger(vec![TargetRequirement::Player], discard.clone()),
        spell_card(vec![], vec![discard]),
    ] {
        assert!(fixture_catalog_v6(vec![invalid]).is_err());
    }
}

fn controlled_land_entry() -> AbilityKind {
    use np_program_mechanics::event_spec::{Cardinality, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming};
    AbilityKind::Triggered {
        event: TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield,
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
            timing: Timing::Zone {
                transition: ZoneTiming::Enter,
                subject: SubjectRelation::Any,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: ControllerRelation::ContextController,
                    types_all: vec![CardType::Land],
                    ..ObjectPredicate::default()
                },
                token: None,
                mana_value_at_most: None,
                equipped: None,
            },
        }),
    }
}

#[test]
fn self_spell_cast_life_payment_requires_its_untargeted_trigger() {
    for half in [false, true] {
        let mut card = spell_card(vec![], vec![Operation::GainLife { amount: 1 }]);
        let mut trigger = card.abilities[0].clone();
        trigger.id = format!("{SPELL_ID}:ab1");
        trigger.kind = AbilityKind::Triggered { event: TriggerEvent::SelfSpellCast };
        trigger.instructions = vec![Operation::OfferLifeToCounterCast { half }];
        card.abilities.push(trigger);
        assert!(fixture_catalog_v6(vec![card.clone()]).is_ok());
        let mut wrong_event = card.clone();
        wrong_event.abilities[1].kind = controlled_land_entry();
        assert!(fixture_catalog_v6(vec![wrong_event]).is_err());
        card.abilities[1].instructions.push(Operation::GainLife { amount: 1 });
        assert!(fixture_catalog_v6(vec![card]).is_err());
    }
}

#[test]
fn land_entry_optional_results_require_their_source_and_target_roles() {
    use np_program_mechanics::artifacts::instruction::SetLifeTotalValue;
    use np_program_mechanics::artifacts::recipient::OptionalControlled;
    use np_program_mechanics::combat_spec::DeclarationRestriction;
    let make_card = |kind, targets, actor, operation| permanent_card_with_ability(kind, targets,
        vec![Operation::OptionalControlled { optional: OptionalControlled {
            actor, body: vec![operation],
        }}]);
    for (targets, child) in [
        (vec![], Operation::SetLifeTotal {
            recipient: RecipientRef::Controller,
            value: SetLifeTotalValue::SourceChargeCounters,
        }),
        (vec![TargetRequirement::Creature], Operation::GrantDeclarationRestriction {
            target: 0,
            restriction: DeclarationRestriction::SourceBlockPair { required: true },
        }),
    ] {
        let card = make_card(controlled_land_entry(), targets.clone(), RecipientRef::Controller, child.clone());
        assert!(fixture_catalog_v6(vec![card]).is_ok());
        let wrong_event = make_card(AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield },
            targets.clone(), RecipientRef::Controller, child.clone());
        assert!(fixture_catalog_v6(vec![wrong_event]).is_err());
        let wrong_actor = make_card(controlled_land_entry(), targets, RecipientRef::ContextPlayer, child);
        assert!(fixture_catalog_v6(vec![wrong_actor]).is_err());
    }
}

#[test]
fn landfall_ordinal_ladder_admits_three_exact_results() {
    use np_program_mechanics::artifacts::instruction::ManaRetention;
    use np_program_mechanics::artifacts::instruction_path::EffectCondition;
    use np_program_mechanics::artifacts::quantity::PublicCondition;
    use np_program_mechanics::artifacts::recipient::DamageBatch;
    let conditional = |ordinal, then_body, else_body| Operation::Conditional {
        condition: EffectCondition::PublicCondition(PublicCondition::AbilityResolutionOrdinal { ordinal }),
        then_body,
        else_body,
    };
    let card = |third_ordinal| {
        let mana = [ManaColor::White, ManaColor::Blue, ManaColor::Red, ManaColor::Green]
            .into_iter().map(|color| Operation::AddMana {
                color, amount: AmountExpr::Fixed(1), retain_until: ManaRetention::EndOfStep,
                spend_restriction: None, recipient: None,
            }).collect();
        let damage = Operation::DamageBatch { batch: DamageBatch {
            amount: AmountExpr::Fixed(4),
            recipients: vec![RecipientRef::Opponents, RecipientRef::Battlefield {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield], controller: ControllerRelation::Opponent,
                    types_all: vec![CardType::Planeswalker], ..ObjectPredicate::default()
                },
            }],
        }};
        permanent_card_with_ability(controlled_land_entry(), vec![], vec![conditional(
            1, vec![Operation::GainLife { amount: 4 }],
            vec![conditional(2, mana, vec![conditional(third_ordinal, vec![damage], vec![])])],
        )])
    };
    assert!(fixture_catalog_v6(vec![card(3)]).is_ok());
    assert!(fixture_catalog_v6(vec![card(4)]).is_err());
    let mut wrong_event = card(3);
    wrong_event.abilities[1].kind = AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield };
    assert!(fixture_catalog_v6(vec![wrong_event]).is_err());
}

#[test]
fn wave8r_admission_strict_selection_and_optional() {
    use np_program_mechanics::artifacts::quantity::ObjectRead;
    use np_program_mechanics::artifacts::recipient::OptionalControlled;
    use np_program_mechanics::artifacts::CapabilityProfile;
    use np_program_mechanics::layer_spec::Modifier;

    let catalog_at_version = |card: CardDefinition, version: u16| {
        Catalog::from_lowered_card(card, Vec::new(), version, CapabilityProfile::CommanderReview)
    };

    let dynamic_amount = AmountExpr::PublicQuery {
        quantity: QueryQuantity {
            domain: QueryDomain::Battlefield,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
            reduction: QueryReduction::Count,
        },
        read: ObjectRead::Current,
    };

    // 1. ModifySelectionDynamic admits subtype-only battlefield predicates in V6 only
    //    (Haldir, Lorien Lieutenant shape: Elves you control gain vigilance and +X/+X).
    let elf_all = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        controller: ControllerRelation::ContextController,
        subtypes_all: vec!["elf".into()],
        exclude_source: true,
        ..ObjectPredicate::default()
    };
    let haldir_all = permanent_card_with_ability(
        AbilityKind::Triggered {
            event: TriggerEvent::SelfAttacked,
        },
        vec![],
        vec![Operation::ModifySelectionDynamic {
            predicate: elf_all.clone(),
            amount: dynamic_amount.clone(),
            keywords: vec![Keyword::Vigilance],
        }],
    );
    assert!(fixture_catalog_v6(vec![haldir_all.clone()]).is_ok());
    assert!(catalog_at_version(haldir_all, 5).is_err());

    let elf_any = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        controller: ControllerRelation::ContextController,
        subtypes_any: vec!["elf".into()],
        exclude_source: true,
        ..ObjectPredicate::default()
    };
    let haldir_any = permanent_card_with_ability(
        AbilityKind::Triggered {
            event: TriggerEvent::SelfAttacked,
        },
        vec![],
        vec![Operation::ModifySelectionDynamic {
            predicate: elf_any,
            amount: dynamic_amount.clone(),
            keywords: vec![Keyword::Vigilance],
        }],
    );
    assert!(fixture_catalog_v6(vec![haldir_any.clone()]).is_ok());
    assert!(catalog_at_version(haldir_any, 5).is_err());

    // Reject dynamic subtype-only when Creature is excluded, no type/subtype is present,
    // or keywords repeat.
    let excluded_creature_dyn = permanent_card_with_ability(
        AbilityKind::Triggered {
            event: TriggerEvent::SelfAttacked,
        },
        vec![],
        vec![Operation::ModifySelectionDynamic {
            predicate: ObjectPredicate {
                types_none: vec![CardType::Creature],
                ..elf_all.clone()
            },
            amount: dynamic_amount.clone(),
            keywords: vec![],
        }],
    );
    assert!(fixture_catalog_v6(vec![excluded_creature_dyn]).is_err());

    let empty_filter_dyn = permanent_card_with_ability(
        AbilityKind::Triggered {
            event: TriggerEvent::SelfAttacked,
        },
        vec![],
        vec![Operation::ModifySelectionDynamic {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..ObjectPredicate::default()
            },
            amount: dynamic_amount.clone(),
            keywords: vec![],
        }],
    );
    assert!(fixture_catalog_v6(vec![empty_filter_dyn]).is_err());

    let dup_kw_dyn = permanent_card_with_ability(
        AbilityKind::Triggered {
            event: TriggerEvent::SelfAttacked,
        },
        vec![],
        vec![Operation::ModifySelectionDynamic {
            predicate: elf_all,
            amount: dynamic_amount,
            keywords: vec![Keyword::Vigilance, Keyword::Vigilance],
        }],
    );
    assert!(fixture_catalog_v6(vec![dup_kw_dyn]).is_err());

    // 2. ModifySelection admits subtype_any-only battlefield predicates in V6 only
    //    (Gnarling Targ shape: Klingons and Warriors you control get +2/+0 and trample).
    let targ_pred = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        controller: ControllerRelation::ContextController,
        subtypes_any: vec!["klingon".into(), "warrior".into()],
        ..ObjectPredicate::default()
    };
    let gnarling_targ = permanent_card_with_ability(
        AbilityKind::Triggered {
            event: TriggerEvent::SelfAttacked,
        },
        vec![],
        vec![Operation::ModifySelection {
            predicate: targ_pred.clone(),
            modifier: Modifier {
                granted_abilities: Vec::new(),
                power: 2,
                toughness: 0,
                keywords: vec![Keyword::Trample],
                remove_keywords: Vec::new(),
                protection: Vec::new(),
            },
        }],
    );
    assert!(fixture_catalog_v6(vec![gnarling_targ.clone()]).is_ok());
    assert!(catalog_at_version(gnarling_targ, 5).is_err());

    let excluded_creature_fixed = permanent_card_with_ability(
        AbilityKind::Triggered {
            event: TriggerEvent::SelfAttacked,
        },
        vec![],
        vec![Operation::ModifySelection {
            predicate: ObjectPredicate {
                types_none: vec![CardType::Creature],
                ..targ_pred
            },
            modifier: Modifier {
                granted_abilities: Vec::new(),
                power: 2,
                toughness: 0,
                keywords: vec![],
                remove_keywords: Vec::new(),
                protection: Vec::new(),
            },
        }],
    );
    assert!(fixture_catalog_v6(vec![excluded_creature_fixed]).is_err());

    // 3. OptionalControlled untargeted body alongside a sibling that consumes target 0
    //    is admitted in V6 only; unused or missing targets stay strictly rejected.
    let destroy_and_may_draw = spell_card(
        vec![TargetRequirement::Creature],
        vec![
            Operation::Destroy { target: 0 },
            Operation::OptionalControlled {
                optional: OptionalControlled {
                    actor: RecipientRef::Controller,
                    body: vec![Operation::Draw { amount: 1 }],
                },
            },
        ],
    );
    assert!(fixture_catalog_v6(vec![destroy_and_may_draw.clone()]).is_ok());
    assert!(catalog_at_version(destroy_and_may_draw, 5).is_err());

    let unused_target_may_draw = spell_card(
        vec![TargetRequirement::Creature],
        vec![Operation::OptionalControlled {
            optional: OptionalControlled {
                actor: RecipientRef::Controller,
                body: vec![Operation::Draw { amount: 1 }],
            },
        }],
    );
    assert!(fixture_catalog_v6(vec![unused_target_may_draw]).is_err());

    let missing_target_may_bounce = spell_card(
        vec![],
        vec![Operation::OptionalControlled {
            optional: OptionalControlled {
                actor: RecipientRef::Controller,
                body: vec![Operation::ReturnToHand { target: 0 }],
            },
        }],
    );
    assert!(fixture_catalog_v6(vec![missing_target_may_bounce]).is_err());

    // 4. ModifyTarget with P/T bonus on ObjectAlternatives (creature or Vehicle shape)
    //    is admitted in V6 when all branches are battlefield-only and creature or subtype-filtered.
    let creature_or_vehicle = TargetRequirement::ObjectAlternatives {
        predicates: vec![
            ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
            ObjectPredicate {
                zones: vec![Zone::Battlefield],
                subtypes_any: vec!["vehicle".into()],
                ..ObjectPredicate::default()
            },
        ],
    };
    let motorcycle_pt = Operation::ModifyTarget {
        target: 0,
        modifier: Modifier {
            granted_abilities: Vec::new(),
            power: 2,
            toughness: 0,
            keywords: vec![],
            remove_keywords: Vec::new(),
            protection: Vec::new(),
        },
        condition: None,
    };
    assert!(operation_target_is_supported(
        &motorcycle_pt,
        &creature_or_vehicle,
        6,
        true
    ));
    assert!(!operation_target_is_supported(
        &motorcycle_pt,
        &creature_or_vehicle,
        5,
        true
    ));
    let non_bf_alt = TargetRequirement::ObjectAlternatives {
        predicates: vec![
            ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
            ObjectPredicate {
                zones: vec![Zone::Graveyard],
                subtypes_any: vec!["vehicle".into()],
                ..ObjectPredicate::default()
            },
        ],
    };
    assert!(!operation_target_is_supported(
        &motorcycle_pt,
        &non_bf_alt,
        6,
        true
    ));
    let non_creature_no_subtype_alt = TargetRequirement::ObjectAlternatives {
        predicates: vec![
            ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
            ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Artifact],
                ..ObjectPredicate::default()
            },
        ],
    };
    assert!(!operation_target_is_supported(
        &motorcycle_pt,
        &non_creature_no_subtype_alt,
        6,
        true
    ));
}

#[test]
fn ordered_target_pairs_require_their_own_roles_and_schema() {
    use np_program_mechanics::artifacts::CapabilityProfile;
    use np_program_mechanics::artifacts::instruction::{MultipliedStat, MultiplyStatsTarget};
    use np_program_mechanics::artifacts::library::{LibraryInstruction, MillPlayer};
    use np_program_mechanics::combat_spec::CreatureDamageMode;
    use np_program_mechanics::layer_spec::Modifier;
    use TargetRequirement::{Creature, Player};

    let accepts = |targets, instructions, version| {
        Catalog::from_lowered_card(
            spell_card(targets, instructions),
            Vec::new(),
            version,
            CapabilityProfile::CommanderReview,
        )
        .is_ok()
    };
    let fight = |slot| vec![
        Operation::MultiplyStats {
            target: MultiplyStatsTarget::Target { slot },
            stat: MultipliedStat::PowerAndToughness,
            factor: 2,
            keywords: vec![],
        },
        Operation::CreaturePowerDamage {
            source: 0,
            recipient: 1,
            mode: CreatureDamageMode::Fight,
        },
    ];
    let mill = |slot| vec![
        Operation::ModifyTarget {
            target: 0,
            modifier: Modifier {
                power: -3,
                toughness: -3,
                keywords: vec![],
                remove_keywords: vec![],
                granted_abilities: vec![],
                protection: vec![],
            },
            condition: None,
        },
        Operation::Library {
            instruction: LibraryInstruction::Mill {
                player: MillPlayer::Target { slot },
                count: 3,
            },
        },
    ];
    assert!(accepts(vec![Creature, Creature], fight(0), 6));
    assert!(accepts(vec![Creature, Player], mill(1), 6));
    assert!(!accepts(vec![Creature, Creature], fight(0), 5));
    assert!(!accepts(vec![Creature, Player], mill(1), 5));
    assert!(!accepts(vec![Creature, Creature], fight(1), 6));
    assert!(!accepts(vec![Creature, Player], fight(0), 6));
    assert!(!accepts(vec![Creature, Player], mill(0), 6));
    assert!(!accepts(vec![Creature, Creature], mill(1), 6));
    assert!(!accepts(vec![Creature, Player, Player], mill(1), 6));
}

#[test]
fn wave9a_v6_prelude_creature_power_damage_pair() {
    use np_program_mechanics::artifacts::{CapabilityProfile, CounterKind};
    use np_program_mechanics::combat_spec::CreatureDamageMode;
    use np_program_mechanics::layer_spec::Modifier;

    let catalog_at_version = |card: CardDefinition, version: u16| {
        Catalog::from_lowered_card(card, Vec::new(), version, CapabilityProfile::CommanderReview)
    };

    let two_creatures = vec![TargetRequirement::Creature, TargetRequirement::Creature];
    let modify_slot0 = Operation::ModifyTarget {
        target: 0,
        modifier: Modifier {
            granted_abilities: Vec::new(),
            power: 1,
            toughness: 1,
            keywords: vec![],
            remove_keywords: Vec::new(),
            protection: Vec::new(),
        },
        condition: None,
    };
    let modify_slot1 = Operation::ModifyTarget {
        target: 1,
        modifier: Modifier {
            granted_abilities: Vec::new(),
            power: 1,
            toughness: 1,
            keywords: vec![],
            remove_keywords: Vec::new(),
            protection: Vec::new(),
        },
        condition: None,
    };
    let counters_slot0 = Operation::AddCounters {
        target: 0,
        kind: CounterKind::PlusOnePlusOne,
        count: 1,
    };
    let counters_slot1 = Operation::AddCounters {
        target: 1,
        kind: CounterKind::PlusOnePlusOne,
        count: 1,
    };
    let proliferate = Operation::Proliferate;
    let bite_01 = Operation::CreaturePowerDamage {
        source: 0,
        recipient: 1,
        mode: CreatureDamageMode::OneSided,
    };
    let bite_10 = Operation::CreaturePowerDamage {
        source: 1,
        recipient: 0,
        mode: CreatureDamageMode::OneSided,
    };

    // V6 accepts all three 2-instruction prelude shapes; V5 rejects all three.
    for prelude in [modify_slot0.clone(), counters_slot0, proliferate] {
        let card = spell_card(two_creatures.clone(), vec![prelude, bite_01.clone()]);
        assert!(fixture_catalog_v6(vec![card.clone()]).is_ok());
        assert!(catalog_at_version(card, 5).is_err());
    }

    // Swapped (1, 0) roles are rejected in V6.
    let swapped = spell_card(two_creatures.clone(), vec![modify_slot0.clone(), bite_10]);
    assert!(fixture_catalog_v6(vec![swapped]).is_err());

    // Prelude targeting slot 1 instead of slot 0 is rejected in V6.
    for bad_prelude in [modify_slot1, counters_slot1] {
        let wrong_slot = spell_card(two_creatures.clone(), vec![bad_prelude, bite_01.clone()]);
        assert!(fixture_catalog_v6(vec![wrong_slot]).is_err());
    }

    // Trailing instruction after CreaturePowerDamage is rejected in V6.
    let trailing = spell_card(
        two_creatures,
        vec![
            modify_slot0.clone(),
            bite_01.clone(),
            Operation::Draw { amount: 1 },
        ],
    );
    assert!(fixture_catalog_v6(vec![trailing]).is_err());

    // 3+ targets are rejected in V6.
    let three_targets = spell_card(
        vec![
            TargetRequirement::Creature,
            TargetRequirement::Creature,
            TargetRequirement::Creature,
        ],
        vec![modify_slot0, bite_01],
    );
    assert!(fixture_catalog_v6(vec![three_targets]).is_err());
}

#[test]
#[ignore = "requires np-card-program Catalog::validate_operation / Operation::requires_v4/v5/v6"]
fn phase1_wave2_admission_contracts() {
    use np_program_mechanics::artifacts::instruction::{CopySpecOrigin, OptionalPaymentCost};
    use np_program_mechanics::layer_spec::Duration;
    use np_program_mechanics::artifacts::quantity::AmountExpr;
    use np_program_mechanics::artifacts::recipient::{
        CompanionGain, DestructionBatch, LifeBatch, OptionalControlled, RegenerationPolicy,
    };
    use np_program_mechanics::artifacts::{CapabilityProfile, CounterKind};
    use np_program_mechanics::combat_spec::CreatureDamageMode;
    use np_program_mechanics::layer_spec::Modifier;

    let catalog_at_version = |card: CardDefinition, version: u16| {
        Catalog::from_lowered_card(card, Vec::new(), version, CapabilityProfile::CommanderReview)
    };

    // 1. AdditionalLandPlay & RevealLandOrHand admitted at V6, rejected at V5.
    let explore_like = spell_card(
        vec![],
        vec![Operation::Draw { amount: 1 }, Operation::AdditionalLandPlay],
    );
    assert!(fixture_catalog_v6(vec![explore_like.clone()]).is_ok());
    assert!(catalog_at_version(explore_like, 5).is_err());

    let coiling_oracle = permanent_card_with_ability(
        AbilityKind::Triggered {
            event: TriggerEvent::SelfEnteredBattlefield,
        },
        vec![],
        vec![Operation::Library {
            instruction: LibraryInstruction::RevealLandOrHand,
        }],
    );
    assert!(fixture_catalog_v6(vec![coiling_oracle.clone()]).is_ok());
    assert!(catalog_at_version(coiling_oracle, 5).is_err());

    // 2. ReturnToHandTargets (V6+ graveyard targets) & ModifyTargetSubtypes in Sequence.
    let gy_creature = ObjectPredicate {
        zones: vec![Zone::Graveyard],
        types_all: vec![CardType::Creature],
        ..ObjectPredicate::default()
    };
    let own_gy_req = TargetRequirement::OwnGraveyard {
        predicate: gy_creature.clone(),
        maximum_mana_value: None,
    };
    let any_gy_req = TargetRequirement::AnyGraveyard {
        predicate: gy_creature.clone(),
        maximum_mana_value: None,
    };
    let bounce_two_gy = spell_card(
        vec![own_gy_req.clone(), any_gy_req],
        vec![Operation::ReturnToHandTargets {
            targets: vec![0, 1],
        }],
    );
    assert!(fixture_catalog_v6(vec![bounce_two_gy.clone()]).is_ok());
    assert!(catalog_at_version(bounce_two_gy, 5).is_err());

    let bounce_bf_ok = spell_card(
        vec![TargetRequirement::Creature, TargetRequirement::Creature],
        vec![Operation::ReturnToHandTargets {
            targets: vec![0, 1],
        }],
    );
    assert!(fixture_catalog_v6(vec![bounce_bf_ok.clone()]).is_ok());
    assert!(catalog_at_version(bounce_bf_ok, 5).is_err());

    let bounce_player_reject = spell_card(
        vec![TargetRequirement::Player, TargetRequirement::Creature],
        vec![Operation::ReturnToHandTargets {
            targets: vec![0, 1],
        }],
    );
    assert!(fixture_catalog_v6(vec![bounce_player_reject]).is_err());

    let steal_untap_subtype = spell_card(
        vec![TargetRequirement::Creature],
        vec![Operation::Sequence {
            body: vec![
                Operation::GainControl {
                    target: 0,
                    duration: Duration::UntilEndOfTurn,
                    source_bound: false,
                },
                Operation::UntapTarget { target: 0 },
                Operation::ModifyTargetSubtypes {
                    target: 0,
                    subtypes: vec!["pirate".into()],
                    modifier: Some(Modifier {
                        granted_abilities: Vec::new(),
                        power: 0,
                        toughness: 0,
                        keywords: vec![Keyword::Haste],
                        remove_keywords: Vec::new(),
                        protection: Vec::new(),
                    }),
                },
            ],
        }],
    );
    assert!(fixture_catalog_v6(vec![steal_untap_subtype.clone()]).is_ok());
    assert!(catalog_at_version(steal_untap_subtype, 5).is_err());

    let bad_empty_subtype = spell_card(
        vec![TargetRequirement::Creature],
        vec![Operation::ModifyTargetSubtypes {
            target: 0,
            subtypes: vec![],
            modifier: None,
        }],
    );
    assert!(fixture_catalog_v6(vec![bad_empty_subtype]).is_err());

    let subtype_non_creature = spell_card(
        vec![TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Artifact],
                ..ObjectPredicate::default()
            },
        }],
        vec![Operation::ModifyTargetSubtypes {
            target: 0,
            subtypes: vec!["pirate".into()],
            modifier: None,
        }],
    );
    assert!(fixture_catalog_v6(vec![subtype_non_creature]).is_err());

    // 3. Multi-prelude CreaturePowerDamage pair, DestructionBatch Sequence, and OptionalControlled.
    let multi_prelude_bite = spell_card(
        vec![TargetRequirement::Creature, TargetRequirement::Creature],
        vec![
            Operation::ModifyTarget {
                target: 0,
                modifier: Modifier {
                    granted_abilities: Vec::new(),
                    power: 1,
                    toughness: 1,
                    keywords: vec![],
                    remove_keywords: Vec::new(),
                    protection: Vec::new(),
                },
                condition: None,
            },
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
    );
    assert!(fixture_catalog_v6(vec![multi_prelude_bite.clone()]).is_ok());
    assert!(catalog_at_version(multi_prelude_bite, 5).is_err());

    let destroy_pair = spell_card(
        vec![TargetRequirement::Creature, TargetRequirement::Creature],
        vec![Operation::Sequence {
            body: vec![
                Operation::DestructionBatch {
                    batch: DestructionBatch {
                        recipients: RecipientRef::AnnouncedTarget { slot: 0 },
                        regeneration: RegenerationPolicy::Allowed,
                    },
                },
                Operation::DestructionBatch {
                    batch: DestructionBatch {
                        recipients: RecipientRef::AnnouncedTarget { slot: 1 },
                        regeneration: RegenerationPolicy::Allowed,
                    },
                },
            ],
        }],
    );
    assert!(fixture_catalog_v6(vec![destroy_pair.clone()]).is_ok());
    assert!(catalog_at_version(destroy_pair, 5).is_err());

    let noggle_tap = Operation::OptionalControlled {
        optional: OptionalControlled {
            actor: RecipientRef::Controller,
            body: vec![Operation::Sequence {
                body: vec![
                    Operation::TapTarget { target: 0 },
                    Operation::TapTarget { target: 1 },
                ],
            }],
        },
    };
    let noggle_card = permanent_card_with_ability(
        AbilityKind::Triggered {
            event: TriggerEvent::SelfEnteredBattlefield,
        },
        vec![TargetRequirement::Creature, TargetRequirement::Creature],
        vec![noggle_tap.clone()],
    );
    assert!(fixture_catalog_v6(vec![noggle_card.clone()]).is_ok());
    assert!(catalog_at_version(noggle_card, 5).is_err());
    let noggle_missing_targets = permanent_card_with_ability(
        AbilityKind::Triggered {
            event: TriggerEvent::SelfEnteredBattlefield,
        },
        vec![],
        vec![noggle_tap.clone()],
    );
    assert!(fixture_catalog_v6(vec![noggle_missing_targets]).is_err());
    assert!(operation_target_is_supported(
        &noggle_tap,
        &TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Land],
                ..ObjectPredicate::default()
            },
        },
        6,
        false
    ));

    let lightwielder = permanent_card_with_ability(
        AbilityKind::Triggered {
            event: TriggerEvent::SelfAttacked,
        },
        vec![TargetRequirement::Creature],
        vec![Operation::OptionalControlled {
            optional: OptionalControlled {
                actor: RecipientRef::Controller,
                body: vec![Operation::Exile { target: 0 }],
            },
        }],
    );
    assert!(fixture_catalog_v6(vec![lightwielder]).is_ok());

    let mirror_sigil = permanent_card_with_ability(
        AbilityKind::Triggered {
            event: TriggerEvent::SelfEnteredBattlefield,
        },
        vec![],
        vec![Operation::OptionalControlled {
            optional: OptionalControlled {
                actor: RecipientRef::Controller,
                body: vec![Operation::CreateTokenCopy {
                    target: 0,
                    amount: AmountExpr::Fixed(1),
                    recipient: None,
                    tapped: false,
                    attacking: false,
                    cleanup: None,
                    origin: CopySpecOrigin::Source,
                    copy_exception: None,
                    temporary_keywords: vec![],
                    keyword_duration: None,
                }],
            },
        }],
    );
    assert!(fixture_catalog_v6(vec![mirror_sigil]).is_ok());

    // 4. Victimize: OfferOptionalPayment with Controller payer wrapping ReanimateTargets.
    let victimize_op = Operation::OfferOptionalPayment {
        payer: RecipientRef::Controller,
        cost: OptionalPaymentCost::Sacrifice {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
            amount: 1,
        },
        then_body: vec![Operation::ReanimateTargets {
            targets: vec![0, 1],
            tapped: true,
            entry_counter: None,
        }],
        else_body: vec![],
        mandatory: false,
    };
    let victimize = spell_card(
        vec![own_gy_req.clone(), own_gy_req.clone()],
        vec![victimize_op.clone()],
    );
    assert!(fixture_catalog_v6(vec![victimize.clone()]).is_ok());
    assert!(catalog_at_version(victimize, 5).is_err());
    assert!(operation_target_is_supported(
        &victimize_op,
        &own_gy_req,
        6,
        true
    ));
    assert!(!operation_target_is_supported(
        &victimize_op,
        &TargetRequirement::Player,
        6,
        true
    ));
    let victimize_missing_slot = spell_card(vec![own_gy_req], vec![victimize_op]);
    assert!(fixture_catalog_v6(vec![victimize_missing_slot]).is_err());

    // 5. Gnarling Targ: subtype_only_selection_v6 accepts any_of subtype-only branches.
    let gnarling_pred = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        any_of: vec![
            ObjectPredicate {
                subtypes_any: vec!["goblin".into()],
                ..ObjectPredicate::default()
            },
            ObjectPredicate {
                subtypes_all: vec!["kithkin".into()],
                ..ObjectPredicate::default()
            },
        ],
        ..ObjectPredicate::default()
    };
    assert!(subtype_only_selection_v6(6, &gnarling_pred));
    assert!(!subtype_only_selection_v6(5, &gnarling_pred));
    let gnarling_bad = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        any_of: vec![ObjectPredicate {
            subtypes_any: vec!["goblin".into()],
            types_none: vec![CardType::Creature],
            ..ObjectPredicate::default()
        }],
        ..ObjectPredicate::default()
    };
    assert!(!subtype_only_selection_v6(6, &gnarling_bad));

    // 6. Markov Retribution: subtype-only battlefield fighter in CreaturePowerDamage.
    let vampire_req = TargetRequirement::Object {
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::ContextController,
            subtypes_any: vec!["vampire".into()],
            ..ObjectPredicate::default()
        },
    };
    let markov = spell_card(
        vec![vampire_req, TargetRequirement::Creature],
        vec![Operation::CreaturePowerDamage {
            source: 0,
            recipient: 1,
            mode: CreatureDamageMode::Fight,
        }],
    );
    assert!(fixture_catalog_v6(vec![markov.clone()]).is_ok());
    assert!(catalog_at_version(markov, 5).is_err());

    let markov_bad_zone = spell_card(
        vec![
            TargetRequirement::Object {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    subtypes_any: vec!["vampire".into()],
                    ..ObjectPredicate::default()
                },
            },
            TargetRequirement::Creature,
        ],
        vec![Operation::CreaturePowerDamage {
            source: 0,
            recipient: 1,
            mode: CreatureDamageMode::Fight,
        }],
    );
    assert!(fixture_catalog_v6(vec![markov_bad_zone]).is_err());

    let markov_non_creature = spell_card(
        vec![
            TargetRequirement::Object {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    subtypes_any: vec!["vampire".into()],
                    types_none: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                },
            },
            TargetRequirement::Creature,
        ],
        vec![Operation::CreaturePowerDamage {
            source: 0,
            recipient: 1,
            mode: CreatureDamageMode::Fight,
        }],
    );
    assert!(fixture_catalog_v6(vec![markov_non_creature]).is_err());

    // 8. Blazing Salvo: ChooseOption binding target: Some(0) with TargetController { slot: 0 }.
    let blazing_salvo = spell_card(
        vec![TargetRequirement::Creature],
        vec![Operation::ChooseOption {
            player: RecipientRef::TargetController { slot: 0 },
            target: Some(0),
            options: vec![
                vec![Operation::Damage {
                    amount: 3,
                    target: 0,
                }],
                vec![Operation::LifeBatch {
                    batch: LifeBatch {
                        amount: AmountExpr::Fixed(5),
                        losers: RecipientRef::TargetController { slot: 0 },
                        gain: CompanionGain::None,
                    },
                }],
            ],
        }],
    );
    assert!(fixture_catalog_v6(vec![blazing_salvo.clone()]).is_ok());
    assert!(catalog_at_version(blazing_salvo, 5).is_err());

    let blazing_mismatch = spell_card(
        vec![TargetRequirement::Creature],
        vec![Operation::ChooseOption {
            player: RecipientRef::TargetController { slot: 0 },
            target: Some(0),
            options: vec![vec![Operation::LifeBatch {
                batch: LifeBatch {
                    amount: AmountExpr::Fixed(5),
                    losers: RecipientRef::TargetController { slot: 1 },
                    gain: CompanionGain::None,
                },
            }]],
        }],
    );
    assert!(fixture_catalog_v6(vec![blazing_mismatch]).is_err());

    let blazing_unbound = spell_card(
        vec![TargetRequirement::Creature],
        vec![Operation::ChooseOption {
            player: RecipientRef::TargetController { slot: 0 },
            target: None,
            options: vec![vec![Operation::LifeBatch {
                batch: LifeBatch {
                    amount: AmountExpr::Fixed(5),
                    losers: RecipientRef::TargetController { slot: 0 },
                    gain: CompanionGain::None,
                },
            }]],
        }],
    );
    assert!(fixture_catalog_v6(vec![blazing_unbound]).is_err());

    let standalone_target_ctrl = spell_card(
        vec![TargetRequirement::Creature],
        vec![Operation::LifeBatch {
            batch: LifeBatch {
                amount: AmountExpr::Fixed(1),
                losers: RecipientRef::TargetController { slot: 0 },
                gain: CompanionGain::None,
            },
        }],
    );
    assert!(fixture_catalog_v6(vec![standalone_target_ctrl]).is_err());
}

#[test]
fn occurrence_controller_damage_requires_committed_entry_block_or_tap() {
    let card = |becomes_tapped| permanent_card_with_ability(
        AbilityKind::Triggered {
            event: TriggerEvent::Subscription(events::Subscription {
                source: events::SourceRoster::Battlefield,
                timing: events::Timing::Tap {
                    subject: events::SubjectRelation::Any,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        is_source_attached_object: Some(true),
                        ..ObjectPredicate::default()
                    },
                    becomes_tapped,
                    mana_scope: events::TapManaScope::AnyTap,
                },
                cardinality: events::Cardinality::EachMember,
                limit: None,
                intervening: None,
            }),
        },
        vec![],
        vec![Operation::DamageTo { amount: 2, recipient: RecipientRef::OccurrenceController }],
    );
    assert!(fixture_catalog_v6(vec![card(true)]).is_ok());
    assert!(fixture_catalog_v6(vec![card(false)]).is_err());

    let block_card = |subject| permanent_card_with_ability(
        AbilityKind::Triggered { event: TriggerEvent::Subscription(events::Subscription {
            source: events::SourceRoster::Battlefield,
            timing: events::Timing::Block { subject },
            cardinality: events::Cardinality::EachMember,
            limit: None,
            intervening: None,
        }) },
        vec![],
        vec![Operation::DamageTo { amount: 1, recipient: RecipientRef::OccurrenceController }],
    );
    assert!(fixture_catalog_v6(vec![block_card(events::BlockSubject::Any)]).is_ok());
    assert!(fixture_catalog_v6(vec![block_card(events::BlockSubject::SourceBecomesBlocked)]).is_err());
}

#[test]
fn turn_prevention_prohibition_stays_before_targeted_damage() {
    use np_program_mechanics::artifacts::instruction_path::EffectCondition;
    use np_program_mechanics::artifacts::quantity::{EffectiveStat, NumericComparison, PublicCondition};
    let guard = Operation::Conditional {
        condition: EffectCondition::PublicCondition(PublicCondition::ControllerCreatureNumericExists {
            characteristic: EffectiveStat::Power, comparison: NumericComparison::AtLeast,
            value: 4, exclude_source: false,
        }),
        then_body: vec![Operation::ProhibitPreventionUntilEndOfTurn],
        else_body: vec![],
    };
    let hit = Operation::Damage { amount: 2, target: 0 };
    let catalog = |body| fixture_catalog_v6(vec![spell_card(vec![TargetRequirement::AnyTarget], body)]);
    assert!(catalog(vec![guard.clone(), hit.clone()]).is_ok());
    assert!(catalog(vec![hit, guard]).is_err());
    assert!(catalog(vec![Operation::ProhibitPreventionUntilEndOfTurn]).is_err());
}

#[test]
fn announced_x_modal_draw_requires_the_exact_commander_cast_and_double_mill_modes() {
    use np_program_mechanics::artifacts::cost::{CastModeLimitCondition, CastModeLimitSpec, CostSpec, ModeId};
    use np_program_mechanics::artifacts::library::{LibraryInstruction, MillPlayer};
    use np_program_mechanics::artifacts::ModeDefinition;
    use np_program_mechanics::artifacts::quantity::{AmountArithmetic, BoundAmountRef};

    let x = AmountExpr::Captured(BoundAmountRef::AnnouncedX);
    let mode = |id, instruction| ModeDefinition {
        id: ModeId(id), targets: vec![TargetRequirement::Player], target_groups: vec![],
        instructions: vec![instruction], distinct_this_turn: false,
    };
    let mut card = spell_card(vec![], vec![]);
    let ability = &mut card.abilities[0];
    ability.min_modes = Some(1);
    ability.max_modes = Some(2);
    ability.costs = Some(CostSpec {
        x_units: 1,
        cast_mode_limit: Some(CastModeLimitSpec { condition: CastModeLimitCondition::ControlsCommander }),
        ..CostSpec::default()
    });
    ability.modes = vec![
        mode(0, Operation::DrawForAmount { amount: x.clone(), target: 0 }),
        mode(1, Operation::Library { instruction: LibraryInstruction::MillAmount {
            amount: AmountExpr::Adjusted { expr: Box::new(x),
                arithmetic: AmountArithmetic { multiplier: 2, ..AmountArithmetic::default() } },
            player: MillPlayer::Target { slot: 0 },
        }}),
    ];
    assert!(fixture_catalog_v6(vec![card.clone()]).is_ok());
    let mut wrong = card.clone();
    wrong.abilities[0].costs.as_mut().unwrap().cast_mode_limit = Some(CastModeLimitSpec {
        condition: CastModeLimitCondition::ControlsWizard,
    });
    assert!(fixture_catalog_v6(vec![wrong]).is_err());
    card.abilities[0].modes[1].instructions = vec![Operation::Library {
        instruction: LibraryInstruction::Mill { count: 2, player: MillPlayer::Target { slot: 0 } },
    }];
    assert!(fixture_catalog_v6(vec![card]).is_err());
}

#[test]
fn announced_time_counter_modes_reject_unpaid_or_wrong_target_branches() {
    use np_program_mechanics::artifacts::action_targets::SuspendedBattlefieldBranch as Branch;
    use np_program_mechanics::artifacts::cost::{CostSpec, ModeId};
    use np_program_mechanics::artifacts::ModeDefinition;
    let mut card = spell_card(vec![], vec![]);
    card.abilities[0].modes = [(false, Branch::AnyPermanent), (true, Branch::PermanentWithTimeCounter)]
        .into_iter().enumerate().map(|(id, (add, battlefield))| ModeDefinition {
            id: ModeId(id as u16), targets: vec![TargetRequirement::PermanentOrSuspended { battlefield }],
            instructions: vec![Operation::AdjustTargetTimeCountersWithX { add }],
            target_groups: vec![], distinct_this_turn: false,
        }).collect();
    card.abilities[0].mode_count = Some(1);
    assert!(fixture_catalog_v6(vec![card.clone()]).is_err());
    card.abilities[0].costs = Some(CostSpec { x_units: 1, ..Default::default() });
    assert!(fixture_catalog_v6(vec![card.clone()]).is_ok());
    card.abilities[0].modes[1].targets[0] = TargetRequirement::PermanentOrSuspended {
        battlefield: Branch::AnyPermanent,
    };
    assert!(fixture_catalog_v6(vec![card]).is_err());
}

#[test]
fn grouped_opponent_drain_admits_two_independent_optional_creature_clauses() {
    use np_program_mechanics::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};
    use np_program_mechanics::artifacts::instruction::CreatureClauseAction;
    use np_program_mechanics::artifacts::recipient::{CompanionGain, LifeBatch};

    let mut card = spell_card(vec![], vec![
        Operation::LifeBatch { batch: LifeBatch {
            amount: AmountExpr::Fixed(1),
            losers: RecipientRef::AnnouncedPlayerSet { group: 0 },
            gain: CompanionGain::Simultaneous { amount: AmountExpr::Fixed(1),
                recipient: RecipientRef::Controller },
        }},
        Operation::ApplyCreatureClause { group: 1,
            action: CreatureClauseAction::ModifyFixedStats { power: 1, toughness: 1 } },
        Operation::ApplyCreatureClause { group: 2,
            action: CreatureClauseAction::ModifyFixedStats { power: -1, toughness: -1 } },
    ]);
    card.abilities[0].target_groups = vec![
        TargetGroup::new(TargetGroupId(0), TargetRequirement::OpponentPlayer, TargetCount::Fixed(1)),
        TargetGroup::new(TargetGroupId(1), TargetRequirement::Creature, TargetCount::up_to(1)),
        TargetGroup::new(TargetGroupId(2), TargetRequirement::Creature, TargetCount::up_to(1)),
    ];
    assert!(fixture_catalog_v6(vec![card.clone()]).is_ok());
    let mut wrong = card.clone();
    wrong.abilities[0].target_groups[0].requirement = TargetRequirement::Player;
    assert!(fixture_catalog_v6(vec![wrong]).is_err());
    let mut wrong = card.clone();
    wrong.abilities[0].target_groups[1].globally_distinct = true;
    assert!(fixture_catalog_v6(vec![wrong]).is_err());
    card.abilities[0].instructions.swap(1, 2);
    assert!(fixture_catalog_v6(vec![card]).is_err());
}

#[test]
fn selected_life_gain_lock_requires_an_untargeted_nonrepeating_spell_mode() {
    use np_program_mechanics::artifacts::cost::ModeId;
    use np_program_mechanics::artifacts::ModeDefinition;
    let mode = |id, op| ModeDefinition {
        id: ModeId(id), targets: vec![], target_groups: vec![],
        instructions: vec![op], distinct_this_turn: false,
    };
    let mut card = spell_card(vec![], vec![]);
    card.abilities[0].modes = vec![
        mode(0, Operation::ProhibitLifeGainUntilEndOfTurn { opponents_only: true }),
        mode(1, Operation::GainLife { amount: 1 }),
    ];
    assert!(fixture_catalog_v6(vec![card.clone()]).is_ok());
    let mut wrong = card.clone();
    wrong.abilities[0].modes[0].instructions = vec![
        Operation::ProhibitLifeGainUntilEndOfTurn { opponents_only: false },
    ];
    assert!(fixture_catalog_v6(vec![wrong]).is_err());
    card.abilities[0].modes[0].targets = vec![TargetRequirement::Player];
    assert!(fixture_catalog_v6(vec![card]).is_err());
}

#[test]
fn table_life_modes_admit_only_the_sources_actual_damage_occurrence() {
    use np_program_mechanics::artifacts::cost::ModeId;
    use np_program_mechanics::artifacts::ModeDefinition;
    use np_program_mechanics::artifacts::recipient::{CompanionGain, LifeBatch};
    let mode = |id, op| ModeDefinition {
        id: ModeId(id), targets: vec![], target_groups: vec![],
        instructions: vec![op], distinct_this_turn: false,
    };
    let subscription = |recipient| events::Subscription {
        source: events::SourceRoster::Battlefield,
        timing: events::Timing::SelfDamageDealt { recipient, combat: None, opponents_only: false },
        cardinality: events::Cardinality::EachMember, intervening: None, limit: None,
    };
    let build = |recipient| {
        let mut card = permanent_card_with_ability(AbilityKind::Triggered {
            event: TriggerEvent::Subscription(subscription(recipient)),
        }, vec![], vec![]);
        let trigger = card.abilities.iter_mut().find(|a| matches!(a.kind, AbilityKind::Triggered { .. })).unwrap();
        trigger.modes = vec![
            mode(0, Operation::LifeBatch { batch: LifeBatch {
                amount: AmountExpr::Fixed(1), losers: RecipientRef::AllPlayers, gain: CompanionGain::None,
            }}),
            mode(1, Operation::GainLifeAmount { amount: AmountExpr::Fixed(1), recipient: RecipientRef::AllPlayers }),
        ];
        fixture_catalog_v6(vec![card])
    };
    assert!(build(events::DamageRecipientKind::Any).is_ok());
    assert!(build(events::DamageRecipientKind::Player).is_err());
}

#[test]
fn bounded_x_per_target_damage_requires_a_paid_x_and_a_damageable_optional_group() {
    use np_program_mechanics::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};
    use np_program_mechanics::artifacts::allocated_damage::AllocatedDamage;
    use np_program_mechanics::artifacts::cost::CostSpec;
    use np_program_mechanics::artifacts::quantity::BoundAmountRef;
    let mut card = spell_card(vec![], vec![Operation::AllocatedDamage {
        allocation: AllocatedDamage::EachTarget {
            group: TargetGroupId(0), amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
        },
    }]);
    card.abilities[0].target_groups = vec![TargetGroup::new(
        TargetGroupId(0), TargetRequirement::AnyTarget, TargetCount::up_to(3),
    )];
    card.abilities[0].costs = Some(CostSpec { x_units: 1, ..CostSpec::default() });
    assert!(fixture_catalog_v6(vec![card.clone()]).is_ok());
    let mut no_x = card.clone();
    no_x.abilities[0].costs = None;
    assert!(fixture_catalog_v6(vec![no_x]).is_err());
    card.abilities[0].target_groups[0].requirement = TargetRequirement::PermanentOrPlayer;
    assert!(fixture_catalog_v6(vec![card]).is_err());
}

#[test]
fn fixed_life_gain_for_all_players_admits_spell_and_untargeted_self_entry() {
    let gain = Operation::GainLifeAmount {
        amount: AmountExpr::Fixed(4), recipient: RecipientRef::AllPlayers,
    };
    let kind = AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield };
    assert!(fixture_catalog_v6(vec![permanent_card_with_ability(kind.clone(), vec![], vec![gain.clone()])]).is_ok());
    assert!(fixture_catalog_v6(vec![permanent_card_with_ability(kind, vec![TargetRequirement::Player], vec![gain.clone()])]).is_err());
    assert!(fixture_catalog_v6(vec![spell_card(vec![], vec![gain.clone()])]).is_ok());

    let unrelated = AbilityKind::Triggered { event: TriggerEvent::SelfAttacked };
    assert!(fixture_catalog_v6(vec![permanent_card_with_ability(unrelated, vec![], vec![gain])]).is_err());
}

#[test]
fn damage_received_controller_amount_needs_a_self_damage_receipt() {
    let operation = Operation::DamageToAmount {
        recipient: RecipientRef::Controller,
        amount: AmountExpr::Captured(BoundAmountRef::CommittedEventAmount),
    };
    for (event, allowed) in [
        (TriggerEvent::DamageDealtToSelf { combat: None }, true),
        (TriggerEvent::SelfEnteredBattlefield, false),
    ] {
        let card = permanent_card_with_ability(AbilityKind::Triggered { event },
            vec![], vec![operation.clone()]);
        assert_eq!(fixture_catalog_v6(vec![card]).is_ok(), allowed);
    }
    assert!(fixture_catalog_v6(vec![spell_card(vec![], vec![operation])]).is_err());
}

#[test]
fn controller_damage_v6_and_legacy_tap_authority() {
    use np_program_mechanics::artifacts::CapabilityProfile;
    use np_program_mechanics::artifacts::effect_operands::{
        DamageAuthority, DamageOperand, Magnitude,
    };

    let catalog_at_version = |card: CardDefinition, version: u16| {
        Catalog::from_lowered_card(card, Vec::new(), version, CapabilityProfile::CommanderReview)
    };
    let self_tap_trigger = TriggerEvent::Subscription(events::Subscription {
        source: events::SourceRoster::Battlefield,
        timing: events::Timing::Tap {
            subject: events::SubjectRelation::Source,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..ObjectPredicate::default()
            },
            becomes_tapped: true,
            mana_scope: events::TapManaScope::AnyTap,
        },
        cardinality: events::Cardinality::EachMember,
        limit: None,
        intervening: None,
    });
    let controller_damage = |amount| Operation::DamageTo {
        amount,
        recipient: RecipientRef::Controller,
    };

    // Schema 6 untargeted spell uses FixedSetSource.
    let spell = spell_card(vec![], vec![controller_damage(2)]);
    let spell_v6 = fixture_catalog_v6(vec![spell.clone()]).unwrap();
    let admitted_spell =
        admit_ability_body(&spell_v6, &spell.abilities[0], None).unwrap();
    assert_eq!(
        admitted_spell[0].operand,
        CanonicalEffect::Damage(DamageOperand {
            amount: Magnitude::Fixed(2),
            recipients: vec![RecipientRef::Controller],
            source: DamageAuthority::FixedSetSource,
        })
    );
    assert!(catalog_at_version(spell, 5).is_err());

    // Schema 6 targeted spell using its target alongside controller damage is admitted.
    let targeted_spell = spell_card(
        vec![TargetRequirement::Creature],
        vec![Operation::Destroy { target: 0 }, controller_damage(2)],
    );
    assert!(fixture_catalog_v6(vec![targeted_spell]).is_ok());

    // Schema 6 non-self-tap trigger uses FixedSetSource; schema 5 rejects it.
    let etb = permanent_card_with_ability(
        AbilityKind::Triggered {
            event: TriggerEvent::SelfEnteredBattlefield,
        },
        vec![],
        vec![controller_damage(1)],
    );
    let etb_v6 = fixture_catalog_v6(vec![etb.clone()]).unwrap();
    let admitted_etb = admit_ability_body(&etb_v6, &etb.abilities[1], None).unwrap();
    assert_eq!(
        admitted_etb[0].operand,
        CanonicalEffect::Damage(DamageOperand {
            amount: Magnitude::Fixed(1),
            recipients: vec![RecipientRef::Controller],
            source: DamageAuthority::FixedSetSource,
        })
    );
    assert!(catalog_at_version(etb, 5).is_err());

    // Schema 6 ordered leaf inside Sequence is admitted.
    let sequenced = spell_card(
        vec![],
        vec![Operation::Sequence {
            body: vec![Operation::Draw { amount: 1 }, controller_damage(1)],
        }],
    );
    assert!(fixture_catalog_v6(vec![sequenced]).is_ok());

    // Zero amount remains rejected at schema 6.
    let zero = spell_card(vec![], vec![controller_damage(0)]);
    assert!(fixture_catalog_v6(vec![zero]).is_err());

    // Self-tap trigger keeps TappedSourceController at both schema 5 and schema 6.
    let tap = permanent_card_with_ability(
        AbilityKind::Triggered {
            event: self_tap_trigger,
        },
        vec![],
        vec![controller_damage(1)],
    );
    let tap_v6 = fixture_catalog_v6(vec![tap.clone()]).unwrap();
    let admitted_tap_v6 = admit_ability_body(&tap_v6, &tap.abilities[1], None).unwrap();
    assert_eq!(
        admitted_tap_v6[0].operand,
        CanonicalEffect::Damage(DamageOperand {
            amount: Magnitude::Fixed(1),
            recipients: vec![RecipientRef::Controller],
            source: DamageAuthority::TappedSourceController,
        })
    );
    let tap_v5 = catalog_at_version(tap.clone(), 5).unwrap();
    let admitted_tap_v5 = admit_ability_body(&tap_v5, &tap.abilities[1], None).unwrap();
    assert_eq!(
        admitted_tap_v5[0].operand,
        CanonicalEffect::Damage(DamageOperand {
            amount: Magnitude::Fixed(1),
            recipients: vec![RecipientRef::Controller],
            source: DamageAuthority::TappedSourceController,
        })
    );
}

#[test]
fn wave5_lifted_operations_admit_v6_and_reject_v5() {
    use np_program_mechanics::artifacts::library::{LibraryInstruction, MillPlayer};
    use np_program_mechanics::artifacts::{CapabilityProfile, CounterKind};
    use np_program_mechanics::artifacts::instruction::PowerDamageParticipantRef;
    use np_program_mechanics::combat_spec::CreatureDamageMode;

    let catalog_at_version = |card: CardDefinition, version: u16| {
        Catalog::from_lowered_card(card, Vec::new(), version, CapabilityProfile::CommanderReview)
    };

    // 1. Incubate
    let incubate = spell_card(
        vec![],
        vec![Operation::Incubate {
            amount: AmountExpr::Fixed(2),
            repetitions: 1,
        }],
    );
    assert!(fixture_catalog_v6(vec![incubate.clone()]).is_ok());
    assert!(catalog_at_version(incubate, 5).is_err());

    // 2. RemoveCounters
    let remove_counters = spell_card(
        vec![TargetRequirement::Creature],
        vec![Operation::RemoveCounters {
            target: Some(0),
            kind: CounterKind::PlusOnePlusOne,
            count: 1,
        }],
    );
    assert!(fixture_catalog_v6(vec![remove_counters.clone()]).is_ok());
    assert!(catalog_at_version(remove_counters, 5).is_err());

    // 3. DoubleCountersOnTargets
    let double_counters = spell_card(
        vec![TargetRequirement::Creature],
        vec![Operation::DoubleCountersOnTargets {
            targets: vec![0],
            kind: Some(CounterKind::PlusOnePlusOne),
            announced_target_count: false,
        }],
    );
    assert!(fixture_catalog_v6(vec![double_counters.clone()]).is_ok());
    assert!(catalog_at_version(double_counters, 5).is_err());

    // 4. MoveCounters { optional: false } admits v6, rejects v5; optional: true rejects v6
    let move_counters = spell_card(
        vec![TargetRequirement::Creature, TargetRequirement::Creature],
        vec![Operation::MoveCounters {
            from: Some(0),
            to: Some(1),
            kind: Some(CounterKind::PlusOnePlusOne),
            count: Some(1),
            optional: false,
        }],
    );
    assert!(fixture_catalog_v6(vec![move_counters.clone()]).is_ok());
    assert!(catalog_at_version(move_counters, 5).is_err());

    let move_counters_optional = spell_card(
        vec![TargetRequirement::Creature, TargetRequirement::Creature],
        vec![Operation::MoveCounters {
            from: Some(0),
            to: Some(1),
            kind: Some(CounterKind::PlusOnePlusOne),
            count: Some(1),
            optional: true,
        }],
    );
    assert!(fixture_catalog_v6(vec![move_counters_optional]).is_err());

    // 5. LibraryInstruction::MillAmount
    let mill_amount = spell_card(
        vec![TargetRequirement::Player],
        vec![Operation::Library {
            instruction: LibraryInstruction::MillAmount {
                player: MillPlayer::Target { slot: 0 },
                amount: AmountExpr::Fixed(3),
            },
        }],
    );
    assert!(fixture_catalog_v6(vec![mill_amount.clone()]).is_ok());
    assert!(catalog_at_version(mill_amount, 5).is_err());

    // 6. CreaturePowerDamageBy
    let bite = spell_card(
        vec![TargetRequirement::Creature],
        vec![Operation::CreaturePowerDamageBy {
            source: PowerDamageParticipantRef::Source,
            recipient: PowerDamageParticipantRef::Target { slot: 0 },
            mode: CreatureDamageMode::OneSided,
        }],
    );
    assert!(fixture_catalog_v6(vec![bite.clone()]).is_ok());
    assert!(catalog_at_version(bite, 5).is_err());

    // 7. Station
    let station = spell_card(vec![], vec![Operation::Station]);
    assert!(fixture_catalog_v6(vec![station.clone()]).is_ok());
    assert!(catalog_at_version(station, 5).is_err());

    // 8. DestroyTargets with announced_target_count: true admits v6, rejects v5
    let mut destroy_targets = spell_card(
        vec![],
        vec![Operation::DestroyTargets {
            targets: Vec::new(),
            regeneration: np_program_mechanics::artifacts::recipient::RegenerationPolicy::Allowed,
            announced_target_count: true,
        }],
    );
    assert!(fixture_catalog_v6(vec![destroy_targets.clone()]).is_err());
    destroy_targets.abilities[0].target_groups = vec![np_program_mechanics::artifacts::action_targets::TargetGroup::new(
        np_program_mechanics::artifacts::action_targets::TargetGroupId(0), TargetRequirement::Creature,
        np_program_mechanics::artifacts::action_targets::TargetCount::up_to(2),
    )];
    assert!(fixture_catalog_v6(vec![destroy_targets.clone()]).is_ok());
    assert!(catalog_at_version(destroy_targets, 5).is_err());

    // 9. CreateTokenThenCounters
    let fractal_id = format!("token:{SPELL_ID}:spell:0");
    let fractal = TokenDefinition {
        id: fractal_id,
        parent_card: SPELL_ID.into(),
        parent_ability: format!("{SPELL_ID}:spell"),
        instruction_path: None,
        definition_sha256: String::new(),
        name: "Fractal Token".into(),
        card_types: vec![CardType::Creature],
        subtypes: vec!["fractal".into()],
        colors: vec![ManaColor::Green, ManaColor::Blue],
        power: Some(0),
        toughness: Some(0),
        keywords: vec![],
        abilities: vec![],
        legendary: false,
    };
    let create_then_counters = spell_card(
        vec![],
        vec![Operation::CreateTokenThenCounters {
            token: fractal.clone(),
            amount: AmountExpr::Fixed(3),
        }],
    );
    assert!(Catalog::from_lowered_card(
        create_then_counters.clone(),
        vec![fractal.clone()],
        6,
        CapabilityProfile::CommanderReview,
    )
    .is_ok());
    assert!(Catalog::from_lowered_card(
        create_then_counters,
        vec![fractal],
        5,
        CapabilityProfile::CommanderReview,
    )
    .is_err());
}

#[test]
fn optional_single_target_modifiers_require_up_to_one_target_group() {
    use np_program_mechanics::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};
    use np_program_mechanics::artifacts::quantity::{
        AmountArithmetic, ObjectRead, TurnMetric, ZoneScope,
    };

    let group_up_to_one = TargetGroup::new(
        TargetGroupId(0),
        TargetRequirement::Creature,
        TargetCount::UpTo(1),
    );
    let modifier = np_program_mechanics::layer_spec::Modifier {
        granted_abilities: Vec::new(),
        power: -1,
        toughness: -1,
        keywords: vec![],
        remove_keywords: Vec::new(),
        protection: Vec::new(),
    };

    // ModifyTargets with up_to: Some(1) + UpTo(1) target group (including Amass followup).
    let mut fixed_card = spell_card(
        vec![],
        vec![
            Operation::ModifyTargets {
                targets: vec![0],
                modifier: modifier.clone(),
                up_to: Some(1),
                condition: None,
            },
            Operation::Amass {
                amount: AmountExpr::Fixed(2),
                subtype: "Zombie".into(),
            },
        ],
    );
    fixed_card.abilities[0].target_groups = vec![group_up_to_one.clone()];
    let fixed_catalog = fixture_catalog_v6(vec![fixed_card.clone()]).unwrap();
    assert!(validate_ability_operations(&fixed_catalog, &fixed_card.abilities[0]).is_ok());

    // ModifyTargetDynamic with up_to: Some(1) + UpTo(1) target group (Gumdrop Poisoner shape).
    let neg_life_gained = AmountExpr::Adjusted {
        expr: Box::new(AmountExpr::PublicQuery {
            quantity: QueryQuantity {
                domain: QueryDomain::TurnHistory(TurnMetric::LifeGained {
                    scope: ZoneScope::Controller,
                }),
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            },
            read: ObjectRead::Current,
        }),
        arithmetic: AmountArithmetic {
            multiplier: -1,
            ..AmountArithmetic::default()
        },
    };
    let mut dyn_card = spell_card(
        vec![],
        vec![Operation::ModifyTargetDynamic {
            target: 0,
            power: neg_life_gained.clone(),
            toughness: neg_life_gained.clone(),
            keywords: vec![],
            up_to: Some(1),
            condition: None,
        }],
    );
    dyn_card.abilities[0].target_groups = vec![group_up_to_one];
    let dyn_catalog = fixture_catalog_v6(vec![dyn_card.clone()]).unwrap();
    assert!(validate_ability_operations(&dyn_catalog, &dyn_card.abilities[0]).is_ok());

    // Fail closed: flat mandatory targets cannot carry ModifyTargetDynamic { up_to: Some(1) }.
    let mut flat_dyn = dyn_card.clone();
    flat_dyn.abilities[0].target_groups.clear();
    flat_dyn.abilities[0].targets = vec![TargetRequirement::Creature];
    assert!(validate_ability_operations(&dyn_catalog, &flat_dyn.abilities[0]).is_err());

    // Fail closed: Fixed(1) target group cannot carry ModifyTargetDynamic { up_to: Some(1) }.
    let mut fixed_group_dyn = dyn_card.clone();
    fixed_group_dyn.abilities[0].target_groups[0].count = TargetCount::Fixed(1);
    assert!(validate_ability_operations(&dyn_catalog, &fixed_group_dyn.abilities[0]).is_err());

    // Fail closed: up_to > 1 is invalid on ModifyTargetDynamic.
    let mut bad_up_to = dyn_card;
    bad_up_to.abilities[0].instructions = vec![Operation::ModifyTargetDynamic {
        target: 0,
        power: neg_life_gained.clone(),
        toughness: neg_life_gained,
        keywords: vec![],
        up_to: Some(2),
        condition: None,
    }];
    assert!(validate_ability_operations(&dyn_catalog, &bad_up_to.abilities[0]).is_err());
}

#[test]
fn selected_graveyard_count_must_match_the_milled_player() {
    use np_program_mechanics::artifacts::library::{LibraryInstruction, MillPlayer};
    use np_program_mechanics::artifacts::quantity::BoundAmountRef;

    let mill = |slot| Operation::Library {
        instruction: LibraryInstruction::MillAmount {
            player: MillPlayer::Target { slot: 0 },
            amount: AmountExpr::Captured(BoundAmountRef::TargetPlayerGraveyardCount { slot }),
        },
    };
    let player = TargetRequirement::Player;
    assert!(fixture_catalog_v6(vec![spell_card(vec![player.clone()], vec![mill(0)])]).is_ok());
    let mismatched = spell_card(vec![player.clone(), player], vec![mill(1)]);
    assert!(fixture_catalog_v6(vec![mismatched]).is_err());
}

#[test]
#[ignore = "requires np-card-program Catalog::validate_operation / Operation::requires_v4/v5/v6"]
fn grant_cast_permission_shapes_admitted_at_v6_and_rejected_below_v6() {
    use np_program_mechanics::artifacts::CapabilityProfile;
    use np_program_mechanics::artifacts::instruction::{
        CastPermissionGrant, LinkedDeathCastPhase, TemporaryCastTimingScope,
    };

    let catalog_at_version = |card: CardDefinition, version: u16| {
        Catalog::from_lowered_card(card, Vec::new(), version, CapabilityProfile::CommanderReview)
    };

    // TemporaryTiming (Borne Upon a Wind / Teferi / Progenitor's Icon / Scout's Warning)
    for (scope, next_turn) in [
        (TemporaryCastTimingScope::Spells, false),
        (TemporaryCastTimingScope::CreatureSpells, false),
        (TemporaryCastTimingScope::SorcerySpells, false),
        (TemporaryCastTimingScope::SorcerySpells, true),
        (TemporaryCastTimingScope::NextSorcery, false),
        (TemporaryCastTimingScope::NextCreatureCard, false),
        (TemporaryCastTimingScope::NextChosenType, false),
    ] {
        let card = spell_card(
            vec![],
            vec![Operation::GrantCastPermission {
                grant: CastPermissionGrant::TemporaryTiming {
                    scope,
                    until_controller_next_turn: next_turn,
                },
            }],
        );
        assert!(fixture_catalog_v6(vec![card.clone()]).is_ok());
        assert!(catalog_at_version(card, 5).is_err());
    }

    let turn = spell_card(vec![], vec![Operation::GrantCastPermission {
        grant: CastPermissionGrant::OwnedGraveyardTurnWithExile,
    }]);
    assert!(fixture_catalog_v6(vec![turn.clone()]).is_ok());
    assert!(catalog_at_version(turn, 5).is_err());
    let unpaid = spell_card(vec![], vec![Operation::GrantCastPermission {
        grant: CastPermissionGrant::CurrentOwnedLegendaryGraveyardCards,
    }]);
    assert!(fixture_catalog_v6(vec![unpaid]).is_err());

    // OneOwnedGraveyardCreature (Chainer)
    let chainer = spell_card(
        vec![],
        vec![Operation::GrantCastPermission {
            grant: CastPermissionGrant::OneOwnedGraveyardCreature,
        }],
    );
    assert!(fixture_catalog_v6(vec![chainer.clone()]).is_ok());
    assert!(catalog_at_version(chainer, 5).is_err());

    // OwnedGraveyardCard (Emry / Zul Ashur)
    let own_gy_artifact = TargetRequirement::OwnGraveyard {
        predicate: ObjectPredicate {
            zones: vec![Zone::Graveyard],
            types_any: vec![CardType::Artifact],
            ..ObjectPredicate::default()
        },
        maximum_mana_value: None,
    };
    let emry = spell_card(
        vec![own_gy_artifact],
        vec![Operation::GrantCastPermission {
            grant: CastPermissionGrant::OwnedGraveyardCard {
                target: 0,
                types_any: vec![CardType::Artifact],
            },
        }],
    );
    assert!(fixture_catalog_v6(vec![emry.clone()]).is_ok());
    assert!(catalog_at_version(emry, 5).is_err());

    // Reject battlefield creature target for OwnedGraveyardCard.
    let bad_emry = spell_card(
        vec![TargetRequirement::Creature],
        vec![Operation::GrantCastPermission {
            grant: CastPermissionGrant::OwnedGraveyardCard {
                target: 0,
                types_any: vec![CardType::Artifact],
            },
        }],
    );
    assert!(fixture_catalog_v6(vec![bad_emry]).is_err());

    // LibraryTopLifePlayTurn (Gwenom)
    let gwenom = permanent_card_with_ability(
        AbilityKind::Triggered {
            event: TriggerEvent::SelfAttacked,
        },
        vec![],
        vec![Operation::GrantCastPermission {
            grant: CastPermissionGrant::LibraryTopLifePlayTurn,
        }],
    );
    assert!(fixture_catalog_v6(vec![gwenom.clone()]).is_ok());
    assert!(catalog_at_version(gwenom, 5).is_err());

    // LinkedSubtypeDeathCast (Serpent's Soul-Jar)
    let soul_jar_grant = spell_card(
        vec![],
        vec![Operation::GrantCastPermission {
            grant: CastPermissionGrant::LinkedSubtypeDeathCast {
                binding_id: "controlled-elf-death:one-linked-creature-spell-v1".into(),
                phase: LinkedDeathCastPhase::Grant,
            },
        }],
    );
    assert!(fixture_catalog_v6(vec![soul_jar_grant.clone()]).is_ok());
    assert!(catalog_at_version(soul_jar_grant, 5).is_err());

    let bad_soul_jar = spell_card(
        vec![],
        vec![Operation::GrantCastPermission {
            grant: CastPermissionGrant::LinkedSubtypeDeathCast {
                binding_id: "   ".into(),
                phase: LinkedDeathCastPhase::Grant,
            },
        }],
    );
    assert!(fixture_catalog_v6(vec![bad_soul_jar]).is_err());
}
