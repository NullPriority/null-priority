use super::{invalid_artifact, AdmissionHost};
use np_program_mechanics::artifacts::{
    AbilityDefinition, AbilityKind, Operation, RecipientRef, TargetRequirement,
};
use np_program_mechanics::artifacts::instruction_path::InstructionPath;
use np_program_mechanics::artifacts::library::LibraryInstruction;
use np_game_types::error::Error;
use super::amounts_and_damage::{validate_amounts, validate_damage, validate_target_reference};
use super::behavior::{validate_behavior, validate_modifiers};
use super::predicates::{is_granted_equip, is_resolving_kind};
use super::result_operands::validate_result_operands;

pub(super) fn validate_header<C: AdmissionHost>(
    catalog: &C,
    ability: &AbilityDefinition,
    targets: &[TargetRequirement],
    instructions: &[Operation],
    target_groups: &[np_program_mechanics::artifacts::action_targets::TargetGroup],
) -> Result<(), Error> {
    if let AbilityKind::Triggered { event } = &ability.kind
        && event.subscriptions().iter().any(np_program_mechanics::event_spec::Subscription::is_graveyard_self_return)
        && (catalog.schema_version() < 6 || event.subscriptions().len() != 1
            || ability.has_mode_shape() || ability.costs.is_some()
            || !targets.is_empty() || !target_groups.is_empty()
            || !matches!(instructions, [Operation::GainLife { amount }] if *amount > 0))
    {
        return Err(invalid_artifact("a graveyard self return requires a single controller life gain"));
    }
    // A cohort representative carries evidence, not an effect subject.
    if let AbilityKind::Triggered { event } = &ability.kind
        && event.subscriptions().iter().any(|sub| matches!(&sub.timing,
            np_program_mechanics::event_spec::Timing::Attack {
                subject: np_program_mechanics::event_spec::AttackSubject::TwoLegendaryAttackers
                    | np_program_mechanics::event_spec::AttackSubject::TwoFlyingAttackers,
            }
        ))
        && (catalog.schema_version() < 6 || ability.has_mode_shape() || event.subscriptions().len() != 1
            || ability.costs.is_some()
            || !matches!(instructions, [Operation::Draw { amount: 1 }]
                | [Operation::AddCountersToTargets { .. }]))
    {
        return Err(invalid_artifact("a qualified attack pair requires an independent draw or counter placement"));
    }
    if let AbilityKind::Triggered { event } = &ability.kind
        && event.subscriptions().iter().any(|sub| matches!(
            &sub.timing,
            np_program_mechanics::event_spec::Timing::Attack {
                subject: np_program_mechanics::event_spec::AttackSubject::QualifiedPlayerBatch { .. },
            }
        ))
        && (catalog.schema_version() < 6
            || event.subscriptions().len() != 1
            || ability.costs.is_some()
            || ability.has_mode_shape()
            || !target_groups.is_empty()
            || !targets.is_empty()
            || !matches!(instructions,
                [Operation::Draw { amount: 1 }]
                | [Operation::CreateToken {
                    count: 1,
                    recipient: None,
                    tapped: false,
                    attacking: false,
                    cleanup: None,
                    ..
                }]
            ))
    {
        return Err(invalid_artifact(
            "per-player attack batches cannot bind their representative attacker",
        ));
    }
    if matches!(ability.kind, AbilityKind::GrantedEquip { .. }) {
        if catalog.schema_version() < 6 {
            return Err(invalid_artifact(
                "granted Equip ability requires artifact schema 6",
            ));
        }
        if !is_granted_equip(catalog.schema_version(), &ability.kind)
            || ability.costs.is_some()
            || ability.has_mode_shape()
            || !target_groups.is_empty()
            || targets.len() != 1
            || !matches!(instructions, [Operation::AttachSource { target: 0 }])
        {
            return Err(invalid_artifact(format!(
                "ability {} does not match the admitted granted Equip shell",
                ability.id
            )));
        }
        return Ok(());
    }
    use np_program_mechanics::artifacts::action_targets::{TargetCount, TargetGroup, TargetGroupId};
    if target_groups.iter().any(|group| group.count == TargetCount::UpToSourceVerse) {
        use np_program_mechanics::artifacts::{ActivationAccess, ActivationResult, CardType, ManaColor, ObjectPredicate};
        use np_program_mechanics::artifacts::recipient::RegenerationPolicy;
        use np_game_types::object::Zone;
        let bad = || invalid_artifact("invalid verse activation source, price, or destruction domain");
        let AbilityKind::Activated { activation } = &ability.kind else { return Err(bad()) };
        let [group] = target_groups else { return Err(bad()) };
        let [Operation::DestroyTargets { targets: slots, regeneration, announced_target_count:true }] =
            instructions else { return Err(bad()) };
        let TargetRequirement::Object { predicate } = &group.requirement else { return Err(bad()) };
        let (generic, color, expected) = match predicate.types_any.as_slice() {
            [CardType::Land] => (0, ManaColor::Red, RegenerationPolicy::Allowed),
            [CardType::Artifact, CardType::Enchantment] => (0, ManaColor::White, RegenerationPolicy::Allowed),
            [CardType::Creature] => (1, ManaColor::Black, RegenerationPolicy::Prohibited),
            _ => return Err(bad()),
        };
        let mut price = [0; 6];
        price[color.index()] = 1;
        let expected_group = TargetGroup::new(TargetGroupId(0), TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones:vec![Zone::Battlefield], types_any:predicate.types_any.clone(),
                colors_none:if expected == RegenerationPolicy::Prohibited { vec![ManaColor::Black] } else { vec![] },
                ..Default::default()
            }
        }, TargetCount::UpToSourceVerse);
        if group != &expected_group || !slots.is_empty() || *regeneration != expected
            || ability.has_mode_shape() || ability.costs.is_some()
            || activation.access != ActivationAccess::BattlefieldController
            || activation.timing != np_program_mechanics::artifacts::ActivationTiming::Priority
            || !activation.requirements.is_empty() || activation.spend_restriction.is_some()
            || activation.result != ActivationResult::Stack || !activation.cost.sacrifice_source
            || activation.cost.exile_source || activation.cost.discard_source
            || activation.cost.life_payment != 0 || activation.cost.energy_payment != 0
            || activation.cost.loyalty_delta.is_some() || activation.cost.crew_power.is_some()
            || activation.cost.selected_cost.is_some() || activation.cost.station.is_some()
            || activation.cost.tap_source || activation.cost.untap_source
            || activation.cost.mana.generic != generic || activation.cost.mana.colored != price
        {
            return Err(bad());
        }
    }
    if !target_groups.is_empty() {
        if catalog.schema_version() < 6 {
            return Err(invalid_artifact(
                "target groups require artifact schema 6",
            ));
        }
        if !targets.is_empty() {
            return Err(invalid_artifact(format!(
                "ability {} cannot mix flat targets and target groups",
                ability.id
            )));
        }
        if !is_resolving_kind(&ability.kind) {
            return Err(invalid_artifact(format!(
                "ability {} has target groups on a nonresolving ability",
                ability.id
            )));
        }
        for (index, group) in target_groups.iter().enumerate() {
            if usize::from(group.id.0) != index {
                return Err(invalid_artifact(format!(
                    "ability {} target group IDs must follow authored order",
                    ability.id
                )));
            }
            group.validate().map_err(invalid_artifact)?;
            if group.division_spec.as_ref().is_some_and(|division|
                division.kind == np_program_mechanics::artifacts::action_targets::TargetDivisionKind::Counters)
                && !matches!(instructions, [Operation::DistributeCounters { .. }])
            {
                return Err(invalid_artifact("counter division must consume its actual declared shares"));
            }
            if let np_program_mechanics::artifacts::action_targets::TargetCount::PaidAddon { slot, .. } =
                group.count
                && !ability
                    .costs
                    .as_ref()
                    .is_some_and(|cost| cost.addons.iter().any(|addon| addon.slot == slot))
            {
                return Err(invalid_artifact(format!(
                    "ability {} target group refers to an undeclared addon slot",
                    ability.id
                )));
            }
            for other_id in &group.different_from_groups {
                if !target_groups.iter().any(|other| other.id == *other_id) {
                    return Err(invalid_artifact(format!(
                        "ability {} target group references missing distinct group {}",
                        ability.id, other_id.0
                    )));
                }
            }
            if let Some(other_id) = group.same_player_group
                && usize::from(other_id.0) >= index
            {
                return Err(invalid_artifact(format!(
                    "ability {} target group same_player_group must reference an earlier group {}",
                    ability.id, other_id.0
                )));
            }
            if let Some(link) = group.shared_permanent_type_group {
                if usize::from(link.group.0) >= index {
                    return Err(invalid_artifact(format!(
                        "ability {} target group shared_permanent_type_group must reference an earlier group {}",
                        ability.id, link.group.0
                    )));
                }
                if !target_groups[usize::from(link.group.0)]
                    .requirement
                    .is_battlefield_object()
                {
                    return Err(invalid_artifact(format!(
                        "ability {} target group shared_permanent_type_group requires both groups to be battlefield objects",
                        ability.id
                    )));
                }
            }
        }
    }
    use np_program_mechanics::artifacts::target_plan::{
        damage_then_tap_next_untap, has_tap_state_choice, independent_combat_prevention,
        is_distinct_tap_state_pair,
    };
    if (targets.len() > 1
        || target_groups.len() > 1
        || target_groups.iter().any(|group| group.count.fixed_maximum() != Some(1))
        || instructions.iter().filter(|operation| matches!(operation,
            Operation::ChooseOption { target: Some(_), .. })).count() > 1)
        && has_tap_state_choice(instructions)
        && (catalog.schema_version() != 6
            || !matches!(ability.kind, AbilityKind::Spell)
            || ability.has_mode_shape()
            || !targets.is_empty()
            || target_groups != np_program_mechanics::artifacts::TargetGroup::distinct_permanent_pair()
            || !is_distinct_tap_state_pair(instructions))
    {
        return Err(invalid_artifact(
            "paired tap-state choices require two distinct permanent roles and ordered same-role outcomes",
        ));
    }
    let damage_tap = damage_then_tap_next_untap(instructions);
    let prevention = independent_combat_prevention(instructions);
    if damage_tap || prevention {
        use np_program_mechanics::artifacts::{CardType, ObjectPredicate};
        use np_game_types::object::Zone;
        let land = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_any: vec![CardType::Land],
                ..Default::default()
            },
        };
        if catalog.schema_version() < 6 || !matches!(ability.kind, AbilityKind::Spell)
            || ability.has_mode_shape() || !target_groups.is_empty()
            || if damage_tap {
                targets != [TargetRequirement::Creature, land]
            } else {
                targets != [TargetRequirement::Creature, TargetRequirement::Creature]
            }
        {
            return Err(invalid_artifact("ordered spell requires both of its independent target roles"));
        }
    }
    if let Some(plan) = np_program_mechanics::artifacts::target_plan::OrderedDrawTargetPlan::for_body(instructions)
        && (catalog.schema_version() < 6 || !matches!(ability.kind, AbilityKind::Spell)
            || ability.has_mode_shape() || !target_groups.is_empty()
            || !plan.matches_targets(targets))
    {
        return Err(invalid_artifact("ordered draw spell requires both of its exact target roles"));
    }
    let current = catalog.schema_version() >= 4;
    let creature_damage = current
        && (matches!(instructions, [Operation::CreaturePowerDamage { .. }])
            || (catalog.schema_version() >= 6
                && (matches!(instructions, [Operation::CreaturePowerDamage { .. }, ..])
                    || np_program_mechanics::artifacts::target_plan::is_v6_prelude_creature_power_damage_pair(
                        instructions,
                        catalog.schema_version(),
                    ))));
    let multi_target_limit = np_program_mechanics::artifacts::target_plan::multi_target_limit(
        instructions,
        catalog.schema_version(),
    );
    let v6_two_target_control_or_life = catalog.schema_version() >= 6
        && instructions.iter().any(|op| {
            matches!(
                op,
                Operation::GiveControl {
                    target: np_program_mechanics::artifacts::instruction::ControlTarget::Target {
                        slot: t_slot
                    },
                    recipient: RecipientRef::AnnouncedTarget { slot: r_slot },
                    ..
                } if t_slot != r_slot
            ) || matches!(
                op,
                Operation::ExchangeLifeTotals {
                    first: RecipientRef::AnnouncedTarget { slot: a },
                    second: RecipientRef::AnnouncedTarget { slot: b },
                } if a != b
            )
        });
    let max_targets = if creature_damage {
        2
    } else if let Some(limit) = multi_target_limit {
        if v6_two_target_control_or_life {
            limit.max(2)
        } else {
            limit
        }
    } else if v6_two_target_control_or_life {
        2
    } else {
        1
    };
    if targets.len() > max_targets {
        return Err(invalid_artifact(format!(
            "ability {} has more targets than its represented body",
            ability.id
        )));
    }
    if targets.iter().any(TargetRequirement::requires_creature_partner)
        && (catalog.schema_version() < 6 || !matches!(ability.kind, AbilityKind::Spell)
            || ability.effective_mode_bounds() != Some((1, 1))
            || !target_groups.is_empty() || targets.len() != 2
            || targets.iter().any(|target| *target != TargetRequirement::shared_creature_return())
            || !matches!(instructions, [Operation::ReturnToHandTargets { targets: slots }]
                if slots.as_slice() == [0, 1]))
    {
        return Err(invalid_artifact("shared creature type requires the exact two-card return mode"));
    }
    let opening_hand_reveal = catalog.schema_version() >= 6
        && matches!(ability.kind, AbilityKind::OpeningHandReveal { .. });
    if !is_resolving_kind(&ability.kind)
        && (!targets.is_empty() || (!instructions.is_empty() && !opening_hand_reveal))
    {
        return Err(invalid_artifact(format!(
            "ability {} has instructions on a nonresolving ability",
            ability.id
        )));
    }
    Ok(())
}

