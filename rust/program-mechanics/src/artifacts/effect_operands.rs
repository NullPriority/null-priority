//! Canonical runtime operands after the original wire schema is authenticated.
//!
//! Only the catalog normalizer sees the old scalar or batch spellings. The
//! resulting damage and life operations retain typed source/result differences
//! and always serve the same event mutation paths.

use super::instruction::Operation;
use super::quantity::AmountExpr;
use super::recipient::{CompanionGain, DestructionBatch, RecipientRef, RegenerationPolicy};
use crate::combat_spec::creature_damage::{CreatureDamageMode, PowerDamageParticipant};
use np_game_types::error::{Error, ErrorCode};

#[derive(Clone, Debug, Eq, PartialEq)]
pub enum Magnitude {
    /// Retain the full accepted unsigned range of the old scalar carrier.
    Fixed(u32),
    Expression(AmountExpr),
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum DamageAuthority {
    OccurrenceObject,
    TargetedSource,
    UnpreventableTargetedSource,
    DeclaredAttack,
    DeclaredAttackPlayerOrPlaneswalker,
    EquippedAttackerPower,
    TappedSourceController,
    FixedSetSource,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct DamageOperand {
    pub amount: Magnitude,
    pub recipients: Vec<RecipientRef>,
    pub source: DamageAuthority,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub enum LifeOperand {
    Gain {
        amount: Magnitude,
        recipient: RecipientRef,
    },
    ScopedLoss {
        amount: Magnitude,
        recipients: RecipientRef,
        gain: CompanionGain,
    },
}

/// A runtime-only short normalization cut. Old wire aliases are no longer
/// executable variants for these three families, while unrelated validated
/// instructions remain with their existing owners.
#[derive(Clone, Debug, Eq, PartialEq)]
pub enum CanonicalEffect {
    AllocatedDamage(super::allocated_damage::AllocatedDamage),
    Damage(DamageOperand),
    DamageEachPlayerHalfLife,
    DamageByPlayerCount {
        predicate: super::ObjectPredicate,
        multiplier: u32,
        opponents_only: bool,
    },
    DamageOpponentsByArrivalCount,
    LoseLifeByPlayerCount { predicate: super::ObjectPredicate, multiplier: u32 },
    TappedCreatureDamageEachOpponent { amount: u32 },
    AttackerDamageEachOpponent { amount: u32 },
    RepeatCombatDamageToOtherOpponents,
    DamageBlockCounterpart { amount: u32 },
    DamageEntryObject { amount: u32 },
    DamageCombatParticipant { amount: u32 },
    DamageSourceAttachment { amount: u32 },
    DamageSourceAttachmentController { amount: u32, required_type: super::CardType },
    DamageToCommittedTarget { amount: u32 },
    DamageToDamagedCreatureController { amount: AmountExpr, include_ability_controller: bool },
    DamageToDefendingPlayer { amount: AmountExpr },
    DamagePlayerAndCreatures { target: u8, player_damage: u32, creature_damage: u32 },
    AnnouncedXCreatureCohortDamage { cohort: super::instruction::CreatureDamageCohort },
    DestroySource,
    DestroyBlockingPair,
    DrawForAttackAvoidingController,
    Draw {
        amount: Magnitude,
        recipient: RecipientRef,
    },
    CreaturePowerDamage {
        source: PowerDamageParticipant,
        recipient: PowerDamageParticipant,
        mode: CreatureDamageMode,
    },
    Life(LifeOperand),
    Destruction(DestructionBatch),
    Other,
}

pub fn normalize(
    operation: Operation,
    validate_op: impl Fn(&Operation) -> Result<(), Error>,
) -> Result<CanonicalEffect, Error> {
    normalize_with_controller_damage_authority(operation, true, validate_op)
}

pub fn normalize_with_controller_damage_authority(
    operation: Operation,
    self_tap_controller_damage: bool,
    validate_op: impl Fn(&Operation) -> Result<(), Error>,
) -> Result<CanonicalEffect, Error> {
    let invalid = |message| Error::new(ErrorCode::InvalidArtifact, message);
    Ok(match operation {
        Operation::AllocatedDamage { allocation } => {
            allocation.validate()?;
            CanonicalEffect::AllocatedDamage(allocation)
        }
        Operation::UnpreventableDamage { amount, target } => CanonicalEffect::Damage(DamageOperand {
            amount: Magnitude::Fixed(amount),
            recipients: vec![RecipientRef::AnnouncedTarget { slot: target }],
            source: DamageAuthority::UnpreventableTargetedSource,
        }),
        Operation::Damage { amount, target }
        | Operation::TargetedDamageWithExcessPowerAndTrample { amount, target } => CanonicalEffect::Damage(DamageOperand {
            amount: Magnitude::Fixed(amount),
            recipients: vec![RecipientRef::AnnouncedTarget { slot: target }],
            source: DamageAuthority::TargetedSource,
        }),
        Operation::GoadedAttackerDamagesItsController => CanonicalEffect::Damage(DamageOperand {
            amount: Magnitude::Fixed(1),
            recipients: vec![RecipientRef::OccurrenceController],
            source: DamageAuthority::OccurrenceObject,
        }),
        Operation::DamageAttackedPlayerOrPlaneswalker => CanonicalEffect::Damage(DamageOperand {
            amount: Magnitude::Fixed(1),
            recipients: vec![RecipientRef::DeclaredAttack],
            source: DamageAuthority::DeclaredAttackPlayerOrPlaneswalker,
        }),
        Operation::EquippedAttackerDealsPowerToAttackedPlayerOrPlaneswalker =>
            CanonicalEffect::Damage(DamageOperand {
                amount: Magnitude::Expression(super::quantity::AmountExpr::Captured(
                    super::quantity::BoundAmountRef::EventObjectCharacteristic {
                        characteristic: super::quantity::PaidObjectCharacteristic::Power,
                        read: super::quantity::ObjectRead::CurrentOrDeparture,
                    },
                )),
                recipients: vec![RecipientRef::DeclaredAttack],
                source: DamageAuthority::EquippedAttackerPower,
            }),
        Operation::DamageFromBlockedAttacker { target } => CanonicalEffect::Damage(DamageOperand {
            amount: Magnitude::Expression(super::quantity::AmountExpr::Captured(
                super::quantity::BoundAmountRef::EventObjectCharacteristic {
                    characteristic: super::quantity::PaidObjectCharacteristic::Power,
                    read: super::quantity::ObjectRead::CurrentOrDeparture,
                },
            )),
            recipients: vec![RecipientRef::AnnouncedTarget { slot: target }],
            source: DamageAuthority::OccurrenceObject,
        }),
        Operation::DamageFromOccurrence { amount, target } => CanonicalEffect::Damage(DamageOperand {
            amount: Magnitude::Expression(amount),
            recipients: vec![RecipientRef::AnnouncedTarget { slot: target }],
            source: DamageAuthority::OccurrenceObject,
        }),
        Operation::TargetedDamageWithLifeGain { amount, target }
        | Operation::TargetedDamageWithExcessLifeGain { amount, target }
        | Operation::TargetedDamageWithExcessTreasure { amount, target, .. }
        | Operation::DamageAmount { amount, target } => CanonicalEffect::Damage(DamageOperand {
            amount: Magnitude::Expression(amount),
            recipients: vec![RecipientRef::AnnouncedTarget { slot: target }],
            source: DamageAuthority::TargetedSource,
        }),
        Operation::LoseLifeByPlayerCount { predicate, multiplier } =>
            CanonicalEffect::LoseLifeByPlayerCount { predicate, multiplier },
        Operation::DamageEachPlayerHalfLife => CanonicalEffect::DamageEachPlayerHalfLife,
        Operation::DamageByPlayerCount { predicate, multiplier, opponents_only } =>
            CanonicalEffect::DamageByPlayerCount { predicate, multiplier, opponents_only },
        Operation::DamageOpponentsByArrivalCount => CanonicalEffect::DamageOpponentsByArrivalCount,
        Operation::AnnouncedXCreatureCohortDamage { cohort } =>
            CanonicalEffect::AnnouncedXCreatureCohortDamage { cohort },
        Operation::DamagePlayerAndCreatures { target, player_damage, creature_damage } => {
            if player_damage == 0 || creature_damage == 0 {
                return Err(invalid("player and creature damage doses must be positive"));
            }
            CanonicalEffect::DamagePlayerAndCreatures { target, player_damage, creature_damage }
        }
        Operation::DestroySource => CanonicalEffect::DestroySource,
        Operation::DestroyBlockingPair => CanonicalEffect::DestroyBlockingPair,
        Operation::TappedCreatureDamageEachOpponent { amount } =>
            CanonicalEffect::TappedCreatureDamageEachOpponent { amount },
        Operation::AttackerDamageEachOpponent { amount } => {
            if amount == 0 { return Err(invalid("attacker damage must be positive")); }
            CanonicalEffect::AttackerDamageEachOpponent { amount }
        }
        Operation::RepeatCombatDamageToOtherOpponents => CanonicalEffect::RepeatCombatDamageToOtherOpponents,
        Operation::DamageBlockCounterpart { amount } => {
            if amount == 0 {
                return Err(invalid("block counterpart damage must be positive"));
            }
            CanonicalEffect::DamageBlockCounterpart { amount }
        }
        Operation::DamageToDamagedCreatureController { amount, include_ability_controller } =>
            CanonicalEffect::DamageToDamagedCreatureController { amount, include_ability_controller },
        Operation::DamageCombatParticipant { amount } => {
            if amount == 0 { return Err(invalid("combat participant damage must be positive")); }
            CanonicalEffect::DamageCombatParticipant { amount }
        }
        Operation::DamageEntrantWithDinosaurPower => CanonicalEffect::DamageEntryObject { amount: 2 },
        Operation::DamageEntryObject { amount } => {
            if amount == 0 {
                return Err(invalid("entrant damage must be positive"));
            }
            CanonicalEffect::DamageEntryObject { amount }
        }
        Operation::DamageToCommittedTarget { amount } => {
            if amount == 0 {
                return Err(invalid("committed-recipient damage must be positive"));
            }
            CanonicalEffect::DamageToCommittedTarget { amount }
        }
        op @ Operation::DamageSourceAttachmentController { amount, required_type } => {
            validate_op(&op)?;
            CanonicalEffect::DamageSourceAttachmentController { amount, required_type }
        }
        Operation::DamageSourceAttachment { amount } => {
            if amount == 0 {
                return Err(invalid("attachment damage must be positive"));
            }
            CanonicalEffect::DamageSourceAttachment { amount }
        }
        Operation::DamageTo { amount, recipient } => {
            let authority = match recipient {
                RecipientRef::DeclaredAttack => DamageAuthority::DeclaredAttack,
                RecipientRef::Controller => {
                    if self_tap_controller_damage {
                        DamageAuthority::TappedSourceController
                    } else {
                        DamageAuthority::FixedSetSource
                    }
                }
                RecipientRef::ContextPlayer | RecipientRef::OccurrenceController => {
                    DamageAuthority::FixedSetSource
                }
                RecipientRef::TargetController { .. } => DamageAuthority::TargetedSource,
                _ => return Err(invalid("damage source lost its authorized recipient")),
            };
            CanonicalEffect::Damage(DamageOperand {
                amount: Magnitude::Fixed(amount),
                recipients: vec![recipient],
                source: authority,
            })
        }
        Operation::DamageToAmount { amount, recipient: RecipientRef::DeclaredAttack } =>
            CanonicalEffect::DamageToDefendingPlayer { amount },
        Operation::DamageToAmount { amount, recipient } => {
            let authority = match recipient {
                RecipientRef::Controller if matches!(&amount, AmountExpr::Captured(
                    super::quantity::BoundAmountRef::CommittedEventAmount
                )) => DamageAuthority::FixedSetSource,
                RecipientRef::Controller if matches!(&amount, AmountExpr::Adjusted { .. }) =>
                    DamageAuthority::FixedSetSource,
                RecipientRef::ContextPlayer => DamageAuthority::FixedSetSource,
                RecipientRef::OccurrenceController if matches!(&amount,
                    AmountExpr::Captured(super::quantity::BoundAmountRef::CommittedEventAmount)) =>
                    DamageAuthority::FixedSetSource,
                RecipientRef::TargetController { slot: 0 } => DamageAuthority::TargetedSource,
                _ => {
                    return Err(invalid(
                        "damage-to-amount source lost its authorized recipient",
                    ));
                }
            };
            CanonicalEffect::Damage(DamageOperand {
                amount: Magnitude::Expression(amount),
                recipients: vec![recipient],
                source: authority,
            })
        }
        Operation::DamageBatch { batch } | Operation::DamageBatchWithFollowup { batch, .. } => {
            if !batch.has_closed_groups() {
                return Err(invalid(
                    "damage set groups are outside the normalized scope",
                ));
            }
            CanonicalEffect::Damage(DamageOperand {
                amount: Magnitude::Expression(batch.amount),
                recipients: batch.recipients,
                source: DamageAuthority::FixedSetSource,
            })
        }
        Operation::CreaturePowerDamage {
            source,
            recipient,
            mode,
        } => CanonicalEffect::CreaturePowerDamage {
            source: PowerDamageParticipant::Target(source),
            recipient: PowerDamageParticipant::Target(recipient),
            mode,
        },
        Operation::DrawForAttackAvoidingController => CanonicalEffect::DrawForAttackAvoidingController,
        draw @ Operation::Draw { amount } => {
            validate_op(&draw)?;
            CanonicalEffect::Draw {
                amount: Magnitude::Fixed(amount),
                recipient: RecipientRef::Controller,
            }
        }
        Operation::DrawFor { amount, recipient } => CanonicalEffect::Draw {
            amount: Magnitude::Fixed(amount),
            recipient,
        },
        Operation::DrawForAmount { amount, target } => CanonicalEffect::Draw {
            amount: Magnitude::Expression(amount),
            recipient: RecipientRef::AnnouncedTarget { slot: target },
        },
        Operation::GainLifeAmount { amount, recipient } => {
            CanonicalEffect::Life(LifeOperand::Gain {
                amount: Magnitude::Expression(amount),
                recipient,
            })
        }
        Operation::GainLife { amount } => CanonicalEffect::Life(LifeOperand::Gain {
            amount: Magnitude::Fixed(amount),
            recipient: RecipientRef::Controller,
        }),
        Operation::LifeBatch { batch } => {
            if !batch.has_closed_recipients() {
                return Err(invalid(
                    "life set is outside the normalized recipient scope",
                ));
            }
            CanonicalEffect::Life(LifeOperand::ScopedLoss {
                amount: Magnitude::Expression(batch.amount),
                recipients: batch.losers,
                gain: batch.gain,
            })
        }
        Operation::Destroy { target } => CanonicalEffect::Destruction(DestructionBatch {
            recipients: RecipientRef::AnnouncedTarget { slot: target },
            regeneration: RegenerationPolicy::Allowed,
        }),
        Operation::DestructionBatch { batch } => {
            if !batch.has_closed_recipients() {
                return Err(invalid(
                    "destruction set is outside the normalized recipient scope",
                ));
            }
            CanonicalEffect::Destruction(batch)
        }
        Operation::UnattachSource
        | Operation::CreateTokenCopy { .. }
        | Operation::ChooseCardsApnap { .. }
        | Operation::CommittedSacrifice { .. }
        | Operation::OfferOptionalManaPayment { .. }
        | Operation::OfferFlexibleManaPayment { .. }
        | Operation::ReanimateTargets { .. }
        | Operation::ReturnLinkedExiled { .. }
        | Operation::Transform { .. }
        | Operation::MadnessCastChoice { .. }
        | Operation::ChooseOption { .. }
        | Operation::DrawAmount { .. }
        | Operation::DrawEachPlayerAmount { .. }
        | Operation::InspectHandAndAct { .. }
        | Operation::InspectTargetLibrary { .. } => {
            validate_op(&operation)?;
            CanonicalEffect::Other
        }
        _ => CanonicalEffect::Other,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::artifacts::ManaCost;
    use crate::artifacts::action_targets::TargetGroupId;
    use crate::artifacts::allocated_damage::AllocatedDamage;
    use crate::artifacts::instruction::{CopySpecOrigin, LinkedReturnDestination};
    use np_game_types::object::ExileLinkLifetime;

    fn test_validate_op(op: &Operation) -> Result<(), Error> {
        let invalid = |msg| Error::new(ErrorCode::InvalidArtifact, msg);
        match op {
            Operation::Draw { amount: 0 } => Err(invalid("draw must be positive")),
            Operation::ReturnLinkedExiled { destination: LinkedReturnDestination::Hand, tapped: true, .. } => {
                Err(invalid("cannot return to hand tapped"))
            }
            Operation::ReanimateTargets { targets, .. } if targets.is_empty() => {
                Err(invalid("reanimate targets cannot be empty"))
            }
            _ => Ok(()),
        }
    }

    #[test]
    fn normalization_rejects_zero_fixed_draw() {
        assert!(normalize(Operation::Draw { amount: 0 }, test_validate_op).is_err());
        assert_eq!(normalize(Operation::Draw { amount: 1 }, test_validate_op).unwrap(), CanonicalEffect::Draw {
            amount: Magnitude::Fixed(1),
            recipient: RecipientRef::Controller,
        });
    }

    #[test]
    fn normalize_validates_allocated_damage_and_preserves_other_ops() {
        let split_amount = AllocatedDamage::SplitAmount {
            group: TargetGroupId(0),
            total: AmountExpr::Fixed(5),
        };
        assert_eq!(
            normalize(Operation::AllocatedDamage {
                allocation: split_amount.clone(),
            }, test_validate_op)
            .unwrap(),
            CanonicalEffect::AllocatedDamage(split_amount)
        );

        let each_target = AllocatedDamage::EachTarget {
            group: TargetGroupId(1),
            amount: AmountExpr::Fixed(2),
        };
        assert_eq!(
            normalize(Operation::AllocatedDamage {
                allocation: each_target.clone(),
            }, test_validate_op)
            .unwrap(),
            CanonicalEffect::AllocatedDamage(each_target)
        );

        assert!(normalize(Operation::AllocatedDamage {
            allocation: AllocatedDamage::Split {
                group: TargetGroupId(0),
                total: 0,
            },
        }, test_validate_op)
        .is_err());

        assert!(normalize(Operation::AllocatedDamage {
            allocation: AllocatedDamage::EachTarget {
                group: TargetGroupId(0),
                amount: AmountExpr::Fixed(0),
            },
        }, test_validate_op)
        .is_err());

        for op in [
            Operation::UnattachSource,
            Operation::Transform { target: None },
            Operation::MadnessCastChoice {
                mana: ManaCost {
                    generic: 1,
                    colored: [0; 6],
                },
            },
            Operation::ReturnLinkedExiled {
                lifetime: ExileLinkLifetime::ReturnOnSourceDeparture,
                destination: LinkedReturnDestination::BattlefieldOwner,
                tapped: false,
                delayed_next_end_step: false,
                entry_counters: Vec::new(),
                transformed: false,
            },
            Operation::ReanimateTargets {
                targets: vec![0, 1],
                tapped: false,
                entry_counter: None,
            },
            Operation::OfferOptionalManaPayment {
                payer: RecipientRef::Controller,
                price: ManaCost {
                    generic: 2,
                    colored: [0; 6],
                },
                then_body: vec![Operation::Draw { amount: 1 }],
                else_body: Vec::new(),
            },
            Operation::CreateTokenCopy {
                target: 0,
                amount: AmountExpr::Fixed(1),
                recipient: None,
                tapped: false,
                attacking: false,
                cleanup: None,
                origin: CopySpecOrigin::Target,
                copy_exception: None,
                temporary_keywords: Vec::new(),
                keyword_duration: None,
            },
        ] {
            assert_eq!(normalize(op, test_validate_op).unwrap(), CanonicalEffect::Other);
        }

        assert!(normalize(Operation::ReturnLinkedExiled {
            lifetime: ExileLinkLifetime::LinkedSourceEffect,
            destination: LinkedReturnDestination::Hand,
            tapped: true,
            delayed_next_end_step: false,
            entry_counters: Vec::new(),
            transformed: false,
        }, test_validate_op)
        .is_err());
        assert!(normalize(Operation::ReanimateTargets {
            targets: Vec::new(),
            tapped: false,
            entry_counter: None,
        }, test_validate_op)
        .is_err());
    }

    #[test]
    fn normalize_controller_damage_preserves_self_tap_and_relaxes_non_tap_authority() {
        let op = Operation::DamageTo {
            amount: 2,
            recipient: RecipientRef::Controller,
        };
        let expected_tap = CanonicalEffect::Damage(DamageOperand {
            amount: Magnitude::Fixed(2),
            recipients: vec![RecipientRef::Controller],
            source: DamageAuthority::TappedSourceController,
        });
        let expected_general = CanonicalEffect::Damage(DamageOperand {
            amount: Magnitude::Fixed(2),
            recipients: vec![RecipientRef::Controller],
            source: DamageAuthority::FixedSetSource,
        });
        assert_eq!(normalize(op.clone(), test_validate_op).unwrap(), expected_tap);
        assert_eq!(
            normalize_with_controller_damage_authority(op.clone(), true, test_validate_op).unwrap(),
            expected_tap
        );
        assert_eq!(
            normalize_with_controller_damage_authority(op, false, test_validate_op).unwrap(),
            expected_general
        );
    }

    #[test]
    fn normalize_creature_power_damage_wraps_slots_as_target_participants() {
        for (source, recipient, mode) in [
            (0u8, 0u8, CreatureDamageMode::OneSided),
            (0u8, 1u8, CreatureDamageMode::Fight),
            (1u8, 0u8, CreatureDamageMode::TrampleExcess),
        ] {
            let op = Operation::CreaturePowerDamage {
                source,
                recipient,
                mode,
            };
            assert_eq!(
                normalize(op, test_validate_op).unwrap(),
                CanonicalEffect::CreaturePowerDamage {
                    source: PowerDamageParticipant::Target(source),
                    recipient: PowerDamageParticipant::Target(recipient),
                    mode,
                }
            );
        }
    }
}
