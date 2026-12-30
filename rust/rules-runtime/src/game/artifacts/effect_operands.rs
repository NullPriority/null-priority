//! Canonical runtime operands after the original wire schema is authenticated.
//!
//! Only the catalog normalizer sees the old scalar or batch spellings. The
//! resulting damage and life operations retain typed source/result differences
//! and always serve the same event mutation paths.

use super::instruction::Operation;
use super::quantity::AmountExpr;
use super::recipient::{CompanionGain, DestructionBatch, RecipientRef, RegenerationPolicy};
use crate::game::combat::creature_damage::CreatureDamageMode;
use crate::game::wire::{Error, ErrorCode};

#[derive(Clone, Debug, Eq, PartialEq)]
pub enum Magnitude {
    /// Retain the full accepted unsigned range of the old scalar carrier.
    Fixed(u32),
    Expression(AmountExpr),
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum DamageAuthority {
    TargetedSource,
    DeclaredAttack,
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
    Draw {
        amount: u32,
        recipient: RecipientRef,
    },
    CreaturePowerDamage {
        source: u8,
        recipient: u8,
        mode: CreatureDamageMode,
    },
    Life(LifeOperand),
    Destruction(DestructionBatch),
    Other,
}

pub fn normalize(operation: Operation) -> Result<CanonicalEffect, Error> {
    let invalid = |message| Error::new(ErrorCode::InvalidArtifact, message);
    Ok(match operation {
        Operation::AllocatedDamage { allocation } => {
            allocation.validate()?;
            CanonicalEffect::AllocatedDamage(allocation)
        }
        Operation::Damage { amount, target } => CanonicalEffect::Damage(DamageOperand {
            amount: Magnitude::Fixed(amount),
            recipients: vec![RecipientRef::AnnouncedTarget { slot: target }],
            source: DamageAuthority::TargetedSource,
        }),
        Operation::DamageAmount { amount, target } => CanonicalEffect::Damage(DamageOperand {
            amount: Magnitude::Expression(amount),
            recipients: vec![RecipientRef::AnnouncedTarget { slot: target }],
            source: DamageAuthority::TargetedSource,
        }),
        Operation::DamageTo { amount, recipient } => {
            let authority = match recipient {
                RecipientRef::DeclaredAttack => DamageAuthority::DeclaredAttack,
                RecipientRef::Controller => DamageAuthority::TappedSourceController,
                _ => return Err(invalid("damage source lost its authorized recipient")),
            };
            CanonicalEffect::Damage(DamageOperand {
                amount: Magnitude::Fixed(amount),
                recipients: vec![recipient],
                source: authority,
            })
        }
        Operation::DamageBatch { batch } => {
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
            source,
            recipient,
            mode,
        },
        Operation::Draw { amount } => CanonicalEffect::Draw {
            amount,
            recipient: RecipientRef::Controller,
        },
        Operation::DrawFor { amount, recipient } => CanonicalEffect::Draw { amount, recipient },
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
        | Operation::OfferOptionalManaPayment { .. }
        | Operation::ReanimateTargets { .. }
        | Operation::ReturnLinkedExiled { .. }
        | Operation::Transform { .. }
        | Operation::MadnessCastChoice { .. }
        | Operation::ChooseOption { .. }
        | Operation::DrawAmount { .. }
        | Operation::DrawEachPlayerAmount { .. } => {
            operation.validate()?;
            CanonicalEffect::Other
        }
        _ => CanonicalEffect::Other,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::ManaCost;
    use crate::game::artifacts::action_targets::TargetGroupId;
    use crate::game::artifacts::allocated_damage::AllocatedDamage;
    use crate::game::artifacts::instruction::{CopySpecOrigin, LinkedReturnDestination};
    use crate::game::state::ExileLinkLifetime;

    #[test]
    fn normalize_validates_allocated_damage_and_preserves_other_ops() {
        let split_amount = AllocatedDamage::SplitAmount {
            group: TargetGroupId(0),
            total: AmountExpr::Fixed(5),
        };
        assert_eq!(
            normalize(Operation::AllocatedDamage {
                allocation: split_amount.clone(),
            })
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
            })
            .unwrap(),
            CanonicalEffect::AllocatedDamage(each_target)
        );

        assert!(normalize(Operation::AllocatedDamage {
            allocation: AllocatedDamage::Split {
                group: TargetGroupId(0),
                total: 0,
            },
        })
        .is_err());

        assert!(normalize(Operation::AllocatedDamage {
            allocation: AllocatedDamage::EachTarget {
                group: TargetGroupId(0),
                amount: AmountExpr::Fixed(0),
            },
        })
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
            assert_eq!(normalize(op).unwrap(), CanonicalEffect::Other);
        }

        assert!(normalize(Operation::ReturnLinkedExiled {
            lifetime: ExileLinkLifetime::LinkedSourceEffect,
            destination: LinkedReturnDestination::Hand,
            tapped: true,
            delayed_next_end_step: false,
        })
        .is_err());
        assert!(normalize(Operation::ReanimateTargets {
            targets: Vec::new(),
            tapped: false,
            entry_counter: None,
        })
        .is_err());
    }
}