pub(super) fn enclosing_choose_option_target(root: &Operation, path: &InstructionPath) -> Option<usize> {
    let mut current = root;
    let mut bound = None;
    for child in path.children() {
        if let Operation::ChooseOption {
            target: Some(slot), ..
        } = current
        {
            bound = Some(usize::from(*slot));
        }
        current = child.branch.body(current)?.get(usize::from(child.slot))?;
    }
    bound
}

fn amount_uses_target(amount: &np_program_mechanics::artifacts::quantity::AmountExpr) -> bool {
    use np_program_mechanics::artifacts::quantity::{AmountExpr, BoundAmountRef};
    match amount {
        AmountExpr::Captured(
            BoundAmountRef::TargetPlayerHandCount { .. }
            | BoundAmountRef::TargetPlayerGraveyardCount { .. }
            | BoundAmountRef::GraveyardTargetManaValue
            | BoundAmountRef::AnnouncedOpponentsCreatureCount
            | BoundAmountRef::TargetCharacteristic { .. },
        ) => true,
        AmountExpr::TargetPlayerBattlefieldCount { .. } => true,
        AmountExpr::Adjusted { expr, .. } => amount_uses_target(expr),
        _ => false,
    }
}

pub(super) fn validate_root<C: AdmissionHost>(
    catalog: &C,
    ability: &AbilityDefinition,
    targets: &[TargetRequirement],
    instructions: &[Operation],
    target_groups: &[np_program_mechanics::artifacts::action_targets::TargetGroup],
    operation: &Operation,
    previous: Option<&Operation>,
    enclosing_choose_target: Option<usize>,
) -> Result<bool, Error> {
    use np_program_mechanics::artifacts::{CardType, TriggerEvent};
    if let Operation::ChoosePublicObject { choice } = operation {
        np_program_mechanics::vocabulary::public_object_choice::admit(catalog, ability, targets, instructions, target_groups, *choice)?;
    }
    if matches!(operation, Operation::ReanimateAfterMill) && !(catalog.schema_version() >= 6
        && matches!(ability.kind, AbilityKind::Spell) && targets.is_empty() && target_groups.is_empty()
        && matches!(instructions, [Operation::Library { instruction: LibraryInstruction::Mill {
            count: 2, player: np_program_mechanics::artifacts::MillPlayer::AllActive
        }}, Operation::ReanimateAfterMill]))
    {
        return Err(invalid_artifact("A single graveyard return requires the all-player mill prefix"));
    }
    if matches!(operation, Operation::EncodeCipher) && !(catalog.schema_version() >= 6
        && matches!(ability.kind, AbilityKind::Spell) && !ability.has_mode_shape()
        && matches!(instructions.last(), Some(Operation::EncodeCipher))
        && instructions.iter().filter(|op| matches!(op, Operation::EncodeCipher)).count() == 1)
    {
        return Err(invalid_artifact("Cipher requires an exact terminal spell instruction"));
    }
    let exact_choice = match operation {
        Operation::CastEncodedCopy => Some(catalog.schema_version() >= 6
            && matches!(ability.kind, AbilityKind::Triggered { event: TriggerEvent::EncodedCombatDamage })
            && matches!(instructions, [Operation::CastEncodedCopy]) && targets.is_empty()
            && target_groups.is_empty() && ability.costs.is_none() && !ability.has_mode_shape()),
        Operation::BounceForPowerCounters => Some(targets.is_empty() && matches!(&ability.kind,
            AbilityKind::Triggered { event } if matches!(event.subscriptions(),
                [sub] if matches!(&sub.timing, np_program_mechanics::event_spec::Timing::Step {
                    step: np_game_types::turn::Step::End,
                    player: np_program_mechanics::event_spec::StepPlayer::Controller(
                        np_program_mechanics::artifacts::trigger::PlayerRelation::Controller),
                    only_first_postcombat_main: false
                })))),
        Operation::ReanimateAttacking => Some(matches!(ability.kind,
            AbilityKind::Triggered { event: TriggerEvent::SelfAttacked })
            && matches!(targets, [TargetRequirement::OwnGraveyard { predicate, .. }]
                if predicate.types_any == [CardType::Creature] || predicate.types_all == [CardType::Creature])),
        Operation::OfferLifeToCounterCast { .. } => Some(matches!(ability.kind,
            AbilityKind::Triggered { event: TriggerEvent::SelfSpellCast }) && targets.is_empty()),
        Operation::DrawTargetOpponentHandSurplus => Some(
            matches!(ability.kind, AbilityKind::Spell) && !ability.has_mode_shape()
                && targets == [TargetRequirement::OpponentPlayer]),
        Operation::DrawOpponentHandSurplus => Some(matches!(ability.kind,
            AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield }) && targets.is_empty()),
        Operation::SpareBeforeDestruction { .. } => Some(matches!(ability.kind, AbilityKind::Spell)
            && targets.is_empty()),
        _ => None,
    };
    if let Some(supported) = exact_choice
        && (!supported || catalog.schema_version() < 6 || !target_groups.is_empty()
            || !matches!(instructions, [only] if only == operation))
    {
        return Err(invalid_artifact("Resolution choice lost its exact source or target contract"));
    }
    if let Operation::CollectiveSourceDamage { opponents_only, result, .. } = operation {
        let proper_kind = if *opponents_only {
            matches!(ability.kind, AbilityKind::Triggered {
                event: np_program_mechanics::artifacts::TriggerEvent::SelfEnteredBattlefield,
            })
        } else {
            matches!(ability.kind, AbilityKind::Spell)
        };
        if !proper_kind || catalog.schema_version() < 6 || !target_groups.is_empty()
            || !matches!(instructions, [Operation::CollectiveSourceDamage { .. }])
            || !match result.as_slice() {
                [Operation::DrawFor { .. } | Operation::Library { .. }] =>
                    matches!(targets, [TargetRequirement::Player]),
                _ => targets.is_empty(),
            }
        {
            return Err(invalid_artifact("Collective damage requires its exact source and targets"));
        }
    }
    use np_program_mechanics::artifacts::quantity::{AmountExpr, BoundAmountRef};
    if operation.amount_operands().any(|mut amount| {
        while let AmountExpr::Adjusted { expr, .. } = amount {
            amount = expr;
        }
        matches!(amount, AmountExpr::Captured(BoundAmountRef::GraveyardTargetManaValue))
    }) && (catalog.schema_version() < 6
        || !matches!(ability.kind, AbilityKind::Spell | AbilityKind::Triggered {
            event: TriggerEvent::SelfEnteredBattlefield,
        })
        || (!matches!(targets, [TargetRequirement::OwnGraveyard { .. } | TargetRequirement::AnyGraveyard { .. }])
            && !matches!(targets, [TargetRequirement::Object { predicate }]
                if predicate.zones == [np_game_types::object::Zone::Graveyard]))
        || !target_groups.is_empty() || ability.has_mode_shape()
        || !matches!(instructions, [first, second, ..] if previous == Some(first) && second == operation
            && np_program_mechanics::vocabulary::zone_results::graveyard_target_value_pair(first, second)))
    {
        return Err(invalid_artifact("graveyard target value lost its preceding same-slot zone move"));
    }
    validate_result_operands(
        catalog,
        ability,
        targets,
        instructions,
        target_groups,
        operation,
    )?;
    validate_version(catalog, ability, operation)?;
    validate_amounts(catalog, ability, targets, operation)?;
    validate_target_reference(
        catalog,
        ability,
        targets,
        target_groups,
        operation,
        previous,
        enclosing_choose_target,
    )?;
    validate_damage(
        catalog,
        ability,
        targets,
        operation,
        previous,
        enclosing_choose_target,
    )?;
    validate_behavior(catalog, ability, targets, target_groups, operation)?;
    validate_modifiers(catalog, catalog.schema_version(), ability, targets, instructions, operation)?;
    let uses_life_target = matches!(
        operation,
        Operation::LifeBatch { batch }
            if matches!(
                batch.losers,
                RecipientRef::AnnouncedTarget { .. } | RecipientRef::TargetController { .. }
                    | RecipientRef::AnnouncedPlayerSet { .. }
            )
    );
    let uses_token_recipient_target = matches!(
        operation,
        Operation::CreateToken {
            recipient: Some(RecipientRef::AnnouncedTarget { .. }),
            ..
        } | Operation::CreateTokenAmount {
            recipient: Some(RecipientRef::AnnouncedTarget { .. }),
            ..
        } | Operation::CreateTokenDynamicPT {
            recipient: Some(RecipientRef::AnnouncedTarget { .. }),
            ..
        } | Operation::CreateTokenCopy {
            recipient: Some(RecipientRef::AnnouncedTarget { .. }),
            ..
        }
    );
    let uses_mill_target = matches!(
        operation,
        Operation::Library {
            instruction: LibraryInstruction::Mill {
                player: np_program_mechanics::artifacts::library::MillPlayer::Target { .. }
                    | np_program_mechanics::artifacts::library::MillPlayer::TargetCurrentController { .. }
                    | np_program_mechanics::artifacts::library::MillPlayer::TargetGroup { .. },
                ..
            } | LibraryInstruction::MillAndFollowup {
                player: np_program_mechanics::artifacts::library::MillPlayer::Target { .. }
                    | np_program_mechanics::artifacts::library::MillPlayer::TargetCurrentController { .. }
                    | np_program_mechanics::artifacts::library::MillPlayer::TargetGroup { .. },
                ..
            } | LibraryInstruction::MillAmount {
                player: np_program_mechanics::artifacts::library::MillPlayer::Target { .. }
                    | np_program_mechanics::artifacts::library::MillPlayer::TargetCurrentController { .. }
                    | np_program_mechanics::artifacts::library::MillPlayer::TargetGroup { .. },
                ..
            } | LibraryInstruction::MillAmountAndFollowup {
                player: np_program_mechanics::artifacts::library::MillPlayer::Target { .. }
                    | np_program_mechanics::artifacts::library::MillPlayer::TargetCurrentController { .. }
                    | np_program_mechanics::artifacts::library::MillPlayer::TargetGroup { .. },
                ..
            } | LibraryInstruction::MillTargetGroupEachGraveyard { .. }
        }
    );
    // These foreign-library effects bind the opponent through the library
    // instruction, rather than Operation::target_slot.
    let uses_foreign_library_target = matches!(operation, Operation::Library {
        instruction: LibraryInstruction::PlayOpponentTopThisTurn
            | LibraryInstruction::PlayOpponentTopThreeNextOwnTurn,
    });
    let uses_give_control_target = matches!(
        operation,
        Operation::GiveControl {
            recipient: RecipientRef::AnnouncedTarget { .. }
                | RecipientRef::TargetController { .. },
            ..
        }
    );
    let uses_exchange_control_target = matches!(
        operation,
        Operation::ExchangePermanentControl { left, right }
            if matches!(
                left,
                np_program_mechanics::artifacts::instruction::ExchangePermanentRef::Target { .. }
            ) || matches!(
                right,
                np_program_mechanics::artifacts::instruction::ExchangePermanentRef::Target { .. }
            )
    );
    let uses_draw_target_group = matches!(
        operation,
        Operation::DrawFor {
            recipient: RecipientRef::AnnouncedPlayerSet { .. },
            ..
        } | Operation::GainLifeAmount {
            recipient: RecipientRef::AnnouncedPlayerSet { .. },
            ..
        }
    );
    let uses_selected_player_discard = matches!(operation,
        Operation::DiscardHands { players: RecipientRef::AnnouncedPlayerSet { .. }, random_count: None }
    ) || matches!(operation, Operation::ChooseCardsApnap { selection }
        if matches!(selection.players, RecipientRef::AnnouncedPlayerSet { .. }));
    let uses_amount_target = operation.amount_operands().any(amount_uses_target);
    // The exact multizone search bypasses generic ordered-leaf admission. Check
    // its exile child here so the root records the target it actually moves.
    let moves_named_search_target = if let Operation::Sequence { body } = operation
        && np_program_mechanics::vocabulary::zone_results::is_departed_name_search(operation)
    {
        validate_target_reference(
            catalog, ability, targets, target_groups, &body[0], None, None,
        )?;
        true
    } else {
        false
    };
    Ok(operation.target_slot().is_some()
        || moves_named_search_target
        || matches!(operation, Operation::TapWhileSourceControlled { .. })
        || matches!(operation, Operation::PlaceCounterGroup { .. })
        || matches!(operation, Operation::AttachTargetEquipment { .. } | Operation::AttachTargetAuraOrEquipment)
        || uses_life_target
        || matches!(operation, Operation::PlaceCounterGroups { .. } | Operation::PlaceScaledCountersOnThreeCreatures)
        || uses_draw_target_group
        || matches!(operation, Operation::GainControlAnnouncedCreatures)
        || uses_selected_player_discard
        || uses_token_recipient_target
        || matches!(operation, Operation::CreateTokenCopyBatch { subjects }
            if subjects.announced_group().is_some()
                || *subjects == np_program_mechanics::artifacts::instruction::TokenCopyBatchSubjects::TargetPlayerCreatures)
        || uses_mill_target
        || uses_foreign_library_target
        || uses_give_control_target
        || uses_exchange_control_target
        || uses_amount_target
        || matches!(
            operation,
            Operation::DoubleCountersOnTargets {
                announced_target_count: true,
                ..
            } | Operation::DestroyForControllerTokens { .. }
            | Operation::MoveAnnouncedTargets { .. }
            | Operation::ModifyAnnouncedCreatures { .. }
            | Operation::DestroyTargets {
                announced_target_count: true,
                ..
            } | Operation::AddCountersToTargets {
                announced_target_count: true,
                ..
            } | Operation::PutGraveyardTargetsInLibrary { .. }
            | Operation::ReanimateGraveyardTargetsWithSelfDamage
            | Operation::ReanimateSmallGraveyardCreaturesThenCounter
            | Operation::ProhibitDamageGroupBlocking
            | Operation::ReturnDistinctOpponentPermanentsToHand
            | Operation::TapAnnouncedPermanentsOfTargetPlayer
            | Operation::ExileSameGraveyardThenDrain
            | Operation::ExileGraveyardGroupWithLife { .. }
            | Operation::ExileGraveyardGroupForClue { .. }
            | Operation::ExileGraveyardGroupForCopies { .. }
            | Operation::PhaseOutTargets {}
            | Operation::AirbendTargets { .. }
            | Operation::SetTargetGroupColorUntilEndOfTurn { .. }
            | Operation::GrantFlyingToAnnouncedAttackers
            | Operation::ModifyTargetThroughNextTurn { target: None, .. }
            | Operation::FightWithEnchantedCreature { target: None }
            | Operation::SetCreatureSubtypeSet {
                recipients: np_program_mechanics::artifacts::instruction::SubtypeSetRecipients::UpToTwoCreatures, ..
            }
        )
        || matches!(operation, Operation::CreaturePowerDamage { .. })
        || np_program_mechanics::vocabulary::zone_results::is_creature_exile_body(operation)
        || np_program_mechanics::vocabulary::zone_results::graveyard_creature_life_or_draw(operation)
        || np_program_mechanics::vocabulary::zone_results::prior_zone_permanent_condition_target(operation).is_some())
}

