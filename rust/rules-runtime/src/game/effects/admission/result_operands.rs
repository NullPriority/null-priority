mod combat_occurrences;
mod counters;
pub(super) mod tokens;
mod untap;
mod zone_changes;

use super::{invalid_artifact, stack_activation};
use crate::game::events;
use crate::game::artifacts::{
    AbilityDefinition, AbilityKind, ActivationResult, ActivationTiming, CardType, Catalog,
    ChosenCreatureTypeResult, ControllerRelation, CounterKind, CreatureTypeChoiceEffect,
    CreatureTypeTargetSet, ObjectPredicate, Operation, RecipientRef, TargetRequirement, TriggerEvent,
};
use crate::game::artifacts::quantity::{AmountExpr, BoundAmountRef};
use crate::game::state::Zone;
use crate::game::wire::Error;
use super::predicates::{
    battlefield_creature, battlefield_creature_or_subtype_v6, battlefield_only,
    has_selected_sacrifice, is_permanent_target_requirement, is_resolving_kind,
    is_spell_or_triggered,
};

fn exact_commander_x_draw_mill_modes(ability: &AbilityDefinition) -> bool {
    use crate::game::artifacts::cost::CastModeLimitCondition;
    use crate::game::artifacts::{LibraryInstruction, library::MillPlayer};
    use crate::game::artifacts::quantity::AmountArithmetic;
    if ability.targets.len() != 0 || !ability.target_groups.is_empty()
        || !ability.instructions.is_empty() || ability.allow_repeat_modes
        || !ability.costs.as_ref().and_then(|cost| cost.cast_mode_limit.as_ref())
            .is_some_and(|limit| limit.condition == CastModeLimitCondition::ControlsCommander)
    {
        return false;
    }
    let [draw, mill] = ability.modes.as_slice() else { return false };
    if ![draw, mill].into_iter().all(|mode| {
        mode.targets == [TargetRequirement::Player] && mode.target_groups.is_empty()
    }) {
        return false;
    }
    matches!(draw.instructions.as_slice(), [Operation::DrawForAmount {
        target: 0, amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
    }]) && matches!(mill.instructions.as_slice(), [Operation::Library {
        instruction: LibraryInstruction::MillAmount { player: MillPlayer::Target { slot: 0 },
            amount: AmountExpr::Adjusted { expr, arithmetic },
        },
    }] if **expr == AmountExpr::Captured(BoundAmountRef::AnnouncedX)
        && *arithmetic == (AmountArithmetic { multiplier: 2, offset: 0, divisor: None, rounding: None }))
}

pub(super) fn exact_drain_and_creature_clauses(
    ability: &AbilityDefinition,
    groups: &[crate::game::artifacts::action_targets::TargetGroup],
) -> bool {
    use crate::game::artifacts::action_targets::TargetCount;
    use crate::game::artifacts::instruction::CreatureClauseAction;
    let [opponent, plus, minus] = groups else { return false };
    let creature = |group: &crate::game::artifacts::action_targets::TargetGroup| {
        group.count == TargetCount::up_to(1)
            && (group.requirement == TargetRequirement::Creature
                || matches!(&group.requirement, TargetRequirement::Object { predicate }
                    if battlefield_creature(predicate)))
    };
    matches!(ability.kind, AbilityKind::Spell) && !ability.has_mode_shape() && ability.targets.is_empty()
        && groups.iter().enumerate().all(|(index, group)|
            usize::from(group.id.0) == index && !group.globally_distinct
                && group.division.is_none() && group.division_spec.is_none())
        && opponent.requirement == TargetRequirement::OpponentPlayer
        && matches!(opponent.count, TargetCount::Fixed(1) | TargetCount::Range { minimum: 1, maximum: 1 })
        && creature(plus) && creature(minus)
        && matches!(ability.instructions.as_slice(),
            [Operation::LifeBatch { batch },
             Operation::ApplyCreatureClause { group: 1, action: CreatureClauseAction::ModifyFixedStats { power: 1.., toughness: 1.. } },
             Operation::ApplyCreatureClause { group: 2, action: CreatureClauseAction::ModifyFixedStats { power: ..=-1, toughness: ..=-1 } }]
                if batch.losers == (RecipientRef::AnnouncedPlayerSet { group: 0 }) && batch.has_closed_recipients())
}

fn exact_player_draw_counter_groups(
    player: &crate::game::artifacts::action_targets::TargetGroup,
    creature: &crate::game::artifacts::action_targets::TargetGroup,
    controlled: bool,
) -> bool {
    use crate::game::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};
    let rich = TargetRequirement::Object { predicate: ObjectPredicate {
        zones: vec![Zone::Battlefield], types_any: vec![CardType::Creature],
        controller: if controlled { ControllerRelation::ContextController } else { ControllerRelation::Any },
        ..Default::default()
    }};
    *player == TargetGroup::new(TargetGroupId(0), TargetRequirement::Player, TargetCount::Fixed(1))
        && (*creature == TargetGroup::new(TargetGroupId(1), rich, TargetCount::up_to(1))
            || !controlled && *creature == TargetGroup::new(
                TargetGroupId(1), TargetRequirement::Creature, TargetCount::up_to(1),
            ))
}

pub(in crate::game::effects) fn exact_player_draw_loss_and_counter(
    ability: &AbilityDefinition,
    groups: &[crate::game::artifacts::action_targets::TargetGroup],
) -> bool {
    use crate::game::artifacts::instruction::CreatureClauseAction;
    use crate::game::artifacts::recipient::CompanionGain;
    let [player, creature] = groups else { return false };
    matches!(ability.kind, AbilityKind::Spell)
        && ability.targets.is_empty() && !ability.has_mode_shape()
        && exact_player_draw_counter_groups(player, creature, false)
        && matches!(ability.instructions.as_slice(), [
            Operation::DrawFor { amount: 2, recipient: RecipientRef::AnnouncedTarget { slot: 0 } },
            Operation::LifeBatch { batch },
            Operation::ApplyCreatureClause {
                group: 1, action: CreatureClauseAction::PlacePlusOneCounters { amount: 1 },
            },
        ] if batch.losers == (RecipientRef::AnnouncedTarget { slot: 0 })
            && batch.amount == AmountExpr::Fixed(2)
            && batch.gain == CompanionGain::None)
}

fn exact_self_damage_table_life_modes(ability: &AbilityDefinition) -> bool {
    use crate::game::artifacts::recipient::CompanionGain;
    use crate::game::events::{Cardinality, DamageRecipientKind, SourceRoster, Timing};
    let [loss, gain] = ability.modes.as_slice() else { return false };
    ability.mode_count.is_none_or(|count| count == 1) && !ability.allow_repeat_modes
        && ability.min_modes.is_none() && ability.max_modes.is_none()
        && ability.costs.is_none() && ability.instructions.is_empty()
        && ability.targets.is_empty() && ability.target_groups.is_empty()
        && [loss, gain].into_iter().all(|mode| mode.targets.is_empty() && mode.target_groups.is_empty())
        && matches!(&ability.kind, AbilityKind::Triggered { event: TriggerEvent::Subscription(sub) }
            if sub.source == SourceRoster::Battlefield && sub.cardinality == Cardinality::EachMember
                && sub.limit.is_none() && sub.intervening.is_none()
                && matches!(sub.timing, Timing::SelfDamageDealt {
                    recipient: DamageRecipientKind::Any, combat: None, opponents_only: false,
                }))
        && matches!(loss.instructions.as_slice(), [Operation::LifeBatch { batch }]
            if batch.losers == RecipientRef::AllPlayers && batch.amount == AmountExpr::Fixed(1)
                && batch.gain == CompanionGain::None)
        && gain.instructions == [Operation::GainLifeAmount {
            amount: AmountExpr::Fixed(1), recipient: RecipientRef::AllPlayers,
        }]
}

fn mode_has_conflicting_role_authority(
    ability: &AbilityDefinition,
    instructions: &[Operation],
    operation: &Operation,
) -> bool {
    ability.has_mode_shape() && (!matches!(ability.kind, AbilityKind::Spell)
        || ability.effective_mode_bounds() != Some((1, 1))
        || ability.allow_repeat_modes
        || ability.costs.as_ref().is_some_and(|cost| cost.entwine.is_some() || cost.cast_mode_limit.is_some())
        || instructions != std::slice::from_ref(operation))
}

fn grouped_creature_restriction_body(
    instructions: &[Operation], groups: &[crate::game::artifacts::TargetGroup],
) -> bool {
    use crate::game::artifacts::action_targets::TargetGroupId;
    use crate::game::artifacts::instruction::CreatureClauseAction;
    use crate::game::artifacts::recipient::{DestructionBatch, RegenerationPolicy};
    use crate::game::artifacts::TargetGroup;
    match instructions {
        [Operation::DestructionBatch { batch: DestructionBatch {
             recipients: RecipientRef::AnnouncedTarget { slot: 0 }, regeneration: RegenerationPolicy::Allowed,
         }},
         Operation::ApplyCreatureClause { group: 1, action: CreatureClauseAction::CantBlockUntilEndOfTurn }]
            => groups == TargetGroup::land_then_optional_creatures(),
        [Operation::ApplyCreatureClause { group: 0, action: CreatureClauseAction::ModifyFixedStats { power: 1, toughness: 0 } },
         Operation::ApplyCreatureClause { group: 0, action: CreatureClauseAction::CantBeBlockedUntilEndOfTurn }]
            => groups == [TargetGroup::optional_creature_pair(TargetGroupId(0))],
        _ => false,
    }
}

