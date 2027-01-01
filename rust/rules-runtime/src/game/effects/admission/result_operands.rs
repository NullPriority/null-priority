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
    let grouped_life = matches!(&ability.kind, AbilityKind::Triggered {
        event: TriggerEvent::Subscription(events::Subscription {
            timing: events::Timing::Attack { subject: events::AttackSubject::PlayerAttacked {
                defender: events::PlayerAttackedDefender::OpponentWithMoreLife, ..
            } }, ..
        })
    });
    let mandatory_pair = |op: &Operation| matches!(op, Operation::ChooseCardsApnap { selection }
        if selection.players == RecipientRef::Controller && selection.minimum == Some(1)
            && selection.action == (crate::game::artifacts::ApnapAction::PlaceCounters {
                kind: CounterKind::PlusOnePlusOne, amount: 2,
            }));
    if grouped_life || mandatory_pair(operation) {
        if !grouped_life || !targets.is_empty() || !target_groups.is_empty()
            || catalog.schema_version() < 6
            || !matches!(instructions, [
                Operation::DrawFor { amount: 1, recipient: RecipientRef::ContextPlayer }, counters
            ] if mandatory_pair(counters))
        {
            return Err(invalid_artifact("grouped attack requires attacker draw and mandatory counters"));
        }
    }
    use crate::game::artifacts::instruction::CastPermissionGrant;
    let supported = match operation {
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
        Operation::PlaceCountersThenFollowup { .. } => {
            catalog.schema_version() >= 6 && is_resolving_kind(&ability.kind)
                && targets.is_empty() && target_groups.is_empty()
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
        Operation::GrantCastPermission { grant: grant @ (
            CastPermissionGrant::OwnedGraveyardTurnWithExile
            | CastPermissionGrant::CurrentOwnedLegendaryGraveyardCards
        ) } => {
            use crate::game::artifacts::cost::ObjectCost;
            use crate::game::artifacts::selected_cost::{PayerAccess, SelectedOperation};
            let payment_matches = match (grant, &ability.kind) {
                (CastPermissionGrant::OwnedGraveyardTurnWithExile, AbilityKind::Spell) => true,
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
        Operation::UntapControlledCreaturesOnAttack => {
            catalog.schema_version() >= 6 && targets.is_empty() && target_groups.is_empty()
                && matches!(instructions, [Operation::UntapControlledCreaturesOnAttack])
                && matches!(ability.kind, AbilityKind::Triggered { event: TriggerEvent::DelayedBoundary })
        }
        Operation::InspectHandAndAct {
            action: crate::game::artifacts::instruction::HandInspectionAction::ExileLinked { lifetime }, ..
        } => {
            operation.validate()?;
            let paired = catalog.card_for_ability(&ability.id).is_some_and(|card| {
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
        Operation::EntrantPower { effect } => {
            use crate::game::artifacts::instruction::EntrantPowerEffect;
            let gap = *effect == EntrantPowerEffect::OpponentLosesStatDifference;
            let subject = if gap { events::SubjectRelation::Any } else { events::SubjectRelation::Other };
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
        Operation::MoveEnchantedCreature { .. } => {
            operation.validate()?;
            catalog.schema_version() >= 6 && targets.is_empty() && target_groups.is_empty()
                && instructions == std::slice::from_ref(operation) && ability.modes.is_empty()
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
            cost: crate::game::artifacts::instruction::OptionalPaymentCost::DiscardOneAtRandom, ..
        } => {
            catalog.schema_version() >= 6 && targets.is_empty() && target_groups.is_empty()
                && ability.costs.is_none() && ability.modes.is_empty()
                && ability.instructions.as_slice() == std::slice::from_ref(operation)
                && matches!(ability.kind, AbilityKind::Triggered {event:TriggerEvent::SelfEnteredBattlefield})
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
            (source && matches!(instructions, [Operation::Exile {target:0},
                Operation::OptionalControlled {optional: actual}] if actual == optional))
                || (catalog.schema_version() >= 6 && destroyed && exact_search
                    && targets.len() == 1 && target_groups.is_empty() && (source || land_source))
        }
        Operation::CounterUnlessPaid { .. } if matches!(targets, [TargetRequirement::StackSpellOrAbility { .. }]) =>
            catalog.schema_version() >= 6 && ability.hand_counter_price().is_some()
                && instructions == std::slice::from_ref(operation),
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
                if !is_resolving_kind(&ability.kind)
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
                && (group.requirement == TargetRequirement::CreatureOrPlaneswalker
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
                                            ) => declared_x,
                                            (
                                                TargetDivisionTotal::Fixed(expected),
                                                AmountExpr::Fixed(actual),
                                            ) => i32::try_from(*expected).ok() == Some(*actual),
                                            _ => false,
                                        }
                            )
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
            selection: crate::game::artifacts::instruction::PublicZoneSelection::CurrentTurnGraveyard { scope },
        } => {
            use crate::game::artifacts::instruction::CurrentTurnGraveyardReturn as Return;
            catalog.schema_version() >= 6 && targets.is_empty() && target_groups.is_empty()
                && instructions.len() == 1 && ability.modes.is_empty()
                && match scope {
                    Return::AllCreaturesToBattlefield => source,
                    Return::OwnCardsToHand => matches!(ability.kind, AbilityKind::Triggered { .. }),
                    Return::OwnCreaturesToHand => matches!(ability.kind, AbilityKind::Triggered { .. })
                        || matches!(&ability.kind, AbilityKind::Activated { activation }
                            if activation.result == ActivationResult::Stack && activation.cost.sacrifice_source),
                }
        }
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
                Operation::MovePublicZoneSetWithFollowup { followup, .. } => {
                    *origin == Zone::Graveyard
                        && *destination == Zone::Exile
                        && *axis
                            == crate::game::artifacts::instruction::PublicZoneRelationAxis::Owner
                        && !*exclude_source
                        && followup.validate().is_ok()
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
            catalog.schema_version() >= 6 && source && *target == 0 && targets.len() == 1
                && target_groups.is_empty() && ability.modes.is_empty()
                && catalog.token(token).is_some_and(|def| def.subtypes == ["aura", "role"]
                    && def.aura_enchant.is_some())
        }
        Operation::CreateTokenThenAttachSource { .. } => {
            targets.is_empty()
                && catalog
                    .card_for_ability(&ability.id)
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
        Operation::ReturnAnnouncedGraveyardTargetsToHand => {
            use crate::game::artifacts::action_targets::{TargetCount, TargetGroupId};
            use crate::game::artifacts::recipient::{CompanionGain, LifeBatch};
            source && catalog.schema_version() >= 6 && targets.is_empty() && ability.modes.is_empty()
                && ability.costs.as_ref().is_some_and(|cost| matches!(cost.x_units, 1 | 2))
                && matches!(target_groups, [group] if group.id == TargetGroupId(0)
                    && matches!(group.requirement, TargetRequirement::OwnGraveyard { .. })
                    && matches!(group.count, TargetCount::AnnouncedX { minimum: 0, coefficient: 1, .. })
                    && group.division.is_none() && group.division_spec.is_none())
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
        Operation::UntapAndModifyAnnouncedCreatures { power, toughness } => {
            use crate::game::artifacts::action_targets::{TargetCount, TargetGroupId};
            catalog.schema_version() >= 6 && source && instructions.len() == 1
                && targets.is_empty() && (*power, *toughness) == (2, 2)
                && matches!(target_groups, [group] if group.id == TargetGroupId(0)
                    && group.count == TargetCount::UpTo(2)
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
            catalog.schema_version() >= 6 && source && *target == 0 && targets.len() == 1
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
                    TargetCount::UpTo(2) | TargetCount::Range { minimum: 1, maximum: 2 } => {
                        use crate::game::artifacts::instruction::MultiTargetCounterAmount;
                        source && *tapped && matches!(instructions, [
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
                    TargetCount::AnyNumber { minimum: 0 } => {
                        single && *tapped && group.distinct_controllers
                            && matches!(ability.kind, AbilityKind::Triggered { .. })
                    }
                    _ => false,
                }
        }
        Operation::DrawForAmount { amount, .. } => {
            catalog.schema_version() >= 6
                && source
                && !ability.has_mode_shape()
                && target_groups.iter().all(|group| {
                    matches!(group.count, crate::game::artifacts::action_targets::TargetCount::Fixed(1..))
                        && group.division.is_none() && group.division_spec.is_none()
                })
                && matches!(amount, AmountExpr::Captured(BoundAmountRef::AnnouncedX))
                && ability.costs.as_ref().is_some_and(|cost| cost.x_units > 0)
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
                            after_move || stack_activation(&ability.kind)
                                && matches!(targets, [TargetRequirement::StackSpell { exclude_self: true, .. }])
                                && matches!(instructions, [Operation::CounterStackFollowup {
                                    target: 0, follow_if_uncounterable: true, body, ..
                                }] if body.as_slice() == std::slice::from_ref(operation))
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
            reveal_pair || v6_standalone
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
        Operation::ExtraTurn {
            recipient: RecipientRef::Controller,
        } => {
            catalog.schema_version() >= 6
                && targets.is_empty()
                && is_resolving_kind(&ability.kind)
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
        Operation::ExtraTurn { .. } => false,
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
        Operation::ScheduleTurnSkip {
            recipient,
            boundary,
            count,
            scope,
        } => {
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
        Operation::ReanimateSourceTapped
        | Operation::ReanimateSourceUntapped
        | Operation::UnearthSource => {
            targets.is_empty()
                && instructions.len() == 1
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
            restriction: crate::game::combat::declaration_rules::DeclarationRestriction::SourceBlockPair { .. },
        } => {
            catalog.schema_version() == 6
                && targets == [TargetRequirement::Creature]
                && (stack_activation(&ability.kind) || matches!(ability.kind, AbilityKind::Triggered { .. }))
        }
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
            let has_subtype = |name: &str| catalog.card_for_ability(&ability.id)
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
                                | Timing::ZoneFiltered { transition:ZoneTiming::Enter, token:Some(true), .. })),
                    _ => false,
                }
        }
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
        Operation::GrantSelfDeclarationRestriction { restriction } => {
            restriction.validate(catalog.schema_version())?;
            catalog.schema_version() >= 6
                && (stack_activation(&ability.kind)
                    || matches!(ability.kind, AbilityKind::Triggered { .. }))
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
            catalog.schema_version() >= 6 && targets.is_empty() && target_groups.is_empty()
                && ability.costs.is_none() && ability.modes.is_empty()
                && matches!(instructions, [Operation::ReanimateDepartedPermanent])
                && matches!(&ability.kind, AbilityKind::Triggered {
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
                    && (predicate == &coin || predicate == &enchanted))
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
        Operation::Populate => {
            catalog.schema_version() >= 6
                && (source
                    || stack_activation(&ability.kind)
                    || matches!(ability.kind, AbilityKind::Triggered { .. }))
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
            };
            catalog.schema_version() >= 6
                && !clue_token.trim().is_empty()
                && count_ok
                && (source
                    || stack_activation(&ability.kind)
                    || matches!(ability.kind, AbilityKind::Triggered { .. }))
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
                && !ability.has_mode_shape() && match (scope, &ability.kind) {
                    (GoadCreatureScope::Opponents, AbilityKind::Spell) => targets.is_empty(),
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
        Operation::ManifestDreadAttachSource => {
            catalog.schema_version() >= 6 && targets.is_empty() && target_groups.is_empty()
                && catalog.card_for_ability(&ability.id).is_some_and(|card| card.subtypes.iter().any(|s| s.eq_ignore_ascii_case("equipment")))
                && matches!(ability.kind, AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield })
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
        Operation::Connive { .. } => {
            catalog.schema_version() >= 6 && is_resolving_kind(&ability.kind)
        }
        Operation::Discover { .. } => {
            catalog.schema_version() >= 6 && is_resolving_kind(&ability.kind)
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
        Operation::OfferModularCounterTransfer { target: _ }
        | Operation::OfferGraftCounterMovement
        | Operation::ChooseMyriadTokenDestinations
        | Operation::Extort
        | Operation::RecycleGraveyardsIntoLibraries { .. }
        | Operation::ReturnRandomGraveyardCards { .. }
        | Operation::PrepareSource
        | Operation::GainClassLevel { .. }
        | Operation::CounterContextStack { .. }
        | Operation::SuspectSourceAttachment
        | Operation::SuspectSource
        | Operation::ClearSuspected { .. }
        | Operation::Endure { .. }
        | Operation::ReanimateControllerGraveyardTop { .. }
        | Operation::ReanimateContextCardLki { .. }
        | Operation::ReturnContextCardLkiToOwnerHand { .. }
        | Operation::ReanimateAttachmentDeparture { .. }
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
        | Operation::ExileDeathArrivals
        | Operation::ExileDeathArrivalsThenReturnTargetToHand { .. }
        | Operation::ShuffleTargetIntoLibraryThenOwnerDiscovers { .. }
        | Operation::ReanimateGraveyardTargetsWithSelfDamage
        | Operation::ExileDiscardedCardForPlay { .. }
        | Operation::BoundedHandCast { .. }
        | Operation::CastTargetedGraveyardSpell { .. }
        | Operation::GrantCastPermission { .. }
        | Operation::ExileTopAndChooseForPlay { .. }
        | Operation::GrantSetDeclarationRestriction { .. }
        | Operation::DestroyAllWithFollowup { .. }
        | Operation::TapWhileSourceControlled { .. }
        | Operation::AttachTargetEquipment { .. }
        | Operation::AttachTargetToEntry { .. }
        | Operation::AttachSourceToEntry
        | Operation::AttachEntryToTarget { .. } => {
            catalog.schema_version() >= 6 && is_resolving_kind(&ability.kind)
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
        Operation::DestroyByManaValue { bound, .. } => {
            use crate::game::artifacts::instruction::SweepManaValue;
            catalog.schema_version() >= 6 && targets.is_empty() && target_groups.is_empty()
                && ability.modes.is_empty()
                && matches!(instructions, [Operation::DestroyByManaValue { .. }])
                && match (&ability.kind, bound) {
                    (AbilityKind::Triggered { event }, SweepManaValue::CastSpell) =>
                        matches!(event, TriggerEvent::SpellCast { .. })
                            || event.subscriptions().iter().any(|sub|
                                matches!(sub.timing, events::Timing::SpellCast { .. })),
                    (AbilityKind::Spell, SweepManaValue::AtMostPaidX) =>
                        ability.costs.as_ref().is_some_and(|cost|
                            cost.x_units > 0 || cost.has_announced_x_life()),
                    (AbilityKind::Activated { activation }, bound)
                        if activation.result == ActivationResult::Stack
                            && activation.cost.sacrifice_source => match bound {
                        SweepManaValue::ChargeCounters | SweepManaValue::FuseCounters => true,
                        SweepManaValue::EqualPaidX | SweepManaValue::AtMostPaidX =>
                            ability.costs.as_ref().is_some_and(|cost| matches!(cost.x_units, 1 | 2)),
                        SweepManaValue::CastSpell => false,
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
        Operation::SacrificeSourceUnlessCastWith { .. } => {
            catalog.schema_version() >= 6 && targets.is_empty() && target_groups.is_empty()
                && ability.modes.is_empty() && instructions.len() == 1
                && matches!(&ability.kind, AbilityKind::Triggered { event }
                    if matches!(event, TriggerEvent::SelfEnteredBattlefield)
                        || event.subscriptions().iter().any(|sub| matches!(sub.timing,
                            events::Timing::Zone { transition: events::ZoneTiming::Enter,
                                subject: events::SubjectRelation::Source, .. })))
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
        Operation::ReanimateWithFollowup { target, .. } => {
            catalog.schema_version() >= 6
                && is_resolving_kind(&ability.kind)
                && targets.len() == 1
                && *target == 0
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
                    CreatureTypeChoiceEffect::SetSubtypes { .. }
                    | CreatureTypeChoiceEffect::ModifyMatching { .. }
                    | CreatureTypeChoiceEffect::Destroy { .. }
                    | CreatureTypeChoiceEffect::Result { .. }
                    | CreatureTypeChoiceEffect::ApnapGraveyardReturn => true,
                }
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
        Operation::GainLifeAmount { amount, recipient } => {
            let creature_target = targets == [TargetRequirement::Creature]
                || matches!(targets, [TargetRequirement::Object { predicate }] if battlefield_creature(predicate));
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
            let v6_context_player_opponents = catalog.schema_version() >= 6
                && matches!(ability.kind, AbilityKind::Triggered { .. })
                && *recipient == RecipientRef::ContextPlayerOpponents
                && !matches!(
                    amount,
                    AmountExpr::Captured(BoundAmountRef::PriorZoneTargetStat { .. })
                );
            let counter_life = catalog.schema_version() >= 6 && source
                && matches!(targets, [TargetRequirement::StackSpell { exclude_self: true, .. }])
                && matches!(recipient, RecipientRef::TargetController { slot: 0 })
                && matches!(amount, AmountExpr::Captured(BoundAmountRef::CounterTargetManaValue))
                && matches!(instructions, [Operation::CounterStackFollowup {
                    target: 0, follow_if_uncounterable: true, guard: None, body, ..
                }] if body.as_slice() == std::slice::from_ref(operation));
            counter_life || swords_shape
                || target_controller_life_v6
                || destroy_owner_life
                || destroy_batch_owner_life
                || v6_general
                || v6_announced_target
                || v6_context_player_opponents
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
                && matches!(instructions, [Operation::DiscardHandsDrawGreatest])
        }
        Operation::DestroyForControllerTokens { token, destroyed_only } => {
            use crate::game::artifacts::action_targets::TargetCount;
            let [group] = target_groups else {
                return Err(invalid_artifact("controller token creation requires one target group"));
            };
            catalog.schema_version() >= 6 && targets.is_empty() && !ability.has_mode_shape()
                && instructions == std::slice::from_ref(operation)
                && group.requirement.is_battlefield_object()
                && group.division.is_none() && group.division_spec.is_none()
                && catalog.token(token).is_some_and(|card| card.aura_enchant.is_none())
                && if *destroyed_only {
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
        | Operation::ChooseUntapLands { .. }
        | Operation::VentureIntoDungeon
        | Operation::TakeInitiative => {
            if catalog.schema_version() < 6 {
                return Err(invalid_artifact(
                    "operation requires schema version 6+",
                ));
            }
            return Ok(());
        }
        Operation::ExileDeathForReflexive { .. } => {
            operation.validate()?;
            catalog.schema_version() >= 6 && super::predicates::is_self_death(&ability.kind)
                && targets.is_empty() && target_groups.is_empty()
                && matches!(instructions, [Operation::OptionalControlled { optional }]
                    if optional.actor == RecipientRef::Controller
                        && optional.body.as_slice() == std::slice::from_ref(operation))
        }
        // This operation is synthesized only in the closed reflexive payload.
        Operation::ExileDistinctControllerTargets => false,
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
