//! An authenticated location in an immutable ordered ability body.

use super::instruction::{Operation, invalid_artifact};
use crate::game::state::Zone;
use crate::game::wire::Error;
use serde::{Deserialize, Serialize};

/// The first V4 controls require no deeper nested body than this. The loader
/// applies the same bound to every reachable authored child before admission.
pub const MAX_CHILD_DEPTH: usize = 4;

#[derive(Clone, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(deny_unknown_fields)]
pub struct InstructionPath {
    root: u32,
    children: Vec<InstructionChild>,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(deny_unknown_fields)]
pub struct InstructionChild {
    pub branch: InstructionBranch,
    pub slot: u16,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum InstructionBranch {
    Sequence,
    Optional,
    Then,
    Else,
    OptionBranch { index: u16 },
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum ReturnToHandCheck {
    ControlledByActor,
    GraveyardCardSubtype { subtype: String },
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum EffectCondition {
    PaidKicker,
    OtherSpellCastThisTurn,
    NamedHandCastAfterAnother { name: String },
    AnnouncedXAtLeast { minimum: u32 },
    PriorZoneCardType {
        slot: u8,
        origin: Zone,
        card_type: super::CardType,
    },
    PriorZonePermanentCard {
        slot: u8,
        origin: Zone,
    },
    ReturnToHandResult { slot: u8, check: ReturnToHandCheck },
    PublicCondition(crate::game::artifacts::quantity::PublicCondition),
}

impl EffectCondition {
    pub(crate) fn requires_v6(&self) -> bool {
        matches!(
            self,
            Self::PriorZonePermanentCard { .. } | Self::ReturnToHandResult { .. }
                | Self::PublicCondition(_) | Self::AnnouncedXAtLeast { .. }
                | Self::OtherSpellCastThisTurn | Self::NamedHandCastAfterAnother { .. }
        )
    }

    pub fn validate(&self) -> Result<(), Error> {
        match self {
            Self::PaidKicker | Self::OtherSpellCastThisTurn => Ok(()),
            Self::NamedHandCastAfterAnother { name }
                if !name.is_empty() && name.trim() == name && !name.chars().any(char::is_control)
                    && !name.contains(" // ") => Ok(()),
            Self::NamedHandCastAfterAnother { .. } => Err(invalid_artifact("invalid resolved spell name")),
            Self::AnnouncedXAtLeast { minimum } if *minimum > 0 => Ok(()),
            Self::AnnouncedXAtLeast { .. } => Err(invalid_artifact("announced X threshold must be positive")),
            Self::PriorZoneCardType { origin, .. } | Self::PriorZonePermanentCard { origin, .. } => {
                if matches!(
                    origin,
                    Zone::Battlefield | Zone::Hand | Zone::Graveyard | Zone::Exile | Zone::Library
                ) {
                    Ok(())
                } else {
                    Err(invalid_artifact(
                        "prior-zone condition requires a card or permanent origin zone",
                    ))
                }
            }
            Self::ReturnToHandResult { slot, check } => {
                if *slot != 0 || matches!(check, ReturnToHandCheck::GraveyardCardSubtype { subtype }
                    if subtype.is_empty() || subtype.trim() != subtype || subtype.to_lowercase() != *subtype)
                {
                    Err(invalid_artifact("return result requires slot zero and a canonical subtype"))
                } else {
                    Ok(())
                }
            }
            Self::PublicCondition(condition) => condition.validate_for_effect(),
        }
    }
}

impl InstructionPath {
    pub fn flat(root: usize) -> Option<Self> {
        Some(Self {
            root: u32::try_from(root).ok()?,
            children: Vec::new(),
        })
    }

    pub fn root(&self) -> usize {
        self.root as usize
    }

    pub fn children(&self) -> &[InstructionChild] {
        &self.children
    }

    pub fn parent(&self) -> Option<Self> {
        let mut path = self.clone();
        path.children.pop()?;
        Some(path)
    }

    pub fn child(&self, branch: InstructionBranch, slot: usize) -> Option<Self> {
        if self.children.len() >= MAX_CHILD_DEPTH {
            return None;
        }
        let mut next = self.clone();
        next.children.push(InstructionChild {
            branch,
            slot: u16::try_from(slot).ok()?,
        });
        Some(next)
    }
}

impl InstructionBranch {
    const ORDERED: [Self; 4] = [Self::Sequence, Self::Optional, Self::Then, Self::Else];

    pub(crate) fn body(self, operation: &Operation) -> Option<&[Operation]> {
        match (self, operation) {
            (Self::Sequence, Operation::Sequence { body } | Operation::EntryXTokenCohort { body } | Operation::AnnouncedXTokenThreshold { body, .. }) => Some(body),
            (Self::Optional, Operation::OptionalControlled { optional }) => Some(&optional.body),
            (Self::Then, Operation::Conditional { then_body, .. })
            | (Self::Then, Operation::OfferOptionalManaPayment { then_body, .. })
            | (Self::Then, Operation::OfferFlexibleManaPayment { then_body, .. })
            | (Self::Then, Operation::OfferOptionalPayment { then_body, .. }) => {
                Some(then_body)
            }
            (Self::Then, Operation::ExileTopWithTypeRewards { rewards }) => Some(rewards),
            (Self::Then, Operation::CollectiveSourceDamage { result, .. }) => Some(result),
            (Self::Then, Operation::CounterUnlessPaidAmount { result: Some(result), .. }) =>
                result.effect().map(std::slice::from_ref),
            (Self::Then, Operation::CounterStackFollowup { body, .. }) => Some(body),
            (Self::Then, Operation::KinshipReveal { followup }) => Some(followup),
            (Self::Else, Operation::Conditional { else_body, .. })
            | (Self::Else, Operation::OfferOptionalManaPayment { else_body, .. })
            | (Self::Else, Operation::OfferOptionalPayment { else_body, .. }) => {
                Some(else_body)
            }
            (Self::OptionBranch { index }, Operation::ChooseOption { options, .. }) => {
                options.get(index as usize).map(Vec::as_slice)
            }
            _ => None,
        }
    }
}

/// Walk immutable program authority in authored order, checking every address.
///
/// Exposed as `pub` so `np-lowering` can collect keyword evidence over lowered
/// ability bodies without duplicating instruction-tree traversal.
pub fn visit_instruction_paths<'a>(
    body: &'a [Operation],
    mut visit: impl FnMut(&InstructionPath, &'a Operation),
) -> Result<(), &'static str> {
    for (root, operation) in body.iter().enumerate() {
        let path =
            InstructionPath::flat(root).ok_or("instruction root exceeds the authored bound")?;
        visit_instruction(&path, operation, &mut visit)?;
    }
    Ok(())
}

fn visit_instruction<'a>(
    path: &InstructionPath,
    operation: &'a Operation,
    visit: &mut impl FnMut(&InstructionPath, &'a Operation),
) -> Result<(), &'static str> {
    visit(path, operation);
    for branch in InstructionBranch::ORDERED {
        if let Some(body) = branch.body(operation) {
            for (slot, child) in body.iter().enumerate() {
                let child_path = path
                    .child(branch, slot)
                    .ok_or("instruction child exceeds the authored bound")?;
                visit_instruction(&child_path, child, visit)?;
            }
        }
    }
    if let Operation::ChooseOption { options, .. } = operation {
        for (index, body) in options.iter().enumerate() {
            let branch = InstructionBranch::OptionBranch {
                index: u16::try_from(index)
                    .map_err(|_| "instruction option branch exceeds the authored bound")?,
            };
            for (slot, child) in body.iter().enumerate() {
                let child_path = path
                    .child(branch, slot)
                    .ok_or("instruction child exceeds the authored bound")?;
                visit_instruction(&child_path, child, visit)?;
            }
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::ManaCost;
    use crate::game::artifacts::recipient::RecipientRef;

    #[test]
    fn prior_zone_permanent_card_round_trip_and_validation() {
        let cond = EffectCondition::PriorZonePermanentCard {
            slot: 0,
            origin: Zone::Graveyard,
        };
        assert!(cond.requires_v6());
        assert!(cond.validate().is_ok());
        assert_eq!(
            serde_json::from_value::<EffectCondition>(serde_json::to_value(&cond).unwrap())
                .unwrap(),
            cond
        );
        assert!(EffectCondition::PriorZonePermanentCard {
            slot: 0,
            origin: Zone::Stack,
        }
        .validate()
        .is_err());
        assert!(EffectCondition::PriorZonePermanentCard {
            slot: 0,
            origin: Zone::Outside,
        }
        .validate()
        .is_err());
    }

    #[test]
    fn visit_instruction_paths_walks_optional_mana_payment_branches() {
        let ops = [Operation::OfferOptionalManaPayment {
            payer: RecipientRef::Controller,
            price: ManaCost {
                generic: 2,
                colored: [0; 6],
            },
            then_body: vec![Operation::Draw { amount: 1 }],
            else_body: vec![Operation::GainLife { amount: 2 }],
        }];
        let mut visited = Vec::new();
        visit_instruction_paths(&ops, |path, _| visited.push(path.children().to_vec())).unwrap();
        assert_eq!(visited.len(), 3);
        assert_eq!(visited[0], vec![]);
        assert_eq!(
            visited[1],
            vec![InstructionChild {
                branch: InstructionBranch::Then,
                slot: 0
            }]
        );
        assert_eq!(
            visited[2],
            vec![InstructionChild {
                branch: InstructionBranch::Else,
                slot: 0
            }]
        );
    }

    #[test]
    fn visit_instruction_paths_walks_optional_payment_branches() {
        use crate::game::artifacts::instruction::OptionalPaymentCost;

        let ops = [Operation::OfferOptionalPayment {
            payer: RecipientRef::Controller,
            cost: OptionalPaymentCost::PayLife { amount: 2 },
            mandatory: false,
            then_body: vec![Operation::Draw { amount: 1 }],
            else_body: vec![Operation::GainLife { amount: 2 }],
        }];
        assert_eq!(
            InstructionBranch::Then.body(&ops[0]),
            Some([Operation::Draw { amount: 1 }].as_slice())
        );
        assert_eq!(
            InstructionBranch::Else.body(&ops[0]),
            Some([Operation::GainLife { amount: 2 }].as_slice())
        );
        assert_eq!(InstructionBranch::Sequence.body(&ops[0]), None);
        assert_eq!(InstructionBranch::Optional.body(&ops[0]), None);

        let mut visited = Vec::new();
        visit_instruction_paths(&ops, |path, _| visited.push(path.children().to_vec())).unwrap();
        assert_eq!(visited.len(), 3);
        assert_eq!(visited[0], vec![]);
        assert_eq!(
            visited[1],
            vec![InstructionChild {
                branch: InstructionBranch::Then,
                slot: 0
            }]
        );
        assert_eq!(
            visited[2],
            vec![InstructionChild {
                branch: InstructionBranch::Else,
                slot: 0
            }]
        );
    }

    #[test]
    fn public_condition_round_trip_and_validation() {
        use crate::game::artifacts::instruction::CounterKind;
        use crate::game::artifacts::quantity::PublicCondition;

        let cond = EffectCondition::PublicCondition(PublicCondition::SourceCounterAtLeast {
            counter: CounterKind::PlusOnePlusOne,
            minimum: 1,
        });
        assert!(cond.requires_v6());
        assert!(cond.validate().is_ok());
        assert_eq!(
            serde_json::from_value::<EffectCondition>(serde_json::to_value(&cond).unwrap())
                .unwrap(),
            cond
        );

        let invalid = EffectCondition::PublicCondition(PublicCondition::SourceCounterAtLeast {
            counter: CounterKind::PlusOnePlusOne,
            minimum: 0,
        });
        assert!(invalid.validate().is_err());
    }

    #[test]
    fn option_branch_round_trip() {
        let branch = InstructionBranch::OptionBranch { index: 2 };
        assert_eq!(
            serde_json::from_value::<InstructionBranch>(serde_json::to_value(branch).unwrap())
                .unwrap(),
            branch
        );
    }
}