pub(super) fn validate_result_operands(
    catalog: &Catalog,
    ability: &AbilityDefinition,
    targets: &[TargetRequirement],
    instructions: &[Operation],
    target_groups: &[crate::game::artifacts::action_targets::TargetGroup],
    operation: &Operation,
) -> Result<(), Error> {
    use crate::game::combat::creature_damage::CreatureDamageMode;
    let source = matches!(ability.kind, AbilityKind::Spell);
    if matches!(operation, Operation::ExileBelowRevealedManaValue | Operation::ExileTargetUpToRevealedPower) {
        let role = if matches!(operation, Operation::ExileTargetUpToRevealedPower) {
            matches!(targets, [TargetRequirement::Creature])
                || matches!(targets, [TargetRequirement::Object { predicate }] if battlefield_creature(predicate))
        } else {
            targets.is_empty()
        };
        if catalog.schema_version() < 6 || !source || !role || !target_groups.is_empty()
            || ability.has_mode_shape() || instructions != std::slice::from_ref(operation)
            || !ability.costs.as_ref().is_some_and(|cost|
                cost.objects == [crate::game::artifacts::cost::ObjectCost::RevealCreature { colorless: true }])
        {
            return Err(invalid_artifact("revealed threshold exile requires its exact colorless creature price and target role"));
        }
    }
    let self_attack = matches!(&ability.kind,
            AbilityKind::Triggered { event: TriggerEvent::SelfAttacked }
            | AbilityKind::Triggered { event: TriggerEvent::Subscription(events::Subscription {
                source: events::SourceRoster::Battlefield, cardinality: events::Cardinality::EachMember,
                limit: None, intervening: None,
                timing: events::Timing::Attack { subject: events::AttackSubject::Source },
            }) });
    let exact_defender_draw = catalog.schema_version() == 6 && !ability.has_mode_shape()
        && targets.is_empty() && target_groups.is_empty()
        && matches!(instructions, [Operation::OptionalControlled { optional }]
            if optional.is_defender_draw_and_remove_source())
        && self_attack;
    let exact_counter_draw = || catalog.schema_version() == 6 && source && !ability.has_mode_shape()
        && target_groups.is_empty()
        && matches!(targets, [TargetRequirement::StackSpell { exclude_self: true, predicate: None }])
        && matches!(instructions, [Operation::CounterStackFollowup {
            target: 0, destination: crate::game::artifacts::instruction::CounterTargetDestination::Graveyard,
            follow_if_uncounterable: true, guard: None, body,
        }] if matches!(body.as_slice(), [Operation::OptionalControlled { optional }]
            if optional.is_counter_controller_draw()));
    zone_changes::destruction_followup(
        catalog, ability, targets, instructions, target_groups, operation, source,
    )?;
    combat_occurrences::combat_dealer_control_transfer(
        catalog, ability, targets, instructions, target_groups, operation,
    )?;
    combat_occurrences::grouped_attack_draw_and_counters(
        catalog, ability, targets, instructions, target_groups, operation,
    )?;
    let combat_dealer_draw = || catalog.schema_version() >= 6
        && targets.is_empty()
        && target_groups.is_empty()
        && !ability.has_mode_shape()
        && matches!(&ability.kind, AbilityKind::Triggered {
            event: TriggerEvent::DamageDealtFiltered { filter, batch: false, limit: None, intervening: None },
        } if filter.combat_dealer_characteristics().is_some())
        && matches!(ability.instructions.as_slice(), [Operation::OptionalControlled { optional }]
            if optional.actor == RecipientRef::OccurrenceController
                && optional.has_closed_body());
    let single_occurrence_result = || catalog.schema_version() >= 6
        && !ability.has_mode_shape()
        && targets.is_empty() && target_groups.is_empty()
        && instructions == std::slice::from_ref(operation);
    let occurrence_subscription = |timing_allowed: fn(&events::Timing) -> bool| {
        matches!(&ability.kind, AbilityKind::Triggered { event }
            if matches!(event.subscriptions(), [subscription]
                if subscription.source == events::SourceRoster::Battlefield
                    && subscription.cardinality == events::Cardinality::EachMember
                    && subscription.limit.is_none() && subscription.intervening.is_none()
                    && timing_allowed(&subscription.timing)))
    };
    use crate::game::artifacts::instruction::CastPermissionGrant;
    let sealed_attached_attack = occurrence_subscription(|timing| matches!(timing,
        events::Timing::Attack { subject: events::AttackSubject::SealedAttachedCreature }));
    let supported = match operation {
        Operation::ModifyTurnedFaceUpCreature { .. } => {
            use crate::game::artifacts::trigger::PlayerRelation;
            use crate::game::events::{Cardinality, SourceRoster, SubjectRelation, Subscription, Timing};
            catalog.schema_version() >= 6 && targets.is_empty() && target_groups.is_empty()
                && !ability.has_mode_shape() && ability.costs.is_none()
                && instructions == std::slice::from_ref(operation)
                && matches!(&ability.kind, AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(Subscription {
                        source: SourceRoster::Battlefield,
                        timing: Timing::TurnedFaceUp {
                            subject: SubjectRelation::Any, predicate, actor: PlayerRelation::Any,
                        },
                        cardinality: Cardinality::EachMember, limit: None, intervening: None,
                    }),
                } if *predicate == (ObjectPredicate { zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature], controller: ControllerRelation::ContextController,
                    ..Default::default() }))
        }
        Operation::CounterOpponentsStackAbilities => {
            use crate::game::artifacts::trigger::PlayerRelation;
            use crate::game::events::{Cardinality, SourceRoster, SubjectRelation, Subscription, Timing};
            catalog.schema_version() >= 6 && targets.is_empty() && target_groups.is_empty()
                && !ability.has_mode_shape() && ability.costs.is_none()
                && instructions == std::slice::from_ref(operation)
                && matches!(&ability.kind, AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(Subscription {
                        source: SourceRoster::Battlefield,
                        timing: Timing::TurnedFaceUp {
                            subject: SubjectRelation::Source, predicate, actor: PlayerRelation::Any,
                        },
                        cardinality: Cardinality::EachMember, limit: None, intervening: None,
                    }),
                } if *predicate == (ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() }))
        }
        Operation::ExileAnnouncedSpells | Operation::ExileOtherSpellsThenCounterAbilities => {
            use crate::game::artifacts::action_targets::TargetGroup;
            catalog.schema_version() >= 6 && source && targets.is_empty() && !ability.has_mode_shape()
                && instructions == std::slice::from_ref(operation)
                && match operation {
                    Operation::ExileAnnouncedSpells => target_groups == [TargetGroup::any_number_of_other_spells()],
                    _ => target_groups.is_empty(),
                }
        }
        Operation::ReflexiveOwnDeathPowerDamage { target: 0 } => {
            catalog.schema_version() == 6
                && crate::game::effects::is_reflexive_own_death_power(ability)
        }
        Operation::DrawIfAnotherCreatureDiedAttacking { otherwise_damage } => {
            combat_occurrences::draw_after_attacking_creature_death(
                catalog, ability, targets, instructions, target_groups, operation, otherwise_damage,
            )
        }
        Operation::CreateTreasureForDamagedPlayersArtifacts { token } => {
            use crate::game::artifacts::{DamageDealtFilter, DamageRecipientFilter, DamageSourceRelation, TriggerEvent};
            use crate::game::events::{Cardinality, SelfCombatDamageRecipient, SourceRoster, Timing};
            catalog.schema_version() >= 6 && targets.is_empty() && target_groups.is_empty()
                && instructions == std::slice::from_ref(operation) && !ability.has_mode_shape()
                && catalog.token(token).is_some_and(|definition|
                    definition.card_types == [crate::game::artifacts::CardType::Artifact]
                        && definition.subtypes.iter().any(|kind| kind.eq_ignore_ascii_case("treasure")))
                && matches!(&ability.kind, AbilityKind::Triggered { event }
                    if matches!(event, TriggerEvent::DamageDealtFiltered {
                        filter, batch:false, limit:None, intervening:None,
                    } if *filter == DamageDealtFilter {
                        combat_only:Some(true),source_relation:DamageSourceRelation::Source,
                        recipient:DamageRecipientFilter::Player,..DamageDealtFilter::default()
                    }) || matches!(event.subscriptions(), [sub]
                        if sub.source == SourceRoster::Battlefield && sub.cardinality == Cardinality::EachMember
                            && sub.limit.is_none() && sub.intervening.is_none()
                            && matches!(sub.timing, Timing::SelfCombatDamage {
                                recipient:SelfCombatDamageRecipient::Player, opponents_only:false
                            })))
        }
        Operation::GrantBoundEntrantHasteUntilNextTurn => single_occurrence_result()
            && matches!(&ability.kind, AbilityKind::Triggered { event: TriggerEvent::Subscription(sub) }
                if sub == &events::EntryComparison::ControlledNontokenNotCastFromOwnHand.subscription()),
        Operation::ChooseCardsApnap { selection }
            if selection.players == RecipientRef::OccurrenceController
                && selection.action == crate::game::artifacts::ApnapAction::Sacrifice =>
        {
            use crate::game::artifacts::ApnapZone;
            single_occurrence_result() && selection.zone == ApnapZone::Battlefield
                && selection.count == 1 && selection.count_expr.is_none()
                && selection.alternative_discard.is_none() && selection.minimum.is_none() && !selection.hidden
                && selection.predicate == (ObjectPredicate { zones: vec![Zone::Battlefield],
                    types_any: vec![CardType::Creature,CardType::Land], ..Default::default() })
                && occurrence_subscription(|timing| matches!(timing, events::Timing::Zone {
                    transition: events::ZoneTiming::Enter, subject: events::SubjectRelation::Any,
                    predicate, token: None, mana_value_at_most: None, equipped: None,
                } if predicate == &ObjectPredicate {
                    zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature], ..Default::default()
                }))
        }
        Operation::SacrificeSourceUnlessEscaped => single_occurrence_result()
            && (matches!(&ability.kind, AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield })
                || occurrence_subscription(|timing| matches!(timing, events::Timing::Zone {
                    transition: events::ZoneTiming::Enter, subject: events::SubjectRelation::Source,
                    predicate, token: None, equipped: None, mana_value_at_most: None,
                } if predicate == &ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() }))),
        Operation::ProhibitUntapSnapshot { scope } => {
            untap::untap_snapshot(
                catalog, ability, targets, instructions, target_groups, operation, scope,
            )
        }
        Operation::SacrificeSourceAtAttackerCounterThreshold { .. }
        | Operation::AddEventObjectCounters { .. } if sealed_attached_attack
            || matches!(operation, Operation::SacrificeSourceAtAttackerCounterThreshold { .. }) =>
        {
            use crate::game::artifacts::instruction::EventCounterBinding;
            catalog.schema_version() >= 6 && sealed_attached_attack && !ability.has_mode_shape()
                && targets.is_empty() && target_groups.is_empty()
                && matches!(instructions, [
                    Operation::AddEventObjectCounters {
                        binding: EventCounterBinding::CounterObject, kind: CounterKind::PlusOnePlusOne, count: 1,
                    },
                    Operation::SacrificeSourceAtAttackerCounterThreshold { minimum: 3 },
                ])
        }
        Operation::DamageCombatParticipant { amount } => {
            combat_occurrences::combat_participant_damage(
                ability, amount, &single_occurrence_result,
            )
        }

        Operation::DrawForAttackAvoidingController => single_occurrence_result()
            && matches!(&ability.kind, AbilityKind::Triggered { event: TriggerEvent::Subscription(sub) }
                if sub.source == events::SourceRoster::Battlefield
                    && sub.cardinality == events::Cardinality::OneOrMore
                    && sub.limit.is_none() && sub.intervening.is_none()
                    && matches!(sub.timing, events::Timing::Attack {
                        subject: events::AttackSubject::PlayerAttacks {
                            attacker: events::PlayerAttackedAttacker::Opponent, min_attackers: 2,
                        },
                    })),
        Operation::ShareCombatKeywords { suite } => {
            single_occurrence_result()
                && matches!(&ability.kind, AbilityKind::Triggered { event }
                    if matches!(event.subscriptions(), [sub]
                        if sub.source == events::SourceRoster::Battlefield
                            && sub.cardinality == events::Cardinality::EachMember
                            && sub.limit.is_none() && sub.intervening.is_none()
                            && matches!(sub.timing, events::Timing::Step {
                                step, player: events::StepPlayer::Controller(crate::game::artifacts::trigger::PlayerRelation::Any),
                                only_first_postcombat_main: false,
                            } if step == suite.step())))
        }
        Operation::ModifyAttackersWithArtifactEntryBonus { subtype, base, bonus } => {
            single_occurrence_result() && self_attack
                && subtype == "food"
                && *base == (crate::game::layers::Modifier { power: 1, toughness: 1, ..Default::default() })
                && *bonus == (crate::game::layers::Modifier { power: 2, toughness: 2, ..Default::default() })
        }
        Operation::ModifyOtherCreaturesAttackingOpponents { modifier } => {
            single_occurrence_result()
                && occurrence_subscription(|timing| matches!(timing, events::Timing::Attack {
                    subject: events::AttackSubject::SealedAttachedCreature,
                }))
                && catalog.face_for_ability(&ability.id).and_then(|face| face.aura_enchant)
                    .is_some_and(|enchant| enchant.predicate.is_some() && enchant.player.is_none())
                && *modifier == crate::game::layers::Modifier { power: 1, toughness: 1, ..Default::default() }
        }
        Operation::GrantMenaceToAttackRecipientGroup => single_occurrence_result()
            && occurrence_subscription(|timing| matches!(timing, events::Timing::Attack {
                subject: events::AttackSubject::OpponentAttackRecipientGroup,
            })),
        Operation::ModifySourcePerExtraBlocker { shrink: Some(_), .. } => single_occurrence_result()
            && occurrence_subscription(|timing| matches!(
                timing, events::Timing::Block { subject: events::BlockSubject::SourceBecomesBlocked }
            )),
        Operation::ModifyBlockedAttacker { .. } => single_occurrence_result()
            && occurrence_subscription(|timing| matches!(
                timing, events::Timing::BecomesBlocked { subject: events::BecomesBlockedSubject::Controlled }
            )),
        Operation::ModifyBlockCounterpart { .. } => single_occurrence_result()
            && occurrence_subscription(|timing| matches!(
                timing, events::Timing::BlockCounterpartPair { .. } | events::Timing::BecomesBlockedBy { .. }
            )),
        Operation::OptionalControlled { optional }
            if matches!(optional.body.as_slice(), [Operation::ReturnGraveyardAuraAttached { .. }]) =>
        {
            catalog.schema_version() == 6 && targets.is_empty() && target_groups.is_empty()
                && !ability.has_mode_shape() && instructions == std::slice::from_ref(operation)
                && admits_graveyard_aura_return(catalog, ability)
        }
        Operation::ReturnGraveyardAuraAttached { .. } => {
            catalog.schema_version() == 6 && targets.is_empty() && target_groups.is_empty()
                && matches!(instructions, [Operation::OptionalControlled { optional }]
                    if optional.body == std::slice::from_ref(operation))
                && admits_graveyard_aura_return(catalog, ability)
        }
        Operation::OptionalControlled { optional }
            if optional.is_optional_current_turn_creature_return() =>
        {
            catalog.schema_version() >= 6 && targets.is_empty() && target_groups.is_empty()
                && !ability.has_mode_shape() && instructions == std::slice::from_ref(operation)
                && matches!(&ability.kind, AbilityKind::Triggered { event }
                    if matches!(event.subscriptions(), [sub]
                        if sub.source == events::SourceRoster::Battlefield
                            && sub.cardinality == events::Cardinality::EachMember
                            && sub.limit.is_none() && sub.intervening.is_none()
                            && sub.timing == (events::Timing::SelfCombatDamage {
                                recipient: events::SelfCombatDamageRecipient::Player, opponents_only: false,
                            })))
        }
        Operation::OptionalControlled { optional }
            if occurrence_subscription(|timing| matches!(timing, events::Timing::BecomesBlocked { .. }))
                && matches!(optional.body.as_slice(), [Operation::MoveEventCardToOwnerZone { .. }]) =>
        {
            single_occurrence_result() && optional.actor == RecipientRef::Controller
                && matches!(optional.body.as_slice(), [Operation::MoveEventCardToOwnerZone {
                    destination: Zone::Hand, position: None, require_zone_change_counter: true,
                }])
                && occurrence_subscription(|timing| matches!(
                    timing, events::Timing::BecomesBlocked { subject: events::BecomesBlockedSubject::Controlled }
                ))
        }
        Operation::OptionalControlled { optional }
            if optional.actor == RecipientRef::OccurrenceController => combat_dealer_draw(),
        Operation::DrawFor { amount, recipient: RecipientRef::OccurrenceController } =>
            (*amount == 1 && (combat_dealer_draw()
                || (single_occurrence_result() && occurrence_subscription(|timing| matches!(
                    timing, events::Timing::BecomesBlockedBy { blocker: Some(predicate) }
                        if predicate == &ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            types_all: vec![CardType::Creature],
                            ..ObjectPredicate::default()
                        }
                )))))
            || (*amount > 0 && single_occurrence_result()
                && matches!(&ability.kind, AbilityKind::Triggered { event }
                    if !event.subscriptions().is_empty()
                        && event.subscriptions().iter().all(|sub|
                            sub.source == events::SourceRoster::Battlefield
                                && matches!(sub.timing,
                                    events::Timing::Zone { transition: events::ZoneTiming::Enter, .. }
                                    | events::Timing::ZoneFiltered { transition: events::ZoneTiming::Enter, .. })))),
        Operation::ChooseTurnMana { amount } => {
            let AbilityKind::Triggered { event } = &ability.kind else {
                return Err(invalid_artifact("retained mana lacks its trigger"));
            };
            let subscriptions = event.subscriptions();
            catalog.schema_version() >= 6 && targets.is_empty() && target_groups.is_empty()
                && match amount {
                    AmountExpr::Fixed(1) => super::predicates::is_attack_occurrence_binding(6, &ability.kind),
                    AmountExpr::Fixed(2) => subscriptions.len() == 1
                        && matches!(&subscriptions[0].timing, events::Timing::TurnedFaceUp {
                            subject: events::SubjectRelation::Source, ..
                        }),
                    AmountExpr::Captured(BoundAmountRef::CommittedEventAmount) =>
                        matches!(event, TriggerEvent::DamageDealt { combat: Some(true), .. })
                            || (subscriptions.len() == 1 && matches!(
                                &subscriptions[0].timing,
                                events::Timing::SelfCombatDamage {
                                    recipient: events::SelfCombatDamageRecipient::Player, ..
                                }
                            )),
                    _ => false,
                }
        }

        Operation::InspectHandAndAct {
            action: crate::game::artifacts::instruction::HandInspectionAction::DiscardUpToVerse, ..
        } => {
            let mut black = [0; 6];
            black[crate::game::artifacts::ManaColor::Black.index()] = 1;
            catalog.schema_version() >= 6
                && targets == [TargetRequirement::OpponentPlayer] && target_groups.is_empty()
                && instructions.len() == 1 && ability.instructions.as_slice() == instructions
                && ability.modes.is_empty() && ability.costs.is_none()
                && matches!(&ability.kind, AbilityKind::Activated { activation }
                    if activation.result == ActivationResult::Stack
                    && activation.timing == ActivationTiming::Priority
                    && activation.access == crate::game::artifacts::ActivationAccess::BattlefieldController
                    && activation.requirements.is_empty() && activation.spend_restriction.is_none()
                    && !activation.cost.exile_source && !activation.cost.discard_source
                    && activation.cost.life_payment == 0 && activation.cost.energy_payment == 0
                    && activation.cost.loyalty_delta.is_none() && activation.cost.crew_power.is_none()
                    && activation.cost.selected_cost.is_none() && activation.cost.station.is_none()
                    && activation.cost.sacrifice_source
                    && !activation.cost.tap_source && !activation.cost.untap_source
                    && activation.cost.mana.generic == 0 && activation.cost.mana.colored == black)
        }
        Operation::DistributeCounters { kind } => {
            use crate::game::artifacts::action_targets::{TargetCount, TargetDivision, TargetGroupId};
            catalog.schema_version() >= 6
                && *kind == CounterKind::PlusOnePlusOne
                && (stack_activation(&ability.kind) || matches!(ability.kind, AbilityKind::Triggered { .. }))
                && instructions == std::slice::from_ref(operation)
                && targets.is_empty() && ability.modes.is_empty()
                && matches!(target_groups, [group]
                    if group.id == TargetGroupId(0)
                        && group.count == (TargetCount::Range { minimum: 1, maximum: 3 })
                        && group.division.is_none()
                        && group.division_spec == Some(TargetDivision::fixed_counters(3))
                        && matches!(&group.requirement, TargetRequirement::Object { predicate }
                            if battlefield_creature(predicate)
                                && predicate.controller == ControllerRelation::ContextController))
        }
        Operation::PlaceCountersThenFollowup { followup } => {
            use crate::game::artifacts::instruction::CounterSetFollowup;
            catalog.schema_version() >= 6 && is_resolving_kind(&ability.kind)
                && targets.is_empty() && target_groups.is_empty()
                && match followup {
                    CounterSetFollowup::FlyingUntilNextTurn => instructions == std::slice::from_ref(operation)
                        && matches!(&ability.kind, AbilityKind::Activated { activation }
                            if activation.result == ActivationResult::Stack && activation.cost.loyalty_delta == Some(0)),
                    CounterSetFollowup::EnteredCreaturesDrawAtTwo => instructions == std::slice::from_ref(operation)
                        && matches!(&ability.kind, AbilityKind::Activated { activation }
                            if activation.result == ActivationResult::Stack && activation.cost.tap_source
                                && activation.cost.mana == (crate::game::artifacts::ManaCost { generic: 1, colored: [0; 6] })
                                && !activation.cost.untap_source && !activation.cost.sacrifice_source
                                && !activation.cost.exile_source && !activation.cost.discard_source
                                && !activation.cost.has_non_mana_payment()),
                    _ => true,
                }
        }
        Operation::PlaceCounterGroup { include_source, .. } => {
            use crate::game::artifacts::action_targets::TargetCount;
            operation.validate()?;
            catalog.schema_version() >= 6 && targets.is_empty()
                && (!*include_source || stack_activation(&ability.kind))
                && is_resolving_kind(&ability.kind)
                && target_groups.len() == (if *include_source { 1 } else { 2 })
                && instructions == std::slice::from_ref(operation)
                && target_groups.iter().enumerate().all(|(index, group)| {
                    usize::from(group.id.0) == index && group.division.is_none() && group.division_spec.is_none()
                        && is_permanent_target_requirement(&group.requirement, catalog.schema_version())
                        && (group.count == TargetCount::Fixed(1)
                            || (index + 1 == target_groups.len() && matches!(group.count,
                                TargetCount::UpTo(1) | TargetCount::Range { minimum: 0, maximum: 1 })))
                })
        }
        Operation::RemoveChosenCounters { target, .. } => {
            catalog.schema_version() >= 6 && *target == 0 && is_resolving_kind(&ability.kind)
                && target_groups.is_empty() && targets.len() == 1
                && is_permanent_target_requirement(&targets[0], catalog.schema_version())
        }
        Operation::GrantCastPermission { grant: CastPermissionGrant::GrantOwnGraveyardFlashback { target } } => {
            catalog.schema_version() >= 6
                && is_spell_or_triggered(&ability.kind)
                && ((ability.costs.is_none() && !ability.has_mode_shape())
                    || (target.is_none() && crate::game::actions::graveyard_flashback::modal_grant_mode(ability).is_some()))
                && target_groups.is_empty()
                && instructions == std::slice::from_ref(operation)
                && match (target, targets) {
                    (None, []) => true,
                    (Some(0), [TargetRequirement::OwnGraveyard { predicate, maximum_mana_value: None }]) =>
                        predicate == &crate::game::artifacts::ObjectPredicate {
                            zones: vec![Zone::Graveyard],
                            types_any: vec![CardType::Instant, CardType::Sorcery], ..Default::default()
                        },
                    _ => false,
                }
        }
        Operation::GrantCastPermission { grant: grant @ (
            CastPermissionGrant::OwnedGraveyardTurnWithExile
            | CastPermissionGrant::OwnedGraveyardCastTurnWithExile
            | CastPermissionGrant::CurrentOwnedLegendaryGraveyardCards
        ) } => {
            use crate::game::artifacts::cost::ObjectCost;
            use crate::game::artifacts::selected_cost::{PayerAccess, SelectedOperation};
            let payment_matches = match (grant, &ability.kind) {
                (CastPermissionGrant::OwnedGraveyardTurnWithExile, AbilityKind::Spell) => true,
                (CastPermissionGrant::OwnedGraveyardCastTurnWithExile,
                    AbilityKind::Triggered { event: TriggerEvent::SelfRoomUnlocked { door: Some(_) } }) =>
                        catalog.card_for_ability(&ability.id)
                            .is_some_and(|card| card.printed_room_faces().is_some()) && ability.costs.is_none(),
                (CastPermissionGrant::OwnedGraveyardTurnWithExile, AbilityKind::Activated { activation }) =>
                    activation.result == ActivationResult::Stack
                        && activation.cost.tap_source && activation.cost.exile_source,
                (CastPermissionGrant::CurrentOwnedLegendaryGraveyardCards, AbilityKind::Activated { activation }) =>
                    activation.result == ActivationResult::Stack
                    && ability.costs.as_ref().is_some_and(|costs|
                        matches!(costs.objects.as_slice(), [ObjectCost::Selected { term }]
                            if term.operation == SelectedOperation::Exile
                            && term.access == PayerAccess::OwnGraveyard && term.count == 2
                            && term.predicate.as_ref().is_some_and(|pred| pred.legendary == Some(true)))),
                _ => false,
            };
            catalog.schema_version() >= 6 && payment_matches && targets.is_empty()
                && target_groups.is_empty() && instructions == std::slice::from_ref(operation)
                && ability.modes.is_empty()
        }
        Operation::LinkedExileSetup {
            lifetime: crate::game::state::ExileLinkLifetime::ReturnOnSourceDeparture,
            subject: crate::game::artifacts::instruction::LinkedExileSubject::ZoneEntrant,
        } => catalog.schema_version() >= 6 && !ability.has_mode_shape()
            && targets.is_empty() && target_groups.is_empty()
            && instructions == std::slice::from_ref(operation)
            && matches!(&ability.kind, AbilityKind::Triggered { event: TriggerEvent::Subscription(sub) }
                if *sub == crate::game::events::EntryComparison::TwoOtherCreatures.subscription()),
        Operation::LinkedExileSetup {
            subject: crate::game::artifacts::instruction::LinkedExileSubject::DelayedBlinkSet { .. }, ..
        } | Operation::ScheduleDelayedTrigger {
            timing: crate::game::artifacts::instruction::DelayedScheduleTiming::LinkedReturnNextEndStep
                | crate::game::artifacts::instruction::DelayedScheduleTiming::LinkedReturnNextCombat, ..
        } => {
            catalog.schema_version() >= 6
                && matches!(instructions.last(), Some(Operation::ScheduleDelayedTrigger { ability_id, .. })
                    if catalog.ability(ability_id).is_some_and(|child|
                        crate::game::artifacts::source_slots::verify_scheduled_linked_return(ability, child, 1)))
        }
        Operation::ReturnDelayedLinkedCohort { .. } => {
            catalog.schema_version() >= 6 && instructions == std::slice::from_ref(operation)
                && targets.is_empty() && target_groups.is_empty()
                && ability.id.strip_suffix(":delayed:1").and_then(|key| catalog.ability(key))
                    .is_some_and(|parent| crate::game::artifacts::source_slots::verify_scheduled_linked_return(parent, ability, 1))
        }
        Operation::LinkedExileSetup {
            lifetime: crate::game::state::ExileLinkLifetime::ReturnOnSourceDeparture,
            subject: crate::game::artifacts::instruction::LinkedExileSubject::AnnouncedNonSagaNonlands,
        } => {
            use crate::game::artifacts::action_targets::TargetGroup;
            catalog.schema_version() >= 6 && targets.is_empty() && !ability.has_mode_shape()
                && target_groups == [TargetGroup::nonsaga_nonlands_per_controller()]
                && instructions == std::slice::from_ref(operation)
                && matches!(&ability.kind, AbilityKind::Triggered { event: TriggerEvent::SagaChapter { chapter: 1 | 2 } })
        }
        Operation::LinkedExileSetup {
            lifetime: crate::game::state::ExileLinkLifetime::ReturnOnSourceDeparture,
            subject: crate::game::artifacts::instruction::LinkedExileSubject::AnnouncedOpponentNonlands,
        } => {
            use crate::game::artifacts::action_targets::TargetGroup;
            catalog.schema_version() >= 6 && targets.is_empty() && !ability.has_mode_shape()
                && target_groups == [TargetGroup::opposing_nonlands_per_controller()]
                && instructions == std::slice::from_ref(operation)
                && matches!(&ability.kind, AbilityKind::Triggered { event }
                    if matches!(event, TriggerEvent::SelfEnteredBattlefield)
                        || matches!(event.subscriptions(), [subscription]
                            if subscription.source == events::SourceRoster::Battlefield
                                && subscription.cardinality == events::Cardinality::EachMember
                                && subscription.limit.is_none() && subscription.intervening.is_none()
                                && matches!(subscription.timing, events::Timing::Zone {
                                    transition: events::ZoneTiming::Enter, subject: events::SubjectRelation::Source, ..
                                })))
        }
        Operation::SacrificeOtherBattlefieldCreatures | Operation::ReturnGraveyardCreaturesExceptSacrificed => {
            use crate::game::artifacts::ObjectPredicate;
            use crate::game::events::{CasterScope, InterveningCondition, SubjectRelation, Timing, ZoneTiming};
            use crate::game::state::Zone;

            catalog.schema_version() == 6 && targets.is_empty() && target_groups.is_empty()
                && !ability.has_mode_shape()
                && instructions == [Operation::SacrificeOtherBattlefieldCreatures,
                    Operation::ReturnGraveyardCreaturesExceptSacrificed]
                && matches!(&ability.kind, AbilityKind::Triggered { event }
                    if matches!(event.subscriptions(), [subscription]
                        if subscription.source == events::SourceRoster::Battlefield
                            && subscription.cardinality == events::Cardinality::EachMember
                            && subscription.limit.is_none()
                            && subscription.intervening == Some(InterveningCondition::SourceEntryCast {
                                origin: None, caster: CasterScope::Controller, spent_color: None, paid_treasure: false,
                            })
                            && matches!(&subscription.timing, Timing::Zone {
                                transition: ZoneTiming::Enter, subject: SubjectRelation::Source, predicate,
                                token: None, mana_value_at_most: None, equipped: None,
                            } if predicate == &ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() })))
        }
        Operation::SacrificeAllBattlefieldCreatures | Operation::LinkedExileSetup {
            subject: crate::game::artifacts::instruction::LinkedExileSubject::GraveyardCreatures, ..
        } => {
            use crate::game::artifacts::instruction::{LinkedExileSubject, LinkedReturnDestination};
            use crate::game::state::ExileLinkLifetime;
            catalog.schema_version() >= 6 && source && targets.is_empty() && target_groups.is_empty()
                && !ability.has_mode_shape()
                && matches!(instructions, [
                    Operation::LinkedExileSetup { lifetime: ExileLinkLifetime::LinkedSourceEffect,
                        subject: LinkedExileSubject::GraveyardCreatures },
                    Operation::SacrificeAllBattlefieldCreatures,
                    Operation::ReturnLinkedExiled {
                        lifetime: ExileLinkLifetime::LinkedSourceEffect,
                        destination: LinkedReturnDestination::BattlefieldOwner, tapped: false,
                        entry_counters, transformed: false, delayed_next_end_step: false,
                    },
                ] if entry_counters.is_empty())
        }
        Operation::RecycleGraveyardsIntoLibraries {
            placement: crate::game::artifacts::instruction::RecycleLibraryPlacement::ShuffleGainLifePerArrival, ..
        } => {
            catalog.schema_version() >= 6 && targets.is_empty() && target_groups.is_empty()
                && !ability.has_mode_shape() && instructions == std::slice::from_ref(operation)
                && matches!(&ability.kind, AbilityKind::Activated { activation }
                    if activation.cost.exile_source && activation.result == crate::game::artifacts::ActivationResult::Stack)
        }
        Operation::ChooseControlRecipient { target } => {
            use crate::game::artifacts::instruction::ControlTarget;
            catalog.schema_version() >= 6 && target_groups.is_empty() && !ability.has_mode_shape()
                && match target {
                    ControlTarget::Source => targets.is_empty() &&
                        (stack_activation(&ability.kind) || matches!(&ability.kind,
                            AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield })),
                    ControlTarget::Target { slot: 0 } =>
                        (source || stack_activation(&ability.kind))
                            && matches!(targets, [TargetRequirement::Object { predicate }]
                                if predicate.zones == [Zone::Battlefield]
                                    && predicate.controller == crate::game::artifacts::ControllerRelation::ContextController),
                    _ => false,
                }
        }
        Operation::ReturnLinkedWithFirstStrike | Operation::ReturnLinkedExiledWithSubtypeCounter { .. }
        | Operation::ReturnLinkedWithSubtypeDraw { .. } => {
            use crate::game::artifacts::instruction::LinkedExileSubject;
            use crate::game::state::ExileLinkLifetime;
            catalog.schema_version() >= 6 && matches!(ability.kind, AbilityKind::Spell)
                && target_groups.is_empty() && !ability.has_mode_shape()
                && matches!(targets, [target] if LinkedExileSubject::matches_controlled_creature(target))
                && matches!(instructions, [
                    Operation::LinkedExileSetup {
                        lifetime: ExileLinkLifetime::LinkedSourceEffect,
                        subject: LinkedExileSubject::Targets { slots },
                    },
                    Operation::ReturnLinkedWithFirstStrike | Operation::ReturnLinkedExiledWithSubtypeCounter { .. }
                        | Operation::ReturnLinkedWithSubtypeDraw { .. },
                ] if slots == &[0])
        }
        Operation::UntapControlledCreaturesOnAttack => {
            catalog.schema_version() >= 6 && targets.is_empty() && target_groups.is_empty()
                && matches!(instructions, [Operation::UntapControlledCreaturesOnAttack])
                && matches!(ability.kind, AbilityKind::Triggered { event: TriggerEvent::DelayedBoundary })
        }
        Operation::InspectHandAndAct {
            action: crate::game::artifacts::instruction::HandInspectionAction::ExileLinked { lifetime }, ..
        } => {
            operation.validate()?;
            let paired = catalog.face_for_ability(&ability.id).is_some_and(|card| {
                card.abilities.iter().any(|other| matches!(other.instructions.as_slice(), [
                    Operation::ReturnLinkedExiled {
                        lifetime: crate::game::state::ExileLinkLifetime::LinkedSourceEffect,
                        destination: crate::game::artifacts::instruction::LinkedReturnDestination::Hand,
                        tapped: false, delayed_next_end_step: false, entry_counters, transformed: false,
                    }
                ] if entry_counters.is_empty()) && matches!(other.kind, AbilityKind::Triggered { .. }))
            });
            catalog.schema_version() >= 6 && matches!(targets, [TargetRequirement::OpponentPlayer])
                && target_groups.is_empty() && instructions.len() == 1
                && matches!(ability.kind, AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield })
                && paired == (*lifetime == crate::game::state::ExileLinkLifetime::LinkedSourceEffect)
        }
        Operation::AdjustOneTargetCounter { time_only_optional } => {
            use crate::game::artifacts::action_targets::SuspendedBattlefieldBranch as Branch;
            let branch = if *time_only_optional {Branch::ControlledPermanentOrOwnedSuspended} else {Branch::AnyPermanent};
            catalog.schema_version() >= 6 && !ability.has_mode_shape() && target_groups.is_empty()
                && targets == [TargetRequirement::PermanentOrSuspended { battlefield:branch }]
                && instructions == std::slice::from_ref(operation)
                && if *time_only_optional {
                    matches!(&ability.kind,AbilityKind::Activated { activation }
                        if activation.access == crate::game::artifacts::ActivationAccess::BattlefieldController
                            && activation.result == ActivationResult::Stack && activation.cost.tap_source)
                } else { source }
        }
        Operation::AdjustTargetCounterKinds => {
            counters::adjust_target_counter_kinds(
                catalog, ability, targets, instructions, target_groups,
            )
        }
        Operation::EntrantPower { effect } => {
            use crate::game::artifacts::instruction::EntrantPowerEffect;
            let gap = *effect == EntrantPowerEffect::OpponentLosesStatDifference;
            let subject = match effect {
                EntrantPowerEffect::OpponentLosesStatDifference
                | EntrantPowerEffect::DrawAtLeastThreeOtherwiseCounters => events::SubjectRelation::Any,
                _ => events::SubjectRelation::Other,
            };
            let valid_trigger = matches!(&ability.kind, AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub)
            } if sub.source == events::SourceRoster::Battlefield
                && sub.cardinality == events::Cardinality::EachMember
                && sub.intervening.is_none() && sub.limit.is_none()
                && matches!(&sub.timing, events::Timing::Zone {
                    transition: events::ZoneTiming::Enter, subject: actual, predicate,
                    token: None, mana_value_at_most: None, equipped: None,
                } if *actual == subject && predicate.zones == [Zone::Battlefield]
                    && predicate.types_all == [CardType::Creature]
                    && predicate.controller == ControllerRelation::ContextController));
            catalog.schema_version() >= 6 && valid_trigger
                && instructions == std::slice::from_ref(operation)
                && target_groups.is_empty() && !ability.has_mode_shape()
                && if gap { targets == [TargetRequirement::OpponentPlayer] } else { targets.is_empty() }
        }
        Operation::MoveSourceToOwnerZone { destination: Zone::Exile, position: None }
            if matches!(ability.kind, AbilityKind::Triggered { .. }) =>
        {
            use super::super::move_library::{
                is_counter_reset_source_exile, is_graveyard_death_source_exile,
                is_opponent_death_battlefield_source_exile, is_opponent_target_source_exile,
            };
            catalog.schema_version() >= 6 && targets.is_empty() && target_groups.is_empty()
                && instructions == ability.instructions.as_slice()
                && (ability.is_recover_trigger()
                    || is_graveyard_death_source_exile(ability)
                    || is_opponent_death_battlefield_source_exile(ability)
                    || is_opponent_target_source_exile(ability)
                    || is_counter_reset_source_exile(ability))
        }
        Operation::GrantCastPermission {
            grant: crate::game::artifacts::instruction::CastPermissionGrant::ProhibitTargetPlayerSpellsThisTurn { .. },
        } => catalog.schema_version() >= 6 && source && !ability.has_mode_shape() && target_groups.is_empty()
            && matches!(targets, [TargetRequirement::Player | TargetRequirement::OpponentPlayer])
            && instructions.first() == Some(operation),
        Operation::GrantCastPermission {
            grant: crate::game::artifacts::instruction::CastPermissionGrant::ProhibitDefendingPlayerSpellsThisTurn,
        } => catalog.schema_version() >= 6 && targets.is_empty() && target_groups.is_empty()
            && !ability.has_mode_shape() && instructions == std::slice::from_ref(operation)
            && matches!(&ability.kind, AbilityKind::Triggered { event }
                if matches!(event, TriggerEvent::SelfAttacked) || matches!(event.subscriptions(), [sub]
                    if matches!(sub.timing, events::Timing::Attack { subject: events::AttackSubject::Source }))),
        Operation::GrantCastPermission {
            grant: crate::game::artifacts::instruction::CastPermissionGrant::ProhibitCounterTargetControllerSpellsThisTurn,
        } => catalog.schema_version() >= 6 && source && !ability.has_mode_shape() && target_groups.is_empty()
            && matches!(targets, [TargetRequirement::StackSpell { exclude_self: true, predicate: None }])
            && matches!(instructions, [Operation::CounterStackFollowup {
                target: 0, destination: crate::game::artifacts::instruction::CounterTargetDestination::Graveyard,
                guard: None, follow_if_uncounterable: true, body,
            }] if body.as_slice() == std::slice::from_ref(operation)),
        Operation::MoveSourceToOwnerZone {
            destination: Zone::Library,
            position: Some(crate::game::state::LibraryPosition::Shuffle),
        } if instructions == std::slice::from_ref(operation)
            && matches!(ability.kind, AbilityKind::Triggered { .. }) =>
        {
            catalog.schema_version() >= 6 && super::super::move_library::is_end_step_source_shuffle(ability)
        }
        Operation::MoveEnchantedCreature { destination, position } => {
            use crate::game::state::LibraryPosition;
            operation.validate()?;
            let shuffle = *destination == Zone::Library && *position == Some(LibraryPosition::Shuffle);
            let exact_body = instructions == std::slice::from_ref(operation)
                || (shuffle && matches!(instructions,
                    [first, Operation::ManifestDread] if first == operation));
            let aura = !shuffle || catalog.card_for_ability(&ability.id)
                .is_some_and(|card| card.aura_enchant.is_some());
            catalog.schema_version() >= 6 && targets.is_empty() && target_groups.is_empty()
                && exact_body && aura && !ability.has_mode_shape()
                && matches!(&ability.kind, AbilityKind::Activated { activation }
                    if activation.access == crate::game::artifacts::ActivationAccess::BattlefieldController
                        && activation.result == ActivationResult::Stack)
        }
        Operation::ProhibitDamageGroupBlocking => {
            use crate::game::artifacts::action_targets::TargetCount;
            use crate::game::artifacts::allocated_damage::AllocatedDamage;
            catalog.schema_version() >= 6 && source && targets.is_empty()
                && !ability.has_mode_shape()
                && matches!(target_groups, [group]
                    if group.id.0 == 0 && group.division.is_none() && group.division_spec.is_none()
                        && matches!(group.count, TargetCount::Range { minimum: 0, maximum: 2 | 3 })
                        && (group.requirement == TargetRequirement::Creature
                            || matches!(&group.requirement, TargetRequirement::Object { predicate }
                                if battlefield_creature(predicate))))
                && matches!(instructions, [
                    Operation::AllocatedDamage { allocation: AllocatedDamage::FixedTargetRoles { roles } },
                    Operation::ProhibitDamageGroupBlocking,
                ] if matches!(roles.as_slice(), [role] if role.group.0 == 0 && role.amount == 1))
        }
        Operation::ChooseCardsApnap {selection} if matches!(selection.action,
            crate::game::artifacts::private_selection::ApnapAction::SacrificeUnlessPay {..}
        ) => {
            catalog.schema_version() >= 6 && targets.is_empty() && target_groups.is_empty()
                && ability.costs.is_none() && ability.modes.is_empty()
                && ability.instructions.as_slice() == std::slice::from_ref(operation)
                && matches!(ability.kind, AbilityKind::Triggered {event:TriggerEvent::SelfEnteredBattlefield})
        }
        Operation::OfferOptionalPayment {
            cost: crate::game::artifacts::instruction::OptionalPaymentCost::Sacrifice { .. }, ..
        } if super::ordered_leaves::scheduled_sacrifice_alternative(ability) =>
            catalog.schema_version() == 6 && instructions == std::slice::from_ref(operation),
        Operation::OfferOptionalPayment {
            cost: crate::game::artifacts::instruction::OptionalPaymentCost::DiscardOneAtRandom, ..
        } => {
            catalog.schema_version() >= 6 && targets.is_empty() && target_groups.is_empty()
                && ability.costs.is_none() && ability.modes.is_empty()
                && ability.instructions.as_slice() == std::slice::from_ref(operation)
                && matches!(ability.kind, AbilityKind::Triggered {event:TriggerEvent::SelfEnteredBattlefield})
        }
        Operation::ProhibitControllerLandsNextUntap => {
            catalog.schema_version() >= 6 && source && target_groups.is_empty() && !ability.has_mode_shape()
                && (matches!(targets,[TargetRequirement::Object {predicate}]
                    if battlefield_only(predicate) && predicate.types_any.len() == 3
                        && [CardType::Artifact,CardType::Creature,CardType::Enchantment]
                            .iter().all(|kind|predicate.types_any.contains(kind)))
                    && matches!(instructions,[Operation::GainControl {
                        target:0,duration:crate::game::layers::Duration::ZoneObject,source_bound:false },
                        Operation::ProhibitControllerLandsNextUntap])
                    || targets.is_empty() && matches!(instructions,[
                        Operation::DestructionBatch { batch }, Operation::ProhibitControllerLandsNextUntap,
                    ] if batch.regeneration == crate::game::artifacts::recipient::RegenerationPolicy::Allowed
                        && batch.recipients == RecipientRef::Battlefield {
                            predicate:ObjectPredicate {
                                zones:vec![Zone::Battlefield],types_all:vec![CardType::Creature],..Default::default()
                            },
                        }))

        }
        Operation::SetTargetZoneColor { colors, .. } => {
            operation.validate()?;
            catalog.schema_version() >= 6 && !ability.has_mode_shape()
                && target_groups.is_empty() && instructions == std::slice::from_ref(operation)
                && ((source && matches!(targets, [target] if target.is_spell_or_battlefield_permanent()))
                    || (stack_activation(&ability.kind) && colors.is_empty()
                        && matches!(targets,[TargetRequirement::StackSpell { predicate:None, .. }])))
        }
        Operation::AddTargetColorUntilEndOfTurn { color, .. } => {
            operation.validate()?;
            catalog.schema_version() >= 6 && stack_activation(&ability.kind)
                && !ability.has_mode_shape() && target_groups.is_empty()
                && matches!(targets,[target] if target.is_battlefield_object())
                && (instructions == std::slice::from_ref(operation)
                    || ability.instructions == [Operation::add_artifact_and_color(*color)]
                        && matches!(targets, [TargetRequirement::Object { predicate }]
                            if predicate.zones == [Zone::Battlefield] && battlefield_creature(predicate)
                                && predicate.controller == ControllerRelation::ContextController))
        }
        Operation::GrantFlyingToAnnouncedAttackers => {
            use crate::game::artifacts::action_targets::{TargetCount, TargetGroupId};
            use crate::game::artifacts::object_predicate::CombatStateFilter;
            let predicate = ObjectPredicate {
                zones: vec![Zone::Battlefield], types_any: vec![CardType::Creature],
                combat_state: Some(CombatStateFilter::Attacking), ..Default::default()
            };
            catalog.schema_version() >= 6 && !ability.has_mode_shape()
                && targets.is_empty() && instructions == std::slice::from_ref(operation)
                && matches!(&ability.kind, AbilityKind::Triggered { event }
                    if matches!(event, TriggerEvent::SelfAttacked)
                        || matches!(event.subscriptions(), [sub]
                            if sub.source == events::SourceRoster::Battlefield && sub.cardinality == events::Cardinality::EachMember
                                && matches!(sub.timing, events::Timing::Attack { subject: events::AttackSubject::Source })))
                && matches!(target_groups, [group] if *group == crate::game::artifacts::action_targets::TargetGroup::new(
                    TargetGroupId(0), TargetRequirement::Object { predicate }, TargetCount::up_to(7)))
        }
        Operation::SetTargetGroupColorUntilEndOfTurn { .. } => {
            use crate::game::artifacts::action_targets::TargetCount;
            operation.validate()?;
            catalog.schema_version() >= 6
                && source
                && ability.modes.is_empty()
                && instructions == std::slice::from_ref(operation)
                && targets.is_empty()
                && matches!(target_groups, [group]
                    if group.count == (TargetCount::AnyNumber { minimum: 1 })
                        && group.division.is_none()
                        && group.division_spec.is_none()
                        && (group.requirement == TargetRequirement::Creature
                            || matches!(&group.requirement, TargetRequirement::Object { predicate }
                                if battlefield_creature(predicate))))
        }
        Operation::CastFromTopLibrary { plan } => catalog.schema_version() == 6
            && instructions == std::slice::from_ref(operation) && plan.matches_ability(ability),
        Operation::DungeonRunestoneCaverns => false,
        Operation::DungeonMadWizardLair => {
            catalog.schema_version() == 6 && targets.is_empty() && target_groups.is_empty()
                && instructions == [Operation::DungeonMadWizardLair]
                && matches!(&ability.kind, AbilityKind::Triggered {
                    event: TriggerEvent::DungeonRoom { room }
                } if *room == crate::game::effects::dungeon::DungeonRoomRef::new(
                    crate::game::effects::dungeon::DungeonId::MadMage, 8))
        }
        Operation::OptionalControlled { optional }
            if optional.optional_single_clue_candidate().is_some() =>
        {
            let token = optional.optional_single_clue_candidate()
                .expect("guard verified the optional token body");
            use crate::game::events::death_observers::{
                DiesControllerRelation, DiesObserverFilter, DiesSubjectFilter,
            };
            catalog.schema_version() == 6 && targets.is_empty() && target_groups.is_empty()
                && instructions == std::slice::from_ref(operation)
                && !ability.has_mode_shape() && ability.costs.is_none()
                && matches!(&ability.kind, AbilityKind::Triggered {
                    event: TriggerEvent::DiesObserverFiltered {
                        source: events::SourceRoster::Battlefield, filter, intervening: None,
                    },
                } if *filter == DiesObserverFilter {
                    subject: DiesSubjectFilter::SelfOrMatching,
                    controller: DiesControllerRelation::SourceController,
                    types_any: vec![CardType::Artifact],
                    ..Default::default()
                })
                && catalog.token(token).is_some_and(|definition| {
                    definition.subtypes == ["clue"]
                        && crate::game::artifacts::token::is_exact_ability_token_for_pack(definition, 6)
                })
        }
        Operation::OptionalControlled { optional } if optional.is_defender_draw_and_remove_source() => {
            exact_defender_draw && instructions == std::slice::from_ref(operation)
        }
        Operation::RemoveFromCombat {
            subject: crate::game::artifacts::instruction::RemoveFromCombatSubject::AttackingSource,
            untap_before: true, untap_after: false,
        } => exact_defender_draw,
        Operation::OptionalControlled { optional }
            if matches!(optional.actor, RecipientRef::TargetController { .. }) =>
        {
            use crate::game::artifacts::recipient::{DestructionBatch, RegenerationPolicy};
            use crate::game::artifacts::library::LibraryInstruction;
            let destroyed = matches!(instructions, [
                Operation::DestructionBatch { batch: DestructionBatch {
                    recipients: RecipientRef::AnnouncedTarget { slot: 0 },
                    regeneration: RegenerationPolicy::Allowed,
                }},
                Operation::OptionalControlled { optional: actual }, ..
            ] if actual == optional);
            let exact_search = matches!(optional.body.as_slice(), [Operation::Library {
                instruction: LibraryInstruction::SearchTargetControllerBasic { slot: 0, .. }
            }]) && optional.actor == RecipientRef::TargetController { slot: 0 };
            let land = matches!(targets, [TargetRequirement::Object { predicate }]
                if predicate.zones == [Zone::Battlefield]
                    && (predicate.types_any == [CardType::Land] || predicate.types_all == [CardType::Land]));
            let land_source = land && (matches!(&ability.kind,
                AbilityKind::Activated { activation } if activation.result == ActivationResult::Stack
                    && activation.access == crate::game::artifacts::ActivationAccess::BattlefieldController
                    && activation.cost.tap_source && activation.cost.sacrifice_source)
                || matches!(&ability.kind, AbilityKind::Triggered {
                    event: TriggerEvent::SelfEnteredBattlefield
                        | TriggerEvent::Subscription(events::Subscription {
                            source: events::SourceRoster::Battlefield,
                            timing: events::Timing::Zone {
                                transition: events::ZoneTiming::Enter,
                                subject: events::SubjectRelation::Source, ..
                            }, ..
                        })
                }));
            let hand_channel = matches!(optional.body.as_slice(), [Operation::Library {
                instruction: LibraryInstruction::SearchTargetControllerLandWithBasicType { slot: 0 },
            }]) && optional.actor == RecipientRef::TargetController { slot: 0 }
                && matches!(&ability.kind, AbilityKind::Activated { activation }
                    if activation.access == crate::game::artifacts::ActivationAccess::HandOwner
                        && activation.result == ActivationResult::Stack && activation.cost.discard_source)
                && instructions.len() == 2 && matches!(targets, [target] if target.is_battlefield_object());
            (optional.is_counter_controller_draw() && exact_counter_draw())
                || (catalog.schema_version() >= 6 && destroyed && hand_channel && target_groups.is_empty())
                || (source && matches!(instructions, [Operation::Exile {target:0},
                    Operation::OptionalControlled {optional: actual}] if actual == optional))
                || (catalog.schema_version() >= 6 && destroyed && exact_search
                    && targets.len() == 1 && target_groups.is_empty() && (source || land_source))
        }
        Operation::CounterUnlessPaid { .. } if matches!(targets, [TargetRequirement::StackSpellOrAbility { .. }]) =>
            catalog.schema_version() >= 6 && ability.hand_counter_price().is_some()
                && instructions == std::slice::from_ref(operation),
        Operation::PlaceCounterKindsOnAnnouncedGroups { kinds } => {
            use crate::game::artifacts::action_targets::TargetCount;
            use crate::game::events::{SourceRoster, SubjectRelation, Timing, ZoneTiming};
            let exact = |group: &crate::game::artifacts::action_targets::TargetGroup, card_type: CardType| {
                let expected = ObjectPredicate {
                    zones: vec![Zone::Battlefield], types_any: vec![card_type], ..Default::default()
                };
                matches!(&group.requirement, TargetRequirement::Creature if card_type == CardType::Creature)
                    || matches!(&group.requirement, TargetRequirement::Object { predicate } if *predicate == expected)
            };
            let source_entry = match &ability.kind {
                AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield } => true,
                AbilityKind::Triggered { event } => matches!(event.subscriptions(), [sub]
                    if sub.source == SourceRoster::Battlefield && matches!(sub.timing,
                        Timing::Zone { transition: ZoneTiming::Enter, subject: SubjectRelation::Source, .. })),
                _ => false,
            };
            catalog.schema_version() >= 6 && source_entry && targets.is_empty()
                && instructions == std::slice::from_ref(operation) && !ability.has_mode_shape()
                && *kinds == [CounterKind::PlusOnePlusOne, CounterKind::Charge]
                && matches!(target_groups, [creatures, artifacts] if exact(creatures, CardType::Creature)
                    && exact(artifacts, CardType::Artifact) && target_groups.iter().all(|group| {
                        group.count == (TargetCount::AnyNumber { minimum: 0 })
                            && !group.globally_distinct && !group.distinct_controllers && !group.same_owner
                            && group.division.is_none() && group.division_spec.is_none()
                            && group.different_from_groups.is_empty() && group.same_player_group.is_none()
                            && group.shared_permanent_type_group.is_none() && group.activation_opponent_comparison.is_none()
                    }))
        }
        Operation::ApplyCreatureClause { .. } if exact_drain_and_creature_clauses(ability, target_groups) =>
            catalog.schema_version() >= 6 && targets.is_empty(),
        Operation::ApplyCreatureClause { .. } if grouped_creature_restriction_body(instructions, target_groups) =>
            catalog.schema_version() >= 6 && source && targets.is_empty() && !ability.has_mode_shape(),
        Operation::ApplyCreatureClause { .. } => {
            use crate::game::artifacts::action_targets::TargetCount;
            use crate::game::artifacts::instruction::{
                CreatureClauseAction, HandChooser, HandInspectionAction, HandInspectionTarget, HandVisibility,
            };
            let [first, second] = target_groups else {
                return Err(invalid_artifact("creature clauses require two target groups"));
            };
            let creature = |target: &TargetRequirement| {
                matches!(target, TargetRequirement::Creature)
                    || matches!(target, TargetRequirement::Object { predicate } if battlefield_creature(predicate))
            };
            catalog.schema_version() >= 6 && source && targets.is_empty() && ability.modes.is_empty()
                && target_groups.iter().all(|g| g.division.is_none() && g.division_spec.is_none())
                && match instructions {
                    [Operation::ApplyCreatureClause { group: 0, action: CreatureClauseAction::ModifyFixedStats { power: ap, toughness: at } },
                     Operation::ApplyCreatureClause { group: 1, action: CreatureClauseAction::ModifyFixedStats { power: bp, toughness: bt } }] =>
                        (*ap != 0 || *at != 0) && (*bp != 0 || *bt != 0)
                            && first.id.0 == 0 && second.id.0 == 1
                            && matches!(first.count, TargetCount::Fixed(1) | TargetCount::Range { minimum:1, maximum:1 })
                            && second.count == TargetCount::up_to(1)
                            && first.globally_distinct && second.globally_distinct
                            && creature(&first.requirement) && creature(&second.requirement),
                    [Operation::DrawFor { amount: 2, recipient: RecipientRef::AnnouncedTarget { slot: 0 } },
                     Operation::ApplyCreatureClause { group: 1, action: CreatureClauseAction::PlacePlusOneCounters { amount: 1 } }]
                        => exact_player_draw_counter_groups(first, second, true),
                    [Operation::DrawFor { .. }, Operation::LifeBatch { .. }, Operation::ApplyCreatureClause { .. }]
                        => exact_player_draw_loss_and_counter(ability, target_groups),
                    [lead, Operation::ApplyCreatureClause {
                        group: 1, action: CreatureClauseAction::PlacePlusOneCounters { amount: 1 | 2 },
                    }] => first.count == TargetCount::Fixed(1)
                        && second.count == (TargetCount::Range { minimum: 0, maximum: 1 })
                        && creature(&second.requirement)
                        && match lead {
                            Operation::CounterStackTarget { target: 0,
                                destination: crate::game::artifacts::instruction::CounterTargetDestination::Graveyard,
                            } => matches!(first.requirement, TargetRequirement::StackSpell { exclude_self: true, .. }),
                            Operation::InspectHandAndAct {
                                target: HandInspectionTarget::TargetGroupClause { group: 0, slot: 0 },
                                visibility: HandVisibility::Reveal, chooser: HandChooser::Controller,
                                action: HandInspectionAction::Discard, predicate: Some(_), optional_owner_play_tax: None,
                            } => first.requirement == TargetRequirement::OpponentPlayer,
                            _ => false,
                        },
                    [Operation::ApplyCreatureClause { group: 0,
                        action: CreatureClauseAction::PlacePlusOneCounters { amount: 1 } },
                     Operation::ApplyCreatureClause { group: 1, action: CreatureClauseAction::GainControlUntilEndOfTurn },
                     Operation::ApplyCreatureClause { group: 1, action: CreatureClauseAction::Untap },
                     Operation::ApplyCreatureClause { group: 1, action: CreatureClauseAction::HasteUntilEndOfTurn }]
                        => first.count == (TargetCount::Range { minimum: 0, maximum: 2 })
                            && second.count == TargetCount::Fixed(1)
                            && creature(&first.requirement) && creature(&second.requirement),
                    _ => false,
                }
        }
        Operation::CounterUnlessPaid { price, .. } => {
            matches!(ability.kind, AbilityKind::Spell | AbilityKind::Activated { .. } | AbilityKind::Triggered { .. }) && price.generic > 0 && price.colored == [0; 6]
        }
        Operation::CounterUnlessPaidAmount { target, result: Some(_), .. } => {
            operation.validate()?;
            catalog.schema_version() >= 6 && source && *target == 0
                && instructions == std::slice::from_ref(operation)
                && !ability.has_mode_shape() && target_groups.is_empty()
                && matches!(targets, [TargetRequirement::StackSpell { exclude_self: true, .. }])
        }
        Operation::CounterUnlessPaidAmount { .. } => {
            catalog.schema_version() >= 6
                && matches!(ability.kind, AbilityKind::Spell | AbilityKind::Activated { .. } | AbilityKind::Triggered { .. })
        }
        Operation::BolsterArtifactTokenNames => {
            catalog.schema_version() >= 6 && matches!(ability.kind, AbilityKind::Triggered { .. })
                && targets.is_empty() && target_groups.is_empty() && !ability.has_mode_shape()
                && matches!(instructions, [Operation::BolsterArtifactTokenNames])
        }
        Operation::BolsterTappedCreatures => {
            use crate::game::artifacts::trigger::PlayerRelation;
            use crate::game::events::{Cardinality, SourceRoster, StepPlayer, Subscription, Timing};
            use crate::game::scheduler::Step;

            catalog.schema_version() >= 6
                && !ability.has_mode_shape()
                && ability.costs.is_none()
                && targets.is_empty()
                && target_groups.is_empty()
                && matches!(instructions, [Operation::BolsterTappedCreatures])
                && matches!(ability.kind, AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(Subscription {
                        source: SourceRoster::Battlefield,
                        timing: Timing::Step {
                            step: Step::End,
                            player: StepPlayer::Controller(PlayerRelation::Controller),
                            only_first_postcombat_main: false,
                        },
                        cardinality: Cardinality::EachMember,
                        limit: None,
                        intervening: None,
                    }),
                })
        }
        Operation::ControlledAttachmentSet { target } => {
            use crate::game::artifacts::trigger::PlayerRelation;
            use crate::game::events::{Cardinality, SourceRoster, StepPlayer, Subscription, Timing};
            use crate::game::scheduler::Step;
            catalog.schema_version() >= 6
                && *target == 0
                && targets == [TargetRequirement::PermanentOrPlayer]
                && matches!(instructions, [Operation::ControlledAttachmentSet { target: 0 }])
                && ability.costs.is_none()
                && ability.modes.is_empty()
                && ability.target_groups.is_empty()
                && matches!(ability.kind, AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(Subscription {
                        source: SourceRoster::Battlefield,
                        timing: Timing::Step { step: Step::BeginningCombat, player: StepPlayer::Controller(PlayerRelation::Controller), only_first_postcombat_main: false },
                        cardinality: Cardinality::EachMember, limit: None, intervening: None,
                    })
                })
        }
        Operation::AddOneMana => {
            targets.is_empty() && matches!(ability.kind, AbilityKind::Triggered { .. })
        }
        Operation::AllocatedDamage { allocation } => {
            use crate::game::artifacts::action_targets::{
                TargetCount, TargetDivisionKind, TargetDivisionTotal,
            };
            use crate::game::artifacts::allocated_damage::AllocatedDamage;
            let damageable_req_for = |req: &TargetRequirement| {
                matches!(
                    req,
                    TargetRequirement::AnyTarget
                        | TargetRequirement::Creature
                        | TargetRequirement::Player
                        | TargetRequirement::PlayerOrPlaneswalker
                        | TargetRequirement::OpponentPlayer
                        | TargetRequirement::OpponentPlayerOrPlaneswalker
                        | TargetRequirement::CreatureOrPlaneswalker
                        | TargetRequirement::Planeswalker
                        | TargetRequirement::Battle
                ) || (catalog.schema_version() >= 6
                    && matches!(
                        req,
                        TargetRequirement::Object { predicate } if battlefield_creature(predicate)
                    ))
            };
            if let AllocatedDamage::FixedTargetRoles { roles } = allocation {
                if mode_has_conflicting_role_authority(ability, instructions, operation)
                    || !is_resolving_kind(&ability.kind)
                    || !targets.is_empty()
                    || catalog.schema_version() < 6
                    || roles.is_empty()
                    || target_groups.len() != roles.len()
                {
                    return Err(invalid_artifact(
                        "fixed target role damage requires matching V6 damageable groups",
                    ));
                }
                let mut seen = std::collections::BTreeSet::new();
                if roles.iter().all(|role| {
                    role.amount > 0
                        && seen.insert(role.group)
                        && target_groups.iter().any(|g| {
                            g.id == role.group
                                && g.division.is_none()
                                && g.division_spec.is_none()
                                && damageable_req_for(&g.requirement)
                        })
                }) {
                    return Ok(());
                }
                return Err(invalid_artifact(
                    "fixed target role damage requires matching V6 damageable groups",
                ));
            }
            let split_origin_ok = source
                || (catalog.schema_version() >= 6
                    && matches!(allocation, AllocatedDamage::Split { .. })
                    && (stack_activation(&ability.kind)
                        || matches!(ability.kind, AbilityKind::Triggered { .. })));
            if !split_origin_ok {
                return Err(invalid_artifact(
                    "allocated damage needs one exact resolving spell or V6 activated/triggered group",
                ));
            }
            if !targets.is_empty() || instructions.is_empty() {
                return Err(invalid_artifact(
                    "allocated damage needs one exact resolving group and no flat targets",
                ));
            }
            let multi_effect_ok = instructions.len() == 1
                || (catalog.schema_version() >= 6
                    && matches!(allocation, AllocatedDamage::Split { .. })
                    && instructions
                        .iter()
                        .filter(|op| matches!(op, Operation::AllocatedDamage { .. }))
                        .count()
                        == 1);
            if !multi_effect_ok {
                return Err(invalid_artifact(
                    "allocated damage cannot share a multi-instruction body with another allocation or outside V6 Split",
                ));
            }
            let [group] = target_groups else {
                return Err(invalid_artifact(
                    "allocated damage needs its one authored damageable group",
                ));
            };
            let entry_split = catalog.schema_version() >= 6 && instructions.len() == 1
                && matches!(&ability.kind, AbilityKind::Triggered { event }
                    if matches!(event, TriggerEvent::SelfEnteredBattlefield)
                        || matches!(event, TriggerEvent::Subscription(sub)
                            if sub.cardinality == events::Cardinality::EachMember
                                && sub.source == events::SourceRoster::Battlefield
                                && matches!(sub.timing, events::Timing::Zone {
                                    transition: events::ZoneTiming::Enter, subject: events::SubjectRelation::Source, ..
                                })))
                && matches!(allocation, AllocatedDamage::Split { total, .. }
                    if group.optional_damage_split() == Some(*total))
                && (matches!(group.requirement, TargetRequirement::AnyTarget | TargetRequirement::CreatureOrPlaneswalker)
                    || matches!(&group.requirement, TargetRequirement::Object { predicate }
                        if predicate.zones == [Zone::Battlefield]
                            && matches!(predicate.controller, ControllerRelation::Any | ControllerRelation::Opponent)
                            && predicate.types_any == [CardType::Creature, CardType::Planeswalker]));
            let damageable_req = entry_split || damageable_req_for(&group.requirement);
            let declared_x = ability.costs.as_ref().is_some_and(|cost| cost.x_units > 0);
            Some(group.id) == allocation.group()
                && damageable_req
                && match allocation {
                    AllocatedDamage::Split { total, .. } => {
                        let legacy_division =
                            group.division == Some(*total) && group.division_spec.is_none();
                        let spec_division = group.division.is_none()
                            && matches!(
                                &group.division_spec,
                                Some(spec)
                                    if spec.kind == TargetDivisionKind::Damage
                                        && spec.total == TargetDivisionTotal::Fixed(*total)
                                        && spec.min_per_target > 0
                                        && spec.min_per_target <= *total
                            );
                        let bounded_ok = (legacy_division || spec_division)
                            && matches!(
                                group.count,
                                TargetCount::Range {
                                    minimum: 1,
                                    maximum
                                } | TargetCount::Fixed(maximum)
                                    if maximum > 0 && u32::from(maximum) <= *total
                            );
                        let any_number_ok = spec_division
                            && matches!(
                                group.count,
                                TargetCount::AnyNumber { minimum }
                                    if minimum <= 1
                                        && matches!(
                                            &group.division_spec,
                                            Some(spec)
                                                if u32::from(minimum)
                                                    .checked_mul(spec.min_per_target)
                                                    .is_some_and(|needed| needed <= *total)
                                        )
                            );
                        bounded_ok || any_number_ok || entry_split
                            || (catalog.schema_version() >= 6
                                && source
                                && instructions.len() == 1
                                && group.optional_damage_split() == Some(*total))
                    }
                    AllocatedDamage::SplitAmount { total, .. } => {
                        let life_x = source && instructions.len() == 1 && !ability.has_mode_shape()
                            && ability.costs.as_ref().is_some_and(|cost| cost.x_units == 0
                                && cost.objects == [crate::game::artifacts::cost::ObjectCost::AnnouncedXLife])
                            && group.count == (TargetCount::AnyNumber { minimum: 0 })
                            && (group.requirement == TargetRequirement::Creature
                                || matches!(&group.requirement, TargetRequirement::Object { predicate }
                                    if predicate == &ObjectPredicate {
                                        zones: vec![Zone::Battlefield], types_any: vec![CardType::Creature],
                                        ..Default::default()
                                    }));
                        group.division.is_none()
                            && matches!(
                                &group.division_spec,
                                Some(spec)
                                    if spec.kind == TargetDivisionKind::Damage
                                        && match (&spec.total, total) {
                                            (
                                                TargetDivisionTotal::AnnouncedX {
                                                    increment: 0,
                                                    double_from: None,
                                                },
                                                AmountExpr::Captured(BoundAmountRef::AnnouncedX),
                                            ) => declared_x || life_x,
                                            (
                                                TargetDivisionTotal::Fixed(expected),
                                                AmountExpr::Fixed(actual),
                                            ) => i32::try_from(*expected).ok() == Some(*actual),
                                            _ => false,
                                        }
                            )
                    }
                    AllocatedDamage::SplitByAnnouncedX { total, .. } => {
                        source && declared_x && !ability.has_mode_shape() && instructions.len() == 1
                            && group.division.is_none()
                            && matches!(&group.division_spec, Some(spec) if spec.kind == TargetDivisionKind::Damage
                                && spec.min_per_target == 1 && &spec.total == total)
                            && allocation.validate().is_ok()
                    }
                    AllocatedDamage::MultiKickerEach {
                        kicker_slot,
                        amount,
                        ..
                    } => {
                        group.division.is_none()
                            && group.division_spec.is_none()
                            && group.count
                                == TargetCount::PaidAddon {
                                    slot: *kicker_slot,
                                    base: 1,
                                }
                            && ability
                                .costs
                                .as_ref()
                                .is_some_and(|cost| {
                                    cost.addons.iter().any(|addon| addon.slot == *kicker_slot)
                                })
                            && matches!(amount, AmountExpr::Captured(BoundAmountRef::AnnouncedX))
                            && declared_x
                    }
                    AllocatedDamage::EachTarget { amount, .. } => {
                        let allowed = match group.count {
                            TargetCount::AnnouncedX { minimum: 0, coefficient: 1, up_to } => {
                                catalog.schema_version() >= 6 && declared_x
                                    && group.requirement == TargetRequirement::AnyTarget
                                    && match amount {
                                        AmountExpr::Fixed(4) => !up_to,
                                        AmountExpr::Adjusted { expr, arithmetic } => up_to
                                            && matches!(expr.as_ref(), AmountExpr::Captured(BoundAmountRef::AnnouncedX))
                                            && arithmetic.multiplier == 5 && arithmetic.offset == 0
                                            && arithmetic.divisor.is_none() && arithmetic.rounding.is_none(),
                                        _ => false,
                                    }
                            }
                            _ => true,
                        };
                        allowed && group.division.is_none() && group.division_spec.is_none()
                    }
                    AllocatedDamage::FixedTargetRoles { .. } => false,
                }
        }
        Operation::MovePublicZoneSet {
            selection: crate::game::artifacts::instruction::PublicZoneSelection::ExileAllHandsAndGraveyards {
                include_artifacts_creatures_and_lands,
            },
        } => {
            zone_changes::exile_hands_and_graveyards(
                catalog, ability, targets, instructions, target_groups, operation, source, include_artifacts_creatures_and_lands,
            )
        }
        Operation::MovePublicZoneSet {
            selection:crate::game::artifacts::instruction::PublicZoneSelection::AnnouncedPlayerGraveyardsToExile,
        } => {
            use crate::game::artifacts::action_targets::{TargetCount,TargetGroup,TargetGroupId};
            let group = TargetGroup::new(TargetGroupId(0),TargetRequirement::Player,
                TargetCount::AnyNumber {minimum:0});
            catalog.schema_version() == 6 && targets.is_empty() && target_groups == [group]
                && !ability.has_mode_shape() && ability.costs.is_none()
                && matches!(instructions,[first,Operation::Draw {amount:1}] if first == operation)
                && matches!(&ability.kind,AbilityKind::Activated {activation}
                    if activation.result == ActivationResult::Stack
                        && activation.access == crate::game::artifacts::ActivationAccess::BattlefieldController
                        && activation.timing == ActivationTiming::Priority
                        && activation.cost.tap_source && activation.cost.sacrifice_source
                        && !activation.cost.untap_source && !activation.cost.exile_source
                        && !activation.cost.discard_source && !activation.cost.has_non_mana_payment()
                        && activation.cost.mana.generic == 2 && activation.cost.mana.colored == [0;6]
                        && activation.requirements.is_empty() && activation.spend_restriction.is_none())
        }
        Operation::MovePublicZoneSet {
            selection: crate::game::artifacts::instruction::PublicZoneSelection::CurrentTurnGraveyard { scope },
        } => {
            use crate::game::artifacts::instruction::CurrentTurnGraveyardReturn as Return;
            catalog.schema_version() >= 6 && targets.is_empty() && target_groups.is_empty()
                && instructions.len() == 1 && ability.modes.is_empty()
                && match scope {
                    Return::AllCreaturesToBattlefield
                    | Return::OwnPermanentsToOwnerBattlefield
                    | Return::AllArtifactsCreaturesEnchantmentsLandsToOwnerBattlefield => source,
                    Return::OwnCardsToHand => matches!(ability.kind, AbilityKind::Triggered { .. }),
                    Return::OwnCreaturesToHand => matches!(ability.kind, AbilityKind::Triggered { .. })
                        || matches!(&ability.kind, AbilityKind::Activated { activation }
                            if activation.result == ActivationResult::Stack && activation.cost.sacrifice_source),
                }
        }
        Operation::MovePublicZoneSet {
            selection: crate::game::artifacts::instruction::PublicZoneSelection::OwnGraveyardCreaturesAndPlaneswalkersByAnnouncedX,
        } => {
            catalog.schema_version() >= 6 && source && !ability.has_mode_shape()
                && targets.is_empty() && target_groups.is_empty()
                && ability.costs.as_ref().is_some_and(|cost| cost.x_units == 1)
                && matches!(instructions, [first, Operation::MoveSourceToOwnerZone {
                    destination: Zone::Exile, position: None,
                }] if first == operation)
        }
        Operation::MovePublicZoneSet {
            selection: crate::game::artifacts::instruction::PublicZoneSelection::OpponentCreaturesByIslandCountToHand,
        } => {
            let entry_trigger = matches!(&ability.kind, AbilityKind::Triggered { event }
                if matches!(event, TriggerEvent::SelfEnteredBattlefield)
                    || matches!(event.subscriptions(), [sub]
                        if sub.source == events::SourceRoster::Battlefield
                            && sub.cardinality == events::Cardinality::EachMember
                            && sub.limit.is_none() && sub.intervening.is_none()
                            && matches!(sub.timing, events::Timing::Zone {
                                transition: events::ZoneTiming::Enter,
                                subject: events::SubjectRelation::Source, ..
                            })));
            catalog.schema_version() >= 6 && targets.is_empty() && target_groups.is_empty()
                && instructions.len() == 1 && !ability.has_mode_shape()
                && (source || entry_trigger)
        }
        Operation::MovePublicZoneSet {
            selection: crate::game::artifacts::instruction::PublicZoneSelection::BattlefieldCreaturePowerAgainstHandSize { .. },
        } => catalog.schema_version() >= 6 && source && targets.is_empty() && target_groups.is_empty()
            && ability.has_mode_shape() && instructions == std::slice::from_ref(operation),
        Operation::MovePublicZoneSet {
            selection:
                crate::game::artifacts::instruction::PublicZoneSelection::BattlefieldCreaturesToHand,
        } => {
            (source || (catalog.schema_version() >= 6 && is_resolving_kind(&ability.kind)))
                && targets.is_empty()
        }
        Operation::MovePublicZoneSet {
            selection:
                crate::game::artifacts::instruction::PublicZoneSelection::OpponentsGraveyardsToExile,
        } => {
            (targets.is_empty()
                || (catalog.schema_version() >= 6
                    && targets.len() == 1
                    && instructions.len() > 1))
                && stack_activation(&ability.kind)
        }
        Operation::MovePublicZoneSet {
            selection:
                crate::game::artifacts::instruction::PublicZoneSelection::Filtered {
                    origin,
                    destination,
                    axis,
                    scope,
                    exclude_source,
                    predicate,
                    ..
                },
        }
        | Operation::MovePublicZoneSetWithFollowup {
            selection:
                crate::game::artifacts::instruction::PublicZoneSelection::Filtered {
                    origin,
                    destination,
                    axis,
                    scope,
                    exclude_source,
                    predicate,
                    ..
                },
            ..
        } => {
            let followup_ok = match operation {
                Operation::MovePublicZoneSetWithFollowup { followup, selection } => {
                    use crate::game::artifacts::instruction::PublicZoneFollowupAction;
                    followup.matches_selection(selection) && followup.validate().is_ok()
                        && (followup.action != PublicZoneFollowupAction::GrantHasteToArrivals
                            || (source && instructions.len() == 1 && targets.is_empty()
                                && target_groups.is_empty() && !ability.has_mode_shape()))
                }
                _ => true,
            };
            catalog.schema_version() >= 6
                && is_resolving_kind(&ability.kind)
                && followup_ok
                && (matches!(
                    (*origin, *destination, *axis),
                    (
                        Zone::Graveyard,
                        Zone::Exile,
                        crate::game::artifacts::instruction::PublicZoneRelationAxis::Owner
                    ) | (Zone::Battlefield, Zone::Hand | Zone::Exile, _)
                        | (Zone::Graveyard, Zone::Battlefield, _)
                ) || (
                    *origin == Zone::Battlefield
                        && *destination == Zone::Command
                        && predicate.commander == Some(true)
                ) || (matches!(
                    (*origin, *destination, *axis),
                    (
                        Zone::Graveyard,
                        Zone::Hand,
                        crate::game::artifacts::instruction::PublicZoneRelationAxis::Owner
                    )
                ) && !*exclude_source))
                && predicate.validate().is_ok()
                && match scope {
                    crate::game::artifacts::instruction::PublicZoneSeatScope::TargetPlayer {
                        slot,
                    } => targets
                        .get(usize::from(*slot))
                        .is_some_and(|req| {
                            matches!(
                                req,
                                TargetRequirement::Player | TargetRequirement::OpponentPlayer
                            )
                        }),
                    crate::game::artifacts::instruction::PublicZoneSeatScope::TargetOwner {
                        slot,
                    } => targets
                        .get(usize::from(*slot))
                        .is_some_and(|req| {
                            is_permanent_target_requirement(req, catalog.schema_version())
                                || matches!(
                                    req,
                                    TargetRequirement::OwnGraveyard { .. }
                                        | TargetRequirement::AnyGraveyard { .. }
                                )
                                || matches!(
                                    req,
                                    TargetRequirement::Object { predicate }
                                        if predicate.zones == [Zone::Graveyard]
                                )
                        }),
                    _ => true,
                }
        }
        Operation::MovePublicZoneSet {
            selection:
                crate::game::artifacts::instruction::PublicZoneSelection::SameName {
                    origin,
                    destination,
                    axis,
                    scope,
                    target,
                    predicate,
                },
        } => {
            catalog.schema_version() >= 6
                && is_resolving_kind(&ability.kind)
                && matches!(origin, Zone::Battlefield | Zone::Graveyard)
                && matches!(destination, Zone::Hand | Zone::Exile)
                && (*origin != Zone::Graveyard
                    || *axis == crate::game::artifacts::instruction::PublicZoneRelationAxis::Owner)
                && matches!(
                    scope,
                    crate::game::artifacts::instruction::PublicZoneSeatScope::Any
                        | crate::game::artifacts::instruction::PublicZoneSeatScope::Actor
                        | crate::game::artifacts::instruction::PublicZoneSeatScope::Opponents
                )
                && predicate.validate().is_ok()
                && targets.get(usize::from(*target)).is_some_and(|req| match origin {
                    Zone::Battlefield => {
                        is_permanent_target_requirement(req, catalog.schema_version())
                    }
                    Zone::Graveyard => matches!(
                        req,
                        TargetRequirement::OwnGraveyard { .. }
                            | TargetRequirement::AnyGraveyard { .. }
                    ) || matches!(
                        req,
                        TargetRequirement::Object { predicate }
                            if predicate.zones == [Zone::Graveyard]
                    ),
                    _ => false,
                })
        }
        Operation::ReturnSpellToHand { or_creature: false } if source
            && matches!(targets, [TargetRequirement::StackSpell { predicate: Some(_), .. }]) =>
        {
            use crate::game::artifacts::instruction::{StackCopySource, StackCopyTargetMode};
            catalog.schema_version() == 6 && target_groups.is_empty() && !ability.has_mode_shape()
                && matches!(instructions, [
                    Operation::CopyStackItem {
                        source: StackCopySource::Target { slot: 0 }, target_mode: StackCopyTargetMode::Retarget,
                    },
                    Operation::ReturnSpellToHand { or_creature: false },
                ])
        }
        Operation::ReturnSpellToHand { or_creature: false } if !source => {
            catalog.schema_version() >= 6 && target_groups.is_empty()
                && instructions == std::slice::from_ref(operation)
                && ability.effective_mode_bounds() == Some((0, 1))
                && matches!(targets, [target] if target.is_opponent_stack_spell())
                && matches!(&ability.kind, AbilityKind::Triggered { event }
                    if matches!(event, TriggerEvent::SpellCast { predicate }
                        if predicate.controller == ControllerRelation::ContextController)
                    || matches!(event.subscriptions(), [sub] if matches!(&sub.timing, events::Timing::SpellCast {
                        predicate, ..
                    } if predicate.controller == ControllerRelation::ContextController)))
        }
        Operation::MoveSpellOrPermanent { destination } => {
            use crate::game::artifacts::instruction::MixedOwnerDestination;
            catalog.schema_version() >= 6 && !ability.has_mode_shape() && target_groups.is_empty()
                && instructions == std::slice::from_ref(operation)
                && match destination {
                    MixedOwnerDestination::Hand =>
                        matches!(targets, [target] if target.is_spell_or_battlefield_permanent())
                        && matches!(&ability.kind, AbilityKind::Triggered {
                            event: TriggerEvent::SelfEnteredBattlefield
                        }),
                    MixedOwnerDestination::LibrarySecondFromTop =>
                        matches!(targets, [target] if target.is_spell_or_nonland_permanent())
                        && ability.kind == AbilityKind::Spell,
                }
        }
        Operation::ReturnOpponentSpellOrNonlandToHand => {
            catalog.schema_version() >= 6 && source && !ability.has_mode_shape()
                && target_groups.is_empty()
                && matches!(targets, [target] if target.is_opponent_spell_or_nonland_permanent())
                && instructions == std::slice::from_ref(operation)
        }
        Operation::UntapTarget { .. } => {
            if catalog.schema_version() >= 6 {
                is_resolving_kind(&ability.kind)
            } else {
                stack_activation(&ability.kind)
            }
        }
        Operation::Explore => {
            targets.is_empty()
                && (matches!(ability.kind, AbilityKind::Triggered { .. })
                    || stack_activation(&ability.kind))
        }
        Operation::UntapTappedEntrant => {
            untap::untap_tapped_entrant(
                catalog, ability, targets, instructions, target_groups, operation,
            )
        }
        Operation::UntapSource => {
            catalog.schema_version() >= 6
                && (matches!(ability.kind, AbilityKind::Triggered { .. })
                    || stack_activation(&ability.kind))
        }
        Operation::CreateAttachedArmorToken { token, target } => {
            catalog.schema_version() >= 6 && stack_activation(&ability.kind)
                && *target == 0 && target_groups.is_empty() && !ability.has_mode_shape()
                && matches!(targets,[TargetRequirement::Object { predicate }]
                    if predicate == &crate::game::artifacts::ObjectPredicate {
                        zones:vec![Zone::Battlefield],exclude_source:true,..Default::default()
                    })
                && catalog.token(token).is_some_and(|def| def.subtypes == ["aura"]
                    && def.aura_enchant.is_some())
        }
        Operation::CreateAttachedRoleToken { token, target } => {
            let creator = source || matches!(&ability.kind, AbilityKind::Triggered { event }
                if matches!(event, TriggerEvent::SelfEnteredBattlefield)
                    || matches!(event.subscriptions(), [sub]
                        if matches!(sub.timing, events::Timing::Zone {
                            transition: events::ZoneTiming::Enter, subject: events::SubjectRelation::Source, ..
                        }) && sub.source == events::SourceRoster::Battlefield));
            let self_entry_or_attack = matches!(&ability.kind, AbilityKind::Triggered { event }
                if matches!(event.subscriptions(), [first, second]
                    if [first, second].iter().all(|sub|
                        sub.source == events::SourceRoster::Battlefield
                            && sub.cardinality == events::Cardinality::EachMember
                            && sub.intervening.is_none() && sub.limit.is_none())
                        && matches!(&first.timing, events::Timing::Zone {
                            transition: events::ZoneTiming::Enter,
                            subject: events::SubjectRelation::Source, predicate,
                            token: None, mana_value_at_most: None, equipped: None,
                        } if *predicate == ObjectPredicate {
                            zones: vec![Zone::Battlefield], ..Default::default()
                        })
                        && second.timing == (events::Timing::Attack { subject: events::AttackSubject::Source })));
            let flat = (creator || self_entry_or_attack && !ability.has_mode_shape()
                && ability.costs.is_none() && instructions == std::slice::from_ref(operation)
                && matches!(targets, [TargetRequirement::Object { predicate }] if *predicate ==
                    (ObjectPredicate { zones: vec![Zone::Battlefield], types_any: vec![CardType::Creature],
                        controller: ControllerRelation::ContextController, exclude_source: true,
                        ..Default::default()
                    })))
                && *target == 0 && targets.len() == 1 && target_groups.is_empty();
            let grouped = *target == 1 && source && targets.is_empty() && !ability.has_mode_shape()
                && matches!(instructions, [first, role] if role == operation
                    && crate::game::artifacts::action_targets::TargetGroup::wicked_role_leading_effect(target_groups)
                        .as_ref() == Some(first));
            let optional = *target == 0 && ability.has_optional_wicked_role_host()
                && ability.instructions.get(1) == Some(operation);
            catalog.schema_version() >= 6 && (flat || grouped || optional)
                && catalog.token(token).is_some_and(|def| def.subtypes == ["aura", "role"]
                    && def.aura_enchant.is_some() && (!(grouped || optional) || def.name == "Wicked")
                    && (!self_entry_or_attack || def.name == "Virtuous"))
        }
        Operation::CreateRoleOnSource { token } => {
            single_occurrence_result()
                && matches!(&ability.kind, AbilityKind::Triggered {
                    event: TriggerEvent::SelfEnteredBattlefield,
                })
                && ability.costs.is_none()
                && catalog.face_for_ability(&ability.id)
                    .is_some_and(|face| face.card_types.contains(&CardType::Creature))
                && catalog.token(token).is_some_and(|def| {
                    def.name == "Cursed" && def.subtypes == ["aura", "role"]
                        && def.aura_enchant.is_some()
                })
        }
        Operation::CreateTokenThenAttachSource { .. } => {
            targets.is_empty()
                && catalog
                    .face_for_ability(&ability.id)
                    .is_some_and(|card| card.subtypes.iter().any(|subtype| subtype == "equipment"))
                && matches!(
                    ability.kind,
                    AbilityKind::Triggered {
                        event: TriggerEvent::SelfEnteredBattlefield
                    }
                )
        }
        Operation::Sequence { .. } if super::zone_results::is_creature_exile_body(operation) => {
            stack_activation(&ability.kind)
                && matches!(targets, [TargetRequirement::Object { predicate }]
                if predicate.zones == [Zone::Graveyard])
        }
        Operation::GrantTemporaryBounceActivation { ability: child } => {
            source && catalog.schema_version() == 6
                && crate::game::artifacts::temporary_activation::bound_bounce(ability) == Some(child.as_ref())
                && target_groups.is_empty()
                && instructions == std::slice::from_ref(operation)
        }
        Operation::GrantTemporaryLandMana { .. } => {
            source && catalog.schema_version() >= 6
                && matches!(ability.kind, AbilityKind::Spell)
                && targets.is_empty() && target_groups.is_empty() && !ability.has_mode_shape()
                && instructions == std::slice::from_ref(operation)
        }
        Operation::ModifyAnnouncedCreatures { .. } => {
            use crate::game::artifacts::action_targets::TargetCount;
            operation.validate()?;
            let hand_channel = matches!(&ability.kind, AbilityKind::Activated { activation }
                if activation.access == crate::game::artifacts::ActivationAccess::HandOwner
                    && activation.result == ActivationResult::Stack && activation.cost.discard_source);
            (source || hand_channel) && catalog.schema_version() >= 6 && targets.is_empty()
                && !ability.has_mode_shape() && instructions == std::slice::from_ref(operation)
                && matches!(target_groups, [group]
                    if group.id.0 == 0 && group.division.is_none() && group.division_spec.is_none()
                        && (group.requirement == TargetRequirement::Creature
                            || matches!(&group.requirement, TargetRequirement::Object { predicate }
                                if battlefield_creature(predicate)))
                        && ability.costs.as_ref().is_some_and(|cost| match group.count {
                            TargetCount::AnnouncedX { minimum: 0, coefficient: 1, up_to: false } =>
                                cost.x_units > 0,
                            TargetCount::AnyNumber { minimum: 0 } => source && cost.per_target_mana.is_some(),
                            _ => false,
                        }))
        }
        Operation::DoubleCountersOnTargets {
            targets: slots, kind: Some(crate::game::artifacts::CounterKind::PlusOnePlusOne),
            announced_target_count: true,
        } if ability.costs.as_ref().is_some_and(|cost| cost.per_target_mana.is_some()) => {
            use crate::game::artifacts::action_targets::TargetCount;
            source && catalog.schema_version() >= 6 && slots.is_empty() && targets.is_empty()
                && !ability.has_mode_shape() && instructions == std::slice::from_ref(operation)
                && matches!(target_groups, [group] if group.id.0 == 0
                    && group.count == (TargetCount::AnyNumber { minimum: 0 })
                    && group.division.is_none() && group.division_spec.is_none()
                    && (group.requirement == TargetRequirement::Creature
                        || matches!(&group.requirement, TargetRequirement::Object { predicate }
                            if battlefield_creature(predicate))))
        }
        Operation::MoveAnnouncedTargets { movement } => {
            use crate::game::artifacts::instruction::AnnouncedTargetMove;
            use crate::game::artifacts::action_targets::TargetCount;
            let [group] = target_groups else {
                return Err(invalid_artifact("announced move requires one target group"));
            };
            let exact_x = group.count == (TargetCount::AnnouncedX {
                minimum: 0, coefficient: 1, up_to: false,
            });
            let printed_x = ability.costs.as_ref().is_some_and(|cost| cost.x_units > 0);
            let discard_x = ability.costs.as_ref().is_some_and(|cost| cost.has_announced_x_discard());
            let selected = group.count == (TargetCount::AnyNumber { minimum: 0 })
                && ability.costs.as_ref().is_some_and(|cost| cost.per_target_mana.is_some());
            let sacrificed = group.is_any_number_of_controlled_creatures()
                && ability.costs.as_ref().is_some_and(|cost| cost.has_fixed_controlled_creature_sacrifice());
            let twice_x_mode = matches!(movement, AnnouncedTargetMove::GraveyardToExile)
                && group.is_up_to_twice_x_any_graveyard()
                && ability.instructions.is_empty() && ability.targets.is_empty() && ability.target_groups.is_empty()
                && ability.effective_mode_bounds() == Some((1, 1)) && !ability.allow_repeat_modes
                && ability.costs.as_ref().is_some_and(|cost|
                    cost.x_units == 1 && cost.entwine.is_none() && cost.cast_mode_limit.is_none())
                && ability.modes.iter().any(|mode| mode.instructions == std::slice::from_ref(operation)
                    && mode.targets.is_empty() && mode.target_groups == target_groups);
            let unpriced = ability.costs.is_none()
                && group.accepts_unpriced_public_move(*movement);
            let compatible = unpriced || match movement {
                AnnouncedTargetMove::BattlefieldToOwnerHand =>
                    group.requirement.is_battlefield_object()
                        && ((exact_x && (printed_x || discard_x)) || selected || sacrificed),
                AnnouncedTargetMove::BattlefieldToExile =>
                    group.requirement.is_battlefield_object()
                        && exact_x && (discard_x || printed_x),
                AnnouncedTargetMove::GraveyardToExile =>
                    exact_x && printed_x && group.same_owner
                        && (matches!(group.requirement, TargetRequirement::AnyGraveyard { .. })
                            || group.is_exact_x_single_graveyard()),
                AnnouncedTargetMove::OwnGraveyardToBattlefield =>
                    exact_x && printed_x
                        && matches!(&group.requirement, TargetRequirement::OwnGraveyard { predicate, .. }
                            if predicate.types_any == [CardType::Creature] || predicate.types_all == [CardType::Creature]),
            };
            let activated = {
                use crate::game::artifacts::{ManaColor,ManaCost, cost::{CostSpec,ObjectCost},
                    selected_cost::{PayerAccess,SelectedOperation,SourceRelation}};
                let mut colored = [0;6]; colored[ManaColor::Blue.index()] = 1;
                let price = ManaCost { generic:0,colored };
                let tap_and_mana = matches!(&ability.kind, AbilityKind::Activated { activation }
                    if stack_activation(&ability.kind) && activation.timing == ActivationTiming::Priority
                        && activation.access == crate::game::artifacts::ActivationAccess::BattlefieldController
                        && activation.cost.tap_source && activation.cost.mana == price
                        && activation.requirements.is_empty() && activation.spend_restriction.is_none()
                        && !activation.cost.sacrifice_source && !activation.cost.exile_source
                        && !activation.cost.discard_source && !activation.cost.untap_source
                        && activation.cost.life_payment == 0 && activation.cost.energy_payment == 0
                        && activation.cost.loyalty_delta.is_none() && activation.cost.selected_cost.is_none()
                        && activation.cost.station.is_none() && activation.cost.crew_power.is_none());
                let fixed_discard = ability.costs.as_ref().is_some_and(|cost|
                    *cost == (CostSpec { x_units:1,objects:cost.objects.clone(),..Default::default() })
                    && matches!(cost.objects.as_slice(),[ObjectCost::Selected {term}]
                        if term.operation == SelectedOperation::Discard && term.access == PayerAccess::OwnHand
                            && term.source_relation == SourceRelation::Eligible && term.count == 2
                            && term.predicate.as_ref().is_none_or(|predicate| *predicate == ObjectPredicate {
                                zones:vec![Zone::Hand],..Default::default()
                            })));
                tap_and_mana && fixed_discard && exact_x
                    && *movement == AnnouncedTargetMove::BattlefieldToOwnerHand
                    && (matches!(group.requirement,TargetRequirement::Creature)
                        || matches!(&group.requirement,TargetRequirement::Object {predicate}
                            if *predicate == ObjectPredicate {zones:vec![Zone::Battlefield],types_any:vec![CardType::Creature],..Default::default()}
                                || *predicate == ObjectPredicate {zones:vec![Zone::Battlefield],types_all:vec![CardType::Creature],..Default::default()}))
                    && *group == crate::game::artifacts::TargetGroup::new(
                        crate::game::artifacts::action_targets::TargetGroupId(0),group.requirement.clone(),group.count)
            };
            catalog.schema_version() >= 6 && targets.is_empty() && (source || activated)
                && instructions == std::slice::from_ref(operation)
                && group.id.0 == 0 && group.division.is_none() && group.division_spec.is_none()
                && ((!ability.has_mode_shape() && (compatible || activated)) || twice_x_mode)
        }
        Operation::ReturnAnnouncedGraveyardTargetsToHand => {
            use crate::game::artifacts::action_targets::{TargetCount, TargetGroupId};
            use crate::game::artifacts::recipient::{CompanionGain, LifeBatch};
            if instructions == [Operation::ReturnAnnouncedGraveyardTargetsToHand, Operation::VentureIntoDungeon] {
                return if catalog.schema_version() == 6 && source && targets.is_empty()
                    && !ability.has_mode_shape()
                    && crate::game::artifacts::TargetGroup::optional_owned_graveyard_creature(target_groups)
                {
                    Ok(())
                } else {
                    Err(invalid_artifact("optional return and Venture need their exact own creature target group"))
                };
            }
            source && catalog.schema_version() >= 6 && targets.is_empty() && ability.modes.is_empty()
                && (crate::game::artifacts::TargetGroup::own_graveyard_per_color(target_groups)
                    && matches!(instructions,
                        [Operation::ReturnAnnouncedGraveyardTargetsToHand]
                        | [Operation::ReturnAnnouncedGraveyardTargetsToHand, Operation::MoveSourceToOwnerZone {
                            destination: Zone::Exile, position: None,
                        }])
                    || matches!(target_groups, [group] if group.id == TargetGroupId(0)
                    && matches!(group.requirement, TargetRequirement::OwnGraveyard { .. })
                    && matches!(group.count, TargetCount::AnnouncedX { minimum: 0, coefficient: 1, up_to }
                        if ability.costs.as_ref().is_some_and(|cost| matches!(cost.x_units, 1 | 2)
                            || (!up_to && cost.has_announced_x_discard())))
                    && group.division.is_none() && group.division_spec.is_none()))
                && matches!(instructions,
                    [Operation::ReturnAnnouncedGraveyardTargetsToHand]
                    | [Operation::ReturnAnnouncedGraveyardTargetsToHand, Operation::MoveSourceToOwnerZone {
                        destination: Zone::Exile, position: None,
                    }]
                    | [Operation::ReturnAnnouncedGraveyardTargetsToHand, Operation::LifeBatch {
                        batch: LifeBatch { losers: RecipientRef::Controller, gain: CompanionGain::None,
                            amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX) }
                    }])
        }
        Operation::SuppressSourceSelfPrevention { ability: rule } => {
            operation.validate()?;
            catalog.schema_version() == 6 && !ability.has_mode_shape()
                && targets.is_empty() && target_groups.is_empty() && instructions == std::slice::from_ref(operation)
                && matches!(&ability.kind, AbilityKind::Activated { activation }
                    if activation.access == crate::game::artifacts::ActivationAccess::BattlefieldAnyPlayer
                        && activation.timing == ActivationTiming::Priority)
                && catalog.card_for_ability(rule).zip(catalog.card_for_ability(&ability.id))
                    .is_some_and(|(rule_owner, activation_owner)| rule_owner.id == activation_owner.id)
        }
        Operation::ModifyCreatureSelectionWhileSourceTapped { .. } => {
            operation.validate()?;
            catalog.schema_version() >= 6 && stack_activation(&ability.kind) && !ability.has_mode_shape()
                && matches!(&ability.kind, AbilityKind::Activated { activation }
                    if activation.access == crate::game::artifacts::ActivationAccess::BattlefieldController
                        && activation.cost.tap_source && !activation.cost.untap_source
                        && !activation.cost.sacrifice_source && !activation.cost.exile_source
                        && !activation.cost.discard_source && activation.requirements.source_payment.is_none())
                && targets.is_empty() && target_groups.is_empty() && instructions == std::slice::from_ref(operation)
        }
        Operation::ModifyCreatureWhileSourceTapped { .. } => {
            use crate::game::artifacts::activation::ActivationAccess;
            operation.validate()?;
            catalog.schema_version() >= 6 && stack_activation(&ability.kind)
                && matches!(&ability.kind, AbilityKind::Activated { activation }
                    if activation.access == ActivationAccess::BattlefieldController
                        && activation.cost.tap_source && !activation.cost.untap_source
                        && !activation.cost.sacrifice_source && !activation.cost.exile_source
                        && !activation.cost.discard_source && activation.requirements.source_payment.is_none())
                && !ability.has_mode_shape() && targets.len() == 1 && target_groups.is_empty()
                && instructions == std::slice::from_ref(operation)
        }
        Operation::UntapAndModifyAnnouncedCreatures { power, toughness } => {
            use crate::game::artifacts::action_targets::{TargetCount, TargetGroupId};
            catalog.schema_version() >= 6 && source && instructions.len() == 1
                && targets.is_empty() && (*power, *toughness) == (2, 2)
                && matches!(target_groups, [group] if group.id == TargetGroupId(0)
                    && matches!(group.count, TargetCount::UpTo(2) | TargetCount::Range { minimum: 0 | 1, maximum: 2 })
                    && group.division.is_none() && group.division_spec.is_none()
                    && !group.distinct_controllers && !group.same_owner
                    && (group.requirement == TargetRequirement::Creature
                        || matches!(&group.requirement, TargetRequirement::Object { predicate }
                            if *predicate == ObjectPredicate {
                                zones: vec![Zone::Battlefield], types_any: vec![CardType::Creature],
                                ..Default::default()
                            })))
        }
        Operation::ChooseCardsApnap { selection } if matches!(selection.action,
            crate::game::artifacts::ApnapAction::KeepCreaturesByPower { .. }) =>
        {
            selection.validate()?;
            catalog.schema_version() >= 6 && source && targets.is_empty()
                && target_groups.is_empty() && instructions.len() == 1 && !ability.has_mode_shape()
        }
        Operation::BecomeBlocked { target } => {
            use crate::game::artifacts::{ActivationAccess, activation_requirements::ActivationRequirements,
                quantity::PublicCondition};
            let legal_source = match &ability.kind {
                AbilityKind::Spell => true,
                AbilityKind::Activated { activation } =>
                    activation.access == ActivationAccess::BattlefieldController
                        && activation.timing == ActivationTiming::Priority
                        && activation.result == ActivationResult::Stack
                        && activation.cost.tap_source && !activation.cost.untap_source
                        && !activation.cost.costs_mana() && !activation.cost.has_non_mana_payment()
                        && !activation.cost.sacrifice_source && !activation.cost.exile_source
                        && !activation.cost.discard_source && activation.spend_restriction.is_none()
                        && activation.requirements == (ActivationRequirements {
                            condition: Some(PublicCondition::CurrentCombatAfterBlockers), ..Default::default()
                        }) && ability.costs.is_none() && !ability.has_mode_shape()
                        && instructions == [Operation::BecomeBlocked { target: 0 }],
                _ => false,
            };
            catalog.schema_version() >= 6 && legal_source && *target == 0 && targets.len() == 1
                && target_groups.is_empty() && matches!(instructions.first(), Some(Operation::BecomeBlocked { .. }))
        }
        Operation::SetAnnouncedTargetsTapped { tapped } => {
            use crate::game::artifacts::action_targets::{TargetCount, TargetGroupId};
            use crate::game::artifacts::library::LibraryInstruction;
            use crate::game::artifacts::recipient::{CompanionGain, LifeBatch};
            let [group] = target_groups else {
                return Err(invalid_artifact("announced tap requires one target group"));
            };
            let single = matches!(instructions, [Operation::SetAnnouncedTargetsTapped { .. }]);
            let spell_body = *tapped && source && (single || matches!(instructions, [
                Operation::SetAnnouncedTargetsTapped { tapped: true },
                Operation::Library { instruction: LibraryInstruction::Scry { count: 1 } }
                | Operation::LifeBatch { batch: LifeBatch {
                    losers: RecipientRef::Controller, gain: CompanionGain::None,
                    amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
                } }
            ]));
            catalog.schema_version() >= 6
                && targets.is_empty()
                && group.id == TargetGroupId(0)
                && group.requirement.is_battlefield_object()
                && group.division.is_none()
                && group.division_spec.is_none()
                && match group.count {
                    TargetCount::AnnouncedX { minimum: 0, coefficient: 1, up_to: false } => {
                        !group.distinct_controllers
                            && (spell_body || (single && stack_activation(&ability.kind)))
                            && ability.costs.as_ref().is_some_and(|cost| cost.x_units > 0 || (cost.loyalty_x && !*tapped))
                    }
                    TargetCount::UpTo(2) | TargetCount::Range { minimum: 0 | 1, maximum: 2 } => {
                        use crate::game::artifacts::instruction::MultiTargetCounterAmount;
                        let self_cast = matches!(ability.kind, AbilityKind::Triggered {
                            event: TriggerEvent::SelfSpellCast,
                        }) && group.count == TargetCount::up_to(2)
                            && instructions.len() == 2;
                        (source || self_cast) && *tapped && matches!(instructions, [
                            Operation::SetAnnouncedTargetsTapped { tapped: true },
                            Operation::AddCountersToTargets {
                                targets: slots,
                                kind: CounterKind::Stun,
                                count: MultiTargetCounterAmount::Fixed(1 | 2),
                                up_to: Some(2),
                                announced_target_count: false,
                                support_source_context: None,
                            }, ..
                        ] if slots.as_slice() == [0, 1])
                    }
                    TargetCount::UpTo(3) | TargetCount::Range { minimum: 0, maximum: 3 } => {
                        use crate::game::artifacts::{ControllerRelation, TargetRequirement};
                        use crate::game::artifacts::instruction::MultiTargetCounterAmount;
                        use crate::game::events::{SourceRoster, SubjectRelation, Timing, ZoneTiming};
                        let self_entry = match &ability.kind {
                            AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield } => true,
                            AbilityKind::Triggered { event } => matches!(event.subscriptions(), [sub]
                                if sub.source == SourceRoster::Battlefield && matches!(sub.timing,
                                    Timing::Zone { transition: ZoneTiming::Enter, subject: SubjectRelation::Source, .. })),
                            _ => false,
                        };
                        self_entry && *tapped && matches!(&group.requirement, TargetRequirement::Object { predicate }
                            if battlefield_creature(predicate) && predicate.controller == ControllerRelation::Opponent)
                            && matches!(instructions, [
                                Operation::SetAnnouncedTargetsTapped { tapped: true },
                                Operation::AddCountersToTargets {
                                    targets, kind: CounterKind::Stun, count: MultiTargetCounterAmount::Fixed(1),
                                    up_to: Some(3), announced_target_count: false, support_source_context: None,
                                },
                            ] if targets.as_slice() == [0, 1, 2])
                    }
                    TargetCount::AnyNumber { minimum: 0 } => {
                        single && *tapped && group.distinct_controllers
                            && matches!(ability.kind, AbilityKind::Triggered { .. })
                    }
                    _ => false,
                }
        }
        Operation::DrawByPublicCount { quantity } => {
            use crate::game::artifacts::instruction::PublicDrawCount;
            let shape = if quantity.uses_player_target() { targets == [TargetRequirement::Player] }
                else { targets.is_empty() };
            catalog.schema_version() == 6 && shape && target_groups.is_empty()
                && !ability.has_mode_shape() && instructions == std::slice::from_ref(operation)
                && match quantity {
                    PublicDrawCount::TargetGraveyardCreaturesThenControllerLifeLoss =>
                        super::predicates::is_self_death(&ability.kind),
                    PublicDrawCount::DepartingCreatureToken =>
                        matches!(&ability.kind, AbilityKind::Triggered {
                            event: TriggerEvent::Subscription(sub),
                        } if sub.source == events::SourceRoster::Battlefield
                            && sub.cardinality == events::Cardinality::EachMember
                            && sub.limit.is_none() && sub.intervening.is_none()
                            && matches!(&sub.timing, events::Timing::Zone {
                                transition: events::ZoneTiming::Leave, subject: events::SubjectRelation::Any,
                                predicate, token: Some(true), mana_value_at_most: None, equipped: None,
                            } if *predicate == (ObjectPredicate {
                                zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController,
                                types_any: vec![CardType::Creature], ..ObjectPredicate::default()
                            }))),
                    PublicDrawCount::ControllerToughnessThresholds =>
                        matches!(&ability.kind, AbilityKind::Triggered {
                            event: TriggerEvent::Subscription(sub),
                        } if sub.source == events::SourceRoster::Battlefield && sub.limit.is_none()
                            && sub.cardinality == events::Cardinality::EachMember
                            && matches!(&sub.timing, events::Timing::Step {
                                step: crate::game::scheduler::Step::End,
                                player: events::StepPlayer::Controller(crate::game::artifacts::trigger::PlayerRelation::Controller),
                                only_first_postcombat_main: false,
                            })
                            && matches!(&sub.intervening, Some(events::InterveningCondition::Public {
                                condition: crate::game::artifacts::quantity::PublicCondition::PublicPowerAggregateAtLeast {
                                    characteristic: crate::game::artifacts::quantity::EffectiveStat::Toughness,
                                    reduction: crate::game::artifacts::quantity::PowerAggregateReduction::Sum,
                                    minimum: 10,
                                },
                            }))),
                    PublicDrawCount::OpponentsWithAtMostOneCard =>
                        matches!(&ability.kind, AbilityKind::Triggered {
                            event: TriggerEvent::Subscription(sub),
                        } if sub.source == events::SourceRoster::Battlefield
                            && sub.limit.is_none() && sub.intervening.is_none()
                            && matches!(&sub.timing, events::Timing::Step {
                                step: crate::game::scheduler::Step::Draw,
                                player: events::StepPlayer::Controller(
                                    crate::game::artifacts::trigger::PlayerRelation::Controller),
                                only_first_postcombat_main: false,
                            })),
                    _ => source,
                }
        }
        Operation::OfferSeatDraw { offer } => {
            use crate::game::artifacts::instruction::{DrawOfferResult, DrawOfferSeats};
            use crate::game::artifacts::activation::{ActivationAccess, ActivationResult};
            use crate::game::events::{SourceRoster, StepPlayer, Timing, ZoneTiming};
            use crate::game::scheduler::Step;
            let single = instructions == std::slice::from_ref(operation);
            let controller_upkeep = matches!(&ability.kind, AbilityKind::Triggered {
                event: TriggerEvent::Subscription(subscription),
            } if subscription.source == SourceRoster::Battlefield && matches!(&subscription.timing,
                Timing::Step { step:Step::Upkeep, player:StepPlayer::Controller(
                    crate::game::artifacts::trigger::PlayerRelation::Controller), .. }));
            catalog.schema_version() == 6 && target_groups.is_empty() && !ability.has_mode_shape()
                && match (offer.seats, &offer.result) {
                    (DrawOfferSeats::CasterOpponents, DrawOfferResult::Draw) =>
                        single && targets.is_empty() && matches!(&ability.kind, AbilityKind::Triggered { event }
                            if event.subscriptions().iter().any(|sub|
                                matches!(&sub.timing, Timing::SpellCast { predicate, .. }
                                    if predicate.types_none == [CardType::Creature]
                                        && predicate.controller == ControllerRelation::Any))
                            || matches!(event, TriggerEvent::SpellCast { predicate }
                                if predicate.types_none == [CardType::Creature]
                                    && predicate.controller == ControllerRelation::Any)),
                    (DrawOfferSeats::TargetOpponent, DrawOfferResult::Draw) =>
                        targets == [TargetRequirement::OpponentPlayer]
                            && matches!(instructions, [Operation::Draw { amount:1 }, effect] if effect == operation)
                            && matches!(&ability.kind, AbilityKind::Triggered { event }
                                if matches!(event, TriggerEvent::SelfEnteredBattlefield)
                                    || event.subscriptions().iter().any(|sub|
                                        matches!(&sub.timing, Timing::Zone { transition:ZoneTiming::Enter,
                                            subject:events::SubjectRelation::Source, .. }))),
                    (DrawOfferSeats::All, DrawOfferResult::DrawThenGainLife) =>
                        single && targets.is_empty() && matches!(&ability.kind, AbilityKind::Activated { activation }
                            if activation.access == ActivationAccess::BattlefieldController
                                && activation.result == ActivationResult::Stack && activation.cost.tap_source
                                && !activation.cost.sacrifice_source),
                    (DrawOfferSeats::ControllerOpponents, DrawOfferResult::MatchedTokens { token, paid_x }) =>
                        targets.is_empty() && catalog.token(token).is_some()
                            && if *paid_x {
                                source && ability.costs.as_ref().is_some_and(|cost| cost.x_units == 1)
                                    && matches!(instructions, [Operation::CreateTokenAmount {
                                        amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
                                        recipient:None, tapped:false, attacking:false, cleanup:None, ..
                                    }, effect] if effect == operation)
                            } else { controller_upkeep && single },
                    (DrawOfferSeats::ControllerOpponents, DrawOfferResult::MatchedDrawAndTokens { token }) =>
                        source && targets.is_empty() && catalog.token(token).is_some()
                            && matches!(instructions, [Operation::Draw { amount:1 }, Operation::CreateToken {
                                count:1, recipient:None, tapped:false, attacking:false, cleanup:None, ..
                            }, effect] if effect == operation),
                    _ => false,
                }
        }
        Operation::DrawForAmount { amount, .. } => {
            catalog.schema_version() >= 6
                && source
                && (!ability.has_mode_shape() || exact_commander_x_draw_mill_modes(ability))
                && target_groups.iter().all(|group| {
                    matches!(group.count, crate::game::artifacts::action_targets::TargetCount::Fixed(1..))
                        && group.division.is_none() && group.division_spec.is_none()
                })
                && (matches!(amount, AmountExpr::Captured(BoundAmountRef::AnnouncedX))
                    && ability.costs.as_ref().is_some_and(|cost| cost.x_units > 0)
                    || matches!(amount, AmountExpr::Captured(BoundAmountRef::CastManaColorCount)))
        }
        Operation::DrawFor { amount: 1, recipient: RecipientRef::AttackingPlayer } => {
            use crate::game::events::occurrences::AttachedPlayerAttackReward;
            combat_occurrences::attached_player_attack_reward(
                catalog, ability, targets, target_groups, &ability.instructions,
            ) && events::occurrences::attached_player_attack_reward(ability)
                == Some(AttachedPlayerAttackReward::OptionalDiscardDraw)
                && matches!(ability.instructions.as_slice(), [Operation::OfferOptionalPayment {
                    then_body, ..
                }] if then_body.as_slice() == std::slice::from_ref(operation))
        }
        Operation::DrawFor { recipient: RecipientRef::ContextPlayer, .. }
            if matches!(&ability.kind, AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub),
            } if events::occurrences::attached_player_attacked(sub)) =>
        {
            combat_occurrences::attached_player_attack_reward(
                catalog, ability, targets, target_groups, instructions,
            )
        }
        Operation::DrawFor { recipient, .. } => {
            let v6_resolving = catalog.schema_version() >= 6
                && (is_spell_or_triggered(&ability.kind) || stack_activation(&ability.kind));
            (source && super::zone_results::is_retained_draw_body(targets, instructions))
                || (source && catalog.schema_version() >= 6
                    && super::zone_results::is_shuffle_owner_draw_body(targets, instructions))
                || (v6_resolving
                    && match recipient {
                        RecipientRef::AnnouncedTarget { .. }
                        | RecipientRef::ContextPlayer
                        | RecipientRef::Opponents
                        | RecipientRef::AllPlayers => true,
                        RecipientRef::ContextPlayerOpponents => {
                            matches!(ability.kind, AbilityKind::Triggered { .. })
                        }
                        RecipientRef::TargetController { slot: 0 } => {
                            let creature = matches!(targets, [TargetRequirement::Creature])
                                || matches!(targets, [TargetRequirement::Object { predicate }]
                                    if battlefield_creature(predicate));
                            let after_move = creature && target_groups.is_empty() && match instructions {
                                [
                                    Operation::ReturnToHand { target: 0 },
                                    Operation::DrawFor { amount: 1, recipient: RecipientRef::TargetController { slot: 0 } },
                                ] => source,
                                [
                                    Operation::Destroy { target: 0 } | Operation::Exile { target: 0 },
                                    Operation::DrawFor { amount: 2, recipient: RecipientRef::TargetController { slot: 0 } },
                                ] => stack_activation(&ability.kind),
                                [
                                    Operation::DestructionBatch { batch },
                                    Operation::DrawFor { amount: 2, recipient: RecipientRef::TargetController { slot: 0 } },
                                ] => matches!(&ability.kind, AbilityKind::Activated { activation }
                                    if activation.result == ActivationResult::Stack
                                        && activation.access == crate::game::artifacts::ActivationAccess::BattlefieldController
                                        && activation.timing == ActivationTiming::Sorcery
                                        && activation.cost.loyalty_delta.is_some())
                                    && !ability.has_mode_shape()
                                    && batch.recipients == (RecipientRef::AnnouncedTarget { slot: 0 })
                                    && batch.regeneration == crate::game::artifacts::recipient::RegenerationPolicy::Allowed,
                                _ => false,
                            };
                                                        after_move
                                || (matches!(operation, Operation::DrawFor { amount: 1, .. })
                                    && exact_counter_draw())
                                || (matches!(targets, [TargetRequirement::StackSpell { exclude_self: true, .. }])
                                && (stack_activation(&ability.kind)
                                    && matches!(instructions, [Operation::CounterStackFollowup {
                                        target: 0, follow_if_uncounterable: true, body, ..
                                    }] if body.as_slice() == std::slice::from_ref(operation))
                                || source && target_groups.is_empty() && !ability.has_mode_shape()
                                    && matches!(instructions, [Operation::CounterStackFollowup {
                                        target: 0, follow_if_uncounterable: true, guard: None, body, ..
                                    }, Operation::Draw { amount: 1 }]
                                        if body.as_slice() == std::slice::from_ref(operation))))
                        }
                        RecipientRef::AnnouncedPlayerSet { group } => {
                            targets.is_empty()
                                && target_groups.iter().any(|g| {
                                    g.id.0 == *group
                                        && matches!(
                                            g.requirement,
                                            TargetRequirement::Player
                                                | TargetRequirement::OpponentPlayer
                                        )
                                })
                        }
                        RecipientRef::BattlefieldControllers { predicate } => {
                            predicate.zones == [Zone::Battlefield] && predicate.validate().is_ok()
                        }
                        _ => false,
                    })
        }
        Operation::PutGraveyardTargetsInLibrary {
            position,
            scope: crate::game::artifacts::instruction::GraveyardTargetScope::AnnouncedPlayer,
        } => {
            use crate::game::artifacts::action_targets::TargetGroup;
            catalog.schema_version() >= 6
                && source
                && !ability.has_mode_shape()
                && targets.is_empty()
                && *position == crate::game::state::LibraryPosition::Shuffle
                && TargetGroup::is_player_with_graveyard_cards(target_groups)
                && (instructions == std::slice::from_ref(operation)
                    || matches!(instructions, [shuffle, Operation::Draw { amount: 1 }] if shuffle == operation))
        }
        Operation::ReturnToHand { .. }
            if targets.contains(&TargetRequirement::owned_exiled_flashback_card()) =>
        {
            catalog.schema_version() >= 6
                && source
                && targets == [TargetRequirement::owned_exiled_flashback_card()]
                && target_groups.is_empty()
                && !ability.has_mode_shape()
                && instructions == [Operation::ReturnToHand { target: 0 }]
        }
        Operation::PutExiledCardInOwnerGraveyard { target: 0 } => {
            catalog.schema_version() >= 6 && source && !ability.has_mode_shape()
                && target_groups.is_empty() && targets == [TargetRequirement::face_up_exiled_card()]
                && instructions == std::slice::from_ref(operation)
        }
        Operation::PutExiledCardInOwnerGraveyard { .. } => false,
        Operation::ShuffleTargetIntoOwnerLibrary { .. } => {
            let reveal_pair = source
                && matches!(
                    instructions,
                    [
                        Operation::ShuffleTargetIntoOwnerLibrary { target: 0 },
                        Operation::RevealLibraryTopFor {
                            recipient: RecipientRef::TargetOwner { slot: 0 }
                        }
                    ]
                )
                && matches!(targets, [TargetRequirement::Object { predicate }] if predicate.zones == [Zone::Battlefield]);
            let paid_activation = matches!(&ability.kind, AbilityKind::Activated { activation }
                if activation.result == ActivationResult::Stack
                    && activation.access == crate::game::artifacts::activation::ActivationAccess::BattlefieldController
                    && (activation.cost.sacrifice_source ^ activation.cost.exile_source));
            let v6_standalone = catalog.schema_version() >= 6
                && (is_spell_or_triggered(&ability.kind) || paid_activation)
                && matches!(
                    instructions,
                    [Operation::ShuffleTargetIntoOwnerLibrary { target: 0 }]
                )
                && matches!(
                    targets,
                    [target]
                        if matches!(
                            target,
                            TargetRequirement::Creature
                                | TargetRequirement::CreatureOrPlaneswalker
                                | TargetRequirement::Planeswalker
                                | TargetRequirement::Battle
                        ) || matches!(
                            target,
                            TargetRequirement::Object { predicate } if battlefield_only(predicate)
                        ) || matches!(
                            target,
                            TargetRequirement::ObjectAlternatives { predicates }
                                if !predicates.is_empty() && predicates.iter().all(battlefield_only)
                        )
                );
            let v6_exile_entry = catalog.schema_version() >= 6
                && matches!(ability.kind, AbilityKind::Triggered {
                    event: TriggerEvent::SelfEnteredBattlefield,
                })
                && target_groups.is_empty()
                && !ability.has_mode_shape()
                && targets == [TargetRequirement::face_up_exiled_card()]
                && instructions == [Operation::ShuffleTargetIntoOwnerLibrary { target: 0 }];
            reveal_pair || v6_standalone || v6_exile_entry
                || (source && catalog.schema_version() >= 6
                    && super::zone_results::is_shuffle_owner_draw_body(targets, instructions))
        }
        Operation::RevealLibraryTopFor { .. } => {
            source
                && matches!(
                    instructions,
                    [
                        Operation::ShuffleTargetIntoOwnerLibrary { target: 0 },
                        Operation::RevealLibraryTopFor {
                            recipient: RecipientRef::TargetOwner { slot: 0 }
                        }
                    ]
                )
                && matches!(targets, [TargetRequirement::Object { predicate }] if predicate.zones == [Zone::Battlefield])
        }
        Operation::AdditionalLandPlays { count: 2 } if ability.has_mode_shape() =>
            catalog.schema_version() >= 6 && source && targets.is_empty() && target_groups.is_empty()
                && instructions == std::slice::from_ref(operation) && ability.instructions.is_empty()
                && ability.targets.is_empty() && ability.target_groups.is_empty() && !ability.allow_repeat_modes
                && ability.effective_mode_bounds()==Some((1,1)) && ability.modes.len() == 2
                && ability.modes.iter().all(|mode| mode.targets.is_empty()
                    && mode.target_groups.is_empty() && mode.instructions.len() == 1)
                && ability.modes.iter().filter(|mode| mode.instructions == [operation.clone()]).count() == 1
                && ability.costs.as_ref().and_then(|cost| cost.entwine.as_ref()).is_some_and(|price|
                    price.mode_ids.iter().copied().eq(ability.modes.iter().map(|mode| mode.id))),
        Operation::AdditionalLandPlays { .. }
        | Operation::ExtraTurnIfOpponentCastColor { .. } =>
            catalog.schema_version() >= 6 && source && targets.is_empty() && target_groups.is_empty()
                && instructions == std::slice::from_ref(operation) && !ability.has_mode_shape(),
        Operation::ExtraTurn {
            recipient: RecipientRef::Controller,
        } => {
            use crate::game::artifacts::target_plan::OrderedDrawTargetPlan;
            let exact_sequence = source && !ability.has_mode_shape() && target_groups.is_empty()
                && OrderedDrawTargetPlan::for_body(instructions) == Some(OrderedDrawTargetPlan::Destruction)
                && OrderedDrawTargetPlan::Destruction.matches_targets(targets);
            catalog.schema_version() >= 6 && is_resolving_kind(&ability.kind)
                && (targets.is_empty() || exact_sequence)
        }
        Operation::ExtraTurn {
            recipient: RecipientRef::AnnouncedTarget { slot: 0 },
        } => {
            source
                && if catalog.schema_version() >= 6 {
                    matches!(
                        targets,
                        [TargetRequirement::Player | TargetRequirement::OpponentPlayer]
                    )
                } else {
                    targets == [TargetRequirement::Player] && instructions.len() == 1
                }
        }
        Operation::ExtraTurn { recipient:RecipientRef::AnnouncedPlayerSet { group:0 } } =>
            catalog.schema_version() >= 6 && source && targets.is_empty() && !ability.has_mode_shape()
            && crate::game::artifacts::action_targets::TargetGroup::ordered_extra_turn_and_return_body(
                target_groups, instructions,
            ),
        Operation::ExtraTurn { .. } => false,
        Operation::ExtraTurnWithEndStepLoss { ability_id } => {
            catalog.schema_version() >= 6 && source && !ability.has_mode_shape()
                && targets.is_empty() && target_groups.is_empty() && instructions == std::slice::from_ref(operation)
                && catalog.face_for_ability(&ability.id).is_some_and(|face| face.abilities.iter().any(|companion|
                    companion.id == *ability_id && matches!(companion.kind,
                        AbilityKind::Triggered { event: TriggerEvent::DelayedBoundary })
                    && companion.instructions == [Operation::LoseControllerAtGrantedEndStep]
                    && companion.targets.is_empty() && companion.target_groups.is_empty() && !companion.has_mode_shape()))
        }
        Operation::LoseControllerAtGrantedEndStep => {
            single_occurrence_result()
                && matches!(ability.kind, AbilityKind::Triggered { event: TriggerEvent::DelayedBoundary })
                && catalog.face_for_ability(&ability.id).is_some_and(|face| face.abilities.iter().any(|parent|
                    matches!(parent.instructions.as_slice(), [Operation::ExtraTurnWithEndStepLoss { ability_id }]
                        if ability_id == &ability.id) && matches!(parent.kind, AbilityKind::Spell)))
        }
        Operation::SkipNextTurn {
            recipient: RecipientRef::Controller,
        } => {
            source
                && targets.is_empty()
                && matches!(
                    instructions,
                    [
                        Operation::Draw { amount: 4 },
                        Operation::SkipNextTurn {
                            recipient: RecipientRef::Controller
                        }
                    ]
                )
        }
        Operation::SkipNextTurn { .. } => false,
        Operation::TapAnnouncedPermanentsOfTargetPlayer =>
            catalog.schema_version() >= 6 && super::super::turn_result::is_targeted_untap_skip_and_tap(
                ability, targets, target_groups, instructions,
            ),
        Operation::ScheduleTurnSkip {
            recipient,
            boundary,
            count,
            scope,
        } => {
            if catalog.schema_version() >= 6 && super::super::turn_result::is_targeted_untap_skip_and_tap(
                ability, targets, target_groups, instructions,
            ) {
                return Ok(());
            }
            catalog.schema_version() >= 6
                && is_resolving_kind(&ability.kind)
                && (1..=10).contains(count)
                && (*boundary == crate::game::scheduler::SkippableBoundary::NextTurn
                    || *count == 1)
                && (*scope == crate::game::artifacts::instruction::TurnSkipScope::Next
                    || *boundary == crate::game::scheduler::SkippableBoundary::CombatPhase)
                && match recipient {
                    RecipientRef::Controller => targets.is_empty(),
                    RecipientRef::AnnouncedTarget { slot } => matches!(
                        targets.get(usize::from(*slot)),
                        Some(TargetRequirement::Player | TargetRequirement::OpponentPlayer)
                    ),
                    RecipientRef::ContextPlayer => {
                        targets.is_empty()
                            && matches!(ability.kind, AbilityKind::Triggered { .. })
                    }
                    RecipientRef::Opponents => targets.is_empty(),
                    _ => false,
                }
        }
        Operation::ReanimateSourceWithCounter { .. } => {
            catalog.schema_version() >= 6 && targets.is_empty() && target_groups.is_empty()
                && instructions == std::slice::from_ref(operation)
                && matches!(&ability.kind, AbilityKind::Activated { activation }
                    if activation.access == crate::game::artifacts::activation::ActivationAccess::OwnGraveyard
                        && activation.result == ActivationResult::Stack)
        }
        Operation::ReanimateSourceTapped
        | Operation::ReanimateSourceUntapped
        | Operation::UnearthSource => {
            let ordered_return = catalog.schema_version() >= 6 && matches!(
                (&ability.kind, instructions),
                (AbilityKind::Activated { activation }, [Operation::ReanimateSourceTapped,
                    Operation::ScheduleTurnSkip {
                        recipient: RecipientRef::Controller,
                        boundary: crate::game::scheduler::SkippableBoundary::NextTurn,
                        count: 1,
                        scope: crate::game::artifacts::instruction::TurnSkipScope::Next,
                    } | Operation::LifeBatch {
                        batch: crate::game::artifacts::recipient::LifeBatch {
                            amount: AmountExpr::Fixed(1), losers: RecipientRef::Controller,
                            gain: crate::game::artifacts::recipient::CompanionGain::None,
                        },
                    }]) if activation.access == crate::game::artifacts::activation::ActivationAccess::OwnGraveyard
                        && activation.result == ActivationResult::Stack
            );
            targets.is_empty()
                && (instructions.len() == 1 || ordered_return)
                && (!(matches!(
                    operation,
                    Operation::UnearthSource | Operation::ReanimateSourceUntapped
                )) || catalog.schema_version() >= 6)
                && (matches!(&ability.kind, AbilityKind::Activated { activation }
                if (activation.access == crate::game::artifacts::activation::ActivationAccess::OwnGraveyard
                    || (matches!(
                        operation,
                        Operation::UnearthSource | Operation::ReanimateSourceUntapped
                    ) && activation.access
                        == crate::game::artifacts::activation::ActivationAccess::GraveyardOwner))
                    && activation.result == ActivationResult::Stack)
                    || (catalog.schema_version() >= 6
                        && !matches!(operation, Operation::UnearthSource)
                        && matches!(&ability.kind, AbilityKind::Triggered { .. })))
        }
        Operation::PreventCombatDamageFromTargetPlayersCreatures =>
            catalog.schema_version() == 6 && source && !ability.has_mode_shape()
                && targets == [TargetRequirement::OpponentPlayer] && target_groups.is_empty()
                && instructions == std::slice::from_ref(operation),
        Operation::CreateDamagePreventionShield {
            subject: crate::game::artifacts::instruction::DamagePreventionSubject::EnchantedCreature, ..
        }
        | Operation::CreateDamageRedirection {
            scope: crate::game::artifacts::instruction::DamageRedirectionScope::Subject {
                subject: crate::game::artifacts::instruction::DamagePreventionSubject::EnchantedCreature,
            }, ..
        } => admit_paid_aura_damage_result(catalog, ability, targets, instructions, target_groups, operation),
        Operation::SwitchAnnouncedCreatureStats => {
            use crate::game::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};
            catalog.schema_version() >= 6 && ability.costs.is_none() && !ability.has_mode_shape()
                && targets.is_empty() && instructions == std::slice::from_ref(operation)
                && matches!(target_groups, [group] if
                    (group.requirement == TargetRequirement::Creature
                        || matches!(&group.requirement, TargetRequirement::Object { predicate }
                            if *predicate == ObjectPredicate { zones: vec![Zone::Battlefield],
                                types_any: vec![CardType::Creature], ..Default::default() }))
                    && *group == TargetGroup::new(TargetGroupId(0), group.requirement.clone(),
                        TargetCount::AnyNumber { minimum: 0 }))
                && super::super::land_animation::admits_combat_step(ability)
        }
        Operation::AnimateAnnouncedLand { .. } => {
            super::super::land_animation::admit_announced(catalog, ability, targets, instructions, target_groups, operation)?
        }
        Operation::AnimateSourceLand { base, .. } => {
            super::super::land_animation::admit(catalog, ability, targets, instructions, target_groups, operation, *base)?
        }
        Operation::SetControlledCreatureBaseToX { all_creature_types, .. } => {
            use crate::game::artifacts::activation::ActivationAccess;
            operation.validate()?;
            let source = if *all_creature_types {
                stack_activation(&ability.kind)
                    && matches!(&ability.kind, AbilityKind::Activated { activation }
                        if activation.access == ActivationAccess::BattlefieldController
                            && activation.cost.mana.generic == 0 && activation.cost.mana.colored == [0; 6]
                            && !activation.cost.reserves_source())
            } else {
                matches!(ability.kind, AbilityKind::Spell)
            };
            catalog.schema_version() >= 6 && targets.is_empty() && target_groups.is_empty()
                && source && !ability.has_mode_shape() && instructions == std::slice::from_ref(operation)
                && ability.costs.as_ref().is_some_and(|cost|
                    if *all_creature_types {
                        *cost == (crate::game::artifacts::CostSpec { x_units: 1, ..Default::default() })
                    } else {
                        cost.x_units > 0
                    })
        }
        Operation::ModifyControllerSubtypesThenUntap { .. } => {
            operation.validate()?;
            catalog.schema_version() >= 6 && targets.is_empty() && target_groups.is_empty()
                && instructions == std::slice::from_ref(operation)
                && (matches!(&ability.kind, AbilityKind::Triggered {
                    event: TriggerEvent::SpellCast { predicate },
                } if predicate == &ObjectPredicate {
                    zones: vec![Zone::Stack], controller: ControllerRelation::ContextController,
                    types_none: vec![CardType::Creature], ..ObjectPredicate::default()
                }) || matches!(&ability.kind, AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(subscription),
                } if subscription.source == events::SourceRoster::Battlefield
                    && matches!(&subscription.timing, events::Timing::SpellCast { predicate, .. }
                        if predicate.controller == ControllerRelation::ContextController
                            && predicate.types_none.as_slice() == [CardType::Creature])))
        }
        Operation::ModifyControllerCreaturesThenUntap { .. } => {
            operation.validate()?;
            catalog.schema_version() >= 6 && targets.is_empty() && target_groups.is_empty()
                && instructions == std::slice::from_ref(operation)
                && matches!(ability.kind, AbilityKind::Spell | AbilityKind::Triggered { .. })
        }
        Operation::ReturnSourceToHand
            if instructions.len() == 1
                && (matches!(
                    &ability.kind,
                    AbilityKind::Activated { activation }
                        if matches!(
                            activation.access,
                            crate::game::artifacts::activation::ActivationAccess::OwnGraveyard
                                | crate::game::artifacts::activation::ActivationAccess::GraveyardOwner
                        )
                ) || (catalog.schema_version() >= 6
                    && matches!(&ability.kind, AbilityKind::Triggered { .. }))) =>
        {
            targets.is_empty()
                && instructions.len() == 1
                && catalog.schema_version() >= 6
                && (matches!(&ability.kind, AbilityKind::Activated { activation }
                    if activation.result == ActivationResult::Stack)
                    || matches!(&ability.kind, AbilityKind::Triggered { .. }))
        }
        Operation::GrantZoneObjectKeyword { target, keyword } => {
            use crate::game::artifacts::Keyword;
            catalog.schema_version() >= 6 && *target == 0 && targets.len() == 1
                && target_groups.is_empty()
                && matches!(keyword, Keyword::Flying | Keyword::FirstStrike | Keyword::Trample | Keyword::Vigilance)
                && matches!(&ability.kind, AbilityKind::Activated { activation }
                    if activation.access == crate::game::artifacts::activation::ActivationAccess::BattlefieldController
                        && activation.result == ActivationResult::Stack && activation.cost.sacrifice_source)
                && matches!(instructions, [
                    Operation::AddCounters { target: 0, kind: CounterKind::PlusTwoPlusTwo, count: 1 },
                    Operation::GrantZoneObjectKeyword { target: 0, .. },
                ])
        }
        Operation::ProhibitRegenerationThisTurn { target } => {
            catalog.schema_version() >= 6 && *target == 0 && targets.len() == 1
                && target_groups.is_empty() && instructions == std::slice::from_ref(operation)
                && matches!(&ability.kind, AbilityKind::Activated { activation }
                    if activation.access == crate::game::artifacts::activation::ActivationAccess::BattlefieldController
                        && activation.result == ActivationResult::Stack)
        }
        Operation::Regenerate { target } => {
            if catalog.schema_version() >= 6 {
                is_resolving_kind(&ability.kind)
                    && targets.get(usize::from(*target)).is_some_and(|requirement| {
                        is_permanent_target_requirement(requirement, catalog.schema_version())
                    })
            } else {
                has_selected_sacrifice(ability)
            }
        }
        Operation::RegenerateControlledCreatures => {
            let scoped_mode = ability.has_mode_shape() && !ability.allow_repeat_modes
                && ability.instructions.is_empty() && ability.targets.is_empty() && ability.target_groups.is_empty()
                && ability.modes.iter().any(|mode| mode.instructions == std::slice::from_ref(operation)
                    && mode.targets.is_empty() && mode.target_groups.is_empty());
            catalog.schema_version() == 6 && targets.is_empty() && target_groups.is_empty()
                && instructions == std::slice::from_ref(operation)
                && (matches!(ability.kind, AbilityKind::Spell) && (!ability.has_mode_shape() || scoped_mode)
                    || !ability.has_mode_shape() && matches!(&ability.kind, AbilityKind::Activated { activation }
                        if activation.access == crate::game::artifacts::ActivationAccess::BattlefieldController
                            && activation.result == crate::game::artifacts::ActivationResult::Stack
                            && activation.cost.sacrifice_source))
        }
        Operation::RegenerateSource => {
            targets.is_empty()
                && (catalog.schema_version() >= 6 || instructions == [Operation::RegenerateSource])
                && (matches!(&ability.kind, AbilityKind::Activated { activation }
                    if activation.access == crate::game::artifacts::activation::ActivationAccess::BattlefieldController
                        && activation.timing == ActivationTiming::Priority
                        && activation.result == ActivationResult::Stack
                        && (catalog.schema_version() >= 6 || activation.cost.costs_mana())
                        && !activation.cost.reserves_source()
                        && (catalog.schema_version() >= 6 || activation.requirements.is_empty()))
                    || (catalog.schema_version() >= 6
                        && matches!(ability.kind, AbilityKind::Triggered { .. })))
        }
        Operation::GrantDeclarationRestriction {
            target: 0,
            restriction: crate::game::combat::declaration_rules::DeclarationRestriction::AttackResolvingControllerIfAble,
        } => {
            use crate::game::artifacts::{ActivationAccess, ActivationResult, ControllerRelation};
            catalog.schema_version() == 6 && instructions == std::slice::from_ref(operation)
                && !ability.has_mode_shape() && target_groups.is_empty()
                && matches!(&ability.kind, AbilityKind::Activated { activation }
                    if activation.access == ActivationAccess::BattlefieldController
                        && activation.result == ActivationResult::Stack && activation.cost.tap_source)
                && matches!(targets, [TargetRequirement::Object { predicate }]
                    if battlefield_creature(predicate) && predicate.controller == ControllerRelation::Opponent)
        }
        Operation::GrantDeclarationRestriction {
            restriction: crate::game::combat::declaration_rules::DeclarationRestriction::AttackResolvingControllerIfAble
                | crate::game::combat::declaration_rules::DeclarationRestriction::BoundAttackPlayer { .. }, ..
        } => false,
        Operation::GrantDeclarationRestriction {
            target: 0,
            restriction: crate::game::combat::declaration_rules::DeclarationRestriction::SourceBlockPair { .. },
        } => {
            catalog.schema_version() == 6
                && targets == [TargetRequirement::Creature]
                && (stack_activation(&ability.kind) || matches!(ability.kind, AbilityKind::Triggered { .. }))
        }
        Operation::CounterQualifiedAttackers => single_occurrence_result()
            && crate::game::effects::counter_placement::qualified_counter_attack_predicate(ability).is_some(),
        Operation::CounterControlledCreaturesByPowerAboveBase => catalog.schema_version() >= 6
            && matches!(ability.kind, AbilityKind::Triggered {
                event: crate::game::artifacts::TriggerEvent::SelfAttacked,
            })
            && !ability.has_mode_shape() && ability.costs.is_none() && targets.is_empty()
            && target_groups.is_empty() && instructions == std::slice::from_ref(operation),
        Operation::CounterOtherCreaturesByToughness | Operation::CounterCreaturesThatAttacked
        | Operation::DoubleEnchantedPlusCounters | Operation::CounterEquippedCreatureBySubtype
        | Operation::CounterEnchantedPermanentByEntryX | Operation::CounterSourceByArrivalCount => {
            use crate::game::artifacts::trigger::PlayerRelation;
            use crate::game::events::{Cardinality, StepPlayer, Timing, ZoneTiming};
            use crate::game::scheduler::Step;
            let AbilityKind::Triggered { event } = &ability.kind else {
                return Err(invalid_artifact("counter instruction has no triggering event"));
            };
            let subscriptions = event.subscriptions();
            let has_subtype = |name: &str| catalog.face_for_ability(&ability.id)
                .is_some_and(|card| card.subtypes.iter().any(|v| v.eq_ignore_ascii_case(name)));
            let step = |expected| matches!(subscriptions, [sub]
                if matches!(&sub.timing, Timing::Step {
                    step, player:StepPlayer::Controller(PlayerRelation::Controller), ..
                } if *step == expected));
            let zone = |expected| matches!(subscriptions, [sub]
                if matches!(&sub.timing, Timing::Zone { transition,.. } | Timing::ZoneFiltered { transition,.. }
                    if *transition == expected));
            catalog.schema_version() >= 6 && targets.is_empty() && target_groups.is_empty()
                && instructions == std::slice::from_ref(operation)
                && match operation {
                    Operation::CounterOtherCreaturesByToughness => step(Step::Upkeep),
                    Operation::DoubleEnchantedPlusCounters => has_subtype("aura") && step(Step::Upkeep),
                    Operation::CounterCreaturesThatAttacked => step(Step::End),
                    Operation::CounterEquippedCreatureBySubtype => has_subtype("equipment")
                        && (zone(ZoneTiming::Dies) || matches!(event, TriggerEvent::DiesObserverFiltered { .. })),
                    Operation::CounterEnchantedPermanentByEntryX => has_subtype("aura")
                        && (matches!(event, TriggerEvent::SelfEnteredBattlefield)
                        || matches!(subscriptions, [sub] if matches!(&sub.timing,
                            Timing::Zone { transition:ZoneTiming::Enter, subject:events::SubjectRelation::Source, .. }
                            | Timing::ZoneFiltered { transition:ZoneTiming::Enter, subject:events::SubjectRelation::Source, .. }))),
                    Operation::CounterSourceByArrivalCount => matches!(subscriptions, [sub]
                        if sub.cardinality == Cardinality::OneOrMore
                            && matches!(&sub.timing, Timing::Zone { transition:ZoneTiming::Enter, token:Some(true), .. }
                                | Timing::ZoneFiltered { transition:ZoneTiming::Enter, token:Some(true), .. }
                                | Timing::LeaveGraveyard {
                                    owner: crate::game::artifacts::trigger::PlayerRelation::Controller,
                                    destination: Some(Zone::Exile), active_player_only: false, ..
                                })),
                    _ => false,
                }
        }
        Operation::PlaceScaledCountersOnThreeCreatures => catalog.schema_version() >= 6 && source
            && targets.is_empty() && !ability.has_mode_shape()
            && instructions == std::slice::from_ref(operation)
            && target_groups == crate::game::artifacts::action_targets::TargetGroup::three_distinct_creature_roles(),
        Operation::PlaceCounterGroups { placements } => {
            use crate::game::artifacts::action_targets::TargetCount;
            use crate::game::artifacts::trigger::PlayerRelation;
            operation.validate()?;
            let [one,two] = target_groups else {
                return Err(invalid_artifact("paired counters need two groups"));
            };
            let creature = |req: &TargetRequirement| matches!(req,TargetRequirement::Creature)
                || matches!(req,TargetRequirement::Object { predicate } if battlefield_creature(predicate));
            catalog.schema_version() >= 6 && targets.is_empty() && ability.modes.is_empty()
                && instructions == std::slice::from_ref(operation)
                && target_groups.iter().all(|group| group.division.is_none()
                    && group.division_spec.is_none() && !group.globally_distinct
                    && group.different_from_groups.is_empty())
                && match placements[1].0 {
                    CounterKind::PlusOnePlusOne => source && target_groups.iter().all(|group| {
                        group.count == (TargetCount::Range { minimum:1, maximum:1 })
                            && creature(&group.requirement)
                    }),
                    CounterKind::Charge => matches!(&ability.kind,AbilityKind::Triggered { event }
                        if matches!(event.subscriptions(),[sub] if matches!(&sub.timing,
                            events::Timing::Draw { player:PlayerRelation::Controller, ordinal:Some(2) })))
                        && one.count == TargetCount::up_to(1) && two.count == TargetCount::up_to(1)
                        && matches!(&one.requirement,TargetRequirement::Object { predicate }
                            if battlefield_creature(predicate) && predicate.exclude_source)
                        && matches!(&two.requirement,TargetRequirement::Object { predicate }
                            if battlefield_only(predicate) && predicate.subtypes_any == ["spacecraft"]),
                    _ => false,
                }
        }
        Operation::SetPublicTapState { predicate, .. } | Operation::ModifySelection { predicate, .. }
            if predicate.controller_seat == Some(crate::game::artifacts::ControllerSeatBinding::DefendingPlayer) =>
        {
            combat_occurrences::defending_player_creature_modifier(
                catalog, ability, targets, instructions, target_groups, operation, predicate,
            )
        }
        Operation::ModifySelectionAsymmetric { power, toughness, .. }
            if power == toughness && matches!(power, AmountExpr::Adjusted { expr, .. }
                if matches!(expr.as_ref(), AmountExpr::Captured(BoundAmountRef::AnnouncedX))) =>
        {
            operation.validate()?;
            let Operation::ModifySelectionAsymmetric { predicate, keywords, .. } = operation else {
                unreachable!()
            };
            catalog.schema_version() >= 6 && source && !ability.has_mode_shape()
                && targets.is_empty() && target_groups.is_empty() && keywords.is_empty()
                && instructions == std::slice::from_ref(operation)
                && ability.costs.as_ref().is_some_and(|cost| cost.has_announced_x_life())
                && *predicate == (ObjectPredicate {
                    zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
                    ..Default::default()
                })
        }
        Operation::SetSourceCreatureSubtypeAndLoseKeyword { .. } => {
            use crate::game::artifacts::activation::ActivationAccess;
            operation.validate()?;
            catalog.schema_version() >= 6 && stack_activation(&ability.kind) && !ability.has_mode_shape()
                && matches!(&ability.kind, AbilityKind::Activated { activation }
                    if activation.access == ActivationAccess::BattlefieldController)
                && targets.is_empty() && target_groups.is_empty() && instructions == std::slice::from_ref(operation)
        }
        Operation::ModifyEquippedPowerByPaidX => {
            use crate::game::artifacts::activation::ActivationAccess;
            catalog.schema_version() >= 6 && stack_activation(&ability.kind) && !ability.has_mode_shape()
                && matches!(&ability.kind, AbilityKind::Activated { activation }
                    if activation.access == ActivationAccess::BattlefieldController)
                && ability.costs.as_ref().is_some_and(|cost| cost.x_units == 1)
                && targets.is_empty() && target_groups.is_empty() && instructions == std::slice::from_ref(operation)
        }
        Operation::SetControllerCreatureBasesToHandSize => {
            use crate::game::artifacts::activation::ActivationAccess;
            catalog.schema_version() >= 6 && stack_activation(&ability.kind) && !ability.has_mode_shape()
                && matches!(&ability.kind, AbilityKind::Activated { activation }
                    if activation.access == ActivationAccess::BattlefieldController)
                && targets.is_empty() && target_groups.is_empty() && instructions == std::slice::from_ref(operation)
        }
        Operation::SetCreatureSubtypeSet { recipients, .. } => {
            use crate::game::artifacts::action_targets::{TargetCount, TargetGroupId};
            use crate::game::artifacts::instruction::SubtypeSetRecipients;
            operation.validate()?;
            let creature = |requirement: &TargetRequirement| *requirement == TargetRequirement::Creature
                || matches!(requirement, TargetRequirement::Object { predicate } if battlefield_creature(predicate));
            catalog.schema_version() >= 6 && !ability.has_mode_shape()
                && instructions == std::slice::from_ref(operation)
                && match recipients {
                    SubtypeSetRecipients::OneCreature => (source || stack_activation(&ability.kind))
                        && target_groups.is_empty() && matches!(targets, [target] if creature(target)),
                    SubtypeSetRecipients::TargetPlayersCreatures => source
                        && target_groups.is_empty() && targets == [TargetRequirement::Player],
                    SubtypeSetRecipients::UpToTwoCreatures => source && targets.is_empty()
                        && matches!(target_groups, [group] if group.id == TargetGroupId(0)
                            && group.count == TargetCount::up_to(2) && creature(&group.requirement)
                            && group.division.is_none() && group.division_spec.is_none()),
                }
        }
        Operation::ModifyTargetThroughNextTurn { target, .. } => {
            use crate::game::artifacts::action_targets::{TargetCount, TargetGroupId};
            operation.validate()?;
            catalog.schema_version() >= 6 && !ability.has_mode_shape()
                && instructions == std::slice::from_ref(operation)
                && match target {
                    Some(0) => target_groups.is_empty()
                        && super::predicates::is_attack_occurrence_binding(catalog.schema_version(), &ability.kind)
                        && matches!(targets, [TargetRequirement::Object { predicate }]
                            if battlefield_creature(predicate)
                                && predicate.controller_seat == Some(crate::game::artifacts::object_predicate::ControllerSeatBinding::DefendingPlayer)),
                    None => targets.is_empty() && stack_activation(&ability.kind)
                        && matches!(&ability.kind, AbilityKind::Activated { activation }
                            if activation.cost.loyalty_delta.is_some())
                        && matches!(target_groups, [group]
                            if group.id == TargetGroupId(0) && group.count == TargetCount::up_to(1)
                                && group.division.is_none() && group.division_spec.is_none()
                                && (group.requirement == TargetRequirement::Creature
                                    || matches!(&group.requirement, TargetRequirement::Object { predicate }
                                        if battlefield_creature(predicate)))),
                    _ => false,
                }
        }
        Operation::MoveEventCardToOwnerZone { .. }
            if matches!(&ability.kind, AbilityKind::Triggered { event:TriggerEvent::DamageDealtFiltered {
                filter,batch:false,limit:None,intervening:None,
            }} if *filter==crate::game::artifacts::DamageDealtFilter::permanent_damage_to_controller()) =>
        {
            catalog.schema_version()>=6 && targets.is_empty() && target_groups.is_empty()
                && !ability.has_mode_shape() && instructions==[Operation::MoveEventCardToOwnerZone {
                    destination:Zone::Hand,position:None,require_zone_change_counter:true,
                }]
        }
        Operation::ReceivedCombatLife { .. } => {
            use crate::game::events::{Timing,Subscription,SourceRoster,Cardinality};
            catalog.schema_version()>=6 && targets.is_empty() && target_groups.is_empty()
                && !ability.has_mode_shape() && instructions==[
                    Operation::ReceivedCombatLife {controller_gains:true},
                    Operation::ReceivedCombatLife {controller_gains:false},
                ]
                && matches!(&ability.kind,AbilityKind::Triggered {event:TriggerEvent::Subscription(
                    Subscription{timing:Timing::SourceReceivesCombatDamage,source:SourceRoster::Battlefield,
                        cardinality:Cardinality::OneOrMore,limit:None,intervening:None}
                )})
        }
        Operation::SetPublicTapState { predicate,.. }
            if predicate.controller_seat==Some(crate::game::artifacts::object_predicate::ControllerSeatBinding::ContextPlayer) =>
        {
            combat_occurrences::combat_hit_land_tap(
                catalog, ability, targets, instructions, target_groups,
            ) || combat_occurrences::attached_player_attack_reward(
                catalog, ability, targets, target_groups, instructions,
            )
        }
        Operation::GainControlAnnouncedPermanents => {
            catalog.schema_version() >= 6 && source && !ability.has_mode_shape()
                && targets.is_empty() && target_groups == [crate::game::artifacts::TargetGroup::paid_x_control_cohort()]
                && instructions == std::slice::from_ref(operation)
                && ability.costs.as_ref().is_some_and(|cost| {
                    *cost == (crate::game::artifacts::CostSpec { x_units: 2, ..Default::default() })
                })
        }
        Operation::GainControlAnnouncedCreatures => {
            use crate::game::artifacts::TargetGroup;
            let opponents = TargetGroup::announced_creature_control(target_groups);
            let body_ok = match (&ability.kind, opponents) {
                (AbilityKind::Spell, Some(false)) =>
                    instructions == std::slice::from_ref(operation)
                        && ability.costs.as_ref().is_some_and(|cost| cost.per_target_mana.as_ref()
                            .is_some_and(|price| price.mana == crate::game::artifacts::ManaCost {
                                generic: 2, colored: [0, 0, 0, 1, 0, 0],
                            })),
                (AbilityKind::Spell, Some(true))
                | (AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield }, Some(true)) =>
                    instructions == std::slice::from_ref(operation),
                (AbilityKind::Triggered { event: TriggerEvent::Subscription(sub) }, Some(true))
                    if sub.source == crate::game::events::SourceRoster::Battlefield
                        && sub.cardinality == crate::game::events::Cardinality::EachMember
                        && sub.intervening.is_none() && sub.limit.is_none()
                        && matches!(&sub.timing, crate::game::events::Timing::Zone {
                            transition: crate::game::events::ZoneTiming::Enter,
                            subject: crate::game::events::SubjectRelation::Source,
                            predicate, token: None, mana_value_at_most: None, equipped: None,
                        } if *predicate == ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() }) =>
                    instructions == std::slice::from_ref(operation),
                (AbilityKind::Triggered { event: TriggerEvent::SagaChapter { .. } }, Some(true)) =>
                    matches!(instructions, [first, Operation::TemptWithTheRing] if first == operation),
                _ => false,
            };
            let role = source && ability.costs.is_none()
                && TargetGroup::wicked_role_leading_effect(target_groups).as_ref() == Some(operation)
                && matches!(instructions, [first, Operation::CreateAttachedRoleToken { target: 1, .. }]
                    if first == operation);
            catalog.schema_version() == 6 && !ability.has_mode_shape() && targets.is_empty() && (body_ok || role)
        }
        Operation::GainControlSet { predicate,duration,untap,haste,untap_before_control }
            if predicate.controller_seat==Some(crate::game::artifacts::object_predicate::ControllerSeatBinding::ContextPlayer) =>
        {
            use crate::game::artifacts::{DamageDealtFilter,object_predicate::ControllerSeatBinding};
            catalog.schema_version()>=6 && targets.is_empty() && target_groups.is_empty()
                && !ability.has_mode_shape() && instructions==std::slice::from_ref(operation)
                && matches!(&ability.kind, AbilityKind::Triggered {event:TriggerEvent::DamageDealtFiltered {
                    filter,batch:false,limit:None,intervening:None,
                }} if *filter==DamageDealtFilter::self_combat_damage_to_player())
                && *predicate==ObjectPredicate { zones:vec![Zone::Battlefield],
                    types_all:vec![CardType::Artifact],controller_seat:Some(ControllerSeatBinding::ContextPlayer),
                    ..ObjectPredicate::default()
                }
                && *duration==crate::game::layers::Duration::ZoneObject && !untap && !haste && !untap_before_control
        }
        Operation::MoveEventCardToOwnerZone { .. }
            if matches!(ability.kind, AbilityKind::Triggered { event: TriggerEvent::SelfDiscardedByOpponentEffect }) =>
        {
            catalog.schema_version() >= 6 && !ability.has_mode_shape()
                && targets.is_empty() && target_groups.is_empty()
                && instructions == [Operation::MoveEventCardToOwnerZone {
                    destination: Zone::Hand, position: None, require_zone_change_counter: true,
                }]
        }
        Operation::AdjustTargetTimeCountersWithX { .. } => {
            counters::modal_time_counter_adjustment(
                catalog, ability, source,
            )
        }
        Operation::ProtectCounteredPermanents => catalog.schema_version() >= 6 && source
            && !ability.has_mode_shape() && targets.is_empty() && target_groups.is_empty()
            && matches!(instructions, [Operation::ProtectCounteredPermanents, Operation::Proliferate]),
        Operation::ApplyCreatureModifierPlan {
            plan: crate::game::artifacts::instruction::CreatureModifierPlan::CombatGrowthIfToxic,
        } => admit_conditional_combat_growth(catalog, ability, targets, instructions, target_groups, operation),
        Operation::ApplyCreatureModifierPlan { .. } | Operation::ApplyCreatureCohortModifierPlan { .. } => {
            operation.validate()?;
            catalog.schema_version() >= 6 && source && !ability.has_mode_shape()
                && target_groups.is_empty() && instructions == std::slice::from_ref(operation)
                && match operation {
                    Operation::ApplyCreatureModifierPlan { .. } =>
                        {
                            use crate::game::artifacts::instruction::CreatureModifierPlan;
                            let controlled = matches!(operation, Operation::ApplyCreatureModifierPlan {
                                plan: CreatureModifierPlan::GrowAndDrawIfToxic,
                            });
                            (!controlled && matches!(targets, [TargetRequirement::Creature]))
                                || matches!(targets, [TargetRequirement::Object { predicate }]
                                    if battlefield_creature(predicate)
                                        && (!controlled || predicate.controller == ControllerRelation::ContextController))
                        },
                    _ => targets.is_empty(),
                }
        }
        Operation::ModifySelectionThroughNextTurn { predicate, modifier } => {
            operation.validate()?;
            catalog.schema_version() >= 6 && is_resolving_kind(&ability.kind)
                && target_groups.is_empty()
                && ((!ability.has_mode_shape() && targets.is_empty()
                    && (instructions == std::slice::from_ref(operation)
                        || (source && is_token_creation_then_nonangel_protection(
                            catalog, ability, instructions, operation,
                        ))))
                    || (source && !ability.has_mode_shape()
                        && is_copy_protect_and_count_tokens(ability, targets, instructions, operation))
                    || (targets.is_empty() && is_entry_attack_opponent_modifier(ability, instructions, operation)))
                && battlefield_only(predicate)
                && ((modifier.power == 0 && modifier.toughness == 0) || battlefield_creature(predicate))
        }
        Operation::ModifyCreatureUntilControllerNextTurn { target, change } => {
            use crate::game::artifacts::instruction::NextTurnCreatureChange;
            use crate::game::effects::dungeon::DungeonId;
            let correct_room = match &ability.kind {
                AbilityKind::Triggered { event: TriggerEvent::DungeonRoom { room } } =>
                    matches!((room.dungeon, room.index, *change),
                        (DungeonId::LostMine, 5, NextTurnCreatureChange::PowerPenaltyFour)
                        | (DungeonId::MadMage, 3, NextTurnCreatureChange::CantAttack)),
                _ => false,
            };
            catalog.schema_version() >= 6 && *target == 0 && correct_room
                && !ability.has_mode_shape() && ability.costs.is_none()
                && instructions.len() == 1 && instructions.first() == Some(operation)
                && target_groups.is_empty()
                && targets == [TargetRequirement::Object {
                    predicate: crate::game::artifacts::ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_any: vec![CardType::Creature],
                        ..Default::default()
                    },
                }]
        }
        Operation::GrantDeclarationRestriction { restriction, .. } => {
            restriction.validate(catalog.schema_version())?;
            stack_activation(&ability.kind)
                || matches!(
                    ability.kind,
                    AbilityKind::Triggered {
                        event: TriggerEvent::SelfEnteredBattlefield
                    }
                )
                || (catalog.schema_version() >= 6 && is_resolving_kind(&ability.kind))
        }
        Operation::DrawRevealDiscardNonland => {
            catalog.schema_version() >= 6 && stack_activation(&ability.kind)
                && matches!(&ability.kind, AbilityKind::Activated { activation }
                    if activation.access == crate::game::artifacts::ActivationAccess::BattlefieldController)
                && targets.is_empty() && target_groups.is_empty() && !ability.has_mode_shape()
                && instructions == std::slice::from_ref(operation)
        }
        Operation::GrantSelfDeclarationRestriction { restriction } => {
            restriction.validate(catalog.schema_version())?;
            catalog.schema_version() >= 6
                && (stack_activation(&ability.kind)
                    || matches!(ability.kind, AbilityKind::Triggered { .. }))
        }
        Operation::ReturnControlledDeathWithFlyingCounter => {
            use events::death_observers::{DiesControllerRelation, DiesObserverFilter};
            let expected = DiesObserverFilter {
                controller: DiesControllerRelation::SourceController,
                excluded_keywords_any: vec!["flying".into()],
                ..DiesObserverFilter::default()
            };
            catalog.schema_version() >= 6 && targets.is_empty() && target_groups.is_empty()
                && !ability.has_mode_shape() && instructions == std::slice::from_ref(operation)
                && matches!(&ability.kind, AbilityKind::Triggered {
                    event: TriggerEvent::DiesObserverFiltered {
                        source: events::SourceRoster::Battlefield, filter, intervening: None,
                    },
                } if *filter == expected)
        }
        Operation::ReanimateDeathArrivalAndAttachEquipment => {
            use events::death_observers::{DiesObserverFilter, DiesOwnerRelation};
            let owner_filter = DiesObserverFilter {
                owner: DiesOwnerRelation::SourceController, non_token_only: true,
                ..DiesObserverFilter::default()
            };
            catalog.schema_version() >= 6 && targets.is_empty() && target_groups.is_empty()
                && !ability.has_mode_shape()
                && matches!(&ability.kind, AbilityKind::Triggered {
                    event: TriggerEvent::DiesObserverFiltered {
                        source: events::SourceRoster::Battlefield, filter, intervening: None,
                    },
                } if *filter == owner_filter)
                && matches!(instructions, [Operation::OfferOptionalManaPayment {
                    payer: RecipientRef::Controller, price, then_body, else_body,
                }] if price.generic == 4 && price.colored == [0; 6]
                    && then_body.as_slice() == std::slice::from_ref(operation) && else_body.is_empty())
                && catalog.card_for_ability(&ability.id).is_some_and(|card|
                    card.subtypes.iter().any(|subtype| subtype.eq_ignore_ascii_case("equipment")))
        }
        Operation::GainLifeForSliverDamageDealer => {
            let predicate = ObjectPredicate {
                zones: vec![Zone::Battlefield],
                subtypes_all: vec!["sliver".into()],
                ..Default::default()
            };
            // The generic damage lowerer normalizes singletons to all-of.
            // Preserve the previously admitted one-element any-of form.
            let equivalent = ObjectPredicate {
                subtypes_all: Vec::new(),
                subtypes_any: vec!["sliver".into()],
                ..predicate.clone()
            };
            let filter = |predicate| crate::game::artifacts::DamageDealtFilter {
                source_predicate: Some(predicate), ..Default::default()
            };
            catalog.schema_version() >= 6 && targets.is_empty() && target_groups.is_empty()
                && !ability.has_mode_shape() && instructions == std::slice::from_ref(operation)
                && matches!(&ability.kind, AbilityKind::Triggered {
                    event: TriggerEvent::DamageDealtFiltered {
                        filter: actual, batch: false, limit: None, intervening: None,
                    },
                } if *actual == filter(predicate) || *actual == filter(equivalent))
        }
        Operation::ReturnElfCardAndGainPowerLife { target } => {
            let exact_firing = matches!(&ability.kind, AbilityKind::Triggered { event }
                if matches!(event.subscriptions(), [first, second]
                    if [first, second].into_iter().all(|sub| sub.source == events::SourceRoster::Battlefield
                        && sub.cardinality == events::Cardinality::EachMember
                        && sub.limit.is_none() && sub.intervening.is_none())
                    && [&first.timing, &second.timing].into_iter().any(|timing|
                        matches!(timing, events::Timing::Zone { transition: events::ZoneTiming::Enter,
                            subject: events::SubjectRelation::Source, .. }))
                    && [&first.timing, &second.timing].into_iter().any(|timing|
                        matches!(timing, events::Timing::Attack { subject: events::AttackSubject::Source, .. }))));
            catalog.schema_version() >= 6 && *target == 0 && targets.len() == 1 && target_groups.is_empty()
                && !ability.has_mode_shape() && instructions == std::slice::from_ref(operation) && exact_firing
        }
        Operation::ExileCreatureAndLoseToughnessLifeWithoutHuman { target } =>
            catalog.schema_version() >= 6 && *target == 0 && source && targets.len() == 1
                && target_groups.is_empty() && !ability.has_mode_shape()
                && instructions == std::slice::from_ref(operation),
        Operation::EquippedAttackerDealsPowerToAttackedPlayerOrPlaneswalker => {
            single_occurrence_result() && sealed_attached_attack
                && catalog.face_for_ability(&ability.id).is_some_and(|face|
                    face.card_types.contains(&CardType::Artifact)
                        && face.subtypes.iter().any(|subtype| subtype == "equipment"))
        }
        Operation::GoadedAttackerDamagesItsController | Operation::DamageAttackedPlayerOrPlaneswalker => {
            combat_occurrences::attack_subject_damage(
                catalog, ability, targets, instructions, target_groups, operation,
            )
        }
        Operation::DamageFromBlockedAttacker { .. } | Operation::SuppressOccurrenceCombatDamage => {
            combat_occurrences::optional_combat_damage_replacement(
                catalog, ability, targets, instructions, target_groups,
            )
        }
        Operation::ReturnDeathArrivalTappedToOwner => {
            use events::{Cardinality, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming};
            let fixed_trigger = matches!(&ability.kind, AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield, cardinality: Cardinality::EachMember,
                    intervening: None, limit: None,
                    timing: Timing::Zone {
                        transition: ZoneTiming::PutIntoGraveyard,
                        subject: SubjectRelation::Source, predicate,
                        token: None, mana_value_at_most: None, equipped: None,
                    },
                }),
            } if predicate == &(ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() }));
            let authored = matches!(instructions,
                [Operation::ReturnDeathArrivalTappedToOwner]
                | [Operation::ReturnDeathArrivalTappedToOwner, Operation::CreateToken {
                    count: 1, recipient: None, tapped: false, attacking: false,
                    cleanup: None, ..
                }]);
            catalog.schema_version() >= 6 && targets.is_empty() && target_groups.is_empty()
                && !ability.has_mode_shape() && ability.costs.is_none() && fixed_trigger && authored
        }
        Operation::ReturnCounterlessDeathTapped => {
            use crate::game::artifacts::object_predicate::{ObjectPredicate, ObjectStatePredicate};
            use events::{Cardinality, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming};
            let expected = ObjectPredicate {
                zones: vec![Zone::Battlefield],
                state_predicate: Some(ObjectStatePredicate {
                    has_any_counter: Some(false), ..Default::default()
                }),
                ..Default::default()
            };
            catalog.schema_version() >= 6 && targets.is_empty() && target_groups.is_empty()
                && ability.costs.is_none() && ability.modes.is_empty()
                && matches!(instructions, [Operation::ReturnCounterlessDeathTapped])
                && matches!(&ability.kind, AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(Subscription {
                        source: SourceRoster::Battlefield, cardinality: Cardinality::EachMember,
                        intervening: None, limit: None,
                        timing: Timing::Zone {
                            transition: ZoneTiming::Dies, subject: SubjectRelation::Source, predicate,
                            token: None, mana_value_at_most: None, equipped: None,
                        },
                    }),
                } if predicate == &expected)
        }
        Operation::AddSourceTypesUntilEndOfTurn { .. } => {
            catalog.schema_version() >= 6
                && (stack_activation(&ability.kind)
                    || matches!(ability.kind, AbilityKind::Triggered { .. }))
        }
        Operation::ReanimateDepartedPermanent => {
            use crate::game::artifacts::object_predicate::{CounterMinimumFilter, ObjectPredicate, ObjectStatePredicate};
            use events::{Cardinality, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming};
            let coin = ObjectPredicate {
                zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
                state_predicate: Some(ObjectStatePredicate {
                    counter_minimum: Some(CounterMinimumFilter { counter_name: "coin".into(), minimum: 1 }),
                    ..Default::default()
                }),
                ..Default::default()
            };
            let enchanted = ObjectPredicate {
                zones: vec![Zone::Battlefield], is_source_attached_object: Some(true), ..Default::default()
            };
            let sacrifice = matches!(&ability.kind, AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield, cardinality: Cardinality::EachMember,
                    intervening: None, limit: None,
                    timing: Timing::Sacrificed {
                        subject: SubjectRelation::Any, predicate,
                        previous_controller: crate::game::artifacts::trigger::PlayerRelation::Opponent,
                        token: Some(false), during_own_turn: false,
                    },
                }),
            } if predicate == &(ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() }));
            catalog.schema_version() >= 6 && targets.is_empty() && target_groups.is_empty()
                && ability.costs.is_none() && ability.modes.is_empty()
                && matches!(instructions, [Operation::ReanimateDepartedPermanent])
                && (sacrifice || matches!(&ability.kind, AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(Subscription {
                        source: SourceRoster::Battlefield, cardinality: Cardinality::EachMember,
                        intervening: None, limit: None,
                        timing: Timing::ZoneFiltered {
                            transition: ZoneTiming::Leave, subject: SubjectRelation::Any, predicate,
                            token: None, mana_value_at_most: None, equipped: None, from_zone: None,
                            exclude_from_zone: None, to_zones, active_player_only: false,
                        },
                    }),
                } if to_zones.as_slice() == [Zone::Graveyard, Zone::Exile]
                    && (predicate == &coin || predicate == &enchanted)))
        }
        Operation::DeathReturnWithCounter { entry_counter } => {
            catalog.schema_version() >= 6
                && targets.is_empty()
                && matches!(
                    entry_counter,
                    CounterKind::PlusOnePlusOne | CounterKind::MinusOneMinusOne
                )
                && matches!(ability.kind, AbilityKind::Triggered { .. })
        }
        Operation::Amass { amount, subtype } => {
            catalog.schema_version() >= 6
                && !subtype.is_empty()
                && amount.validate().is_ok()
                && (source
                    || stack_activation(&ability.kind)
                    || matches!(ability.kind, AbilityKind::Triggered { .. }))
        }
        Operation::PopulateWithHasteAndCleanup => {
            tokens::populate_with_haste_and_cleanup(
                catalog, ability, targets, instructions, target_groups, operation,
            )
        }
        Operation::Populate => {
            catalog.schema_version() >= 6
                && (source
                    || stack_activation(&ability.kind)
                    || matches!(ability.kind, AbilityKind::Triggered { .. }))
        }
        Operation::CreateDeclaredAttackerToken { token, attacking } => {
            tokens::create_declared_attacker_token(
                catalog, ability, targets, instructions, target_groups, operation, (token, attacking),
            )?
        }
        Operation::CreateAttackingOpponentToken { token } => {
            use events::{AttackSubject, Cardinality, PlayerAttackedAttacker, PlayerAttackedDefender,
                SourceRoster, Subscription, Timing};
            let [Operation::CreateToken { token: initial, count: 1, recipient: None, tapped: false,
                attacking: false, cleanup: None }, Operation::CreateAttackingOpponentToken { .. }]
                = instructions else { return Err(invalid_artifact("attack token pair is incomplete")) };
            let (Some(first), Some(second)) = (catalog.token(initial), catalog.token(token)) else {
                return Err(invalid_artifact("attack token derivative is missing"));
            };
            let valid_token = |def: &crate::game::artifacts::CardDefinition| {
                def.subtypes == ["gold"] && crate::game::artifacts::token::is_exact_ability_token(def)
                    || (def.subtypes == ["zombie"] && def.card_types == [CardType::Creature]
                        && def.colors == [crate::game::artifacts::ManaColor::Black]
                        && def.power == Some(2) && def.toughness == Some(2)
                        && !def.legendary && def.abilities.is_empty() && def.keywords.is_empty())
            };
            catalog.schema_version() >= 6 && targets.is_empty() && target_groups.is_empty()
                && ability.costs.is_none() && ability.modes.is_empty()
                && valid_token(first) && valid_token(second) && first.subtypes == second.subtypes
                && matches!(&ability.kind, AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(Subscription {
                        source: SourceRoster::Battlefield, cardinality: Cardinality::EachMember,
                        intervening: None, limit: None, timing: Timing::Attack {
                            subject: AttackSubject::PlayerAttacked {
                                attacker: PlayerAttackedAttacker::Any,
                                defender: PlayerAttackedDefender::AttachedPlayer,
                                min_attackers: 1, per_player: true,
                            },
                        },
                    }),
                })
        }
        Operation::CreateTokensForPlayerTotals { token, measure } => {
            use crate::game::artifacts::instruction::TokenPlayerMeasure;
            catalog.schema_version() >= 6 && targets.is_empty() && target_groups.is_empty()
                && matches!(ability.kind, AbilityKind::Triggered { .. }) && !ability.has_mode_shape()
                && catalog.token(token).is_some_and(|token| token.card_types == [CardType::Creature])
                && match measure {
                    TokenPlayerMeasure::TotalRadCounters =>
                        matches!(ability.kind, AbilityKind::Triggered { event:TriggerEvent::SagaChapter { .. } })
                        && matches!(instructions, [Operation::CreateTokensForPlayerTotals { .. }]),
                    TokenPlayerMeasure::OpponentsWithLessLife =>
                        matches!(&ability.kind, AbilityKind::Triggered { event: TriggerEvent::Subscription(
                            events::Subscription {
                                source: events::SourceRoster::Battlefield,
                                timing: events::Timing::Step {
                                    step: crate::game::scheduler::Step::End,
                                    player: events::StepPlayer::Controller(
                                        crate::game::artifacts::trigger::PlayerRelation::Controller),
                                    only_first_postcombat_main:false,
                                },
                                cardinality: events::Cardinality::EachMember, limit:None, intervening:None,
                            }
                        )})
                        && matches!(instructions, [Operation::LifeBatch { batch },
                            Operation::CreateTokensForPlayerTotals { .. }]
                            if batch.losers == RecipientRef::Opponents && batch.amount == AmountExpr::Fixed(2)
                                && matches!(batch.gain, crate::game::artifacts::recipient::CompanionGain::None)),
                }
        }
        Operation::CreateTokensForDepartureCounters { token } => {
            use crate::game::artifacts::object_predicate::{CounterMinimumFilter, ObjectPredicate, ObjectStatePredicate};
            use events::{Cardinality, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming};
            let expected = ObjectPredicate {
                zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
                controller: ControllerRelation::ContextController,
                state_predicate: Some(ObjectStatePredicate {
                    counter_minimum: Some(CounterMinimumFilter { counter_name: "+1/+1".into(), minimum: 1 }),
                    ..Default::default()
                }),
                ..Default::default()
            };
            catalog.schema_version() >= 6 && targets.is_empty() && target_groups.is_empty()
                && ability.costs.is_none() && ability.modes.is_empty()
                && matches!(instructions, [Operation::CreateTokensForDepartureCounters { .. }])
                && catalog.token(token).is_some_and(|card|
                    card.subtypes == ["mutagen"] && crate::game::artifacts::token::is_exact_ability_token(card))
                && matches!(&ability.kind, AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(Subscription {
                        source: SourceRoster::Battlefield, cardinality: Cardinality::EachMember,
                        intervening: None, limit: None,
                        timing: Timing::Zone {
                            transition: ZoneTiming::Leave, subject: SubjectRelation::Any, predicate,
                            token: None, mana_value_at_most: None, equipped: None,
                        },
                    }),
                } if predicate == &expected)
        }
        Operation::CreatePromisedToken { token } => {
            if matches!(ability.kind, AbilityKind::Spell) {
                return if super::super::spell_gift::admitted(catalog, ability, token) {
                    Ok(())
                } else {
                    Err(invalid_artifact("spell Gift requires its exact typed token and delayed return clauses"))
                };
            }
            catalog.schema_version() >= 6 && targets.is_empty() && target_groups.is_empty()
                && ability.modes.is_empty() && ability.costs.is_none()
                && matches!(instructions, [Operation::CreatePromisedToken { .. }])
                && matches!(&ability.kind, AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(events::Subscription {
                        intervening: Some(events::InterveningCondition::SourceGiftPromised), ..
                    }),
                })
                && catalog.token(token).is_some_and(|card|
                    card.card_types == [CardType::Creature] && card.subtypes == ["octopus"]
                    && card.power == Some(8) && card.toughness == Some(8)
                    && card.colors == [crate::game::artifacts::ManaColor::Blue]
                    && card.abilities.is_empty() && card.keywords.is_empty())
        }
        Operation::InvestigateSequential { clue_token, count } => {
            let count_ok = match count {
                crate::game::artifacts::instruction::InvestigateCount::Amount { expr } => {
                    expr.validate().is_ok()
                }
                crate::game::artifacts::instruction::InvestigateCount::OpponentsWithLargerHands => {
                    true
                }
                crate::game::artifacts::instruction::InvestigateCount::GoadedCreaturesThenClear => {
                    use crate::game::artifacts::trigger::PlayerRelation;
                    use crate::game::events::{Cardinality, SourceRoster, StepPlayer, Timing};
                    use crate::game::scheduler::Step;
                    targets.is_empty() && target_groups.is_empty() && !ability.has_mode_shape()
                        && instructions == std::slice::from_ref(operation)
                        && matches!(&ability.kind, AbilityKind::Triggered { event }
                            if matches!(event.subscriptions(), [sub] if sub.source == SourceRoster::Battlefield
                                && sub.cardinality == Cardinality::EachMember && sub.limit.is_none()
                                && sub.intervening.is_none()
                                && matches!(sub.timing, Timing::Step {
                                    step: Step::BeginningCombat,
                                    player: StepPlayer::Controller(PlayerRelation::Controller),
                                    only_first_postcombat_main: false,
                                })))
                }
            };
            catalog.schema_version() >= 6
                && !clue_token.trim().is_empty()
                && count_ok
                && (source
                    || stack_activation(&ability.kind)
                    || matches!(ability.kind, AbilityKind::Triggered { .. }))
        }
        Operation::MonstrosityFromControlledCreatureCounters => {
            catalog.schema_version() >= 6 && targets.is_empty() && target_groups.is_empty()
                && !ability.has_mode_shape() && instructions == std::slice::from_ref(operation)
                && stack_activation(&ability.kind)
        }
        Operation::Monstrosity { .. } => {
            catalog.schema_version() >= 6
                && targets.is_empty()
                && (stack_activation(&ability.kind)
                    || matches!(ability.kind, AbilityKind::Triggered { .. }))
        }
        Operation::Renown { amount } => {
            catalog.schema_version() >= 6
                && *amount > 0
                && targets.is_empty()
                && matches!(ability.kind, AbilityKind::Triggered { .. })
        }
        Operation::SpellAscend => {
            use crate::game::artifacts::instruction_path::EffectCondition;
            use crate::game::artifacts::quantity::PublicCondition;
            catalog.schema_version() >= 6 && source && targets.is_empty()
                && target_groups.is_empty()
                && matches!(instructions, [Operation::SpellAscend, Operation::Conditional {
                    condition: EffectCondition::PublicCondition(PublicCondition::ControllerHasCitysBlessing),
                    then_body, else_body,
                }] if !then_body.is_empty() && !else_body.is_empty())
        }
        Operation::GrantNextUncounterable { scope } => {
            use crate::game::artifacts::instruction::NextUncounterableScope;
            catalog.schema_version() >= 6 && targets.is_empty() && target_groups.is_empty()
                && match scope {
                    NextUncounterableScope::Any => stack_activation(&ability.kind)
                        && matches!(instructions,[Operation::GrantNextUncounterable { .. }]),
                    NextUncounterableScope::Creature | NextUncounterableScope::InstantOrSorcery =>
                        source && matches!(instructions,[Operation::GrantNextUncounterable { .. },
                            Operation::Draw { amount: 1 }]),
                }
        }
        Operation::BecomeSaddled => {
            catalog.schema_version() >= 6
                && targets.is_empty()
                && stack_activation(&ability.kind)
        }
        Operation::ChooseNewStackTargets => {
            source && catalog.schema_version() == 6 && target_groups.is_empty()
                && !ability.has_mode_shape()
                && matches!(targets, [TargetRequirement::StackSpell { exclude_self: true, .. }
                    | TargetRequirement::StackSpellOrAbility { exclude_self: true, .. }])
                && matches!(instructions, [Operation::ChooseNewStackTargets]
                    | [Operation::ChooseNewStackTargets, Operation::CopyStackItem {
                        source: crate::game::artifacts::instruction::StackCopySource::Target { slot: 0 },
                        target_mode: crate::game::artifacts::instruction::StackCopyTargetMode::Retarget,
                    }])
        }
        Operation::RedirectStackTargetToSource { optional } => {
            let carrier = match (&ability.kind, optional) {
                (AbilityKind::Triggered { event }, true) => matches!(event, TriggerEvent::SelfEnteredBattlefield)
                    || matches!(event.subscriptions(), [subscription]
                        if subscription.source == events::SourceRoster::Battlefield
                            && subscription.limit.is_none() && subscription.intervening.is_none()
                            && subscription.cardinality == events::Cardinality::EachMember
                            && matches!(&subscription.timing, events::Timing::Zone {
                                transition: events::ZoneTiming::Enter,
                                subject: events::SubjectRelation::Source, predicate,
                                token: None, mana_value_at_most: None, equipped: None,
                            } if *predicate == ObjectPredicate {
                                zones: vec![Zone::Battlefield], ..Default::default()
                            })),
                (AbilityKind::Activated { activation }, false) =>
                    activation.access == crate::game::artifacts::ActivationAccess::BattlefieldController
                        && activation.result == ActivationResult::Stack,
                _ => false,
            };
            catalog.schema_version() >= 6 && carrier && !ability.has_mode_shape()
                && target_groups.is_empty() && instructions == std::slice::from_ref(operation)
                && (matches!(targets, [TargetRequirement::StackSpellOrAbility {
                    exclude_self: true, predicate: None,
                }]) || *optional && targets == [TargetRequirement::single_target_instant_or_sorcery()])
        }
        Operation::ChangeSingleStackTarget => {
            use crate::game::events::SubjectRelation;
            let face_up = matches!(&ability.kind, AbilityKind::Triggered {
                event: TriggerEvent::Subscription(events::Subscription {
                    timing: events::Timing::TurnedFaceUp { subject: SubjectRelation::Source, .. },
                    ..
                }),
            });
            catalog.schema_version() >= 6 && (source || face_up)
                && target_groups.is_empty()
                && matches!(targets, [target] if target.is_single_stack_item())
                && instructions == [Operation::ChangeSingleStackTarget]
                && (!ability.has_mode_shape() || ability.single_mode_stack_change().is_some_and(|mode|
                    mode.targets.as_slice() == targets && mode.instructions.as_slice() == instructions))
        }
        Operation::ChangeSingleSpellTarget => source && catalog.schema_version() >= 6
            && target_groups.is_empty() && matches!(targets, [TargetRequirement::SingleTargetSpell])
            && (matches!(instructions, [Operation::ChangeSingleSpellTarget]
                | [Operation::ChangeSingleSpellTarget, Operation::LoseLifeForTargetSpellManaValue])
                || matches!(instructions, [payment] if payment.is_retarget_payment())),
        Operation::LoseLifeForTargetSpellManaValue => source && catalog.schema_version() >= 6
            && target_groups.is_empty() && matches!(targets, [TargetRequirement::SingleTargetSpell])
            && matches!(instructions, [Operation::ChangeSingleSpellTarget, Operation::LoseLifeForTargetSpellManaValue]),
        Operation::CopyStackItem {
            source: _,
            target_mode: _,
        } => catalog.schema_version() >= 6 && is_resolving_kind(&ability.kind),
        Operation::ExileSourceWithAttacker => {
            use crate::game::artifacts::{ActivationAccess, ActivationRequirements, Keyword, ManaColor};
            use crate::game::artifacts::object_predicate::CombatStateFilter;
            let AbilityKind::Activated { activation } = &ability.kind else {
                return Err(invalid_artifact("source and attacker exile requires a printed activation"));
            };
            let mut colored = [0; 6];
            colored[ManaColor::Red.index()] = 1;
            colored[ManaColor::Green.index()] = 1;
            let cost = &activation.cost;
            catalog.schema_version() == 6
                && activation.result == ActivationResult::Stack
                && activation.access == ActivationAccess::BattlefieldController
                && activation.timing == ActivationTiming::Priority
                && activation.requirements == ActivationRequirements::default()
                && activation.spend_restriction.is_none()
                && cost.mana.generic == 1 && cost.mana.colored == colored
                && cost.tap_source && !cost.untap_source && !cost.sacrifice_source
                && !cost.exile_source && !cost.discard_source
                && cost.life_payment == 0 && cost.energy_payment == 0
                && cost.loyalty_delta.is_none() && cost.crew_power.is_none()
                && cost.selected_cost.is_none() && cost.station.is_none()
                && !ability.has_mode_shape() && ability.costs.is_none() && target_groups.is_empty()
                && instructions == std::slice::from_ref(operation)
                && matches!(targets, [TargetRequirement::Object { predicate }]
                    if predicate == &ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_any: vec![CardType::Creature],
                        combat_state: Some(CombatStateFilter::AttackingActor),
                        keywords_none: vec![Keyword::Flying],
                        ..ObjectPredicate::default()
                    })
        }
        Operation::RestorePermanentControlToOwners =>
            catalog.schema_version() == 6
                && matches!(&ability.kind, AbilityKind::Triggered {
                    event: TriggerEvent::SagaChapter { chapter: 2 },
                })
                && !ability.has_mode_shape() && ability.costs.is_none()
                && targets.is_empty() && target_groups.is_empty()
                && instructions == std::slice::from_ref(operation),
        Operation::PhaseOutEquippedCreature => {
            use crate::game::artifacts::{ActivationAccess, ActivationRequirements, ManaColor};
            let AbilityKind::Activated { activation } = &ability.kind else {
                return Err(invalid_artifact("equipped phasing requires its printed stack activation"));
            };
            let mut colored = [0; 6];
            colored[ManaColor::White.index()] = 1;
            let cost = &activation.cost;
            catalog.schema_version() == 6
                && activation.access == ActivationAccess::BattlefieldController
                && activation.timing == ActivationTiming::Priority
                && activation.result == ActivationResult::Stack
                && activation.requirements == ActivationRequirements::default()
                && activation.spend_restriction.is_none()
                && cost.mana.generic == 1 && cost.mana.colored == colored
                && !cost.tap_source && !cost.untap_source && !cost.sacrifice_source
                && !cost.exile_source && !cost.discard_source
                && cost.life_payment == 0 && cost.energy_payment == 0
                && cost.crew_power.is_none() && cost.loyalty_delta.is_none()
                && cost.selected_cost.is_none() && cost.station.is_none()
                && !ability.has_mode_shape() && ability.costs.is_none()
                && targets.is_empty() && target_groups.is_empty()
                && instructions == std::slice::from_ref(operation)
        }
        Operation::PhaseOutTargetWhileSourceControlled =>
            catalog.schema_version() == 6
                && matches!(&ability.kind, AbilityKind::Triggered {
                    event: TriggerEvent::SagaChapter { chapter: 1 | 2 },
                })
                && !ability.has_mode_shape() && ability.costs.is_none()
                && target_groups.is_empty() && instructions == std::slice::from_ref(operation)
                && matches!(targets, [TargetRequirement::Object { predicate }]
                    if predicate == &ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_none: vec![CardType::Land],
                        exclude_source: true,
                        ..ObjectPredicate::default()
                    }),
        Operation::UntapAndHoldCreaturesWithTimeCounters =>
            catalog.schema_version() == 6
                && matches!(&ability.kind, AbilityKind::Triggered {
                    event: TriggerEvent::SelfEnteredBattlefield,
                })
                && !ability.has_mode_shape() && ability.costs.is_none()
                && targets.is_empty() && target_groups.is_empty()
                && instructions == std::slice::from_ref(operation),
        Operation::PhaseOutControlledLands => {
            use crate::game::artifacts::trigger::PlayerRelation;
            use crate::game::events::{Cardinality, SourceRoster, StepPlayer, Subscription, Timing};
            use crate::game::scheduler::Step;

            catalog.schema_version() == 6
                && !ability.has_mode_shape()
                && ability.costs.is_none()
                && targets.is_empty()
                && target_groups.is_empty()
                && instructions == std::slice::from_ref(operation)
                && matches!(&ability.kind, AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(Subscription {
                        source: SourceRoster::Battlefield,
                        timing: Timing::Step {
                            step: Step::Upkeep,
                            player: StepPlayer::Controller(PlayerRelation::Controller),
                            only_first_postcombat_main: false,
                        },
                        cardinality: Cardinality::EachMember,
                        limit: None,
                        intervening: None,
                    }),
                })
        }
        Operation::AirbendTargets { subjects } => {
            use crate::game::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};
            use crate::game::artifacts::instruction::AirbendSubjects;

            let entry = matches!(ability.kind, AbilityKind::Triggered {
                event: TriggerEvent::SelfEnteredBattlefield,
            });
            let base = ObjectPredicate { zones: vec![Zone::Battlefield], ..ObjectPredicate::default() };
            let any_creature = ObjectPredicate { types_any: vec![CardType::Creature], ..base.clone() };
            let nonland = ObjectPredicate { types_none: vec![CardType::Land], ..base };
            catalog.schema_version() == 6 && ability.costs.is_none()
                && match subjects {
                    AirbendSubjects::OptionalCreature => entry && !ability.has_mode_shape()
                        && targets.is_empty() && instructions == std::slice::from_ref(operation)
                        && (target_groups == [TargetGroup::new(TargetGroupId(0),
                            TargetRequirement::Creature, TargetCount::up_to(1))]
                            || target_groups == [TargetGroup::new(TargetGroupId(0),
                            TargetRequirement::Object { predicate: any_creature }, TargetCount::up_to(1))]),
                    AirbendSubjects::OtherCreature => entry && !ability.has_mode_shape()
                        && target_groups.is_empty() && instructions == std::slice::from_ref(operation)
                        && targets == [TargetRequirement::Object { predicate: ObjectPredicate {
                            exclude_source: true, ..any_creature
                        }}],
                    AirbendSubjects::OtherControlledNonlands => entry && !ability.has_mode_shape()
                        && targets.is_empty() && instructions == std::slice::from_ref(operation)
                        && target_groups == [TargetGroup::new(TargetGroupId(0),
                            TargetRequirement::Object { predicate: ObjectPredicate {
                                exclude_source: true, controller: ControllerRelation::ContextController, ..nonland
                            }}, TargetCount::AnyNumber { minimum: 0 })],
                    AirbendSubjects::Nonland => source && !ability.has_mode_shape()
                        && target_groups.is_empty() && targets == [TargetRequirement::Object { predicate: nonland }]
                        && matches!(instructions, [airbend, Operation::Draw { amount: 1 }] if airbend == operation),
                    AirbendSubjects::ControlledCreature => source && ability.modes.len() == 2
                        && !ability.allow_repeat_modes
                        && ability.mode_count.is_none_or(|count| count == 1)
                        && ability.min_modes.is_none_or(|count| count == 1)
                        && ability.max_modes.is_none_or(|count| count == 1)
                        && target_groups.is_empty() && instructions == std::slice::from_ref(operation)
                        && targets == [TargetRequirement::Object { predicate: ObjectPredicate {
                            controller: ControllerRelation::ContextController, ..any_creature
                        }}],
                }
        }
        Operation::PhaseOutTargets {} => {
            use crate::game::artifacts::action_targets::TargetGroup;
            let entry = matches!(ability.kind, AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield });
            catalog.schema_version() == 6 && (source || entry)
                && ability.modes.is_empty() && targets.is_empty()
                && instructions == std::slice::from_ref(operation)
                && target_groups == [TargetGroup::controlled_phase_out_group(entry)]
        }
        Operation::PhaseOutPermanent { target: _ } => {
            catalog.schema_version() >= 6 && is_resolving_kind(&ability.kind)
        }
        Operation::GoadCreatures { scope } => {
            use crate::game::artifacts::instruction::GoadCreatureScope;
            use crate::game::artifacts::{DamageDealtFilter, DamageRecipientFilter, DamageSourceRelation};
            use crate::game::events::{Cardinality, SourceRoster, SubjectRelation, Timing, ZoneTiming};
            catalog.schema_version() == 6 && instructions.len() == 1 && target_groups.is_empty()
                && match (scope, &ability.kind) {
                    (GoadCreatureScope::TargetPlayer, AbilityKind::Spell) if ability.has_mode_shape() =>
                        targets == [TargetRequirement::Player],
                    (GoadCreatureScope::Opponents, AbilityKind::Spell) =>
                        !ability.has_mode_shape() && targets.is_empty(),
                    (GoadCreatureScope::TargetPlayer, AbilityKind::Triggered {
                        event: TriggerEvent::Subscription(sub),
                    }) => targets == [TargetRequirement::Player]
                        && sub.source == SourceRoster::Battlefield && sub.cardinality == Cardinality::EachMember
                        && sub.limit.is_none() && sub.intervening.is_none()
                        && matches!(&sub.timing, Timing::Zone {
                            transition: ZoneTiming::Enter, subject: SubjectRelation::Any, predicate,
                            token: None, mana_value_at_most: None, equipped: None,
                        } if predicate == &ObjectPredicate {
                            zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController,
                            types_all: vec![CardType::Land], ..ObjectPredicate::default()
                        }),
                    (GoadCreatureScope::CombatDamageRecipient, AbilityKind::Triggered {
                        event: TriggerEvent::DamageDealtFiltered {
                            filter, batch: false, limit: None, intervening: None,
                        },
                    }) => targets.is_empty()
                        && matches!(filter.source_relation,
                            DamageSourceRelation::ControlledBySourceController
                                | DamageSourceRelation::SourceOrAttached)
                        && filter == &DamageDealtFilter {
                        combat_only: Some(true),
                        source_relation: filter.source_relation,
                        source_predicate: Some(ObjectPredicate {
                            zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
                            ..ObjectPredicate::default()
                        }),
                        recipient: DamageRecipientFilter::Player,
                        ..DamageDealtFilter::default()
                    },
                    _ => false,
                }
        }
        Operation::Goad {
            target: _,
            rest_of_game: _,
        } => catalog.schema_version() >= 6 && is_resolving_kind(&ability.kind),
        Operation::Detain { target: _ } => {
            catalog.schema_version() >= 6 && is_resolving_kind(&ability.kind)
        }
        Operation::DetainOpponentsNonlands { .. } => {
            catalog.schema_version() == 6 && targets.is_empty() && target_groups.is_empty()
                && instructions == std::slice::from_ref(operation)
                && matches!(&ability.kind, AbilityKind::Triggered { event }
                    if matches!(event, TriggerEvent::SelfEnteredBattlefield)
                        || matches!(event, TriggerEvent::Subscription(subscription)
                            if subscription.source == events::SourceRoster::Battlefield
                                && matches!(subscription.timing, events::Timing::Zone {
                                    transition: events::ZoneTiming::Enter,
                                    subject: events::SubjectRelation::Source,
                                    ..
                                })))
        }
        Operation::Suspect { target: _ } => {
            catalog.schema_version() >= 6 && is_resolving_kind(&ability.kind)
        }
        Operation::ManifestTopTwo | Operation::CloakTopFiveChooseTwo => {
            catalog.schema_version() >= 6 && targets.is_empty() && target_groups.is_empty()
                && instructions.len() == 1 && matches!(&ability.kind, AbilityKind::Spell)
        }
        Operation::ManifestHand | Operation::CloakTop => {
            catalog.schema_version() >= 6 && targets.is_empty() && target_groups.is_empty()
                && instructions.len() == 1 && stack_activation(&ability.kind)
        }
        Operation::ManifestTopWithCounters { .. } => {
            operation.validate()?;
            catalog.schema_version() >= 6 && source && targets.is_empty() && target_groups.is_empty()
        }
        Operation::ManifestDreadWithCounters { .. } => {
            operation.validate()?;
            catalog.schema_version() >= 6 && targets.is_empty() && target_groups.is_empty()
                && instructions == std::slice::from_ref(operation)
                && catalog.card_for_ability(&ability.id)
                    .is_some_and(|card| card.printed_room_faces().is_some())
                && matches!(ability.kind, AbilityKind::Triggered {
                    event: TriggerEvent::SelfRoomUnlocked { door: Some(_) }
                })
        }
        Operation::ManifestDreadAttachSource => {
            catalog.schema_version() >= 6 && targets.is_empty() && target_groups.is_empty()
                && catalog.face_for_ability(&ability.id).is_some_and(|card| card.subtypes.iter().any(|s| s.eq_ignore_ascii_case("equipment")))
                && matches!(ability.kind, AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield })
        }
        Operation::ManifestForTargetController { dread } => {
            catalog.schema_version() >= 6 && source && targets.len() == 1
                && (targets == [TargetRequirement::Creature]
                    || matches!(targets,[TargetRequirement::Object { predicate }] if battlefield_creature(predicate)))
                && target_groups.is_empty() && !ability.has_mode_shape()
                && match instructions {
                    [Operation::Exile { target: 0 }, manifest] if !dread => manifest == operation,
                    [Operation::DestructionBatch { batch }, manifest] if *dread =>
                        manifest == operation
                            && batch.recipients == (RecipientRef::AnnouncedTarget { slot: 0 })
                            && batch.regeneration == crate::game::artifacts::recipient::RegenerationPolicy::Allowed,
                    _ => false,
                }
        }
        Operation::ManifestTop
        | Operation::ManifestDread
        | Operation::ManifestTopAttachSourceAsAura => {
            catalog.schema_version() >= 6 && is_resolving_kind(&ability.kind)
        }
        Operation::KinshipReveal { followup } => {
            catalog.schema_version() >= 6
                && is_resolving_kind(&ability.kind)
                && (1..=3).contains(&followup.len())
        }
        Operation::Connive { card: crate::game::artifacts::ConniveCardRef::EquippedCombatDealer, .. } =>
            catalog.schema_version() >= 6 && targets.is_empty() && target_groups.is_empty()
                && !ability.has_mode_shape() && instructions == std::slice::from_ref(operation)
                && matches!(&ability.kind, AbilityKind::Triggered { event } if matches!(event.subscriptions(),
                    [sub] if sub.timing == crate::game::events::Timing::EquippedCombatDamageToPlayer)),
        Operation::Connive { .. } => {
            catalog.schema_version() >= 6 && is_resolving_kind(&ability.kind)
        }
        Operation::Discover {
            amount: AmountExpr::SourceStat { characteristic: crate::game::artifacts::quantity::EffectiveStat::Toughness,
                read: crate::game::artifacts::quantity::ObjectRead::CurrentOrDeparture },
            tapped_treasure_difference: None,
        } => {
            use crate::game::events::{SourceRoster, SubjectRelation, Timing, ZoneTiming};
            catalog.schema_version() >= 6 && targets.is_empty() && target_groups.is_empty()
                && !ability.has_mode_shape()
                && matches!(ability.instructions.as_slice(), [Operation::OptionalControlled { optional }]
                    if optional.actor == RecipientRef::Controller && optional.body.as_slice() == std::slice::from_ref(operation))
                && matches!(&ability.kind, AbilityKind::Triggered { event }
                    if matches!(event.subscriptions(),[subscription]
                        if subscription.source == SourceRoster::Battlefield && matches!(&subscription.timing,
                            Timing::Zone { transition:ZoneTiming::Dies, subject:SubjectRelation::Source,.. })))
        }
        Operation::Discover { tapped_treasure_difference, .. } => {
            catalog.schema_version() >= 6 && is_resolving_kind(&ability.kind)
                && tapped_treasure_difference.as_ref().is_none_or(|token| {
                    matches!(ability.kind, AbilityKind::Spell)
                        && targets.is_empty() && target_groups.is_empty() && !ability.has_mode_shape()
                        && instructions == std::slice::from_ref(operation)
                        && catalog.token(token).is_some_and(|definition| {
                            definition.token && definition.card_types == [CardType::Artifact]
                                && definition.subtypes == ["treasure"]
                        })
                })
        }
        Operation::ReturnOwnCommanderToHand
        | Operation::DrawAndLoseLifeByOwnedCommanderManaValue => {
            catalog.schema_version() >= 6
                && is_resolving_kind(&ability.kind)
                && targets.is_empty()
        }
        Operation::EncoreTokens => {
            catalog.schema_version() >= 6
                && targets.is_empty()
                && instructions.len() == 1
                && matches!(
                    &ability.kind,
                    AbilityKind::Activated { activation }
                        if activation.access
                            == crate::game::artifacts::activation::ActivationAccess::GraveyardOwner
                            && activation.timing == ActivationTiming::Sorcery
                            && activation.cost.exile_source
                            && activation.result == ActivationResult::Stack
                )
        }
        Operation::AddCountersToTargets {
            targets: slots,
            count,
            announced_target_count,
            ..
        } => {
            if matches!(
                count,
                crate::game::artifacts::instruction::MultiTargetCounterAmount::AnnouncedX
            ) {
                let declared_x = ability.costs.as_ref().is_some_and(|cost| cost.x_units > 0);
                if !source || !declared_x {
                    false
                } else if *announced_target_count && slots.is_empty() {
                    matches!(
                        target_groups,
                        [group]
                            if group.division.is_none()
                                && group.division_spec.is_none()
                                && matches!(
                                    group.count,
                                    crate::game::artifacts::action_targets::TargetCount::PaidAddon {
                                        slot,
                                        base: 1,
                                    } if ability.costs.as_ref().is_some_and(|cost| {
                                        cost.addons.iter().any(|addon| addon.slot == slot)
                                    })
                                )
                    )
                } else {
                    true
                }
            } else {
                true
            }
        }
        Operation::PrepareTarget { target } =>
            super::preparation::admitted_target(catalog, ability, targets, instructions, target_groups, *target),
        Operation::PrepareSource =>
            super::preparation::admitted_result(catalog, ability, targets, instructions, target_groups),
        Operation::ChooseGraveyardCardToZone { spec }
            if matches!(spec.destination, crate::game::artifacts::instruction::GraveyardReturnDestination::ExileWithLifeForType { .. }) =>
        {
            spec.validate()?;
            catalog.schema_version() >= 6
                && matches!(targets, [TargetRequirement::Player | TargetRequirement::OpponentPlayer])
                && target_groups.is_empty() && instructions == std::slice::from_ref(operation)
                && !ability.has_mode_shape()
                && matches!(&ability.kind, AbilityKind::Activated { activation }
                    if activation.access == crate::game::artifacts::ActivationAccess::BattlefieldController
                        && activation.result == ActivationResult::Stack)
        }
        Operation::ReanimateContextCardLki { transformed_entry: true, .. } => {
            instructions == std::slice::from_ref(operation)
                && targets.is_empty() && target_groups.is_empty()
                && super::super::death_returns::admits_tapped_transformed_self_return(catalog, ability)
        }
        Operation::ReanimateContextCardLki { return_as_enchantment, .. } => {
            catalog.schema_version() >= 6 && targets.is_empty() && target_groups.is_empty()
                && super::super::death_returns::has_death_binding(ability, *return_as_enchantment)
        }
        Operation::ReanimateAttachmentDeparture { transformed: false, .. } => {
            catalog.schema_version() >= 6 && targets.is_empty() && target_groups.is_empty()
                && super::super::death_returns::has_death_binding(ability, false)
        }
        Operation::ReanimateAttachmentDeparture { transformed: true, .. } => {
            instructions == ability.instructions.as_slice()
                && targets.is_empty() && target_groups.is_empty()
                && super::super::attached_permanent::admits_transformed_aura_return(catalog, ability)
        }
        Operation::CreateTokenCopyBatch { .. }
        | Operation::OfferModularCounterTransfer { target: _ }
        | Operation::OfferGraftCounterMovement
        | Operation::ChooseMyriadTokenDestinations
        | Operation::Extort
        | Operation::RecycleGraveyardsIntoLibraries { .. }
        | Operation::ReturnRandomGraveyardCards { .. }
        | Operation::GainClassLevel { .. }
        | Operation::CounterContextStack { .. }
        | Operation::SuspectSourceAttachment
        | Operation::SuspectSource
        | Operation::ClearSuspected { .. }
        | Operation::Endure { .. }
        | Operation::ReanimateControllerGraveyardTop { .. }
        | Operation::ReturnContextCardLkiToOwnerHand { .. }
        | Operation::ModifyTargets { .. }
        | Operation::ExileSourceAttachment { .. }
        | Operation::DestroySourceAttachment { .. }
        | Operation::TapSourceAttachment { .. }
        | Operation::AddCountersToAttached { .. }
        | Operation::SwitchPowerToughness { .. }
        | Operation::MultiplyStats { .. }
        | Operation::ChooseGraveyardCardToZone { .. }
        | Operation::RequireBlockingThisCombat { .. }
        | Operation::RemoveFromCombat { .. }
        | Operation::TapEventObject { .. }
        | Operation::ProhibitNextUntapEventObject { .. }
        | Operation::DestroyEventObject { .. }
        | Operation::PhaseOutSource
        | Operation::MoveEventCardToOwnerZone { .. }
        | Operation::Haunt { .. }
        | Operation::ExileDeathArrivals
        | Operation::ExileDeathArrivalsThenReturnTargetToHand { .. }
        | Operation::ShuffleTargetIntoLibraryThenOwnerDiscovers { .. }
        | Operation::ReanimateGraveyardTargetsWithSelfDamage
        | Operation::ExileDiscardedCardForPlay { .. }
        | Operation::CastTargetedGraveyardSpell { .. }
        | Operation::GrantCastPermission { .. }
        | Operation::ExileTopAndChooseForPlay { .. }
        | Operation::GrantSetDeclarationRestriction { .. }
        | Operation::DestroyAllWithFollowup { .. }
        | Operation::TapWhileSourceControlled { .. }
        | Operation::ClearSourceCountersThenUntap { .. }
        | Operation::AttachTargetEquipment { .. }
        | Operation::AttachTargetAuraOrEquipment
        | Operation::AttachTargetToEntry { .. }
        | Operation::AttachSourceToEntry
        | Operation::AttachEntryToTarget { .. } => {
            catalog.schema_version() >= 6 && is_resolving_kind(&ability.kind)
        }
        Operation::BoundedHandCast { .. } => {
            catalog.schema_version() == 6
                && is_resolving_kind(&ability.kind)
                && !ability.has_mode_shape()
                && crate::game::effects::bounded_hand_cast::admits_parent(operation, ability)
                && instructions.last() == Some(operation)
                && instructions.iter().filter(|op| matches!(op, Operation::BoundedHandCast { .. })).count() == 1
        }
        Operation::OfferManaForOpponentsIslands => {
            use crate::game::artifacts::trigger::PlayerRelation;
            use crate::game::events::{Cardinality, SourceRoster, StepPlayer, Timing};
            use crate::game::scheduler::Step;
            catalog.schema_version() >= 6 && targets == [TargetRequirement::OpponentPlayer]
                && instructions.len() == 1 && target_groups.is_empty() && ability.modes.is_empty()
                && matches!(&ability.kind, AbilityKind::Triggered {
                    event: TriggerEvent::Subscriptions(subs)
                } if subs.len() == 2 && [Step::PrecombatMain, Step::PostcombatMain].into_iter().all(|step|
                    subs.iter().any(|sub| sub.source == SourceRoster::Battlefield
                        && sub.cardinality == Cardinality::EachMember
                        && sub.limit.is_none() && sub.intervening.is_none()
                        && sub.timing == (Timing::Step {
                            step, player: StepPlayer::Controller(PlayerRelation::Controller),
                            only_first_postcombat_main: false,
                        }))))
        }
        Operation::ControllerHexproofUntilEndOfTurn => {
            catalog.schema_version() >= 6 && targets.is_empty()
                && matches!(ability.kind, AbilityKind::Spell)
        }
        Operation::DestroyByManaValue { bound, predicate } => {
            use crate::game::artifacts::instruction::SweepManaValue;
            catalog.schema_version() >= 6 && targets.is_empty() && target_groups.is_empty()
                && ability.modes.is_empty()
                && matches!(instructions, [Operation::DestroyByManaValue { .. }])
                && match (&ability.kind, bound) {
                    (AbilityKind::Triggered { event }, SweepManaValue::SourceCounter { .. }) =>
                        matches!(event.subscriptions(), [sub]
                            if sub.source == events::SourceRoster::Battlefield
                                && sub.cardinality == events::Cardinality::EachMember
                                && sub.limit.is_none() && sub.intervening.is_none()
                                && matches!(sub.timing, events::Timing::Step {
                                    step: crate::game::scheduler::Step::Draw | crate::game::scheduler::Step::End,
                                    player: events::StepPlayer::Controller(crate::game::artifacts::trigger::PlayerRelation::Controller),
                                    only_first_postcombat_main: false,
                                })),
                    (AbilityKind::Triggered { event }, SweepManaValue::CastSpell) =>
                        matches!(event, TriggerEvent::SpellCast { .. })
                            || event.subscriptions().iter().any(|sub|
                                matches!(sub.timing, events::Timing::SpellCast { .. })),
                    (AbilityKind::Spell, SweepManaValue::EqualPaidX) =>
                        ability.costs.as_ref().is_some_and(|cost| cost.x_units > 0),
                    (AbilityKind::Spell, SweepManaValue::AtMostPaidX) =>
                        ability.costs.as_ref().is_some_and(|cost|
                            cost.x_units > 0 || cost.has_announced_x_life()),
                    (AbilityKind::Activated { .. }, SweepManaValue::AtMostPaidX)
                        if super::amounts_and_damage::is_fixed_discard_x_activation(
                            ability, 1, crate::game::artifacts::ManaColor::Red,
                        ) => predicate == &ObjectPredicate {
                            zones: vec![Zone::Battlefield], types_all: vec![CardType::Artifact],
                            ..Default::default()
                        },
                    (AbilityKind::Activated { activation }, bound)
                        if activation.result == ActivationResult::Stack
                            && activation.cost.sacrifice_source => match bound {
                        SweepManaValue::ChargeCounters | SweepManaValue::FuseCounters => true,
                        SweepManaValue::EqualPaidX | SweepManaValue::AtMostPaidX =>
                            ability.costs.as_ref().is_some_and(|cost| matches!(cost.x_units, 1 | 2)),
                        SweepManaValue::CastSpell | SweepManaValue::SourceCounter { .. } => false,
                    },
                    _ => false,
                }
        }
        Operation::DestroyAttachedSet { scope } => {
            use crate::game::artifacts::instruction::AttachedDestructionScope as Scope;
            let single = matches!(instructions, [Operation::DestroyAttachedSet { .. }]);
            catalog.schema_version() >= 6 && target_groups.is_empty()
                && scope.accepts_targets(targets)
                && match scope {
                    Scope::EquipmentOnCreature => source && matches!(instructions, [
                        Operation::Damage { target: 0, amount: 5 },
                        Operation::DestroyAttachedSet { .. }
                    ]),
                    Scope::AurasOnLand => single
                        && super::predicates::is_attack_occurrence_binding(catalog.schema_version(), &ability.kind),
                    _ => source && single,
                }
        }
        Operation::ScheduleDelayedTrigger {
            timing, ability_id, bind_source,
            object_binding: Some(crate::game::artifacts::instruction::DelayedObjectBinding::SmallOwnedDeathArrival),
        } => {
            use crate::game::artifacts::instruction::{DelayedScheduleTiming, DelayedFixedObjectAction};
            catalog.schema_version() >= 6 && *bind_source
                && *timing == DelayedScheduleTiming::NextEndStep
                && instructions == std::slice::from_ref(operation)
                && targets.is_empty() && target_groups.is_empty() && !ability.has_mode_shape()
                && matches!(&ability.kind, AbilityKind::Triggered { event } if event.is_small_owned_death())
                && catalog.ability(ability_id).is_some_and(|ab|
                    matches!(ab.instructions.as_slice(), [Operation::OptionalControlled { optional }]
                        if optional.actor == RecipientRef::Controller
                        && matches!(optional.body.as_slice(), [Operation::ApplyDelayedReferredObject {
                            action: DelayedFixedObjectAction::ReturnWhileSourcePresent,
                        }])))
        }
        Operation::ScheduleDelayedTrigger {
            timing, ability_id, bind_source, object_binding: Some(binding),
        } if matches!(binding,
            crate::game::artifacts::instruction::DelayedObjectBinding::SourceDeathArrival
            | crate::game::artifacts::instruction::DelayedObjectBinding::EquippedCreatureDeathArrival
            | crate::game::artifacts::instruction::DelayedObjectBinding::ObservedCreatureDeathArrival
            | crate::game::artifacts::instruction::DelayedObjectBinding::PaidSacrificeArrival) =>
        {
            use crate::game::artifacts::instruction::{
                DelayedFixedObjectAction as Action, DelayedObjectBinding as Binding, DelayedScheduleTiming,
            };
            use crate::game::artifacts::cost::ObjectCost;
            use crate::game::artifacts::selected_cost::SourceRelation;
            let (carrier, action) = match binding {
                Binding::SourceDeathArrival => (
                    matches!(&ability.kind, AbilityKind::Triggered { event: TriggerEvent::Subscription(s) }
                        if s.source == events::SourceRoster::Battlefield
                            && s.cardinality == events::Cardinality::EachMember
                            && s.limit.is_none() && s.intervening.is_none()
                            && matches!(s.timing, events::Timing::Zone {
                                transition: events::ZoneTiming::PutIntoGraveyard,
                                subject: events::SubjectRelation::Source, ..
                            })),
                    Action::ReturnDeathArrivalToOwnerHand,
                ),
                Binding::ObservedCreatureDeathArrival => (
                    matches!(&ability.kind, AbilityKind::Triggered { event } if event.is_observed_death_owner_hand()),
                    Action::ReturnDeathArrivalToOwnerHand,
                ),
                Binding::EquippedCreatureDeathArrival => {
                    use events::death_observers::{DiesObserverFilter, DiesSubjectFilter};
                    let filter = DiesObserverFilter { subject: DiesSubjectFilter::AttachedToSource,
                        ..DiesObserverFilter::default() };
                    let equipped_creature = matches!(&ability.kind, AbilityKind::Triggered {
                        event: TriggerEvent::DiesObserverFiltered {
                            source: events::SourceRoster::Battlefield, filter: actual, intervening: None,
                        },
                    } if *actual == filter)
                        && catalog.card_for_ability(&ability.id).is_some_and(|card|
                            card.subtypes.iter().any(|subtype| subtype.eq_ignore_ascii_case("equipment")));
                    (equipped_creature, Action::ReturnDeathArrivalToOwnerBattlefield)
                }
                Binding::PaidSacrificeArrival => (
                    stack_activation(&ability.kind)
                        && ability.costs.as_ref().is_some_and(|cost| matches!(cost.objects.as_slice(),
                            [ObjectCost::Selected { term }] if term.is_sacrifice() && term.count == 1
                                && term.source_relation == SourceRelation::Another
                                && term.predicate.as_ref().is_some_and(|p| p.token == Some(false)
                                    && p.types_all == [CardType::Creature]))),
                    Action::ReturnSacrificeArrivalToOwnerBattlefield,
                ),
                _ => unreachable!(),
            };
            catalog.schema_version() >= 6 && carrier && !*bind_source
                && *timing == DelayedScheduleTiming::NextEndStep && instructions.len() == 1
                && targets.is_empty() && target_groups.is_empty()
                && catalog.ability(ability_id).is_some_and(|ab|
                    matches!(ab.instructions.as_slice(),
                        [Operation::ApplyDelayedReferredObject { action: actual }] if *actual == action))
        }
        Operation::SacrificeSourceByCurrentController => {
            catalog.schema_version() >= 6
                && targets.is_empty()
                && target_groups.is_empty()
                && ability.costs.is_none()
                && ability.modes.is_empty()
                && matches!(instructions, [Operation::SacrificeSourceByCurrentController])
                && matches!(&ability.kind, AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(subscription),
                } if *subscription == crate::game::artifacts::cast_permissions::evoke_entry_subscription())
        }
        Operation::SacrificeSourceForTokens { token, .. } => {
            use events::{Cardinality, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming};
            let controlled_death = matches!(&ability.kind, AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield, cardinality: Cardinality::EachMember,
                    intervening: None, limit: None,
                    timing: Timing::Zone {
                        transition: ZoneTiming::PutIntoGraveyard,
                        subject: SubjectRelation::Any, predicate,
                        token: None, mana_value_at_most: None, equipped: None,
                    },
                }),
            } if predicate.zones == [Zone::Battlefield]
                && predicate.controller == ControllerRelation::ContextController
                && (predicate.types_all == [CardType::Creature] || predicate.types_any == [CardType::Creature]));
            catalog.schema_version() >= 6 && targets.is_empty() && target_groups.is_empty()
                && !ability.has_mode_shape() && instructions == std::slice::from_ref(operation)
                && controlled_death
                && catalog.token(token).is_some_and(|definition| definition.abilities.is_empty())
        }
        Operation::SacrificeSourceForLandSearch { .. } => {
            operation.validate()?;
            catalog.schema_version() >= 6 && targets.is_empty() && target_groups.is_empty()
                && !ability.has_mode_shape() && instructions == std::slice::from_ref(operation)
                && matches!(&ability.kind, AbilityKind::Triggered { event }
                    if matches!(event, TriggerEvent::SelfEnteredBattlefield)
                        || matches!(event.subscriptions(), [sub]
                            if sub.source == events::SourceRoster::Battlefield
                                && sub.cardinality == events::Cardinality::EachMember
                                && sub.limit.is_none() && sub.intervening.is_none()
                                && matches!(sub.timing, events::Timing::Zone {
                                    transition: events::ZoneTiming::Enter,
                                    subject: events::SubjectRelation::Source, ..
                                })))
        }
        Operation::SacrificeSourceUnlessCastWith { .. } => {
            catalog.schema_version() >= 6 && targets.is_empty() && target_groups.is_empty()
                && ability.modes.is_empty() && instructions.len() == 1
                && matches!(&ability.kind, AbilityKind::Triggered { event }
                    if matches!(event, TriggerEvent::SelfEnteredBattlefield)
                        || event.subscriptions().iter().any(|sub| matches!(sub.timing,
                            events::Timing::Zone { transition: events::ZoneTiming::Enter,
                                subject: events::SubjectRelation::Source, .. })))
        }
        Operation::ApplyDelayedReferredObject {
            action: crate::game::artifacts::instruction::DelayedFixedObjectAction::SacrificeCreatedTokenGroup,
        } => {
            catalog.schema_version() == 6 && ability.is_created_group_sacrifice()
                && ability.id.strip_suffix(":delayed:0").and_then(|id| catalog.ability(id))
                    .and_then(|parent| parent.created_group_sacrifice_companion()).as_deref() == Some(ability.id.as_str())
        }
        Operation::ApplyDelayedReferredObject { .. } => {
            catalog.schema_version() >= 6
                && targets.is_empty()
                && matches!(
                    ability.kind,
                    AbilityKind::Triggered {
                        event: TriggerEvent::DelayedBoundary,
                    }
                )
        }
        Operation::NinjutsuEntry => {
            catalog.schema_version() >= 6
                && targets.is_empty()
                && crate::game::actions::ninjutsu::ability_is_ninjutsu(ability)
        }
        Operation::ReanimateSmallGraveyardCreaturesThenCounter => {
            catalog.schema_version() >= 6 && targets.is_empty() && !ability.has_mode_shape()
                && matches!(target_groups, [group] if group.is_up_to_two_own_small_graveyard_creatures())
                && instructions == std::slice::from_ref(operation)
                && matches!(&ability.kind, AbilityKind::Triggered { event }
                    if matches!(event.subscriptions(), [sub]
                        if sub.source == events::SourceRoster::Battlefield
                            && sub.cardinality == events::Cardinality::EachMember
                            && sub.limit.is_none() && sub.intervening.is_none()
                            && sub.timing == (events::Timing::Step {
                                step: crate::game::scheduler::Step::Upkeep,
                                player: events::StepPlayer::Controller(crate::game::artifacts::trigger::PlayerRelation::Controller),
                                only_first_postcombat_main: false,
                            })))
        }
        Operation::ReanimateOpposingGraveyardCohort => {
            use crate::game::artifacts::action_targets::TargetGroup;
            catalog.schema_version() == 6 && !ability.has_mode_shape() && targets.is_empty()
                && target_groups == [TargetGroup::opposing_graveyard_creatures_per_owner()]
                && instructions == [Operation::ReanimateOpposingGraveyardCohort]
                && matches!(ability.kind, AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield })
        }
        Operation::ReanimateObservedDeathWithForm { form } => {
            use crate::game::artifacts::instruction::ReanimatedForm;
            use crate::game::events::death_observers::DiesObserverFilter;
            catalog.schema_version() == 6 && *form == ReanimatedForm::BlackZombie
                && targets.is_empty() && target_groups.is_empty() && !ability.has_mode_shape()
                && instructions == std::slice::from_ref(operation)
                && matches!(&ability.kind, AbilityKind::Triggered { event: TriggerEvent::DiesObserverFiltered {
                    source:events::SourceRoster::Battlefield, filter, intervening:None,
                }} if *filter == DiesObserverFilter {
                    require_creature:true, source_dealt_damage_this_turn:true, ..Default::default()
                })
        }
        Operation::ReanimateWithForm { target, form } =>
            super::reanimated_forms::admits(catalog, ability, targets, instructions, target_groups, *target, *form),
        Operation::ReanimateOwnCreatureWithRider { rider } =>
            super::super::reanimation_riders::admitted(catalog, ability, targets, instructions, target_groups, operation, *rider),
        Operation::ReanimateTargetToOwner { target } => {
            let fixed_activation = targets.len() == 1 && target_groups.is_empty()
                && matches!(&ability.kind, AbilityKind::Activated { activation }
                    if activation.access == crate::game::artifacts::ActivationAccess::BattlefieldController
                        && activation.result == ActivationResult::Stack);
            let optional_combat = targets.is_empty()
                && matches!(target_groups, [group] if group.is_optional_nonland_graveyard_permanent())
                && matches!(&ability.kind, AbilityKind::Triggered { event }
                    if matches!(event.subscriptions(), [sub]
                        if sub.source == events::SourceRoster::Battlefield
                            && sub.cardinality == events::Cardinality::EachMember
                            && sub.limit.is_none() && sub.intervening.is_none()
                            && sub.timing == (events::Timing::SelfCombatDamage {
                                recipient: events::SelfCombatDamageRecipient::PlayerOrBattle,
                                opponents_only: false,
                            })));
            catalog.schema_version() >= 6 && *target == 0 && !ability.has_mode_shape()
                && instructions == std::slice::from_ref(operation)
                && (fixed_activation || optional_combat)
        }
        Operation::ReanimateThenGainToughness => {
            catalog.schema_version() >= 6
                && matches!(ability.kind, AbilityKind::Triggered {
                    event: TriggerEvent::SelfClassLevelChanged { level: 3 }
                })
                && catalog.face_for_ability(&ability.id)
                    .is_some_and(|face| face.subtypes.iter().any(|subtype| subtype == "class"))
                && instructions == std::slice::from_ref(operation)
                && targets.len() == 1 && target_groups.is_empty() && !ability.has_mode_shape()
        }
        Operation::ReanimateWithFollowup { target, .. } => {
            catalog.schema_version() >= 6
                && is_resolving_kind(&ability.kind)
                && targets.len() == 1
                && *target == 0
        }
        Operation::ChooseAttackingTokenDestinations {
            cleanup: Some(crate::game::artifacts::instruction::TokenCleanup::SacrificeCreatedGroupAtEndStep),
            source, ..
        } => {
            use crate::game::artifacts::{ManaColor, instruction::AttackingTokenSource};
            catalog.schema_version() == 6 && instructions == std::slice::from_ref(operation)
                && !ability.has_mode_shape()
                && matches!(source, AttackingTokenSource::Fixed { token } if catalog.token_at_instruction_root(
                    token, &ability.id, 0,
                ).is_some_and(|definition|
                    definition.name == "Warrior"
                    && definition.card_types == [CardType::Creature] && !definition.legendary
                    && definition.subtypes == ["warrior"] && definition.colors == [ManaColor::Red]
                    && definition.power == Some(1) && definition.toughness == Some(1)
                    && definition.keywords.is_empty() && definition.abilities.is_empty()))
                && ability.created_group_sacrifice_companion()
                    .and_then(|id| catalog.ability(&id)).is_some_and(|child| child.is_created_group_sacrifice())
        }
        Operation::ChooseAttackingTokenDestinations {
            source,
            destination_scope,
            declared_defender_token,
            other_attacker_token_result,
            ..
        } => {
            catalog.schema_version() >= 6
                && is_resolving_kind(&ability.kind)
                && !declared_defender_token
                && !other_attacker_token_result
                && matches!(
                    destination_scope,
                    crate::game::artifacts::instruction::AttackDestinationScope::ChooseAnyDefender
                        | crate::game::artifacts::instruction::AttackDestinationScope::EachOpponentPlayer
                        | crate::game::artifacts::instruction::AttackDestinationScope::EachOpponentOrTheirPlaneswalker
                )
                && match source {
                    crate::game::artifacts::instruction::AttackingTokenSource::Fixed { .. } => true,
                    crate::game::artifacts::instruction::AttackingTokenSource::CopyOf {
                        target,
                        ..
                    } => targets.get(usize::from(*target)).is_some_and(|requirement| {
                        is_permanent_target_requirement(requirement, catalog.schema_version())
                    }),
                }
        }
        Operation::SetTargetBasicLandType { .. } => {
            operation.validate()?;
            zone_changes::set_target_basic_land_type(
                catalog, ability, targets, instructions, target_groups, operation,
            )
        }
        Operation::ChooseBasicLandType {
            choices: _,
            targets: land_targets,
        } => {
            catalog.schema_version() >= 6
                && is_resolving_kind(&ability.kind)
                && match land_targets {
                    crate::game::artifacts::instruction::BasicLandTypeTargetSet::Target0 => {
                        targets.first().is_some_and(|requirement| {
                            matches!(
                                requirement,
                                TargetRequirement::Object { predicate }
                                    if predicate.zones == [crate::game::state::Zone::Battlefield]
                                        && (predicate.types_all.contains(&crate::game::artifacts::CardType::Land)
                                            || predicate.types_any == [crate::game::artifacts::CardType::Land])
                            )
                        })
                    }
                    crate::game::artifacts::instruction::BasicLandTypeTargetSet::ControlledLands => {
                        targets.is_empty()
                    }
                }
        }
        Operation::ChooseCreatureType {
            excluded: _,
            effect,
        } => {
            catalog.schema_version() >= 6
                && is_resolving_kind(&ability.kind)
                && match effect {
                    CreatureTypeChoiceEffect::SetSubtypes {
                        targets: CreatureTypeTargetSet::Target0,
                    } => targets.first().is_some_and(|requirement| {
                        matches!(requirement, TargetRequirement::Creature)
                            || matches!(requirement, TargetRequirement::Object { predicate } if battlefield_creature(predicate))
                    }),
                    CreatureTypeChoiceEffect::Result {
                        kind: ChosenCreatureTypeResult::TargetPlayerCreatureDrawAndLoss,
                        target_player: Some(player),
                    } => player.announced_slot().is_some_and(|slot| {
                        targets.get(slot).is_some_and(|requirement| {
                            matches!(
                                requirement,
                                TargetRequirement::Player | TargetRequirement::OpponentPlayer
                            )
                        })
                    }),
                    CreatureTypeChoiceEffect::Result {
                        kind: ChosenCreatureTypeResult::TargetPlayerCreatureDrawAndLoss,
                        target_player: None,
                    }
                    | CreatureTypeChoiceEffect::Result {
                        target_player: Some(_),
                        ..
                    }
                    | CreatureTypeChoiceEffect::Result {
                        kind: ChosenCreatureTypeResult::ControlledCreatureTreasure,
                        ..
                    } => false,
                    CreatureTypeChoiceEffect::TreasureForControlledCreatures { token } =>
                        targets.is_empty() && target_groups.is_empty() && !ability.has_mode_shape()
                            && instructions == std::slice::from_ref(operation)
                            && matches!(&ability.kind, AbilityKind::Triggered { event }
                                if matches!(event.subscriptions(), [sub]
                                    if sub.source == crate::game::events::SourceRoster::Battlefield
                                        && sub.cardinality == crate::game::events::Cardinality::EachMember
                                        && sub.limit.is_none() && sub.intervening.is_none()
                                        && sub.timing == crate::game::events::Timing::EquippedCombatDamageToPlayer))
                            && catalog.token(token).is_some_and(crate::game::artifacts::token::is_exact_treasure),
                    CreatureTypeChoiceEffect::SetSubtypes { .. }
                    | CreatureTypeChoiceEffect::ModifyMatching { .. }
                    | CreatureTypeChoiceEffect::Destroy { .. }
                    | CreatureTypeChoiceEffect::Result { .. }
                    | CreatureTypeChoiceEffect::ApnapGraveyardReturn => true,
                }
        }
        Operation::OfferOptionalPayment {
            cost: crate::game::artifacts::instruction::OptionalPaymentCost::PayLifeFromGain, ..
        } => catalog.schema_version() >= 6 && instructions == std::slice::from_ref(operation)
            && super::ordered_leaves::life_gain_draw_payment(ability),
        Operation::OfferOptionalPayment { payer: RecipientRef::AttackingPlayer, .. } =>
            instructions == std::slice::from_ref(operation)
                && combat_occurrences::attached_player_attack_reward(
                    catalog, ability, targets, target_groups, instructions,
                ),
        Operation::OfferOptionalPayment { payer, cost, mandatory, then_body, else_body }
            if matches!(&ability.kind, AbilityKind::Triggered { event: TriggerEvent::Subscription(sub) }
                if matches!(sub.timing, events::Timing::Echo)) =>
        {
            use crate::game::artifacts::instruction::OptionalPaymentCost;
            use crate::game::artifacts::object_predicate::SeatRelation;
            catalog.schema_version() >= 6 && targets.is_empty() && target_groups.is_empty()
                && instructions == std::slice::from_ref(operation) && !ability.has_mode_shape()
                && *payer == RecipientRef::Controller && !mandatory && then_body.is_empty()
                && else_body.as_slice() == [Operation::SacrificeSource]
                && matches!(cost, OptionalPaymentCost::Discard { predicate, amount: 1 }
                    if *predicate == ObjectPredicate { zones: vec![Zone::Hand],
                        owner:Some(SeatRelation::ContextController), known_to_actor:Some(true),
                        ..ObjectPredicate::default() })
        }
        Operation::Echo { price } => {
            instructions.len() == 1
                && targets.is_empty()
                && (price.generic != 0 || price.colored != [0; 6])
                && matches!(&ability.kind, AbilityKind::Triggered { event: TriggerEvent::Subscription(subscription) }
                    if matches!(subscription.timing, events::Timing::Echo)
                        && subscription.source == events::SourceRoster::Battlefield
                        && subscription.cardinality == events::Cardinality::EachMember)
        }
        Operation::SelectFromHand { instruction: instruction @ (
            crate::game::artifacts::HandSelection::PutLandWithSubtypeLife { .. }
                | crate::game::artifacts::HandSelection::PutLandCountBoundedPermanentTapped
        ) } => {
            zone_changes::draw_then_put_from_hand(
                catalog, ability, targets, instructions, target_groups, operation, instruction,
            )
        }
        Operation::SelectFromHand {
            instruction: crate::game::artifacts::HandSelection::PutCreatureOrSpacecraftWithLandCounters,
        } => catalog.schema_version() >= 6 && stack_activation(&ability.kind)
            && targets.is_empty() && target_groups.is_empty()
            && instructions.len() == 1 && instructions.first() == Some(operation),
        Operation::SelectFromHand { instruction } => {
            instruction.is_closed()
                && (source
                    || matches!(ability.kind, AbilityKind::Triggered { .. })
                    || (catalog.schema_version() >= 6 && stack_activation(&ability.kind)))
        }
        Operation::DrawBySelfCombatD20 | Operation::GrantUnlimitedHandSizeForGame => {
            catalog.schema_version() == 6 && targets.is_empty() && target_groups.is_empty()
                && !ability.has_mode_shape()
                && (matches!(instructions,[Operation::DrawBySelfCombatD20,Operation::GrantUnlimitedHandSizeForGame])
                    && super::super::token_die::admits_self_combat_draw(ability)
                    || source && matches!(instructions,[Operation::DrawAmount { .. },Operation::GrantUnlimitedHandSizeForGame]))
        }
        Operation::CreateTokensFromD20 { token, result } => {
            super::super::token_die::admits(
                catalog, ability, targets, instructions, target_groups, operation, token, *result,
            )
        }
        Operation::CreateFoodByPaidToughness { token, .. } => {
            operation.validate()?;
            tokens::food_for_paid_toughness(
                catalog, ability, targets, instructions, target_groups, operation, token,
            )
        }
        Operation::CreateTokenAmount {
            token,
            amount: AmountExpr::PublicQuery { quantity, read },
            recipient, tapped, attacking, cleanup,
        } if quantity.domain == crate::game::artifacts::quantity::QueryDomain::ControllerExperienceCounters => {
            use crate::game::artifacts::ManaColor;
            use crate::game::artifacts::quantity::{ObjectRead, QueryReduction};
            use crate::game::artifacts::trigger::PlayerRelation;
            use crate::game::events::{Cardinality, SourceRoster, StepPlayer, Subscription, Timing};
            use crate::game::scheduler::Step;
            catalog.schema_version() == 6 && !ability.has_mode_shape() && ability.costs.is_none()
                && targets.is_empty() && target_groups.is_empty()
                && instructions == std::slice::from_ref(operation)
                && *read == ObjectRead::Current && quantity.reduction == QueryReduction::Count
                && quantity.predicate == ObjectPredicate::default()
                && recipient.is_none() && !*tapped && !*attacking && cleanup.is_none()
                && matches!(&ability.kind, AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(Subscription {
                        source: SourceRoster::Battlefield,
                        timing: Timing::Step {
                            step: Step::Upkeep, player: StepPlayer::Controller(PlayerRelation::Controller),
                            only_first_postcombat_main: false,
                        },
                        cardinality: Cardinality::EachMember, limit: None, intervening: None,
                    })
                })
                && catalog.token_at_instruction_root(token, &ability.id, 0).is_some_and(|token| {
                    token.name == "Ally Token" && token.card_types == [CardType::Creature]
                        && token.subtypes == ["ally"] && token.colors == [ManaColor::White]
                        && token.power == Some(1) && token.toughness == Some(1)
                        && token.keywords.is_empty() && token.abilities.is_empty() && !token.legendary
                })
        }
        Operation::CreateTokenAmount {
            amount: AmountExpr::Captured(BoundAmountRef::TargetCharacteristic {
                slot, characteristic: crate::game::artifacts::quantity::PaidObjectCharacteristic::ManaValue,
            }), recipient, ..
        } => {
            catalog.schema_version() >= 6 && source && *slot == 0 && target_groups.is_empty()
                && !ability.has_mode_shape() && matches!(targets, [target] if target.is_battlefield_object())
                && matches!(recipient, None | Some(RecipientRef::Controller))
                && match instructions {
                    [Operation::Exile { target: 0 }, create] => create == operation,
                    [Operation::DestructionBatch { batch }, create] => create == operation
                        && batch.recipients == (RecipientRef::AnnouncedTarget { slot: 0 }),
                    _ => false,
                }
        }
        Operation::LockControllerLifeTotalUntilEndOfTurn => {
            use crate::game::artifacts::Keyword;
            use crate::game::layers::Modifier;
            catalog.schema_version() >= 6 && source && !ability.has_mode_shape()
                && targets.is_empty() && target_groups.is_empty()
                && matches!(instructions, [
                    Operation::LockControllerLifeTotalUntilEndOfTurn,
                    Operation::ModifySelection { predicate, modifier },
                ] if *predicate == (ObjectPredicate { zones: vec![Zone::Battlefield],
                    controller: ControllerRelation::ContextController, ..Default::default()
                }) && (modifier.keywords == [Keyword::Hexproof, Keyword::Indestructible]
                    || modifier.keywords == [Keyword::Indestructible, Keyword::Hexproof])
                    && *modifier == (Modifier { keywords: modifier.keywords.clone(), ..Default::default() }))
        }
        Operation::DamageNonbasicDestroyTargetController { .. } => {
            use crate::game::artifacts::recipient::{DestructionBatch, RegenerationPolicy};
            let target = TargetRequirement::Object { predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield], types_any: vec![CardType::Land], subtypes_none: vec!["swamp".into()],
                ..Default::default()
            }};
            catalog.schema_version() >= 6 && source && !ability.has_mode_shape() && target_groups.is_empty()
                && targets == [target]
                && matches!(instructions, [
                    Operation::DestructionBatch { batch: DestructionBatch {
                        recipients: RecipientRef::AnnouncedTarget { slot:0 }, regeneration: RegenerationPolicy::Allowed,
                    }},
                    Operation::DamageNonbasicDestroyTargetController { amount: 2 },
                ])
        }
        Operation::GainLifeFromDestroyTargetSubtype { .. } => {
            use crate::game::artifacts::recipient::{DestructionBatch, RegenerationPolicy};
            catalog.schema_version() >= 6 && source && !ability.has_mode_shape() && target_groups.is_empty()
                && (targets == [TargetRequirement::Creature]
                    || matches!(targets, [TargetRequirement::Object { predicate }] if battlefield_creature(predicate)))
                && matches!(instructions, [
                    Operation::DestructionBatch { batch: DestructionBatch {
                        recipients: RecipientRef::AnnouncedTarget { slot:0 }, regeneration: RegenerationPolicy::Allowed,
                    }}, gain,
                ] if gain == operation)
        }
        Operation::GainLifeAmount { amount, recipient } => {
            let creature_target = targets == [TargetRequirement::Creature]
                || matches!(targets, [TargetRequirement::Object { predicate }] if battlefield_creature(predicate));
            if catalog.schema_version() == 6
                && crate::game::artifacts::target_plan::admits_optional_exile_power_life(ability, targets, target_groups)
                && instructions == crate::game::artifacts::target_plan::optional_exile_power_life_body()
                && instructions.get(1) == Some(operation)
            {
                return Ok(());
            }
            let swords_shape = source
                && matches!(
                    instructions,
                    [
                        Operation::Exile { target: 0 },
                        Operation::GainLifeAmount {
                            amount: AmountExpr::Captured(BoundAmountRef::PriorZoneTargetStat {
                                slot: 0,
                                characteristic:
                                    crate::game::artifacts::quantity::EffectiveStat::Power
                            }),
                            recipient: RecipientRef::TargetController { slot: 0 }
                        }
                    ]
                )
                && creature_target;
            let permanent_target = matches!(
                targets,
                [requirement] if is_permanent_target_requirement(requirement, catalog.schema_version())
            );
            let target_controller_life_v6 = catalog.schema_version() >= 6
                && (source || stack_activation(&ability.kind))
                && permanent_target
                && match instructions {
                    // V6 single-target destruction lowers to a batch. The controller
                    // is read from the surviving object or its departure receipt.
                    [
                        Operation::DestructionBatch { batch },
                        Operation::GainLifeAmount {
                            amount: AmountExpr::Fixed(fixed),
                            recipient: RecipientRef::TargetController { slot: 0 },
                        },
                    ] => source
                        && *fixed > 0
                        && target_groups.is_empty()
                        && batch.recipients == (RecipientRef::AnnouncedTarget { slot: 0 })
                        && batch.regeneration == crate::game::artifacts::recipient::RegenerationPolicy::Allowed,
                    [
                        Operation::Exile { target: 0 }
                            | Operation::Destroy { target: 0 }
                            | Operation::MoveToOwnerLibrary { target: 0, .. },
                        Operation::GainLifeAmount {
                            amount: AmountExpr::Fixed(fixed),
                            recipient: RecipientRef::TargetController { slot: 0 },
                        },
                    ] => *fixed > 0,
                    [
                        Operation::Exile { target: 0 }
                            | Operation::Destroy { target: 0 }
                            | Operation::MoveToOwnerLibrary { target: 0, .. },
                        Operation::GainLifeAmount {
                            amount: AmountExpr::Captured(BoundAmountRef::PriorZoneTargetStat {
                                slot: 0,
                                characteristic:
                                    crate::game::artifacts::quantity::EffectiveStat::Power
                                        | crate::game::artifacts::quantity::EffectiveStat::Toughness,
                            }),
                            recipient: RecipientRef::TargetController { slot: 0 },
                        },
                    ] => true,
                    _ => false,
                };
            let artifact_destroyed_value = catalog.schema_version() >= 6 && source
                && target_groups.is_empty()
                && matches!(targets, [TargetRequirement::Object { predicate }]
                    if predicate.zones == [Zone::Battlefield]
                        && (predicate.types_all == [CardType::Artifact] || predicate.types_any == [CardType::Artifact]))
                && matches!(instructions, [Operation::DestructionBatch { batch }, gain]
                    if gain == operation && batch.recipients == (RecipientRef::AnnouncedTarget { slot: 0 })
                        && batch.regeneration == crate::game::artifacts::recipient::RegenerationPolicy::Prohibited)
                && *recipient == (RecipientRef::TargetController { slot: 0 })
                && matches!(amount, AmountExpr::Captured(BoundAmountRef::TargetCharacteristic {
                    slot: 0, characteristic: crate::game::artifacts::quantity::PaidObjectCharacteristic::ManaValue,
                }));
            let destroy_owner_life = catalog.schema_version() >= 6
                && source
                && matches!(
                    instructions,
                    [
                        Operation::Destroy { target: 0 },
                        Operation::GainLifeAmount {
                            amount: AmountExpr::Fixed(amount),
                            recipient: RecipientRef::TargetOwner { slot: 0 }
                        }
                    ] if *amount > 0
                )
                && creature_target;
            let destroy_batch_owner_life = catalog.schema_version() >= 6
                && source
                && matches!(
                    instructions,
                    [
                        Operation::DestructionBatch { batch },
                        Operation::GainLifeAmount {
                            amount: AmountExpr::Fixed(amount),
                            recipient: RecipientRef::TargetOwner { slot: 0 }
                        }
                    ] if *amount > 0
                        && batch.recipients == RecipientRef::AnnouncedTarget { slot: 0 }
                )
                && creature_target;
            let v6_general = catalog.schema_version() >= 6
                && is_resolving_kind(&ability.kind)
                && *recipient == RecipientRef::Controller
                && !matches!(
                    amount,
                    AmountExpr::Captured(BoundAmountRef::PriorZoneTargetStat { .. })
                );
            let v6_announced_target = catalog.schema_version() >= 6
                && is_resolving_kind(&ability.kind)
                && *recipient == RecipientRef::AnnouncedTarget { slot: 0 }
                && targets.first().is_some_and(|requirement| {
                    matches!(
                        requirement,
                        TargetRequirement::Player | TargetRequirement::OpponentPlayer
                    )
                })
                && !matches!(
                    amount,
                    AmountExpr::Captured(BoundAmountRef::PriorZoneTargetStat { .. })
                );
            let received_damage_opponents = catalog.schema_version() >= 6
                && *recipient == RecipientRef::Opponents
                && matches!(amount, AmountExpr::Captured(BoundAmountRef::CommittedEventAmount))
                && targets.is_empty() && target_groups.is_empty()
                && instructions == std::slice::from_ref(operation)
                && matches!(&ability.kind, AbilityKind::Triggered { event }
                    if matches!(event, TriggerEvent::DamageDealtToSelf { combat: None })
                        || matches!(event.subscriptions(), [sub]
                            if sub.source == events::SourceRoster::Battlefield
                                && sub.cardinality == events::Cardinality::EachMember
                                && sub.limit.is_none() && sub.intervening.is_none()
                                && matches!(sub.timing, events::Timing::DamageDealtToSelf { combat: None })));
            let selected_players = catalog.schema_version() >= 6 && source && targets.is_empty()
                && !ability.has_mode_shape() && instructions == std::slice::from_ref(operation)
                && matches!((recipient, target_groups),
                    (RecipientRef::AnnouncedPlayerSet { group }, [domain])
                        if domain.id.0 == *group
                        && domain == &crate::game::artifacts::action_targets::TargetGroup::new(
                            domain.id, TargetRequirement::Player,
                            crate::game::artifacts::action_targets::TargetCount::AnyNumber { minimum: 0 }))
                && (matches!(amount, AmountExpr::Fixed(1..))
                    || matches!(amount, AmountExpr::PublicQuery { quantity, read: crate::game::artifacts::quantity::ObjectRead::Current }
                        if quantity.domain == crate::game::artifacts::quantity::QueryDomain::Battlefield
                            && quantity.reduction == crate::game::artifacts::quantity::QueryReduction::MaximumManaValue
                            && quantity.predicate == ObjectPredicate {
                                zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController,
                                ..Default::default()
                            }));
            let self_entry_all_players = catalog.schema_version() >= 6
                && matches!(&ability.kind, AbilityKind::Triggered {
                    event: crate::game::artifacts::TriggerEvent::SelfEnteredBattlefield,
                })
                && *recipient == RecipientRef::AllPlayers
                && matches!(amount, AmountExpr::Fixed(1..))
                && targets.is_empty() && target_groups.is_empty()
                && instructions == std::slice::from_ref(operation);
            let v6_context_player_opponents = catalog.schema_version() >= 6
                && matches!(ability.kind, AbilityKind::Triggered { .. })
                && *recipient == RecipientRef::ContextPlayerOpponents
                && !matches!(
                    amount,
                    AmountExpr::Captured(BoundAmountRef::PriorZoneTargetStat { .. })
                );
            let all_players = catalog.schema_version() >= 6 && source && target_groups.is_empty()
                && !ability.has_mode_shape() && *recipient == RecipientRef::AllPlayers
                && matches!(amount, AmountExpr::Fixed(1..))
                && ((targets.is_empty() && instructions == std::slice::from_ref(operation))
                    || (creature_target && matches!(instructions,
                        [Operation::Exile { target: 0 }, gain] if gain == operation)));
            let counter_life = catalog.schema_version() >= 6 && source
                && matches!(targets, [TargetRequirement::StackSpell { exclude_self: true, .. }])
                && matches!(recipient, RecipientRef::TargetController { slot: 0 })
                && matches!(amount, AmountExpr::Captured(BoundAmountRef::CounterTargetManaValue))
                && matches!(instructions, [Operation::CounterStackFollowup {
                    target: 0, follow_if_uncounterable: true, guard: None, body, ..
                }] if body.as_slice() == std::slice::from_ref(operation));
            let selected_table_life = catalog.schema_version() >= 6
                && *recipient == RecipientRef::AllPlayers && *amount == AmountExpr::Fixed(1)
                && targets.is_empty() && target_groups.is_empty()
                && instructions == std::slice::from_ref(operation)
                && exact_self_damage_table_life_modes(ability);
            let attached_player_attacker = catalog.schema_version() >= 6 && !ability.has_mode_shape()
                && *recipient == RecipientRef::OccurrenceController && *amount == AmountExpr::Fixed(1)
                && targets.is_empty() && target_groups.is_empty()
                && instructions == std::slice::from_ref(operation)
                && matches!(&ability.kind, AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(events::Subscription {
                        source: events::SourceRoster::Battlefield,
                        timing: events::Timing::Attack { subject: events::AttackSubject::AttackingAttachedPlayer },
                        cardinality: events::Cardinality::EachMember, limit: None, intervening: None,
                    })
                });
            attached_player_attacker || all_players || selected_table_life || counter_life || swords_shape
                || target_controller_life_v6
                || artifact_destroyed_value
                || destroy_owner_life
                || destroy_batch_owner_life
                || v6_general
                || v6_announced_target
                || v6_context_player_opponents
                || self_entry_all_players
                || received_damage_opponents
                || selected_players
        }
        Operation::Reanimate { .. }
            if targets == [TargetRequirement::below_death_mana_graveyard_creature()] =>
        {
            catalog.schema_version() >= 6 && target_groups.is_empty() && !ability.has_mode_shape()
                && instructions == [Operation::Reanimate { target: 0, entry_counter: None }]
                && matches!(&ability.kind, AbilityKind::Triggered {
                    event: TriggerEvent::DiesObserverFiltered {
                        source: events::SourceRoster::Battlefield, filter, intervening: None,
                    }
                } if *filter == events::death_observers::self_or_controlled_flying())
        }
        Operation::Reanimate { .. }
            if targets == [TargetRequirement::self_entry_spent_graveyard_card()] =>
        {
            use events::{Cardinality, SourceRoster, SubjectRelation, Timing, ZoneTiming};
            let self_entry = matches!(&ability.kind, AbilityKind::Triggered { event }
                if matches!(event, TriggerEvent::SelfEnteredBattlefield)
                    || matches!(event.subscriptions(), [sub]
                        if sub.source == SourceRoster::Battlefield
                            && sub.cardinality == Cardinality::EachMember
                            && sub.limit.is_none() && sub.intervening.is_none()
                            && matches!(&sub.timing, Timing::Zone {
                                transition: ZoneTiming::Enter, subject: SubjectRelation::Source,
                                predicate, token: None, mana_value_at_most: None, equipped: None,
                            } if *predicate == ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() })));
            catalog.schema_version() >= 6 && target_groups.is_empty() && !ability.has_mode_shape()
                && instructions == [Operation::Reanimate { target: 0, entry_counter: None }]
                && self_entry
        }
        Operation::Reanimate {
            entry_counter: None,
            ..
        } => {
            source
                || (catalog.schema_version() >= 6
                    && targets.len() == 1
                    && is_resolving_kind(&ability.kind))
                || (catalog.schema_version() >= 6
                    && stack_activation(&ability.kind)
                    && targets.is_empty()
                    && !ability.has_mode_shape()
                    && crate::game::artifacts::action_targets::TargetGroup::opposing_return_body(target_groups)
                        .is_some_and(|body| instructions == body.as_slice() && operation == &body[1]))
        }
        Operation::Reanimate {
            entry_counter: Some(counter),
            ..
        } => {
            source
                && if catalog.schema_version() >= 6 {
                    counter.count > 0
                } else {
                    counter.kind == crate::game::artifacts::CounterKind::PlusOnePlusOne
                        && counter.count == 1
                        && counter.required_type == CardType::Creature
                }
        }
        Operation::TapSelectionWhileSourceRemainsTapped { .. } => {
            operation.validate()?;
            catalog.schema_version() >= 6 && targets.is_empty() && target_groups.is_empty()
                && !ability.has_mode_shape() && ability.costs.is_none()
                && instructions == std::slice::from_ref(operation)
                && matches!(&ability.kind, AbilityKind::Activated { activation }
                    if activation.access == crate::game::artifacts::ActivationAccess::BattlefieldController
                        && activation.result == ActivationResult::Stack && activation.timing == ActivationTiming::Priority
                        && activation.cost.tap_source && !activation.cost.sacrifice_source
                        && !activation.cost.untap_source && !activation.cost.exile_source
                        && !activation.cost.discard_source && !activation.cost.has_non_mana_payment()
                        && activation.cost.mana.generic == 2 && activation.cost.mana.colored == [0;6]
                        && activation.requirements.is_empty() && activation.spend_restriction.is_none())
        }
        Operation::TapTarget { .. } | Operation::TapTargetWhileSourceRemainsTapped { .. } => {
            is_resolving_kind(&ability.kind)
        }
        Operation::CreaturePowerDamage {
            source: striker,
            recipient,
            mode,
        } => {
            let is_creature_req = |req: &TargetRequirement| {
                matches!(req, TargetRequirement::Creature)
                    || matches!(
                        req,
                        TargetRequirement::Object { predicate }
                            if battlefield_creature_or_subtype_v6(catalog.schema_version(), predicate)
                    )
            };
            let is_damageable_object_req = |req: &TargetRequirement| {
                is_creature_req(req)
                    || matches!(
                        req,
                        TargetRequirement::Planeswalker
                            | TargetRequirement::Battle
                            | TargetRequirement::CreatureOrPlaneswalker
                            | TargetRequirement::AnyTarget
                            | TargetRequirement::Player
                            | TargetRequirement::OpponentPlayer
                            | TargetRequirement::PlayerOrPlaneswalker
                            | TargetRequirement::OpponentPlayerOrPlaneswalker
                    )
                    || matches!(
                        req,
                        TargetRequirement::Object { predicate }
                            if battlefield_only(predicate)
                                && !predicate.types_any.is_empty()
                                && predicate.types_any.iter().all(|t| matches!(
                                    t,
                                    CardType::Creature | CardType::Planeswalker | CardType::Battle
                                ))
                    )
            };
            if catalog.schema_version() >= 6 {
                if !is_resolving_kind(&ability.kind) || instructions.is_empty() {
                    return Err(invalid_artifact(
                        "creature damage requires two distinct authored roles in one resolving ability",
                    ));
                }
                match ((*striker, *recipient), targets) {
                    ((0, 0), [only]) if *mode == CreatureDamageMode::OneSided => {
                        is_creature_req(only)
                    }
                    ((0, 1), [from, to]) => match mode {
                        CreatureDamageMode::OneSided => {
                            is_creature_req(from) && is_damageable_object_req(to)
                        }
                        CreatureDamageMode::DoublePower => source
                            && instructions.len() == 1
                            && target_groups.is_empty()
                            && matches!((from, to), (
                                TargetRequirement::Object { predicate: from },
                                TargetRequirement::Object { predicate: to },
                            ) if battlefield_creature(from)
                                && from.controller == ControllerRelation::ContextController
                                && to.controller == ControllerRelation::Opponent
                                && battlefield_only(to)
                                && (battlefield_creature(to)
                                    || to.types_any == [CardType::Creature, CardType::Planeswalker])),
                        CreatureDamageMode::Fight => is_creature_req(from) && is_creature_req(to),
                        CreatureDamageMode::TrampleExcess => matches!(
                            (from, to),
                            (
                                TargetRequirement::Object { predicate: from },
                                TargetRequirement::Object { predicate: to },
                            ) if battlefield_creature_or_subtype_v6(catalog.schema_version(), from)
                                && from.controller == ControllerRelation::ContextController
                                && to.zones == [Zone::Battlefield]
                                && to.controller == ControllerRelation::Opponent
                                && battlefield_creature_or_subtype_v6(catalog.schema_version(), to)
                        ),
                    },
                    _ => {
                        return Err(invalid_artifact(
                            "creature damage requires two distinct authored roles in one spell",
                        ));
                    }
                }
            } else {
                if !source || (*striker, *recipient) != (0, 1) || instructions.len() != 1 {
                    return Err(invalid_artifact(
                        "creature damage requires two distinct authored roles in one spell",
                    ));
                }
                matches!(targets, [
                    TargetRequirement::Object { predicate: from },
                    TargetRequirement::Object { predicate: to },
                ] if battlefield_creature(from)
                    && from.controller == ControllerRelation::ContextController
                    && to.zones == [Zone::Battlefield] && to.controller == ControllerRelation::Opponent
                    && match mode {
                        CreatureDamageMode::OneSided => to.types_any == [CardType::Creature, CardType::Planeswalker],
                        CreatureDamageMode::Fight => battlefield_creature(to),
                        CreatureDamageMode::DoublePower => false,
                        CreatureDamageMode::TrampleExcess => battlefield_creature(to),
                    })
            }
        }
        Operation::FightWithEnchantedCreature { target } => {
            use crate::game::artifacts::action_targets::{TargetCount, TargetGroupId};
            use crate::game::events::{Cardinality, SourceRoster, SubjectRelation, Timing, ZoneTiming};
            operation.validate()?;
            let self_entry = matches!(&ability.kind, AbilityKind::Triggered { event }
                if matches!(event, TriggerEvent::SelfEnteredBattlefield)
                    || matches!(event.subscriptions(), [sub]
                        if sub.source == SourceRoster::Battlefield && sub.cardinality == Cardinality::EachMember
                            && matches!(sub.timing, Timing::Zone {
                                transition: ZoneTiming::Enter, subject: SubjectRelation::Source, ..
                            })));
            let is_opposed_creature = |req: &TargetRequirement| matches!(req,
                TargetRequirement::Object { predicate }
                    if battlefield_creature(predicate) && predicate.controller == ControllerRelation::Opponent);
            catalog.schema_version() >= 6 && self_entry && !ability.has_mode_shape() && ability.costs.is_none()
                && match target {
                    Some(0) => target_groups.is_empty() && matches!(targets, [req] if is_opposed_creature(req))
                        && (instructions == std::slice::from_ref(operation)
                            || matches!(instructions, [Operation::OptionalControlled { optional }]
                                if optional.actor == RecipientRef::Controller
                                    && optional.body.as_slice() == std::slice::from_ref(operation))),
                    None => targets.is_empty() && instructions == std::slice::from_ref(operation)
                        && matches!(target_groups, [group] if group.id == TargetGroupId(0)
                            && group.count == TargetCount::up_to(1) && is_opposed_creature(&group.requirement)
                            && group.division.is_none() && group.division_spec.is_none()),
                    _ => false,
                }
        }
        Operation::TargetPowerToOtherCreaturesAndOpponents { .. } => {
            operation.validate()?;
            catalog.schema_version() >= 6 && source && !ability.has_mode_shape() && target_groups.is_empty()
                && instructions == std::slice::from_ref(operation)
                && matches!(targets, [TargetRequirement::Object { predicate }]
                    if battlefield_creature(predicate) && predicate.controller == ControllerRelation::ContextController)
        }
        Operation::CreatureCohortDamageToControllers { .. } => {
            operation.validate()?;
            catalog.schema_version() >= 6 && source && targets.is_empty() && target_groups.is_empty()
                && instructions == std::slice::from_ref(operation)
        }
        Operation::CreaturePowerDamageBy {
            source: crate::game::artifacts::instruction::PowerDamageParticipantRef::Source,
            recipient: crate::game::artifacts::instruction::PowerDamageParticipantRef::Target { slot: 0 },
            mode: CreatureDamageMode::OneSided,
        } if targets.iter().any(|target| matches!(target, TargetRequirement::AnyTarget)) => {
            catalog.schema_version() >= 6
                && matches!(targets, [TargetRequirement::AnyTarget])
                && target_groups.is_empty()
                && matches!(instructions, [single] if single == operation)
                && stack_activation(&ability.kind)
        }
        Operation::CreaturePowerDamageBy { .. }
            if targets.iter().any(|target| matches!(target, TargetRequirement::AnyTarget)) => false,
        Operation::CreaturePowerDamageBy {
            source: crate::game::artifacts::instruction::PowerDamageParticipantRef::Target { slot: 0 },
            recipient: crate::game::artifacts::instruction::PowerDamageParticipantRef::Source,
            mode: CreatureDamageMode::OneSided,
        } => {
            use crate::game::artifacts::instruction::PowerDamageParticipantRef;
            catalog.schema_version() >= 6
                && stack_activation(&ability.kind)
                && targets.len() == 1
                && target_groups.is_empty()
                && matches!(instructions, [
                    Operation::CreaturePowerDamageBy {
                        source: PowerDamageParticipantRef::Source,
                        recipient: PowerDamageParticipantRef::Target { slot: 0 },
                        mode: CreatureDamageMode::OneSided,
                    },
                    reverse,
                ] if reverse == operation)
        }
        Operation::DiscardHandsDrawGreatest => {
            catalog.schema_version() >= 6 && (source || stack_activation(&ability.kind))
                && targets.is_empty() && target_groups.is_empty() && !ability.has_mode_shape()
                && (matches!(instructions, [Operation::DiscardHandsDrawGreatest])
                    || (source && matches!(instructions,
                        [Operation::DiscardHandsDrawGreatest, Operation::EncodeCipher])))
        }
        Operation::DestroyForControllerTokens { token, destroyed_only, graveyard_only } => {
            use crate::game::artifacts::action_targets::TargetCount;
            let [group] = target_groups else {
                return Err(invalid_artifact("controller token creation requires one target group"));
            };
            catalog.schema_version() >= 6 && targets.is_empty() && !ability.has_mode_shape()
                && group.requirement.is_battlefield_object()
                && group.division.is_none() && group.division_spec.is_none()
                && catalog.token(token).is_some_and(|card| card.aura_enchant.is_none())
                && if *graveyard_only {
                    *destroyed_only && !group.distinct_controllers && !group.same_owner
                        && ability.costs.is_none()
                        && group.count == TargetCount::up_to(3)
                        && matches!(&group.requirement, TargetRequirement::Object { predicate }
                            if *predicate == (ObjectPredicate { zones: vec![Zone::Battlefield],
                                types_none: vec![CardType::Creature], ..Default::default() }))
                        && matches!(instructions, [Operation::OptionalControlled { optional }]
                            if optional.actor == RecipientRef::Controller
                                && optional.body == std::slice::from_ref(operation))
                        && (matches!(ability.kind, AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield })
                            || matches!(&ability.kind, AbilityKind::Triggered { event: TriggerEvent::Subscription(sub) }
                                if sub.source == events::SourceRoster::Battlefield
                                    && sub.cardinality == events::Cardinality::EachMember
                                    && sub.limit.is_none() && sub.intervening.is_none()
                                    && matches!(&sub.timing, events::Timing::Zone {
                                        transition: events::ZoneTiming::Enter,
                                        subject: events::SubjectRelation::Source,
                                        predicate, token:None, mana_value_at_most:None, equipped:None,
                                    } if *predicate == (ObjectPredicate {
                                        zones:vec![Zone::Battlefield], ..Default::default()
                                    }))))
                } else if instructions != std::slice::from_ref(operation) {
                    false
                } else if *destroyed_only {
                    source && group.count == (TargetCount::AnyNumber { minimum: 0 })
                        && matches!(&group.requirement, TargetRequirement::Creature
                            | TargetRequirement::Object { .. })
                        && !matches!(&group.requirement, TargetRequirement::Object { predicate }
                            if !battlefield_creature(predicate))
                } else {
                    matches!(ability.kind, AbilityKind::Triggered { .. })
                        && group.count == TargetCount::up_to(1)
                        && matches!(&group.requirement, TargetRequirement::Object { predicate }
                            if predicate.legendary == Some(true) || predicate.supertypes_all == ["legendary"])
                }
        }
        Operation::DestroyTargets { targets: slots, announced_target_count, .. } => {
            operation.validate()?;
            catalog.schema_version() >= 6 && is_resolving_kind(&ability.kind)
                && if *announced_target_count && slots.is_empty() {
                    targets.is_empty() && matches!(target_groups, [group]
                        if group.requirement.is_battlefield_object()
                            && group.division.is_none() && group.division_spec.is_none())
                } else {
                    target_groups.is_empty() && !slots.is_empty() && slots.iter().all(|slot|
                        targets.get(usize::from(*slot)).is_some_and(TargetRequirement::is_battlefield_object))
                }
        }
        Operation::CreaturePowerDamageBy {
            source: crate::game::artifacts::instruction::PowerDamageParticipantRef::Target { slot: 0 },
            recipient: crate::game::artifacts::instruction::PowerDamageParticipantRef::ControllerOfTarget { slot: 0 },
            mode: CreatureDamageMode::OneSided,
        } => {
            let any = ObjectPredicate { zones: vec![Zone::Battlefield], types_any: vec![CardType::Creature],
                tapped: Some(false), ..Default::default() };
            let all = ObjectPredicate { types_any: vec![], types_all: vec![CardType::Creature], ..any.clone() };
            catalog.schema_version() >= 6 && source && !ability.has_mode_shape()
                && target_groups.is_empty()
                && matches!(targets, [TargetRequirement::Object { predicate }] if *predicate == any || *predicate == all)
                && matches!(instructions, [Operation::TapTarget { target: 0 }, hit] if hit == operation)
        }
        Operation::CreaturePowerDamageBy {
            recipient: crate::game::artifacts::instruction::PowerDamageParticipantRef::ControllerOfTarget { .. }, ..
        } => false,
        Operation::CreaturePowerDamageBy {
            recipient: crate::game::artifacts::instruction::PowerDamageParticipantRef::Itself, ..
        } => {
            operation.validate()?;
            catalog.schema_version() >= 6 && source && !ability.has_mode_shape()
                && targets.is_empty() && target_groups.is_empty()
                && instructions == std::slice::from_ref(operation)
        }
        Operation::DoubleCountersOnTargets { announced_target_count: true, .. }
            if ability.costs.as_ref().is_some_and(|cost| cost.per_target_mana.is_some()) =>
        {
            return Err(invalid_artifact("per-target counter doubling requires one named counter and its sole group"));
        }
        Operation::CreaturePowerDamageBy { .. }
        | Operation::Station
        | Operation::Incubate { .. }
        | Operation::CreateTokenThenCounters { .. }
        | Operation::Earthbend { .. }
        | Operation::CreateTokenWithTemporaryHaste { .. }
        | Operation::RemoveAllTargetCounters { .. }
        | Operation::RemoveCounters { .. }
        | Operation::DoubleCountersOnTargets { .. }
        | Operation::MoveCounters {
            optional: false, ..
        }
        | Operation::CreateEmblem(..)
        | Operation::DamageWithDeathExile { .. }
        | Operation::LoseTargetPlayer
        | Operation::WinGame { .. }
        | Operation::SetLifeTotal { .. }
        | Operation::ExchangeLifeTotals { .. }
        | Operation::ExchangeLifeAndSourceCharacteristic { .. }
        | Operation::CopyUntilEndOfTurn { .. }
        | Operation::GrantNextSpellCostReduction { .. }
        | Operation::RestoreCreatureControlToOwners
        | Operation::ExchangePermanentControl { .. }
        | Operation::ChooseDamageSource { .. }
        | Operation::RevealColoredHandThenEffect { .. }
        | Operation::ChooseUntapLands { .. } => {
            if catalog.schema_version() < 6 {
                return Err(invalid_artifact(
                    "operation requires schema version 6+",
                ));
            }
            return Ok(());
        }
        Operation::GrantCastBenefits { benefits } => {
            crate::game::artifacts::instruction::validate_cast_benefits(benefits)?;
            catalog.schema_version() == 6
                && targets.is_empty() && target_groups.is_empty()
                && !ability.has_mode_shape() && instructions == std::slice::from_ref(operation)
                && match &ability.kind {
                    AbilityKind::Activated { activation } =>
                        activation.access == crate::game::artifacts::activation::ActivationAccess::BattlefieldController
                            && activation.result == ActivationResult::Stack,
                    AbilityKind::Triggered { .. } => true,
                    _ => false,
                }
        }
        Operation::ExileDeathForReflexive { .. } => {
            operation.validate()?;
            catalog.schema_version() >= 6 && super::predicates::is_self_death(&ability.kind)
                && targets.is_empty() && target_groups.is_empty()
                && matches!(instructions, [Operation::OptionalControlled { optional }]
                    if optional.actor == RecipientRef::Controller
                        && optional.body.as_slice() == std::slice::from_ref(operation))
        }
        Operation::ExileGraveyardGroupForCopies { copies } => {
            catalog.schema_version() >= 6
                && targets.is_empty()
                && !ability.has_mode_shape()
                && instructions == std::slice::from_ref(operation)
                && target_groups == [copies.target_group()]
                && super::zone_results::admits_graveyard_exile_copies(ability, *copies)
        }
        Operation::ExileGraveyardGroupForClue { token } => {
            use crate::game::artifacts::TargetGroup;
            catalog.schema_version() >= 6 && !ability.has_mode_shape() && targets.is_empty()
                && instructions == std::slice::from_ref(operation)
                && matches!(&ability.kind, AbilityKind::Triggered { event }
                    if super::zone_results::is_graveyard_clue_trigger(event))
                && target_groups == [TargetGroup::graveyard_cards_up_to(1)]
                && catalog.card(token).is_some_and(|definition| definition.subtypes == ["clue"]
                    && crate::game::artifacts::token::is_exact_ability_token_for_pack(definition, 6))
        }
        Operation::ExileGraveyardGroupWithLife { outcome } => {
            let closed = if *outcome == crate::game::artifacts::instruction::GraveyardExileLife::GainTwoIfCreatureOtherwiseBoostSource {
                matches!(&ability.kind, AbilityKind::Triggered { event }
                    if super::zone_results::is_graveyard_clue_trigger(event))
                    && target_groups.is_empty() && matches!(targets, [requirement]
                        if *requirement == TargetRequirement::AnyGraveyard {
                            predicate: ObjectPredicate { zones: vec![Zone::Graveyard], ..Default::default() },
                            maximum_mana_value: None,
                        } || *requirement == TargetRequirement::Object {
                            predicate: ObjectPredicate { zones: vec![Zone::Graveyard], ..Default::default() },
                        })
                    && matches!(instructions, [Operation::OptionalControlled { optional }]
                        if optional.actor == RecipientRef::Controller
                            && optional.body.as_slice() == std::slice::from_ref(operation))
            } else {
                targets.is_empty() && instructions == std::slice::from_ref(operation)
                    && outcome.matches_ability(&ability.kind)
                    && target_groups == [outcome.target_group()]
            };
            catalog.schema_version() >= 6 && !ability.has_mode_shape() && closed
        }
        Operation::ExileSameGraveyardThenDrain => {
            use crate::game::artifacts::action_targets::TargetGroup;
            catalog.schema_version() >= 6 && !ability.has_mode_shape() && targets.is_empty()
                && matches!(ability.kind, AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield })
                && instructions == std::slice::from_ref(operation)
                && target_groups == [TargetGroup::same_owner_graveyard_cards(2)]
        }
        Operation::ReturnDistinctOpponentPermanentsToHand => {
            use crate::game::artifacts::action_targets::TargetGroup;
            catalog.schema_version() >= 6 && !ability.has_mode_shape() && targets.is_empty()
                && matches!(&ability.kind, AbilityKind::Activated { activation }
                    if activation.cost.loyalty_delta.is_some()
                        && activation.access == crate::game::artifacts::ActivationAccess::BattlefieldController
                        && activation.result == ActivationResult::Stack)
                && instructions == std::slice::from_ref(operation)
                && target_groups == [TargetGroup::opposing_artifacts_and_creatures_per_controller()]
        }
        // This operation is synthesized only in the closed reflexive payload.
        Operation::ExileDistinctControllerTargets => false,
        Operation::UntapControlledCreaturesAfterDungeon => {
            catalog.schema_version() == 6 && targets.is_empty() && target_groups.is_empty()
                && !ability.has_mode_shape() && instructions == std::slice::from_ref(operation)
                && super::super::dungeon::untap::is_opponent_upkeep(&ability.kind)
        }
        Operation::TakeInitiative => {
            catalog.schema_version() == 6 && is_resolving_kind(&ability.kind)
                && !ability.has_mode_shape()
        }
        Operation::VentureIntoUndercity => {
            catalog.schema_version() == 6 && targets.is_empty() && target_groups.is_empty()
                && instructions == [Operation::VentureIntoUndercity]
                && catalog.initiative_program(false).is_some_and(|(_, expected)| expected == ability)
        }
        Operation::VentureIntoDungeon => {
            return Err(invalid_artifact(
                "dungeon progression requires complete admission of every reachable room",
            ));
        }
        Operation::DamageAmount { target: 0, amount: AmountExpr::Captured(BoundAmountRef::ReflexiveSacrificedCreaturePower { double_for_subtype }) } => {
            let pack = matches!(double_for_subtype, None);
            let valid = if pack {
                matches!(targets, [TargetRequirement::Creature])
                    || matches!(targets, [TargetRequirement::Object { predicate }]
                        if *predicate == ObjectPredicate { zones:vec![Zone::Battlefield],
                            types_any:vec![CardType::Creature], ..Default::default() })
            } else {
                matches!(double_for_subtype, Some(crate::game::artifacts::quantity::SacrificePowerSubtype::Giant)) && targets == [TargetRequirement::AnyTarget]
            };
            valid && catalog.schema_version() >= 6 && target_groups.is_empty() && !ability.has_mode_shape()
                && instructions == std::slice::from_ref(operation)
                && matches!(ability.instructions.as_slice(), [parent] if
                    matches!(parent.paid_creature_power_reflexive(), Some(Operation::ReflexiveTrigger { targets: child, body, .. })
                        if child == targets && body == instructions))
                && if pack {
                    occurrence_subscription(|timing| matches!(timing, events::Timing::Attack {
                        subject: events::AttackSubject::SourceWithMinTotalPower { minimum: 6 },
                    }))
                } else {
                    self_attack
                }
        }
        Operation::AddCountersAndCreatureSubtype { target: 0, subtype, placements } => {
            use crate::game::artifacts::instruction::{CounterKeyword, OptionalPaymentCost};
            use crate::game::artifacts::CombatStateFilter;
            let creature = ObjectPredicate {
                zones: vec![Zone::Battlefield], types_any: vec![CardType::Creature],
                combat_state: Some(CombatStateFilter::Attacking), ..Default::default()
            };
            catalog.schema_version() >= 6 && !ability.has_mode_shape() && target_groups.is_empty()
                && targets == [TargetRequirement::Object { predicate: creature }]
                && instructions == std::slice::from_ref(operation)
                && subtype == "angel"
                && *placements == [(CounterKind::PlusOnePlusOne, 2), (CounterKind::Keyword(CounterKeyword::Flying), 1)]
                && matches!(&ability.kind, AbilityKind::Triggered { event }
                    if matches!(event.subscriptions(), [sub] if sub.source == events::SourceRoster::Battlefield
                        && sub.cardinality == events::Cardinality::OneOrMore && sub.limit.is_none() && sub.intervening.is_none()
                        && matches!(sub.timing, events::Timing::Attack { subject: events::AttackSubject::Controlled })))
                && matches!(ability.instructions.as_slice(), [Operation::OfferOptionalPayment {
                    payer: RecipientRef::Controller, cost: OptionalPaymentCost::PayEnergy { amount: 3 },
                    mandatory: false, then_body, else_body,
                }] if else_body.is_empty() && matches!(then_body.as_slice(),
                    [Operation::ReflexiveTrigger { controller: RecipientRef::Controller, target_schema_present: true,
                        targets: child_targets, target_groups: child_groups, body, paid_x_binding: false, .. }]
                        if child_targets == targets && child_groups.is_empty() && body == instructions))
        }
        Operation::ReflexiveTrigger {
            targets: rt_targets,
            target_groups: rt_target_groups,
            body,
            ..
        } => {
            if catalog.schema_version() < 6 {
                return Err(invalid_artifact(
                    "operation requires schema version 6+",
                ));
            }
            let (eff_targets, eff_groups) =
                if !rt_targets.is_empty() || !rt_target_groups.is_empty() {
                    (rt_targets.as_slice(), rt_target_groups.as_slice())
                } else {
                    (targets, target_groups)
                };
            for op in body {
                validate_result_operands(catalog, ability, eff_targets, body, eff_groups, op)?;
            }
            return Ok(());
        }
        Operation::MoveCounters { optional: true, .. } => {
            return Err(invalid_artifact(
                "operation is not yet admitted by runtime effect execution",
            ));
        }
        _ => return Ok(()),
    };
    if catalog.schema_version() < 4 || !supported {
        return Err(invalid_artifact(
            "effect requires its exact V4 source, target roles, and ordered result body",
        ));
    }
    Ok(())
}

