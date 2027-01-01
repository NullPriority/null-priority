use super::{invalid_artifact, stack_activation};
use crate::game::events;
use crate::game::artifacts::{
    AbilityDefinition, AbilityKind, ActivationResult, ActivationTiming, CardType, Catalog,
    ChosenCreatureTypeResult, ControllerRelation, CounterKind, CreatureTypeChoiceEffect,
    CreatureTypeTargetSet, Operation, RecipientRef, TargetRequirement, TriggerEvent,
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
    let supported = match operation {
        Operation::OptionalControlled { optional }
            if matches!(optional.actor, RecipientRef::TargetController { .. }) =>
        {
            source
                && matches!(instructions, [Operation::Exile {target:0}, Operation::OptionalControlled {optional: actual}] if actual == optional)
        }
        Operation::CounterUnlessPaid { price, .. } => {
            matches!(ability.kind, AbilityKind::Spell | AbilityKind::Activated { .. } | AbilityKind::Triggered { .. }) && price.generic > 0 && price.colored == [0; 6]
        }
        Operation::CounterUnlessPaidAmount { .. } => {
            catalog.schema_version() >= 6
                && matches!(ability.kind, AbilityKind::Spell | AbilityKind::Activated { .. } | AbilityKind::Triggered { .. })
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
            let damageable_req = damageable_req_for(&group.requirement);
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
                        bounded_ok || any_number_ok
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
                    AllocatedDamage::EachTarget { .. } => {
                        group.division.is_none() && group.division_spec.is_none()
                    }
                    AllocatedDamage::FixedTargetRoles { .. } => false,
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
        Operation::DrawFor { recipient, .. } => {
            let v6_resolving = catalog.schema_version() >= 6
                && (is_spell_or_triggered(&ability.kind) || stack_activation(&ability.kind));
            (source && super::zone_results::is_retained_draw_body(targets, instructions))
                || (v6_resolving
                    && match recipient {
                        RecipientRef::AnnouncedTarget { .. }
                        | RecipientRef::ContextPlayer
                        | RecipientRef::Opponents
                        | RecipientRef::AllPlayers => true,
                        RecipientRef::ContextPlayerOpponents => {
                            matches!(ability.kind, AbilityKind::Triggered { .. })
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
            let v6_standalone = catalog.schema_version() >= 6
                && is_spell_or_triggered(&ability.kind)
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
        Operation::AddSourceTypesUntilEndOfTurn { .. } => {
            catalog.schema_version() >= 6
                && (stack_activation(&ability.kind)
                    || matches!(ability.kind, AbilityKind::Triggered { .. }))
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
        Operation::BecomeSaddled => {
            catalog.schema_version() >= 6
                && targets.is_empty()
                && stack_activation(&ability.kind)
        }
        Operation::CopyStackItem {
            source: _,
            target_mode: _,
        } => catalog.schema_version() >= 6 && is_resolving_kind(&ability.kind),
        Operation::PhaseOutPermanent { target: _ } => {
            catalog.schema_version() >= 6 && is_resolving_kind(&ability.kind)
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
        | Operation::AttachTargetToEntry { .. }
        | Operation::AttachSourceToEntry
        | Operation::AttachEntryToTarget { .. } => {
            catalog.schema_version() >= 6 && is_resolving_kind(&ability.kind)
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
            swords_shape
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
                        CreatureDamageMode::TrampleExcess => battlefield_creature(to),
                    })
            }
        }
        Operation::CreaturePowerDamageBy { .. }
        | Operation::Station
        | Operation::Incubate { .. }
        | Operation::CreateTokenThenCounters { .. }
        | Operation::Earthbend { .. }
        | Operation::RemoveCounters { .. }
        | Operation::DoubleCountersOnTargets { .. }
        | Operation::DestroyTargets { .. }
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
