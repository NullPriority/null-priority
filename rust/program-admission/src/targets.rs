use np_program_mechanics::artifacts::{
    CardType, ChosenCreatureTypeResult, ControllerRelation, CreatureTypeChoiceEffect,
    CreatureTypeTargetSet, ObjectPredicate, Operation, RecipientRef, TargetRequirement,
};
use np_program_mechanics::artifacts::library::LibraryInstruction;
use np_game_types::object::Zone;
use super::predicates::{battlefield_creature, battlefield_only, is_permanent_target_requirement};

pub fn operation_target_is_supported(
    operation: &Operation,
    requirement: &TargetRequirement,
    schema_version: u16,
    is_spell: bool,
) -> bool {
    let creature = matches!(requirement, TargetRequirement::Creature)
        || matches!(requirement, TargetRequirement::Object { predicate } if battlefield_creature(predicate));
    let permanent = is_permanent_target_requirement(requirement, schema_version);
    match operation {
        Operation::ApplyCreatureModifierPlan {
            plan: np_program_mechanics::artifacts::instruction::CreatureModifierPlan::CombatGrowthIfToxic,
        } => schema_version == 6 && !is_spell
            && matches!(requirement, TargetRequirement::Object { predicate }
                if battlefield_creature(predicate) && predicate.controller == ControllerRelation::ContextController),
        Operation::ApplyCreatureModifierPlan { .. } => schema_version >= 6 && is_spell && creature,
        Operation::GrantTemporaryBounceActivation { .. } => schema_version == 6 && is_spell && creature,
        Operation::OfferManaForOpponentsIslands =>
            schema_version >= 6 && matches!(requirement, TargetRequirement::OpponentPlayer),
        Operation::EntrantPower {
            effect: np_program_mechanics::artifacts::instruction::EntrantPowerEffect::OpponentLosesStatDifference,
        } => schema_version >= 6 && *requirement == TargetRequirement::OpponentPlayer,
        Operation::DamageBatch { batch } if batch.binds_announced_controller() => {
            schema_version >= 6 && match requirement {
                TargetRequirement::Player => true,
                TargetRequirement::OpponentPlayer => is_spell && batch.recipients.len() == 1,
                TargetRequirement::PlayerOrPlaneswalker => is_spell && batch.recipients.len() == 2
                    && matches!(batch.amount, np_program_mechanics::artifacts::quantity::AmountExpr::Captured(
                        np_program_mechanics::artifacts::quantity::BoundAmountRef::AnnouncedX)),
                _ => false,
            }
        }
        Operation::CreateAttachedArmorToken { target:0, .. } =>
            schema_version >= 6 && !is_spell && permanent,
        Operation::CreateAttachedRoleToken { target: 0, .. } => {
            schema_version >= 6 && creature
        }
        Operation::Earthbend { .. } => {
            schema_version >= 6
                && matches!(
                    requirement,
                    TargetRequirement::Object { predicate }
                        if predicate.zones.as_slice() == [Zone::Battlefield]
                            && (predicate.types_all.contains(&CardType::Land)
                                || predicate.types_any.contains(&CardType::Land))
                )
        }
        Operation::ChooseCardsApnap { selection } if selection.is_announced_x_damage_target_discard() =>
            schema_version == 6 && is_spell && *requirement == TargetRequirement::OpponentPlayerOrPlaneswalker,
        Operation::ChooseCardsApnap { selection } if schema_version >= 6 => match selection.players
        {
            RecipientRef::AnnouncedTarget { slot: 0 }
                if matches!(selection.action, np_program_mechanics::artifacts::ApnapAction::SacrificeForLife { .. }) =>
            {
                is_spell && matches!((selection.action, requirement),
                    (np_program_mechanics::artifacts::ApnapAction::SacrificeForLife { opponent_only: true, .. },
                        TargetRequirement::OpponentPlayer)
                    | (np_program_mechanics::artifacts::ApnapAction::SacrificeForLife { opponent_only: false, .. },
                        TargetRequirement::Player)
                )
            }
            RecipientRef::AnnouncedTarget { slot: 0 }
                if selection.action == np_program_mechanics::artifacts::ApnapAction::ExileGreatestManaValue =>
            {
                is_spell && matches!(requirement, TargetRequirement::OpponentPlayer)
            }
            RecipientRef::AnnouncedTarget { .. }
                if matches!(selection.action, np_program_mechanics::artifacts::ApnapAction::PlaceCounters { .. }) =>
            {
                matches!(requirement, TargetRequirement::OpponentPlayer)
            }
            RecipientRef::TargetController { .. } => {
                permanent
                    || matches!(
                        requirement,
                        TargetRequirement::StackSpell { .. }
                            | TargetRequirement::StackSpellOrAbility { .. }
                            | TargetRequirement::StackAbility { .. }
                    )
            }
            RecipientRef::TargetOwner { .. } => permanent,
            _ => matches!(
                requirement,
                TargetRequirement::Player | TargetRequirement::OpponentPlayer
            ),
        },
        Operation::ChooseCardsApnap { .. } => false,
        Operation::CommittedSacrifice { spec } if schema_version >= 6 => match spec.followup {
            np_program_mechanics::artifacts::SacrificeFollowup::DealDamage { .. } => {
                creature
                    || matches!(
                        requirement,
                        TargetRequirement::AnyTarget
                            | TargetRequirement::Player
                            | TargetRequirement::PlayerOrPlaneswalker
                            | TargetRequirement::OpponentPlayer
                            | TargetRequirement::OpponentPlayerOrPlaneswalker
                            | TargetRequirement::Planeswalker
                            | TargetRequirement::CreatureOrPlaneswalker
                            | TargetRequirement::Battle
                    )
            }
            _ => false,
        },
        Operation::CommittedSacrifice { .. } => false,
        Operation::UntapTarget { .. } => {
            if schema_version >= 6 {
                permanent
            } else {
                matches!(requirement, TargetRequirement::Object { predicate }
                if battlefield_only(predicate) && predicate.subtypes_any == [String::from("forest")])
            }
        }
        Operation::TapTarget { .. } => permanent,
        Operation::ReanimateThenGainToughness => schema_version >= 6 && !is_spell
            && matches!(requirement, TargetRequirement::OwnGraveyard { predicate, maximum_mana_value: None }
                if predicate == &ObjectPredicate {
                    zones: vec![Zone::Graveyard], types_any: vec![CardType::Creature], ..Default::default()
                } || predicate == &ObjectPredicate {
                    zones: vec![Zone::Graveyard], types_all: vec![CardType::Creature], ..Default::default()
                }),
        Operation::GrantCastPermission {
            grant: np_program_mechanics::artifacts::instruction::CastPermissionGrant::GrantOwnGraveyardFlashback { target: Some(0) },
        } => schema_version >= 6 && matches!(requirement, TargetRequirement::OwnGraveyard {
            predicate, maximum_mana_value: None,
        } if predicate == &ObjectPredicate { zones: vec![Zone::Graveyard],
            types_any: vec![CardType::Instant, CardType::Sorcery], ..Default::default() }),
        Operation::ReanimateAttacking => schema_version >= 6 && !is_spell
            && matches!(requirement, TargetRequirement::OwnGraveyard { predicate, .. }
                if predicate.zones == [Zone::Graveyard]
                    && (predicate.types_any == [CardType::Creature] || predicate.types_all == [CardType::Creature])),
        Operation::GiveOtherControlledPermanents if schema_version >= 6 && !is_spell =>
            matches!(requirement, TargetRequirement::OpponentPlayer),
        Operation::ReanimateWithSubtypeEntryCounter { count, .. } => schema_version >= 6
            && matches!(requirement, TargetRequirement::OwnGraveyard { predicate, maximum_mana_value: None }
                if match (is_spell, count) {
                    (true, 2) => predicate == &ObjectPredicate {
                        zones: vec![Zone::Graveyard], types_any: vec![CardType::Creature],
                        ..ObjectPredicate::default()
                    },
                    (false, 1) => predicate.zones == [Zone::Graveyard]
                        && predicate.types_any == [CardType::Creature]
                        && predicate.mana_value == Some(np_program_mechanics::artifacts::object_predicate::ManaValueFilter::AtMostSourcePower),
                    _ => false,
                }),
        Operation::ReanimateWithForm { form, .. } =>
            schema_version == 6 && super::reanimated_forms::target_matches(requirement, *form, is_spell),
        Operation::Reanimate { entry_counter, .. } => {
            if entry_counter.is_some() && schema_version < 6 {
                matches!(requirement, TargetRequirement::OwnGraveyard { predicate, maximum_mana_value: Some(3) }
                    if predicate.zones == [Zone::Graveyard]
                        && matches!(predicate.types_any.as_slice(),
                            [CardType::Creature, CardType::Artifact]
                            | [CardType::Artifact, CardType::Creature]))
            } else if schema_version >= 6 {
                let is_non_spell_graveyard = |predicate: &ObjectPredicate| {
                    predicate.zones == [Zone::Graveyard]
                        && predicate
                            .types_all
                            .iter()
                            .all(|t| !matches!(t, CardType::Instant | CardType::Sorcery))
                        && predicate
                            .types_any
                            .iter()
                            .all(|t| !matches!(t, CardType::Instant | CardType::Sorcery))
                };
                np_program_mechanics::vocabulary::zone_results::is_bounded_own_graveyard_permanent_target(requirement, 3)
                    || matches!(
                        requirement,
                        TargetRequirement::OwnGraveyard { predicate, .. }
                            | TargetRequirement::AnyGraveyard { predicate, .. }
                            | TargetRequirement::Object { predicate }
                            if is_non_spell_graveyard(predicate)
                    )
            } else {
                np_program_mechanics::vocabulary::zone_results::is_bounded_own_graveyard_permanent_target(requirement, 3)
            }
        }
        Operation::OptionalControlled { optional } => match optional.body.first() {
            Some(Operation::Sequence { body }) if schema_version >= 6 => {
                !body.is_empty()
                    && body.iter().all(|child| {
                        operation_target_is_supported(child, requirement, schema_version, is_spell)
                    })
            }
            Some(child) => operation_target_is_supported(child, requirement, schema_version, is_spell),
            None => false,
        },
        Operation::AdjustTargetTimeCountersWithX { add } => {
            use np_program_mechanics::artifacts::action_targets::SuspendedBattlefieldBranch as Branch;
            schema_version == 6 && is_spell && matches!(requirement,
                TargetRequirement::PermanentOrSuspended { battlefield }
                    if *battlefield == if *add { Branch::PermanentWithTimeCounter } else { Branch::AnyPermanent })
        }
        Operation::AddCounters { target: 0, kind: np_program_mechanics::artifacts::CounterKind::Time, count: 2 }
            if schema_version == 6 && matches!(requirement, TargetRequirement::PermanentOrSuspended {
                battlefield: np_program_mechanics::artifacts::action_targets::SuspendedBattlefieldBranch::PermanentWithTimeCounter,
            }) => true,
        Operation::RemoveCounters { target: Some(0), kind: np_program_mechanics::artifacts::CounterKind::Time, count: 2 }
            if schema_version == 6 && matches!(requirement, TargetRequirement::PermanentOrSuspended {
                battlefield: np_program_mechanics::artifacts::action_targets::SuspendedBattlefieldBranch::AnyPermanent,
            }) => true,
        Operation::AddCounters { .. } | Operation::AddCountersAmount { .. }
            if schema_version >= 6 =>
        {
            permanent || matches!(requirement, TargetRequirement::MentorAttackingCreature)
        }
        Operation::AddCounters {
            target: 0,
            kind: np_program_mechanics::artifacts::CounterKind::PlusOnePlusOne,
            count: 1,
        } => creature || matches!(requirement, TargetRequirement::MentorAttackingCreature),
        Operation::SearchTargetNamedLibrary { .. } if schema_version >= 6 => {
            matches!(
                requirement,
                TargetRequirement::Player | TargetRequirement::OpponentPlayer
            )
        }
        Operation::Library { instruction: LibraryInstruction::PlayOpponentTopThisTurn
            | LibraryInstruction::PlayOpponentTopThreeNextOwnTurn
            | LibraryInstruction::SearchAndPartition { .. } } =>
            schema_version >= 6 && matches!(requirement, TargetRequirement::OpponentPlayer),
        Operation::Library { instruction: LibraryInstruction::ShuffleTargetPlayer } =>
            schema_version >= 6 && matches!(requirement, TargetRequirement::Player),
        Operation::Library {
            instruction:
                LibraryInstruction::Selection {
                    selection:
                        np_program_mechanics::artifacts::private_selection::LibrarySelection::SearchTargetedLibrary {
                            library_player_slot,
                            name_target_slot,
                            ..
                        },
                },
        } if schema_version >= 6 => {
            if library_player_slot.is_some() {
                matches!(
                    requirement,
                    TargetRequirement::Player | TargetRequirement::OpponentPlayer
                )
            } else if name_target_slot.is_some() {
                permanent
            } else {
                false
            }
        }
        Operation::DamageFromBlockedAttacker { target: 0 } => schema_version >= 6 && !is_spell && creature,
        Operation::ReflexiveOwnDeathPowerDamage { target: 0 } =>
            schema_version == 6 && matches!(requirement, TargetRequirement::AnyTarget),
        Operation::DamageFromOccurrence { target: 0, amount } if schema_version >= 6 => {
            use np_program_mechanics::artifacts::quantity::{
                AmountExpr, BoundAmountRef, ObjectRead, PaidObjectCharacteristic,
            };
            matches!(requirement, TargetRequirement::AnyTarget)
                || (matches!(requirement, TargetRequirement::OpponentPlayerOrPlaneswalker)
                    && matches!(amount, AmountExpr::Fixed(1..)))
                || (matches!(requirement, TargetRequirement::DamageableOrPlayer { .. })
                    && matches!(amount, AmountExpr::Captured(BoundAmountRef::CommittedEventAmount)))
                || (matches!(requirement, TargetRequirement::PlayerOrPlaneswalker)
                    && matches!(amount, AmountExpr::Captured(BoundAmountRef::EventObjectCharacteristic {
                        characteristic: PaidObjectCharacteristic::Power,
                        read: ObjectRead::CurrentOrDeparture,
                    })))
        }
        Operation::AnnouncedXCreatureCohortDamage { .. } | Operation::DoubleTargetPowerAnnouncedX =>
            schema_version == 6 && is_spell && *requirement == TargetRequirement::Creature,
        Operation::DamagePlayerAndCreatures { target: 0, .. } =>
            schema_version >= 6 && is_spell && requirement == &TargetRequirement::Player,
        Operation::TargetedDamageWithExcessTreasure { target: 0, announced_creature_only, .. } =>
            schema_version >= 6 && is_spell && (if *announced_creature_only { creature } else {
                matches!(requirement, TargetRequirement::AnyTarget)
            }),
        Operation::TargetedDamageWithExcessPowerAndTrample { target: 0, .. } => schema_version >= 6 && is_spell && creature,
        Operation::TargetedDamageWithExcessLifeGain { target: 0, .. } => schema_version >= 6
            && !is_spell && matches!(requirement, TargetRequirement::Object { predicate }
                if predicate.controller == np_program_mechanics::artifacts::ControllerRelation::Opponent
                    && predicate.zones == [Zone::Battlefield]
                    && (predicate.types_any == [CardType::Creature] || predicate.types_all == [CardType::Creature])),
        Operation::TargetedDamageWithLifeGain { target: 0, .. } => schema_version >= 6
            && is_spell && matches!(requirement, TargetRequirement::AnyTarget | TargetRequirement::PlayerOrPlaneswalker),
        Operation::UnpreventableDamage { target: 0, amount: 1.. } =>
            schema_version >= 6 && is_spell && matches!(requirement, TargetRequirement::AnyTarget),
        Operation::DamageAmount {
            amount: np_program_mechanics::artifacts::quantity::AmountExpr::Captured(
                np_program_mechanics::artifacts::quantity::BoundAmountRef::CommittedCastManaValue),
            target: 0,
        } if matches!(requirement, TargetRequirement::PlayerOtherThanCastActor) =>
            schema_version >= 6 && !is_spell,
        Operation::ExileTargetUpToRevealedPower => schema_version >= 6 && creature,
        Operation::Damage { .. }
        | Operation::DamageAmount { .. }
        | Operation::DamageWithDeathExile { .. } => {
            creature
                || matches!(
                    requirement,
                    TargetRequirement::Player | TargetRequirement::AnyTarget
                )
                || (schema_version >= 4
                    && matches!(
                        requirement,
                        TargetRequirement::Planeswalker
                            | TargetRequirement::CreatureOrPlaneswalker
                    ))
                || (schema_version >= 6
                    && (matches!(
                        requirement,
                        TargetRequirement::OpponentPlayer
                            | TargetRequirement::PlayerOrPlaneswalker
                            | TargetRequirement::OpponentPlayerOrPlaneswalker
                            | TargetRequirement::DamageableOrPlayer { .. }
                            | TargetRequirement::Battle
                    ) || matches!(
                        requirement,
                        TargetRequirement::Object { predicate }
                            if battlefield_only(predicate)
                                && !predicate.types_any.is_empty()
                                && predicate.types_any.iter().all(|t| matches!(
                                    t,
                                    CardType::Creature | CardType::Planeswalker | CardType::Battle
                                ))
                    ) || matches!(
                        requirement,
                        TargetRequirement::Object { predicate }
                            if battlefield_only(predicate)
                                && matches!(
                                    predicate.combat_state,
                                    Some(
                                        np_program_mechanics::artifacts::CombatStateFilter::Attacking
                                            | np_program_mechanics::artifacts::CombatStateFilter::Blocking
                                            | np_program_mechanics::artifacts::CombatStateFilter::AttackingOrBlocking
                                            | np_program_mechanics::artifacts::CombatStateFilter::UnblockedAttacking
                                            | np_program_mechanics::artifacts::CombatStateFilter::BlockedAttacking
                                            | np_program_mechanics::artifacts::CombatStateFilter::AttackingAlone
                                            | np_program_mechanics::artifacts::CombatStateFilter::BlockingSource
                                            | np_program_mechanics::artifacts::CombatStateFilter::BlockedBySource
                                            | np_program_mechanics::artifacts::CombatStateFilter::BlockingOrBlockedBySource
                                            | np_program_mechanics::artifacts::CombatStateFilter::AttackingActor
                                            | np_program_mechanics::artifacts::CombatStateFilter::AttackingActorOrPlaneswalker
                                    )
                                )
                    )))
        }
        Operation::GainLifeAmount {
            recipient: RecipientRef::AnnouncedTarget { .. },
            ..
        } if schema_version >= 6 => matches!(
            requirement,
            TargetRequirement::Player | TargetRequirement::OpponentPlayer
        ),
        Operation::GainLifeAmount {
            amount: np_program_mechanics::artifacts::quantity::AmountExpr::Captured(
                np_program_mechanics::artifacts::quantity::BoundAmountRef::CounterTargetManaValue,
            ),
            recipient: RecipientRef::TargetController { slot: 0 },
        } if schema_version >= 6 && is_spell => matches!(
            requirement,
            TargetRequirement::StackSpell { exclude_self: true, .. }
        ),
        Operation::GainLifeAmount {
            recipient: RecipientRef::TargetController { .. },
            ..
        } if schema_version >= 6 => permanent,
        Operation::DrawFor {
            amount: 1, recipient: RecipientRef::TargetController { slot: 0 },
        } if schema_version >= 6 && matches!(requirement, TargetRequirement::StackSpell { .. }) => true,
        Operation::DrawFromResult {
            result: np_program_mechanics::artifacts::instruction::DrawResultSource::RevealedOpponentHand { .. },
        } => schema_version >= 6 && is_spell && matches!(requirement, TargetRequirement::OpponentPlayer),
        Operation::ManifestForTargetController { .. } => schema_version >= 6 && is_spell && creature,
        Operation::DrawTargetOpponentHandSurplus =>
            schema_version >= 6 && is_spell && *requirement == TargetRequirement::OpponentPlayer,
        Operation::DrawByPublicCount { quantity } => schema_version == 6
            && quantity.uses_player_target() && *requirement == TargetRequirement::Player,
        Operation::OfferSeatDraw { offer } => schema_version == 6
            && offer.seats == np_program_mechanics::artifacts::instruction::DrawOfferSeats::TargetOpponent
            && *requirement == TargetRequirement::OpponentPlayer,
        Operation::DrawForAmount { .. } => schema_version >= 6 && is_spell
            && matches!(requirement, TargetRequirement::Player | TargetRequirement::OpponentPlayer),
        Operation::DrawFor { recipient, .. } => {
            if matches!(recipient, RecipientRef::ContextPlayer) {
                false
            } else if matches!(recipient, RecipientRef::AnnouncedTarget { .. })
                && schema_version >= 6
            {
                matches!(
                    requirement,
                    TargetRequirement::Player | TargetRequirement::OpponentPlayer
                )
            } else {
                permanent
                    || matches!(requirement, TargetRequirement::Object { predicate }
                        if predicate.zones == [Zone::Graveyard])
            }
        }
        Operation::PutExiledCardInOwnerGraveyard { target: 0 } =>
            schema_version >= 6 && is_spell && *requirement == TargetRequirement::face_up_exiled_card(),
        Operation::ShuffleTargetIntoOwnerLibrary { target: 0 }
            if schema_version >= 6 && *requirement == TargetRequirement::face_up_exiled_card() =>
        {
            !is_spell
        }
        Operation::ExileOwnGraveyardPermanentForPlay =>
            schema_version >= 6 && !is_spell && requirement.is_own_graveyard_permanent_card(),
        Operation::ExileSourceWithAttacker => schema_version == 6 && permanent,
        Operation::Exile { .. }
        | Operation::ExileTargets { .. }
        | Operation::ShuffleTargetIntoOwnerLibrary { .. }
        | Operation::RevealLibraryTopFor { .. } => {
            permanent
                || matches!(requirement, TargetRequirement::Object { predicate }
                if predicate.zones == [Zone::Graveyard])
                || (schema_version >= 6
                    && matches!(
                        operation,
                        Operation::Exile { .. } | Operation::ExileTargets { .. }
                    )
                    && matches!(
                        requirement,
                        TargetRequirement::AnyGraveyard { .. }
                            | TargetRequirement::OwnGraveyard { .. }
                    ))
        }
        Operation::OptionalWholeHandRedraw {
            plan: np_program_mechanics::artifacts::instruction::OptionalHandRedrawPlan::ControllerForTargetDamage { .. },
        } => schema_version >= 6 && matches!(requirement, TargetRequirement::OpponentPlayer),
        Operation::ExtraTurn { .. } | Operation::ScheduleTurnSkip { .. } => {
            matches!(requirement, TargetRequirement::Player)
                || (schema_version >= 6
                    && matches!(requirement, TargetRequirement::OpponentPlayer))
        }
        Operation::OfferOptionalManaPayment { .. } if operation.is_retarget_payment() =>
            schema_version >= 6 && is_spell && matches!(requirement, TargetRequirement::SingleTargetSpell),
        Operation::OfferOptionalManaPayment { .. } => matches!(
            requirement,
            TargetRequirement::Player | TargetRequirement::OpponentPlayer
        ),
        Operation::CounterUnlessPaid { target: 0, .. }
            if schema_version >= 6 && !is_spell && matches!(requirement,
                TargetRequirement::StackSpellOrAbility { exclude_self: true, predicate: None }) => true,
        Operation::CounterUnlessPaid { .. } | Operation::CounterUnlessPaidAmount { .. } => matches!(
            requirement,
            TargetRequirement::StackSpell { exclude_self, .. } if *exclude_self || !is_spell
        ),
        Operation::ReturnToHandTargets { targets } if schema_version == 6 && is_spell
            && targets == &[0] && matches!(requirement, TargetRequirement::PermanentOrSuspended {
                battlefield: np_program_mechanics::artifacts::action_targets::SuspendedBattlefieldBranch::NonlandPermanent,
            }) => true,
        Operation::ReturnToHandTargets { .. } => {
            schema_version >= 6
                && (permanent
                    || matches!(
                        requirement,
                        TargetRequirement::OwnGraveyard { .. }
                            | TargetRequirement::AnyGraveyard { .. }
                    )
                    || matches!(requirement, TargetRequirement::Object { predicate }
                        if predicate.zones == [Zone::Graveyard]))
        }
        Operation::ChooseNewStackTargets => schema_version == 6 && is_spell
            && matches!(requirement, TargetRequirement::StackSpell { exclude_self: true, .. }
                | TargetRequirement::StackSpellOrAbility { exclude_self: true, .. }),
        Operation::MoveSpellOrPermanent { destination } => {
            use np_program_mechanics::artifacts::instruction::MixedOwnerDestination;
            schema_version >= 6 && match destination {
                MixedOwnerDestination::Hand => !is_spell && requirement.is_spell_or_battlefield_permanent(),
                MixedOwnerDestination::LibrarySecondFromTop => is_spell && requirement.is_spell_or_nonland_permanent(),
            }
        }
        Operation::ReturnOpponentSpellOrNonlandToHand =>
            schema_version >= 6 && is_spell && requirement.is_opponent_spell_or_nonland_permanent(),
        Operation::ReturnSpellToHand { or_creature: false } if !is_spell =>
            schema_version >= 6 && requirement.is_opponent_stack_spell(),
        Operation::ReturnSpellToHand { or_creature } => schema_version >= 6 && is_spell &&
            if *or_creature {
                requirement.is_spell_or_battlefield_creature()
            } else {
                matches!(requirement, TargetRequirement::StackSpell { predicate: None, .. })
                    || matches!(requirement, TargetRequirement::StackSpell {
                        exclude_self: true, predicate: Some(predicate),
                    } if predicate == &ObjectPredicate {
                        zones: vec![Zone::Stack], types_any: vec![CardType::Instant, CardType::Sorcery],
                        ..Default::default()
                    })
            },
        Operation::ReturnElfCardAndGainPowerLife { .. } => schema_version >= 6
            && matches!(requirement, TargetRequirement::OwnGraveyard { predicate, maximum_mana_value: None }
                if predicate.zones == [Zone::Graveyard] && predicate.subtypes_any == ["elf"]),
        Operation::ExileCreatureAndLoseToughnessLifeWithoutHuman { .. } => schema_version >= 6 && creature,
        Operation::ReturnToHand { target: 0 }
            if *requirement == TargetRequirement::owned_exiled_flashback_card() =>
        {
            schema_version >= 6 && is_spell
        }
        Operation::ReturnToHand { .. } => {
            permanent
                || matches!(requirement, TargetRequirement::OwnGraveyard { .. })
                || (schema_version >= 6
                    && (matches!(requirement, TargetRequirement::AnyGraveyard { .. })
                        || matches!(requirement, TargetRequirement::Object { predicate }
                            if predicate.zones == [Zone::Graveyard])))
        }
        Operation::InspectHandAndAct {
            target: np_program_mechanics::artifacts::instruction::HandInspectionTarget::TargetSlot { .. },
            ..
        } if schema_version >= 6 => matches!(
            requirement,
            TargetRequirement::Player | TargetRequirement::OpponentPlayer
        ),
        Operation::InspectTargetLibrary { opponent_only, .. } if schema_version >= 6 => {
            if *opponent_only {
                matches!(requirement, TargetRequirement::OpponentPlayer)
            } else {
                matches!(
                    requirement,
                    TargetRequirement::Player | TargetRequirement::OpponentPlayer
                )
            }
        }
        Operation::Library {
            instruction:
                LibraryInstruction::Mill {
                    player: np_program_mechanics::artifacts::library::MillPlayer::Target { .. },
                    ..
                }
                | LibraryInstruction::MillAmount {
                    player: np_program_mechanics::artifacts::library::MillPlayer::Target { .. },
                    ..
                }
                | LibraryInstruction::MillAndFollowup {
                    player: np_program_mechanics::artifacts::library::MillPlayer::Target { .. },
                    ..
                }
                | LibraryInstruction::MillAmountAndFollowup {
                    player: np_program_mechanics::artifacts::library::MillPlayer::Target { .. },
                    ..
                }
                | LibraryInstruction::ExileTop {
                    player: np_program_mechanics::artifacts::library::MillPlayer::Target { .. },
                    ..
                },
        } => matches!(
            requirement,
            TargetRequirement::Player | TargetRequirement::OpponentPlayer
        ),
        Operation::Library {
            instruction:
                LibraryInstruction::Mill {
                    player:
                        np_program_mechanics::artifacts::library::MillPlayer::TargetCurrentController { .. },
                    ..
                }
                | LibraryInstruction::MillAmount {
                    player:
                        np_program_mechanics::artifacts::library::MillPlayer::TargetCurrentController { .. },
                    ..
                }
                | LibraryInstruction::MillAndFollowup {
                    player:
                        np_program_mechanics::artifacts::library::MillPlayer::TargetCurrentController { .. },
                    ..
                }
                | LibraryInstruction::MillAmountAndFollowup {
                    player:
                        np_program_mechanics::artifacts::library::MillPlayer::TargetCurrentController { .. },
                    ..
                }
                | LibraryInstruction::ExileTop {
                    player:
                        np_program_mechanics::artifacts::library::MillPlayer::TargetCurrentController { .. },
                    ..
                },
        } if schema_version >= 6 => {
            permanent
                || matches!(
                    requirement,
                    TargetRequirement::StackSpell { .. }
                        | TargetRequirement::StackSpellOrAbility { .. }
                        | TargetRequirement::StackAbility { .. }
                )
        }
        Operation::MovePublicZoneSet { selection }
        | Operation::MovePublicZoneSetWithFollowup { selection, .. }
            if schema_version >= 6 =>
        {
            match selection {
                np_program_mechanics::artifacts::instruction::PublicZoneSelection::Filtered {
                    scope:
                        np_program_mechanics::artifacts::instruction::PublicZoneSeatScope::TargetPlayer {
                            ..
                        },
                    ..
                } => matches!(
                    requirement,
                    TargetRequirement::Player | TargetRequirement::OpponentPlayer
                ),
                np_program_mechanics::artifacts::instruction::PublicZoneSelection::Filtered {
                    scope:
                        np_program_mechanics::artifacts::instruction::PublicZoneSeatScope::TargetOwner {
                            ..
                        },
                    ..
                } => {
                    permanent
                        || matches!(
                            requirement,
                            TargetRequirement::OwnGraveyard { .. }
                                | TargetRequirement::AnyGraveyard { .. }
                        )
                        || matches!(
                            requirement,
                            TargetRequirement::Object { predicate }
                                if predicate.zones == [Zone::Graveyard]
                        )
                }
                np_program_mechanics::artifacts::instruction::PublicZoneSelection::SameName {
                    origin: Zone::Battlefield,
                    ..
                } => permanent,
                np_program_mechanics::artifacts::instruction::PublicZoneSelection::SameName {
                    origin: Zone::Graveyard,
                    ..
                } => {
                    matches!(
                        requirement,
                        TargetRequirement::OwnGraveyard { .. }
                            | TargetRequirement::AnyGraveyard { .. }
                    ) || matches!(
                        requirement,
                        TargetRequirement::Object { predicate }
                            if predicate.zones == [Zone::Graveyard]
                    )
                }
                _ => false,
            }
        }
        Operation::RecycleGraveyardsIntoLibraries {
            players: RecipientRef::AnnouncedTarget { .. },
            ..
        } if schema_version >= 6 => matches!(
            requirement,
            TargetRequirement::Player | TargetRequirement::OpponentPlayer
        ),
        Operation::LifeBatch { batch } if matches!(requirement,
            TargetRequirement::PlayerLostLifeThisTurn | TargetRequirement::PlayerDamagedBySourceThisTurn) => {
            schema_version >= 6 && !is_spell
                && matches!(batch.losers, RecipientRef::AnnouncedTarget { slot:0 })
                && matches!(batch.amount, np_program_mechanics::artifacts::quantity::AmountExpr::Fixed(1))
                && matches!(batch.gain, np_program_mechanics::artifacts::recipient::CompanionGain::None)
        }
        Operation::LifeBatch { batch } => {
            if matches!(
                batch.losers,
                RecipientRef::ContextPlayer | RecipientRef::OccurrenceController
            ) {
                false
            } else if matches!(batch.losers, RecipientRef::TargetController { .. }) {
                schema_version >= 6
                    && (permanent
                        || matches!(
                            requirement,
                            TargetRequirement::StackSpell { .. }
                                | TargetRequirement::StackSpellOrAbility { .. }
                        ))
            } else {
                matches!(requirement, TargetRequirement::Player)
                    || (schema_version >= 6
                        && matches!(requirement, TargetRequirement::OpponentPlayer))
            }
        }
        Operation::DestructionBatch { batch }
        | Operation::DestroyAllWithFollowup { batch, .. }
            if matches!(batch.recipients, RecipientRef::BattlefieldControlledByTarget { .. }) =>
        {
            schema_version >= 6
                && matches!(requirement, TargetRequirement::Player | TargetRequirement::OpponentPlayer)
        }
        Operation::DestructionBatch {
            batch: np_program_mechanics::artifacts::recipient::DestructionBatch {
                recipients: RecipientRef::BattlefieldSameName { permanent_type, .. },
                ..
            },
        } => schema_version >= 6 && permanent
            && np_program_mechanics::artifacts::recipient::DestructionBatch::matches_same_name_anchor(
                *permanent_type, requirement,
            ),
        Operation::Destroy { .. }
        | Operation::DestructionBatch { .. }
        | Operation::Transform { .. } => permanent,
        Operation::DestroyAttachedSet { .. }
        | Operation::DestroyAllWithFollowup { .. }
        | Operation::AttachTargetToEntry { .. }
        | Operation::AttachEntryToTarget { .. }
            if schema_version >= 6 =>
        {
            permanent
        }
        Operation::GrantZoneObjectKeyword { .. } | Operation::ProhibitRegenerationThisTurn { .. }
            if schema_version >= 6 => creature,
        Operation::Regenerate { .. } if schema_version >= 6 => permanent,
        Operation::CreateToken { recipient: Some(RecipientRef::AllPlayersExceptTarget { .. }), .. } =>
            schema_version >= 6 && matches!(requirement, TargetRequirement::Player),
        Operation::CreateToken { recipient, .. }
        | Operation::CreateTokenAmount { recipient, .. }
        | Operation::CreateTokenDynamicPT { recipient, .. } => {
            if schema_version >= 6
                && matches!(recipient, Some(RecipientRef::AnnouncedTarget { .. }))
            {
                matches!(
                    requirement,
                    TargetRequirement::Player | TargetRequirement::OpponentPlayer
                )
            } else {
                permanent
                    || (schema_version >= 6
                        && matches!(recipient, Some(RecipientRef::TargetController { .. }))
                        && matches!(requirement, TargetRequirement::StackSpell { .. }))
            }
        }
        Operation::CreateTokenCopy {
            recipient, origin, ..
        } => {
            let graveyard_creature_target = schema_version >= 6
                && matches!(
                    origin,
                    np_program_mechanics::artifacts::instruction::CopySpecOrigin::GraveyardTarget
                )
                && matches!(recipient, None | Some(RecipientRef::Controller))
                && matches!(
                    requirement,
                    TargetRequirement::OwnGraveyard { predicate, .. }
                        | TargetRequirement::AnyGraveyard { predicate, .. }
                        | TargetRequirement::Object { predicate }
                        if predicate.zones == [Zone::Graveyard]
                            && (predicate.types_all.contains(&CardType::Creature)
                                || predicate.types_any == [CardType::Creature])
                );
            permanent
                || graveyard_creature_target
                || (schema_version >= 6
                    && matches!(recipient, Some(RecipientRef::TargetController { .. }))
                    && matches!(requirement, TargetRequirement::StackSpell { .. }))
        }
        Operation::ReanimateTargets { .. } => {
            matches!(
                requirement,
                TargetRequirement::OwnGraveyard { .. } | TargetRequirement::AnyGraveyard { .. }
            ) || matches!(requirement, TargetRequirement::Object { predicate }
                if predicate.zones == [Zone::Graveyard])
        }
        Operation::Haunt { .. } if schema_version >= 6 => creature,
        Operation::ExileDeathArrivalsThenReturnTargetToHand { .. }
        | Operation::ReanimateGraveyardTargetsWithSelfDamage
            if schema_version >= 6 =>
        {
            matches!(
                requirement,
                TargetRequirement::OwnGraveyard { .. } | TargetRequirement::AnyGraveyard { .. }
            ) || matches!(requirement, TargetRequirement::Object { predicate }
                if predicate.zones == [Zone::Graveyard])
        }
        Operation::ShuffleTargetIntoLibraryThenOwnerDiscovers { .. } if schema_version >= 6 => {
            permanent
        }
        Operation::ReanimateTargetToOwner { .. } | Operation::ReanimateOwnCreatureWithRider { .. }
            if schema_version >= 6 => {
            requirement.is_graveyard_creature_card()
        }
        Operation::ReanimateWithFollowup { .. } if schema_version >= 6 => {
            matches!(
                requirement,
                TargetRequirement::OwnGraveyard { .. } | TargetRequirement::AnyGraveyard { .. }
            ) || matches!(requirement, TargetRequirement::Object { predicate }
                if predicate.zones == [Zone::Graveyard])
        }
        Operation::AddCountersToTargets { .. }
        | Operation::ModifyTargets { .. }
        | Operation::RemoveChosenCounters { .. }
        | Operation::RemoveAllTargetCounters { .. }
        | Operation::RemoveCounters { .. }
        | Operation::DoubleCountersOnTargets { .. }
        | Operation::DestroyTargets { .. }
        | Operation::MoveCounters { .. }
            if schema_version >= 6 =>
        {
            permanent
        }
        Operation::ChooseAttackingTokenDestinations {
            source: np_program_mechanics::artifacts::instruction::AttackingTokenSource::CopyOf { .. },
            destination_scope,
            declared_defender_token: false,
            other_attacker_token_result: false,
            ..
        } if schema_version >= 6
            && matches!(
                destination_scope,
                np_program_mechanics::artifacts::instruction::AttackDestinationScope::ChooseAnyDefender
                    | np_program_mechanics::artifacts::instruction::AttackDestinationScope::EachOpponentPlayer
                    | np_program_mechanics::artifacts::instruction::AttackDestinationScope::EachOpponentOrTheirPlaneswalker
            ) =>
        {
            permanent
        }
        Operation::CounterAbilityAndDestroySource if schema_version >= 6 && !is_spell => {
            requirement.is_artifact_or_enchantment_ability()
        }
        Operation::CounterSpellIfColor { target: 0, .. } | Operation::CounterSpellIf { target: 0, .. }
            if schema_version >= 6 && is_spell => {
            matches!(requirement, TargetRequirement::StackSpell { exclude_self: true, predicate: None })
        }
        Operation::CounterStackTarget { .. } => {
            matches!(
                requirement,
                TargetRequirement::StackSpell {
                    exclude_self: true,
                    ..
                }
            ) || (schema_version >= 6
                && matches!(
                    requirement,
                    TargetRequirement::StackSpell { .. }
                        | TargetRequirement::StackSpellOrAbility { .. }
                        | TargetRequirement::StackAbility { .. }
                ))
        }
        Operation::CounterStackFollowup { .. } if schema_version >= 6 => matches!(
            requirement,
            TargetRequirement::StackSpell { .. }
                | TargetRequirement::StackSpellOrAbility { .. }
                | TargetRequirement::StackAbility { .. }
        ),
        Operation::ChangeSingleStackTarget => schema_version >= 6 && requirement.is_single_stack_item(),
        Operation::RedirectStackTargetToSource { optional } => schema_version >= 6
            && (matches!(requirement, TargetRequirement::StackSpellOrAbility {
                exclude_self: true, predicate: None,
            }) || *optional && *requirement == TargetRequirement::single_target_instant_or_sorcery()),
        Operation::ChangeSingleSpellTarget | Operation::LoseLifeForTargetSpellManaValue => schema_version >= 6 && is_spell
            && matches!(requirement, TargetRequirement::SingleTargetSpell),
        Operation::CopyStackItem { .. } if schema_version >= 6 => matches!(
            requirement,
            TargetRequirement::StackSpell { .. }
                | TargetRequirement::StackSpellOrAbility { .. }
                | TargetRequirement::StackAbility { .. }
        ),
        Operation::PhaseOutPermanent { .. } | Operation::PhaseOutTargetWhileSourceControlled
            if schema_version >= 6 => permanent,
        Operation::GoadCreatures {
            scope: np_program_mechanics::artifacts::instruction::GoadCreatureScope::TargetPlayer,
        } if schema_version == 6 => matches!(requirement, TargetRequirement::Player),
        Operation::Goad { .. } if schema_version >= 6 => creature,
        Operation::Detain { .. } if schema_version >= 6 => permanent,
        Operation::Suspect { .. } | Operation::PrepareTarget { .. } if schema_version >= 6 => creature,
        Operation::SwitchPowerToughness { .. } if schema_version >= 6 => permanent,
        Operation::ChooseGraveyardCardToZone { .. } if schema_version >= 6 => matches!(
            requirement,
            TargetRequirement::Player | TargetRequirement::OpponentPlayer
        ),
        Operation::MultiplyStats { .. } if schema_version >= 6 => permanent,
        Operation::RequireBlockingThisCombat { .. } if schema_version >= 6 => creature,
        Operation::BecomeBlocked { target: 0 } if schema_version >= 6 =>
            matches!(requirement, TargetRequirement::Object { predicate }
                if *predicate == ObjectPredicate {
                    zones: vec![Zone::Battlefield], types_any: vec![CardType::Creature],
                    combat_state: Some(np_program_mechanics::artifacts::object_predicate::CombatStateFilter::UnblockedAttacking),
                    ..Default::default()
                }),
        Operation::AdjustOneTargetCounter { time_only_optional } => {
            use np_program_mechanics::artifacts::action_targets::SuspendedBattlefieldBranch as Branch;
            schema_version >= 6 && matches!(requirement,TargetRequirement::PermanentOrSuspended { battlefield }
                if *battlefield == if *time_only_optional {Branch::ControlledPermanentOrOwnedSuspended} else {Branch::AnyPermanent})
        }
        Operation::RemoveFromCombat { .. } | Operation::AdjustTargetCounterKinds
            if schema_version >= 6 => permanent,
        Operation::PlaceSourceDepartureCounters { target: 0, .. } if schema_version >= 6 => {
            matches!(requirement, TargetRequirement::Object { predicate }
                if battlefield_creature(predicate)
                    && predicate.controller == ControllerRelation::ContextController)
        }
        Operation::OfferModularCounterTransfer { .. } if schema_version >= 6 => permanent,
        Operation::ModifySelectionCharacteristics { target_player: Some(0), .. } =>
            schema_version >= 6 && is_spell && matches!(requirement, TargetRequirement::Player),
        Operation::SetTargetBasicLandType { target:0, .. } => schema_version >= 6 && !is_spell
            && matches!(requirement,TargetRequirement::Object {predicate} if battlefield_only(predicate)
                && (predicate.types_any == [CardType::Land] || predicate.types_all.contains(&CardType::Land))),
        Operation::ChooseBasicLandType {
            targets: np_program_mechanics::artifacts::instruction::BasicLandTypeTargetSet::Target0,
            ..
        } if schema_version >= 6 => matches!(
            requirement,
            TargetRequirement::Object { predicate }
                if battlefield_only(predicate)
                    && (predicate.types_all.contains(&CardType::Land)
                        || predicate.types_any == [CardType::Land])
        ),
        Operation::ChooseCreatureType { effect, .. } if schema_version >= 6 => match effect {
            CreatureTypeChoiceEffect::SetSubtypes {
                targets: CreatureTypeTargetSet::Target0,
            } => creature,
            CreatureTypeChoiceEffect::Result {
                kind: ChosenCreatureTypeResult::TargetPlayerCreatureDrawAndLoss,
                target_player: Some(_),
            } => matches!(
                requirement,
                TargetRequirement::Player | TargetRequirement::OpponentPlayer
            ),
            CreatureTypeChoiceEffect::Result {
                kind: ChosenCreatureTypeResult::ControlledCreatureTreasure,
                ..
            } => false,
            _ => false,
        },
        Operation::Connive { card, player, .. }
            if schema_version >= 6
                && (matches!(
                    card,
                    np_program_mechanics::artifacts::instruction::ConniveCardRef::Target { .. }
                ) || matches!(
                    player,
                    np_program_mechanics::artifacts::instruction::ConnivePlayerRef::TargetCurrentController { .. }
                )) =>
        {
            permanent
        }
        Operation::ProhibitUntapSnapshot { scope } if schema_version >= 6 && is_spell => {
            use np_program_mechanics::artifacts::instruction::UntapSnapshotScope;
            matches!((scope, requirement),
                (UntapSnapshotScope::TargetPlayerLands, TargetRequirement::Player)
                    | (UntapSnapshotScope::TargetOpponentCreaturesAndLands, TargetRequirement::OpponentPlayer))
        }
        Operation::ProhibitNextUntap { .. }
        | Operation::TapTargetWhileSourceRemainsTapped { .. }
            if schema_version >= 6 =>
        {
            permanent
        }
        Operation::ScheduleExtraCombat { plan }
            if plan.untap == np_program_mechanics::artifacts::instruction::ExtraCombatUntapScope::TargetCreature =>
            schema_version >= 6 && is_spell && creature,
        Operation::TapTargetPlayerLandsAndEmptyMana { .. } =>
            schema_version >= 6 && is_spell && matches!(requirement, TargetRequirement::Player),
        Operation::TapPublicSetAndProhibitUntap { .. }
        | Operation::SetPublicTapState { .. }
        | Operation::DiscardRandomAmount { .. } | Operation::DiscardHands { .. }
        | Operation::DiscardHandsThenDraw { .. }

            if schema_version >= 6 =>
        {
            matches!(
                requirement,
                TargetRequirement::Player | TargetRequirement::OpponentPlayer
            )
        }
        Operation::PlacePlayerCounters { recipient, .. }
        | Operation::PlacePlayerCountersAmount { recipient, .. }
            if schema_version >= 6 =>
        {
            matches!(
                requirement,
                TargetRequirement::Player | TargetRequirement::OpponentPlayer
            ) || (matches!(recipient, RecipientRef::TargetController { .. }) && permanent)
        }
        Operation::OfferOptionalPayment {
            payer,
            then_body,
            else_body,
            ..
        } if schema_version >= 6 => {
            if *payer == RecipientRef::Controller {
                then_body
                    .iter()
                    .chain(else_body.iter())
                    .filter(|child| !child.target_slots().is_empty())
                    .any(|child| {
                        operation_target_is_supported(child, requirement, schema_version, is_spell)
                    })
            } else {
                matches!(
                    requirement,
                    TargetRequirement::Player | TargetRequirement::OpponentPlayer
                )
            }
        }
        Operation::PreventCombatDamageFromTargetPlayersCreatures =>
            schema_version == 6 && is_spell && *requirement == TargetRequirement::OpponentPlayer,
        Operation::CreateDamagePreventionShield { .. }
        | Operation::CreateDamageRedirection { .. }
            if schema_version >= 6 => {
            permanent
                || matches!(
                    requirement,
                    TargetRequirement::Player
                        | TargetRequirement::OpponentPlayer
                        | TargetRequirement::PlayerOrPlaneswalker
                        | TargetRequirement::OpponentPlayerOrPlaneswalker
                        | TargetRequirement::AnyTarget
                        | TargetRequirement::PermanentOrPlayer
                )
        }
        Operation::ChooseDamageSource { .. } if schema_version >= 6 => {
            permanent
                || matches!(
                    requirement,
                    TargetRequirement::Player
                        | TargetRequirement::OpponentPlayer
                        | TargetRequirement::PlayerOrPlaneswalker
                        | TargetRequirement::OpponentPlayerOrPlaneswalker
                        | TargetRequirement::AnyTarget
                        | TargetRequirement::PermanentOrPlayer
                )
        }
        Operation::ReflexiveTrigger { controller, .. } if schema_version >= 6 => {
            matches!(controller, RecipientRef::AnnouncedTarget { .. })
                && matches!(
                    requirement,
                    TargetRequirement::Player | TargetRequirement::OpponentPlayer
                )
        }
        Operation::ChooseOption { .. } if operation.is_spell_controller_damage_choice()
            && matches!(requirement, TargetRequirement::StackSpell { .. }) =>
        {
            schema_version >= 6 && is_spell && matches!(requirement,
                TargetRequirement::StackSpell { exclude_self: true, .. })
        }
        Operation::DamageTo { amount: 1.., recipient: RecipientRef::TargetController { slot: 0 } }
            if schema_version >= 6 && is_spell && matches!(requirement,
                TargetRequirement::StackSpell { exclude_self: true, .. }) => true,
        Operation::ChooseOption { .. } if operation.is_counter_library_choice() => {
            schema_version >= 6 && is_spell && matches!(requirement,
                TargetRequirement::StackSpell { exclude_self: true, predicate: None })
        }
        Operation::ChoosePublicObject { choice:
            np_program_mechanics::artifacts::instruction::PublicObjectChoice::GreatestPowerExileTargetOpponent
            | np_program_mechanics::artifacts::instruction::PublicObjectChoice::OpponentLoneBlocker }
            if schema_version >= 6 => matches!(requirement, TargetRequirement::OpponentPlayer),
        Operation::ChooseOption { target, .. } if schema_version >= 6 => {
            if target.is_some() {
                permanent
                    || matches!(
                        requirement,
                        TargetRequirement::Player
                            | TargetRequirement::OpponentPlayer
                            | TargetRequirement::AnyTarget
                            | TargetRequirement::PermanentOrPlayer
                    )
            } else {
                matches!(
                    requirement,
                    TargetRequirement::Player | TargetRequirement::OpponentPlayer
                )
            }
        }
        Operation::LinkedExileSetup {
            subject: np_program_mechanics::artifacts::instruction::LinkedExileSubject::SameNameNonlands { .. },
            ..
        } => schema_version >= 6 && !is_spell
            && np_program_mechanics::artifacts::instruction::LinkedExileSubject::matches_same_name_anchor(requirement),
        Operation::LinkedExileSetup {
            subject: np_program_mechanics::artifacts::instruction::LinkedExileSubject::DelayedBlinkSet {
                selection: np_program_mechanics::artifacts::instruction::LinkedBlinkSubject::PlayerNonlands,
            }, ..
        } => schema_version >= 6 && is_spell && matches!(requirement, TargetRequirement::Player),
        Operation::LinkedExileSetup { .. } | Operation::MoveToOwnerLibrary { .. }
            if schema_version >= 6 =>
        {
            permanent
                || matches!(
                    requirement,
                    TargetRequirement::OwnGraveyard { .. } | TargetRequirement::AnyGraveyard { .. }
                )
                || matches!(requirement, TargetRequirement::Object { predicate }
                    if predicate.zones == [Zone::Graveyard])
        }
        Operation::GainControl { .. } | Operation::ChooseControlRecipient { .. }
            if schema_version >= 6 => permanent,
        Operation::ExchangePermanentControl { .. } if schema_version >= 6 => permanent,
        Operation::GiveControl { target, .. } if schema_version >= 6 => match target {
            np_program_mechanics::artifacts::instruction::ControlTarget::Target { .. } => permanent,
            np_program_mechanics::artifacts::instruction::ControlTarget::Source => matches!(
                requirement,
                TargetRequirement::Player | TargetRequirement::OpponentPlayer
            ),
        },
        Operation::IncrementTargetCounterKinds { .. } =>
            schema_version >= 6 && matches!(requirement, TargetRequirement::PermanentOrPlayer),
        Operation::ControlledAttachmentSet { .. } => matches!(requirement, TargetRequirement::PermanentOrPlayer),
        Operation::DestroyCreatureIf { .. } if schema_version >= 6 => creature,
        Operation::TapTargetForManaValue if schema_version >= 6 && is_spell => creature,
        Operation::AttachSourceAura if schema_version >= 6 && !is_spell => creature,
        Operation::AttachTargetAuraOrEquipment if schema_version >= 6 => permanent,
        Operation::AttachSource { target: 0 } if schema_version >= 6
            && !is_spell
            && np_program_mechanics::artifacts::opponent_attachment_target(requirement) => true,
        Operation::AttachSource { .. } => {
            matches!(requirement, TargetRequirement::Object { predicate }
            if (battlefield_creature(predicate)
                || (schema_version >= 6
                    && battlefield_only(predicate)
                    && predicate.types_all == [CardType::Planeswalker]))
                && predicate.controller == ControllerRelation::ContextController)
        }
        Operation::PlaceCountersOnTargetPlayerSet { .. } if schema_version >= 6 => {
            matches!(requirement, TargetRequirement::Player | TargetRequirement::OpponentPlayer)
        }
        Operation::SetTargetZoneColor { target: 0, colors } =>
            schema_version >= 6 && if is_spell {
                requirement.is_spell_or_battlefield_permanent()
            } else {
                colors.is_empty() && matches!(requirement, TargetRequirement::StackSpell { predicate:None, .. })
            },
        Operation::AddTargetColorUntilEndOfTurn { target: 0, .. } =>
            schema_version >= 6 && !is_spell && permanent,
        Operation::ModifyCreatureWhileSourceTapped { target: 0, .. } => schema_version >= 6 && creature,
        Operation::ModifyTargetSubtypes { .. } => creature,
        Operation::ModifyTargetBoundSelection { selector, .. } if schema_version >= 6 => {
            match selector {
                np_program_mechanics::artifacts::instruction::TargetBoundSelection::ControlledByTargetPlayer { .. } => {
                    matches!(
                        requirement,
                        TargetRequirement::Player | TargetRequirement::OpponentPlayer
                    )
                }
                np_program_mechanics::artifacts::instruction::TargetBoundSelection::SameNameAsTarget { .. } => {
                    permanent
                }
            }
        }
        Operation::FightWithEnchantedCreature { .. } => schema_version >= 6 && !is_spell && creature,
        Operation::TargetPowerToOtherCreaturesAndOpponents { target: 0 } => schema_version >= 6 && is_spell && creature,
        Operation::AddCountersAndCreatureSubtype { .. } => schema_version >= 6 && creature,
        Operation::SetCreatureSubtypeSet { recipients, .. } => {
            use np_program_mechanics::artifacts::instruction::SubtypeSetRecipients;
            schema_version >= 6 && match recipients {
                SubtypeSetRecipients::OneCreature | SubtypeSetRecipients::UpToTwoCreatures => creature,
                SubtypeSetRecipients::TargetPlayersCreatures =>
                    is_spell && matches!(requirement, TargetRequirement::Player),
            }
        }
        Operation::ModifyTargetThroughNextTurn { .. }
        | Operation::ModifyCreatureUntilControllerNextTurn { .. } => schema_version >= 6 && creature,
        Operation::GrantDeclarationRestriction { .. } if schema_version >= 6 => {
            creature
                || matches!(
                    requirement,
                    TargetRequirement::Object { predicate }
                        if battlefield_only(predicate) && !predicate.subtypes_any.is_empty()
                )
        }
        Operation::ModifyTargetCharacteristics { base_power: Some(0), base_toughness: None, .. }
            if schema_version >= 6 => creature,
        Operation::ModifyTargetCharacteristics { .. } if schema_version >= 6 => permanent,
        Operation::ModifyTargetDynamic { .. } if schema_version >= 6 => permanent,
        Operation::ModifyTarget {
            modifier,
            condition,
            ..
        } => {
            let keyword_only = modifier.power == 0 && modifier.toughness == 0;
            permanent
                && (keyword_only
                    || creature
                    || (schema_version >= 6
                        && match requirement {
                            TargetRequirement::Object { predicate } => {
                                battlefield_only(predicate) && !predicate.subtypes_any.is_empty()
                            }
                            TargetRequirement::ObjectAlternatives { predicates } => {
                                !predicates.is_empty()
                                    && predicates.iter().all(|predicate| {
                                        battlefield_only(predicate)
                                            && (battlefield_creature(predicate)
                                                || !predicate.subtypes_any.is_empty())
                                    })
                            }
                            _ => false,
                        })
                    || condition.as_ref().is_some_and(battlefield_creature))
        }
        Operation::CreaturePowerDamageBy {
            source: np_program_mechanics::artifacts::instruction::PowerDamageParticipantRef::Source,
            recipient: np_program_mechanics::artifacts::instruction::PowerDamageParticipantRef::Target { .. },
            mode: np_program_mechanics::combat_spec::CreatureDamageMode::OneSided,
        } if schema_version >= 6 => {
            creature
                || (!is_spell && matches!(requirement, TargetRequirement::AnyTarget))
                || matches!(
                    requirement,
                    TargetRequirement::Object { predicate }
                        if battlefield_only(predicate)
                            && !predicate.types_any.is_empty()
                            && predicate.types_any.iter().all(|t| matches!(
                                t,
                                CardType::Creature | CardType::Planeswalker | CardType::Battle
                            ))
                )
        }
        Operation::CreaturePowerDamageBy {
            source: np_program_mechanics::artifacts::instruction::PowerDamageParticipantRef::Target { slot: 0 },
            recipient: np_program_mechanics::artifacts::instruction::PowerDamageParticipantRef::Source,
            mode: np_program_mechanics::combat_spec::CreatureDamageMode::OneSided,
        } if schema_version >= 6 => !is_spell && creature,
        Operation::CreaturePowerDamageBy {
            source: np_program_mechanics::artifacts::instruction::PowerDamageParticipantRef::Target { slot: 0 },
            recipient: np_program_mechanics::artifacts::instruction::PowerDamageParticipantRef::ControllerOfTarget { slot: 0 },
            mode: np_program_mechanics::combat_spec::CreatureDamageMode::OneSided,
        } if schema_version >= 6 => is_spell && creature,
        Operation::CopyUntilEndOfTurn { scope, .. } if schema_version >= 6 => {
            if matches!(
                scope,
                np_program_mechanics::artifacts::instruction::TemporaryCopyScope::SourceFromGraveyardTarget { .. }
            ) {
                matches!(
                    requirement,
                    TargetRequirement::OwnGraveyard { .. } | TargetRequirement::AnyGraveyard { .. }
                ) || matches!(requirement, TargetRequirement::Object { predicate }
                    if predicate.zones == [Zone::Graveyard])
            } else {
                permanent
            }
        }
        Operation::GrantCastPermission {
            grant: np_program_mechanics::artifacts::instruction::CastPermissionGrant::ProhibitTargetPlayerSpellsThisTurn { .. },
        } => schema_version >= 6 && is_spell
            && matches!(requirement, TargetRequirement::Player | TargetRequirement::OpponentPlayer),
        Operation::GrantCastPermission {
            grant: np_program_mechanics::artifacts::instruction::CastPermissionGrant::OwnedGraveyardCard { .. },
        } if schema_version >= 6 => {
            matches!(requirement, TargetRequirement::OwnGraveyard { .. })
                || matches!(requirement, TargetRequirement::Object { predicate }
                    if predicate.zones == [Zone::Graveyard])
        }
        Operation::CastTargetedGraveyardSpell {
            source: np_program_mechanics::artifacts::instruction::GraveyardSpellSource::Target { .. },
            ..
        } if schema_version >= 6 => {
            matches!(
                requirement,
                TargetRequirement::OwnGraveyard { .. } | TargetRequirement::AnyGraveyard { .. }
            ) || matches!(requirement, TargetRequirement::Object { predicate }
                if predicate.zones == [Zone::Graveyard])
        }
        Operation::RevealColoredHandThenEffect { followup, .. } if schema_version >= 6 => {
            match followup {
                np_program_mechanics::artifacts::ColoredHandFollowup::ModifyTargetStatsUntilEndOfTurn {
                    ..
                } => creature,
                np_program_mechanics::artifacts::ColoredHandFollowup::DealDamage { target, .. } => {
                    operation_target_is_supported(
                        &Operation::Damage {
                            amount: 0,
                            target: *target,
                        },
                        requirement,
                        schema_version,
                        is_spell,
                    )
                }
                np_program_mechanics::artifacts::ColoredHandFollowup::CounterUnlessPay {
                    target, ..
                } => operation_target_is_supported(
                    &Operation::CounterUnlessPaid {
                        target: *target,
                        price: np_program_mechanics::artifacts::ManaCost {
                            generic: 1,
                            colored: [0; 6],
                        },
                    },
                    requirement,
                    schema_version,
                    is_spell,
                ),
                np_program_mechanics::artifacts::ColoredHandFollowup::GainLife { .. }
                | np_program_mechanics::artifacts::ColoredHandFollowup::MatchingManaValueTreasures { .. }
                | np_program_mechanics::artifacts::ColoredHandFollowup::BeholdSubtypeTreasure { .. } => {
                    false
                }
            }
        }
        Operation::SetLifeTotal { .. }
        | Operation::ExchangeLifeTotals { .. }
        | Operation::ExchangeLifeAndSourceCharacteristic { .. }
        | Operation::LoseTargetPlayer
        | Operation::WinGame { .. }
            if schema_version >= 6 =>
        {
            matches!(
                requirement,
                TargetRequirement::Player | TargetRequirement::OpponentPlayer
            )
        }
        _ => creature,
    }
}

