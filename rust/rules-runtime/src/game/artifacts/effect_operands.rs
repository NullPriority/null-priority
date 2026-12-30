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
        Operation::AllocatedDamage { allocation } => CanonicalEffect::AllocatedDamage(allocation),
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
        _ => CanonicalEffect::Other,
    })
}