pub(super) fn validate_version<C: AdmissionHost>(
    catalog: &C,
    ability: &AbilityDefinition,
    operation: &Operation,
) -> Result<(), Error> {
    let expanded = matches!(
        operation,
        Operation::DamageAmount { .. }
            | Operation::DamageBatch { .. }
            | Operation::LifeBatch { .. }
            | Operation::DestructionBatch { .. }
            | Operation::OptionalControlled { .. }
            | Operation::AddSourceCounters { .. }
            | Operation::AddSourceCountersAmount { .. }
            | Operation::ModifySource { .. }
            | Operation::ModifyTargetDynamic { .. }
            | Operation::ModifySourceDynamic { .. }
            | Operation::ModifyBoundAttackerDynamic { .. }
            | Operation::ModifyBoundEntryObject { .. }
            | Operation::ModifyBoundPowerCostPermanent { .. }
            | Operation::OfferGraftCounterMovement
            | Operation::ModifySourceCharacteristics { .. }
            | Operation::ModifySelectionCharacteristics { .. }
            | Operation::ModifyTargetCharacteristics { .. }
            | Operation::ModifySourceAttachment { .. }
            | Operation::UntapSourceAttachment { .. }
            | Operation::RegenerateSourceAttachment { .. }
            | Operation::AddCountersToAttached { .. }
            | Operation::GrantSourceAttachmentDeclarationRestriction { .. }
            | Operation::CreateTokenAmount { .. }
            | Operation::CreateTokenDynamicPT { .. }
            | Operation::CreateToken {
                recipient: Some(_),
                ..
            }
    );
    if expanded && catalog.schema_version() < 3 {
        return Err(invalid_artifact(format!(
            "ability {} needs a versioned effect operand",
            ability.id
        )));
    }
    Ok(())
}