fn admit_conditional_combat_growth(
    catalog: &Catalog, ability: &AbilityDefinition, targets: &[TargetRequirement], instructions: &[Operation],
    target_groups: &[crate::game::artifacts::action_targets::TargetGroup], operation: &Operation,
) -> bool {
    use crate::game::artifacts::trigger::PlayerRelation;
    use crate::game::events::{Cardinality, SourceRoster, StepPlayer, Subscription, Timing};
    use crate::game::scheduler::Step;
    catalog.schema_version() == 6 && ability.costs.is_none() && !ability.has_mode_shape()
        && target_groups.is_empty() && instructions == std::slice::from_ref(operation)
        && matches!(targets, [TargetRequirement::Object { predicate }] if *predicate == ObjectPredicate {
            zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
            controller: ControllerRelation::ContextController, ..Default::default()
        })
        && matches!(ability.kind, AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield, cardinality: Cardinality::EachMember,
            limit: None, intervening: None,
            timing: Timing::Step { step: Step::BeginningCombat,
                player: StepPlayer::Controller(PlayerRelation::Controller), only_first_postcombat_main: false },
        }) })
}

fn admits_graveyard_aura_return(catalog: &Catalog, ability: &AbilityDefinition) -> bool {
    use crate::game::artifacts::{object_predicate::ManaValueFilter, recipient::OptionalControlled};
    let [Operation::OptionalControlled { optional: OptionalControlled { actor: RecipientRef::Controller, body } }]
        = ability.instructions.as_slice() else { return false; };
    let [Operation::ReturnGraveyardAuraAttached { minimum_mana_value }] = body.as_slice()
        else { return false; };
    let creature = ObjectPredicate {
        zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature], ..Default::default()
    };
    *minimum_mana_value > 0 && ability.costs.is_none() && !ability.has_mode_shape()
        && ability.targets.is_empty() && ability.target_groups.is_empty()
        && catalog.face_for_ability(&ability.id).and_then(|face| face.aura_enchant)
            .is_some_and(|enchant| enchant.player.is_none() && enchant.predicate.as_ref() ==
                Some(&ObjectPredicate { exclude_source: true, ..creature.clone() }))
        && matches!(&ability.kind, AbilityKind::Triggered {
            event: TriggerEvent::Subscription(events::Subscription {
                source: events::SourceRoster::Graveyard, cardinality: events::Cardinality::EachMember,
                limit: None, intervening: None,
                timing: events::Timing::Zone { transition: events::ZoneTiming::Enter,
                    subject: events::SubjectRelation::Any, token: None, mana_value_at_most: None,
                    equipped: None, predicate },
            })
        } if *predicate == ObjectPredicate {
            mana_value: Some(ManaValueFilter::AtLeast(*minimum_mana_value)), ..creature
        })
}