#[test]
fn legacy_counter_reanimation_accepts_only_the_two_type_union_in_either_order() {
    use np_program_mechanics::artifacts::{CounterKind, instruction::EntryCounterOperand};
    let op = Operation::Reanimate {
        target: 0,
        entry_counter: Some(EntryCounterOperand {
            kind: CounterKind::PlusOnePlusOne,
            count: 1,
            required_type: CardType::Creature,
        }),
    };
    let admits = |types_any, zone, limit| {
        let target = TargetRequirement::OwnGraveyard {
            predicate: ObjectPredicate {
                zones: vec![zone],
                types_any,
                ..ObjectPredicate::default()
            },
            maximum_mana_value: Some(limit),
        };
        operation_target_is_supported(&op, &target, 5, true)
    };
    use CardType::{Artifact, Creature, Land};
    for pair in [vec![Creature, Artifact], vec![Artifact, Creature]] {
        assert!(admits(pair.clone(), Zone::Graveyard, 3));
        assert!(!admits(pair.clone(), Zone::Hand, 3));
        assert!(!admits(pair, Zone::Graveyard, 4));
    }
    for invalid in [vec![Artifact], vec![Artifact, Artifact], vec![Artifact, Creature, Land]] {
        assert!(!admits(invalid, Zone::Graveyard, 3));
    }
}