fn is_copy_protect_and_count_tokens(
    ability: &AbilityDefinition, targets: &[TargetRequirement], instructions: &[Operation], operation: &Operation,
) -> bool {
    use crate::game::artifacts::instruction::{CopySpecOrigin, TokenKeywordDuration};
    use crate::game::artifacts::quantity::{ObjectRead, QueryDomain, QueryReduction};
    use crate::game::artifacts::Keyword;
    use crate::game::layers::Modifier;
    let [TargetRequirement::Object { predicate: target }] = targets else { return false };
    let [Operation::CreateTokenCopy {
        target: 0, amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
        recipient: None | Some(RecipientRef::Controller), tapped: false, attacking: false,
        cleanup: None, origin: CopySpecOrigin::Target, copy_exception: None, temporary_keywords,
        keyword_duration: None | Some(TokenKeywordDuration::ZoneObject),
    }, middle @ Operation::ModifySelectionThroughNextTurn { predicate, modifier },
        Operation::GainLifeAmount { recipient: RecipientRef::Controller,
            amount: AmountExpr::PublicQuery { quantity, read: ObjectRead::Current } }] = instructions
    else { return false };
    let tokens = ObjectPredicate {
        zones: vec![Zone::Battlefield], token: Some(true),
        controller: ControllerRelation::ContextController, ..Default::default()
    };
    *target == tokens && *predicate == tokens && middle == operation && temporary_keywords.is_empty()
        && *modifier == (Modifier { keywords: vec![Keyword::Indestructible], ..Default::default() })
        && quantity.domain == QueryDomain::Battlefield && quantity.reduction == QueryReduction::Count
        && quantity.predicate == tokens
        && ability.costs.as_ref().is_some_and(|cost| cost.x_units == 2)
}

fn is_entry_attack_opponent_modifier(
    ability: &AbilityDefinition, instructions: &[Operation], operation: &Operation,
) -> bool {
    use crate::game::artifacts::object_predicate::SeatRelation;
    use crate::game::events::{AttackSubject, Cardinality, SourceRoster, SubjectRelation, Timing, ZoneTiming};
    use crate::game::layers::Modifier;
    let AbilityKind::Triggered { event } = &ability.kind else { return false };
    let subs = event.subscriptions();
    let [Operation::ModifySelectionThroughNextTurn { predicate, modifier }] = instructions else { return false };
    let expected = ObjectPredicate {
        zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
        excluded_controllers: vec![SeatRelation::ContextController], ..Default::default()
    };
    ability.has_mode_shape() && instructions == std::slice::from_ref(operation)
        && ability.modes.iter().any(|mode| mode.targets.is_empty() && mode.target_groups.is_empty()
            && mode.instructions.as_slice() == instructions)
        && subs.len() == 2 && subs.iter().all(|sub| sub.source == SourceRoster::Battlefield
            && sub.cardinality == Cardinality::EachMember && sub.limit.is_none() && sub.intervening.is_none())
        && subs.iter().any(|sub| matches!(sub.timing, Timing::Zone {
            transition: ZoneTiming::Enter, subject: SubjectRelation::Source, ..
        }))
        && subs.iter().any(|sub| matches!(sub.timing, Timing::Attack { subject: AttackSubject::Source }))
        && *predicate == expected && *modifier == (Modifier { power: -1, ..Default::default() })
}

#[test]
fn token_copy_followup_accepts_only_the_original_count_and_cohort() {
    use crate::game::artifacts::{fixture_ability, Keyword};
    use crate::game::artifacts::instruction::CopySpecOrigin;
    use crate::game::artifacts::quantity::{ObjectRead, QueryDomain, QueryQuantity, QueryReduction};
    use crate::game::layers::Modifier;
    let predicate = ObjectPredicate { zones: vec![Zone::Battlefield], token: Some(true),
        controller: ControllerRelation::ContextController, ..Default::default() };
    let copy = Operation::CreateTokenCopy {
        target: 0, amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
        recipient: None, tapped: false, attacking: false, cleanup: None, origin: CopySpecOrigin::Target,
        copy_exception: None, temporary_keywords: vec![], keyword_duration: None,
    };
    let protection = Operation::ModifySelectionThroughNextTurn {
        predicate: predicate.clone(),
        modifier: Modifier { keywords: vec![Keyword::Indestructible], ..Default::default() },
    };
    let life = Operation::GainLifeAmount {
        recipient: RecipientRef::Controller,
        amount: AmountExpr::PublicQuery {
            quantity: QueryQuantity { domain: QueryDomain::Battlefield, predicate: predicate.clone(),
                reduction: QueryReduction::Count },
            read: ObjectRead::Current,
        },
    };
    let targets = vec![TargetRequirement::Object { predicate }];
    let mut ability = fixture_ability("fixture:token_copy", AbilityKind::Spell, targets.clone(),
        vec![copy, protection.clone(), life]);
    ability.costs = Some(crate::game::artifacts::cost::CostSpec { x_units: 2, ..Default::default() });
    assert!(is_copy_protect_and_count_tokens(&ability, &targets, &ability.instructions, &protection));
    let mut underpriced = ability.clone();
    underpriced.costs.as_mut().unwrap().x_units = 1;
    assert!(!is_copy_protect_and_count_tokens(&underpriced, &targets, &underpriced.instructions, &protection));
    ability.instructions.swap(0, 1);
    assert!(!is_copy_protect_and_count_tokens(&ability, &targets, &ability.instructions, &protection));
}

#[test]
fn next_turn_opponent_mode_requires_both_self_occurrences() {
    use crate::game::artifacts::{ModeDefinition, fixture_ability};
    use crate::game::artifacts::cost::ModeId;
    use crate::game::artifacts::object_predicate::SeatRelation;
    use crate::game::events::{AttackSubject, Cardinality, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming};
    use crate::game::layers::Modifier;
    let subscription = |timing| Subscription {
        source: SourceRoster::Battlefield, cardinality: Cardinality::EachMember, timing,
        limit: None, intervening: None,
    };
    let enter = subscription(Timing::Zone {
        transition: ZoneTiming::Enter, subject: SubjectRelation::Source,
        predicate: ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() },
        token: None, mana_value_at_most: None, equipped: None,
    });
    let attack = subscription(Timing::Attack { subject: AttackSubject::Source });
    let effect = Operation::ModifySelectionThroughNextTurn {
        predicate: ObjectPredicate { zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
            excluded_controllers: vec![SeatRelation::ContextController], ..Default::default() },
        modifier: Modifier { power: -1, ..Default::default() },
    };
    let mut ability = fixture_ability("fixture:entry_or_attack", AbilityKind::Triggered {
        event: TriggerEvent::Subscriptions(vec![enter.clone(), attack]),
    }, vec![], vec![]);
    ability.modes = vec![
        ModeDefinition { id: ModeId(0), targets: vec![], target_groups: vec![], distinct_this_turn: false,
            instructions: vec![Operation::Draw { amount: 1 }] },
        ModeDefinition { id: ModeId(1), targets: vec![], target_groups: vec![], distinct_this_turn: false,
            instructions: vec![effect.clone()] },
    ];
    assert!(is_entry_attack_opponent_modifier(&ability, std::slice::from_ref(&effect), &effect));
    ability.kind = AbilityKind::Triggered { event: TriggerEvent::Subscription(enter) };
    assert!(!is_entry_attack_opponent_modifier(&ability, std::slice::from_ref(&effect), &effect));
}

/// A spell can create its flying tokens before taking the snapshot of the
/// non-Angel cohort. The derivative and both operands are bound to this body.
fn is_token_creation_then_nonangel_protection(
    catalog: &Catalog,
    ability: &AbilityDefinition,
    instructions: &[Operation],
    operation: &Operation,
) -> bool {
    use crate::game::artifacts::{Keyword, ManaColor};
    use crate::game::layers::Modifier;
    let [Operation::CreateToken {
        token, count: 2, recipient: None, tapped: false, attacking: false, cleanup: None,
    }, second @ Operation::ModifySelectionThroughNextTurn { predicate, modifier }] = instructions else {
        return false;
    };
    second == operation
        && *predicate == (ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Creature],
            controller: ControllerRelation::ContextController,
            subtypes_none: vec!["angel".into()],
            ..ObjectPredicate::default()
        })
        && *modifier == (Modifier { keywords: vec![Keyword::Indestructible], ..Modifier::default() })
        && catalog.token_at_instruction_root(token, &ability.id, 0).is_some_and(|token|
            token.card_types == [CardType::Creature]
                && token.subtypes.len() == 2
                && token.subtypes.iter().any(|name| name.eq_ignore_ascii_case("angel"))
                && token.subtypes.iter().any(|name| name.eq_ignore_ascii_case("warrior"))
                && token.colors == [ManaColor::White]
                && token.power == Some(4) && token.toughness == Some(4)
                && token.keywords == [Keyword::Flying]
                && token.abilities.is_empty() && !token.legendary)
}

fn admit_paid_aura_damage_result(
    catalog: &Catalog, ability: &AbilityDefinition, targets: &[TargetRequirement],
    instructions: &[Operation], groups: &[crate::game::artifacts::action_targets::TargetGroup],
    operation: &Operation,
) -> bool {
    use crate::game::artifacts::activation_requirements::{ActivationRequirements, SourceCounterCost};
    use crate::game::artifacts::instruction::{
        DamagePreventionKind, DamagePreventionMode, DamagePreventionSubject,
        DamageRedirectionScope, DamageRedirectionDestination,
    };
    use crate::game::artifacts::{ActivationAccess, ManaColor};
    let AbilityKind::Activated { activation } = &ability.kind else { return false };
    let cost = &activation.cost;
    if catalog.schema_version() < 6 || ability.costs.is_some() || ability.has_mode_shape()
        || !groups.is_empty() || instructions != std::slice::from_ref(operation)
        || activation.access != ActivationAccess::BattlefieldController
        || activation.result != ActivationResult::Stack || activation.timing != ActivationTiming::Priority
        || cost.reserves_source() || cost.has_non_mana_payment()
        || activation.spend_restriction.is_some()
        || !catalog.face_for_ability(&ability.id).is_some_and(|face| face.aura_enchant.is_some())
    { return false; }
    match operation {
        Operation::CreateDamagePreventionShield { subject: DamagePreventionSubject::EnchantedCreature,
            mode: DamagePreventionMode::Amount { amount: AmountExpr::Fixed(1) },
            damage_kind: DamagePreventionKind::Any, application_group: None, scope: None, aftermath: None,
        } => targets.is_empty() && !cost.costs_mana()
            && activation.requirements == ActivationRequirements {
                source_counter: Some(SourceCounterCost { counter: CounterKind::Healing, amount: 1, any_kind: false }),
                ..Default::default()
            },
        Operation::CreateDamageRedirection {
            scope: DamageRedirectionScope::Subject { subject: DamagePreventionSubject::EnchantedCreature },
            destination: DamageRedirectionDestination::Target { slot: 0 },
            maximum_damage: Some(1), consume_on_application: true,
        } => targets == [TargetRequirement::AnyTarget]
            && activation.requirements.is_empty()
            && cost.mana.generic == 1 && cost.mana.colored[ManaColor::White.index()] == 1
            && cost.mana.colored.into_iter().map(u32::from).sum::<u32>() == 1,
        _ => false,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::instruction::EventObjectRef;
    use crate::game::artifacts::recipient::RegenerationPolicy;
    use crate::game::artifacts::{
        CardDefinition, CardProvenance, CardType, ManaColor, ManaCost, fixture_catalog,
        fixture_catalog_v6,
    };

    #[test]
    fn destroy_event_object_requires_schema_v6_and_resolving_kind() {
        let pin = "3".repeat(64);
        let dummy = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: "31000000-0000-0000-0000-000000000001".into(),
            name: "Dummy Creature".into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: Some(2),
            toughness: Some(2),
            keywords: vec![],
            colors: vec![ManaColor::Black],
            color_identity: vec![ManaColor::Black],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0, 0, 1, 0, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: "31000000-0000-0000-0000-000000000001:spell".into(),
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
            }],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
            saga_final_chapter: None,
        };
        let op = Operation::DestroyEventObject {
            ref_kind: EventObjectRef::DamagedPermanent,
            regeneration: RegenerationPolicy::Allowed,
        };
        let ability = AbilityDefinition {
            id: "31000000-0000-0000-0000-000000000001:spell".into(),
            kind: AbilityKind::Spell,
            targets: Vec::new(),
            instructions: vec![op.clone()],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        };
        let v6 = fixture_catalog_v6(vec![dummy.clone()]).unwrap();
        let v3 = fixture_catalog(vec![dummy]).unwrap();
        assert!(
            validate_result_operands(&v6, &ability, &[], &ability.instructions, &[], &op).is_ok()
        );
        assert!(
            validate_result_operands(&v3, &ability, &[], &ability.instructions, &[], &op).is_err()
        );
    }

    #[test]
    fn occurrence_draw_requires_an_arrival_or_the_exact_optional_damage_body() {
        use crate::game::artifacts::{fixture_ability, damage_filter::{
            DamageDealtFilter, DamageRecipientFilter, DamageSourceRelation,
        }};
        use crate::game::artifacts::object_predicate::PowerBound;
        use crate::game::artifacts::recipient::OptionalControlled;
        use crate::game::events::{Cardinality, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming};
        let draw = Operation::DrawFor { amount: 1, recipient: RecipientRef::OccurrenceController };
        let arrival = TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield, cardinality: Cardinality::EachMember,
            limit: None, intervening: None,
            timing: Timing::Zone {
                transition: ZoneTiming::Enter, subject: SubjectRelation::Any,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
                    power: Some(PowerBound::AtLeast(4)), ..Default::default()
                },
                token: None, mana_value_at_most: None, equipped: None,
            },
        });
        let id = "40000000-0000-4000-8000-000000000007";
        let arrival_ability = fixture_ability(format!("{id}:arrival"), AbilityKind::Triggered { event: arrival },
            vec![], vec![draw.clone()]);
        let dealer = DamageDealtFilter {
            combat_only: Some(true),
            source_relation: DamageSourceRelation::Any,
            recipient: DamageRecipientFilter::Player,
            source_predicate: Some(ObjectPredicate {
                zones: vec![Zone::Battlefield], subtypes_any: vec!["sliver".into()], ..Default::default()
            }),
            ..DamageDealtFilter::default()
        };
        let optional = Operation::OptionalControlled {
            optional: OptionalControlled { actor: RecipientRef::OccurrenceController, body: vec![draw.clone()] },
        };
        let damage = fixture_ability(format!("{id}:damage"), AbilityKind::Triggered {
            event: TriggerEvent::DamageDealtFiltered {
                filter: dealer, batch: false, limit: None, intervening: None,
            },
        }, vec![], vec![optional]);
        let mut wrong_dealer = damage.clone();
        let AbilityKind::Triggered { event: TriggerEvent::DamageDealtFiltered { filter, .. } } = &mut wrong_dealer.kind
            else { unreachable!() };
        filter.combat_only = Some(false);
        let mut wrong_arrival = arrival_ability.clone();
        wrong_arrival.kind = wrong_dealer.kind.clone();
        let pin = "3".repeat(64);
        let card = CardDefinition {
            layout: Default::default(), secondary_face: None,
            id: id.into(), name: "Occurrence draw test".into(), card_types: vec![CardType::Enchantment],
            legendary: false, basic: false, snow: false, world: false, token: false,
            subtypes: vec![], power: None, toughness: None, keywords: vec![],
            colors: vec![], color_identity: vec![],
            mana_cost: Some(ManaCost { generic: 1, colored: [0; 6] }), aura_enchant: None,
            abilities: vec![
                fixture_ability(format!("{id}:spell"), AbilityKind::Spell, vec![], vec![]),
                arrival_ability.clone(), damage.clone(),
            ],
            source: CardProvenance { oracle_source_hash: pin.clone(), rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin, commander_legal: true },
            saga_final_chapter: None,
        };
        let catalog = fixture_catalog_v6(vec![card]).unwrap();
        let admit = |ability| crate::game::effects::admission::admit_ability_body(&catalog, ability, None);
        assert!(admit(&arrival_ability).is_ok());
        assert!(admit(&damage).is_ok());
        assert!(admit(&wrong_dealer).is_err());
        assert!(admit(&wrong_arrival).is_err());
    }

    #[test]
    fn token_creation_precedes_the_exact_nonangel_next_turn_cohort() {
        use crate::game::artifacts::{Keyword, TokenDefinition, fixture_ability, fixture_catalog_v6_with_tokens};
        use crate::game::layers::Modifier;
        let id = "40000000-0000-4000-8000-000000000008";
        let spell = format!("{id}:spell");
        let token_id = format!("token:{spell}:0");
        let token = TokenDefinition {
            id: token_id.clone(), parent_card: id.into(), parent_ability: spell.clone(),
            instruction_path: None, definition_sha256: String::new(),
            name: "Angel Warrior".into(), card_types: vec![CardType::Creature],
            legendary: false, subtypes: vec!["angel".into(), "warrior".into()],
            colors: vec![ManaColor::White], power: Some(4), toughness: Some(4),
            keywords: vec![Keyword::Flying], abilities: vec![],
        };
        let create = Operation::CreateToken {
            token: token_id, count: 2, recipient: None, tapped: false, attacking: false, cleanup: None,
        };
        let protect = Operation::ModifySelectionThroughNextTurn {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
                controller: ControllerRelation::ContextController, subtypes_none: vec!["angel".into()],
                ..Default::default()
            },
            modifier: Modifier { keywords: vec![Keyword::Indestructible], ..Modifier::default() },
        };
        let ability = fixture_ability(spell, AbilityKind::Spell, vec![], vec![create.clone(), protect.clone()]);
        let pin = "3".repeat(64);
        let card = CardDefinition {
            layout: Default::default(), secondary_face: None,
            id: id.into(), name: "Creation and protection test".into(), card_types: vec![CardType::Sorcery],
            legendary: false, basic: false, snow: false, world: false, token: false,
            subtypes: vec![], power: None, toughness: None, keywords: vec![],
            colors: vec![ManaColor::White], color_identity: vec![ManaColor::White],
            mana_cost: Some(ManaCost { generic: 4, colored: [3, 0, 0, 0, 0, 0] }), aura_enchant: None,
            abilities: vec![ability.clone()],
            source: CardProvenance { oracle_source_hash: pin.clone(), rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin, commander_legal: true },
            saga_final_chapter: None,
        };
        let catalog = fixture_catalog_v6_with_tokens(vec![card], vec![token]).unwrap();
        let admit = |ability| crate::game::effects::admission::admit_ability_body(&catalog, ability, None);
        assert!(admit(&ability).is_ok());
        let mut reverse = ability.clone();
        reverse.instructions.swap(0, 1);
        assert!(admit(&reverse).is_err());
        let mut wrong = ability.clone();
        let Operation::ModifySelectionThroughNextTurn { predicate, .. } = &mut wrong.instructions[1]
            else { unreachable!() };
        predicate.subtypes_none.clear();
        assert!(admit(&wrong).is_err());
        let mut standalone = ability.clone();
        standalone.instructions = vec![protect];
        assert!(admit(&standalone).is_ok());
    }

    #[test]
    fn allocated_damage_split_admits_max_lt_total_any_number_activated_and_multi_effect() {
        use crate::game::artifacts::action_targets::{
            TargetCount, TargetDivision, TargetDivisionKind, TargetDivisionTotal, TargetGroup,
            TargetGroupId,
        };
        use crate::game::artifacts::activation::{ActivationAccess, ActivationCost, ActivationSpec};
        use crate::game::artifacts::activation_requirements::ActivationRequirements;
        use crate::game::artifacts::allocated_damage::AllocatedDamage;

        let pin = "4".repeat(64);
        let dummy = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: "31000000-0000-0000-0000-000000000002".into(),
            name: "Split Test Card".into(),
            card_types: vec![CardType::Sorcery],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: None,
            toughness: None,
            keywords: vec![],
            colors: vec![ManaColor::Red],
            color_identity: vec![ManaColor::Red],
            mana_cost: Some(ManaCost {
                generic: 4,
                colored: [0, 0, 0, 1, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: "31000000-0000-0000-0000-000000000002:spell".into(),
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
            }],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
            saga_final_chapter: None,
        };
        let v6 = fixture_catalog_v6(vec![dummy]).unwrap();
        let split_op = Operation::AllocatedDamage {
            allocation: AllocatedDamage::Split {
                group: TargetGroupId(0),
                total: 5,
            },
        };
        let make_group = |count: TargetCount, legacy: bool| TargetGroup {
            id: TargetGroupId(0),
            requirement: TargetRequirement::AnyTarget,
            count,
            division: legacy.then_some(5),
            division_spec: (!legacy).then_some(TargetDivision {
                kind: TargetDivisionKind::Damage,
                total: TargetDivisionTotal::Fixed(5),
                min_per_target: 1,
            }),
            distinct_controllers: false,
            same_owner: false,
            globally_distinct: false,
            different_from_groups: Vec::new(),
            same_player_group: None,
            shared_permanent_type_group: None,
            activation_opponent_comparison: None,
        };
        let make_ability = |kind: AbilityKind, instructions: Vec<Operation>, group: TargetGroup| {
            AbilityDefinition {
                id: "31000000-0000-0000-0000-000000000002:ab".into(),
                kind,
                targets: Vec::new(),
                instructions,
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: vec![group],
            }
        };

        // Range 1..=2 with total=5 (max < total).
        let range_ab = make_ability(
            AbilityKind::Spell,
            vec![split_op.clone()],
            make_group(
                TargetCount::Range {
                    minimum: 1,
                    maximum: 2,
                },
                false,
            ),
        );
        assert!(
            validate_result_operands(
                &v6,
                &range_ab,
                &[],
                &range_ab.instructions,
                &range_ab.target_groups,
                &split_op,
            )
            .is_ok()
        );

        // AnyNumber (min 0 and min 1) admitted with division_spec, rejected with legacy division.
        for min in [0, 1] {
            let ab = make_ability(
                AbilityKind::Spell,
                vec![split_op.clone()],
                make_group(TargetCount::AnyNumber { minimum: min }, false),
            );
            assert!(
                validate_result_operands(
                    &v6,
                    &ab,
                    &[],
                    &ab.instructions,
                    &ab.target_groups,
                    &split_op,
                )
                .is_ok()
            );
        }
        let legacy_any = make_ability(
            AbilityKind::Spell,
            vec![split_op.clone()],
            make_group(TargetCount::AnyNumber { minimum: 0 }, true),
        );
        assert!(
            validate_result_operands(
                &v6,
                &legacy_any,
                &[],
                &legacy_any.instructions,
                &legacy_any.target_groups,
                &split_op,
            )
            .is_err()
        );

        // V6 stack-activated ability admitted.
        let act_ab = make_ability(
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
            vec![split_op.clone()],
            make_group(
                TargetCount::Range {
                    minimum: 1,
                    maximum: 2,
                },
                false,
            ),
        );
        assert!(
            validate_result_operands(
                &v6,
                &act_ab,
                &[],
                &act_ab.instructions,
                &act_ab.target_groups,
                &split_op,
            )
            .is_ok()
        );

        // Safe multi-effect body admitted; duplicate allocation rejected.
        let multi_ok = make_ability(
            AbilityKind::Spell,
            vec![split_op.clone(), Operation::Draw { amount: 1 }],
            make_group(TargetCount::AnyNumber { minimum: 1 }, false),
        );
        assert!(
            validate_result_operands(
                &v6,
                &multi_ok,
                &[],
                &multi_ok.instructions,
                &multi_ok.target_groups,
                &split_op,
            )
            .is_ok()
        );
        let multi_dup = make_ability(
            AbilityKind::Spell,
            vec![split_op.clone(), split_op.clone()],
            make_group(TargetCount::AnyNumber { minimum: 1 }, false),
        );
        assert!(
            validate_result_operands(
                &v6,
                &multi_dup,
                &[],
                &multi_dup.instructions,
                &multi_dup.target_groups,
                &split_op,
            )
            .is_err()
        );

        // V6 triggered fixed-total Split admitted via StackEntry.triggered_damage_shares.
        let trig_ab = make_ability(
            AbilityKind::Triggered {
                event: TriggerEvent::SelfAttacked,
            },
            vec![split_op.clone()],
            make_group(
                TargetCount::Range {
                    minimum: 1,
                    maximum: 2,
                },
                false,
            ),
        );
        assert!(
            validate_result_operands(
                &v6,
                &trig_ab,
                &[],
                &trig_ab.instructions,
                &trig_ab.target_groups,
                &split_op,
            )
            .is_ok()
        );
        // Triggered variable SplitAmount(AnnouncedX) still rejected.
        let trig_x_op = Operation::AllocatedDamage {
            allocation: AllocatedDamage::SplitAmount {
                group: TargetGroupId(0),
                total: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
            },
        };
        assert!(
            validate_result_operands(
                &v6,
                &trig_ab,
                &[],
                &[trig_x_op.clone()],
                &trig_ab.target_groups,
                &trig_x_op,
            )
            .is_err()
        );
    }

    #[test]
    fn schedule_turn_skip_and_creatures_to_hand_admit_v6_resolving_abilities() {
        use crate::game::artifacts::activation::{ActivationAccess, ActivationCost, ActivationSpec};
        use crate::game::artifacts::activation_requirements::ActivationRequirements;
        use crate::game::artifacts::instruction::{PublicZoneSelection, TurnSkipScope};
        use crate::game::scheduler::SkippableBoundary;

        let pin = "5".repeat(64);
        let dummy = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: "31000000-0000-0000-0000-000000000003".into(),
            name: "Turn Skip Test Card".into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: Some(1),
            toughness: Some(1),
            keywords: vec![],
            colors: vec![ManaColor::Blue],
            color_identity: vec![ManaColor::Blue],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0, 1, 0, 0, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![
                AbilityDefinition {
                    id: "31000000-0000-0000-0000-000000000003:spell".into(),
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
                    id: "31000000-0000-0000-0000-000000000003:etb".into(),
                    kind: AbilityKind::Triggered {
                        event: TriggerEvent::SelfEnteredBattlefield,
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
            ],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
            saga_final_chapter: None,
        };
        let v6 = fixture_catalog_v6(vec![dummy.clone()]).unwrap();
        let v3 = fixture_catalog(vec![dummy]).unwrap();

        let make_ability = |kind: AbilityKind, targets: Vec<TargetRequirement>, ops: Vec<Operation>| {
            AbilityDefinition {
                id: "31000000-0000-0000-0000-000000000003:ab".into(),
                kind,
                targets,
                instructions: ops,
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            }
        };

        let activated_kind = AbilityKind::Activated {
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
                requirements: ActivationRequirements::default(),
            },
        };
        let etb_kind = AbilityKind::Triggered {
            event: TriggerEvent::SelfEnteredBattlefield,
        };

        let skip_one = Operation::ScheduleTurnSkip {
            recipient: RecipientRef::Controller,
            boundary: SkippableBoundary::NextTurn,
            count: 1,
            scope: TurnSkipScope::Next,
        };
        let skip_two = Operation::ScheduleTurnSkip {
            recipient: RecipientRef::Controller,
            boundary: SkippableBoundary::NextTurn,
            count: 2,
            scope: TurnSkipScope::Next,
        };
        let skip_bad_count = Operation::ScheduleTurnSkip {
            recipient: RecipientRef::Controller,
            boundary: SkippableBoundary::NextTurn,
            count: 11,
            scope: TurnSkipScope::Next,
        };
        let bounce_all = Operation::MovePublicZoneSet {
            selection: PublicZoneSelection::BattlefieldCreaturesToHand,
        };

        // V6 triggered (counts 1 & 2) and V6 stack-activated admitted.
        for (kind, op) in [
            (etb_kind.clone(), skip_one.clone()),
            (etb_kind.clone(), skip_two),
            (activated_kind.clone(), skip_one.clone()),
            (etb_kind.clone(), bounce_all.clone()),
            (activated_kind, bounce_all.clone()),
        ] {
            let ab = make_ability(kind, Vec::new(), vec![op.clone()]);
            assert!(
                validate_result_operands(&v6, &ab, &[], &ab.instructions, &[], &op).is_ok()
            );
        }

        // Reject pre-V6 triggered, out-of-range count, and targeted forms.
        let v3_trig_skip = make_ability(etb_kind.clone(), Vec::new(), vec![skip_one.clone()]);
        assert!(
            validate_result_operands(&v3, &v3_trig_skip, &[], &v3_trig_skip.instructions, &[], &skip_one)
                .is_err()
        );
        let v3_trig_bounce = make_ability(etb_kind.clone(), Vec::new(), vec![bounce_all.clone()]);
        assert!(
            validate_result_operands(&v3, &v3_trig_bounce, &[], &v3_trig_bounce.instructions, &[], &bounce_all)
                .is_err()
        );
        let bad_count_ab = make_ability(etb_kind.clone(), Vec::new(), vec![skip_bad_count.clone()]);
        assert!(
            validate_result_operands(&v6, &bad_count_ab, &[], &bad_count_ab.instructions, &[], &skip_bad_count)
                .is_err()
        );
        let targeted_skip = make_ability(
            etb_kind.clone(),
            vec![TargetRequirement::Player],
            vec![skip_one.clone()],
        );
        assert!(
            validate_result_operands(
                &v6,
                &targeted_skip,
                &targeted_skip.targets,
                &targeted_skip.instructions,
                &[],
                &skip_one,
            )
            .is_err()
        );
        let targeted_bounce = make_ability(
            etb_kind,
            vec![TargetRequirement::Creature],
            vec![bounce_all.clone()],
        );
        assert!(
            validate_result_operands(
                &v6,
                &targeted_bounce,
                &targeted_bounce.targets,
                &targeted_bounce.instructions,
                &[],
                &bounce_all,
            )
            .is_err()
        );
    }
}
