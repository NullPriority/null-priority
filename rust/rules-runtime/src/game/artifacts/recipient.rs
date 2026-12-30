//! Closed recipient and result contracts for ordered effect instructions.
//!
//! Note: continuous-effect `RecipientBinding` lives in `artifacts::continuous`.
//! This module extends `RecipientRef` with multi-player, hand-inspection, and
//! shared-target-set bindings while reusing `action_targets` validation helpers.

use super::ObjectPredicate;
use super::action_targets::validate_predicate_in_zone;
use super::instruction::Operation;
use super::quantity::AmountExpr;
use crate::game::wire::{Error, ErrorCode};
use serde::{Deserialize, Serialize};

/// Replaces the initial instruction-local recipient enum. Its original unit
/// variant keeps the same wire form when it moves to this shared module.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum RecipientRef {
    Controller,
    AnnouncedTarget { slot: u8 },
    TargetController { slot: u8 },
    TargetOwner { slot: u8 },
    DeclaredAttack,
    Opponents,
    AllPlayers,
    AnnouncedPlayerSet { group: u16 },
    OpponentGroup { group: u16 },
    TargetControllers { group: u16 },
    HandOfTarget { slot: u8 },
    SharedTargetSet { group: u16 },
    Battlefield { predicate: ObjectPredicate },
}

impl RecipientRef {
    pub fn announced_slot(&self) -> Option<usize> {
        match self {
            Self::AnnouncedTarget { slot }
            | Self::TargetController { slot }
            | Self::TargetOwner { slot }
            | Self::HandOfTarget { slot } => Some(usize::from(*slot)),
            _ => None,
        }
    }

    pub fn group_id(&self) -> Option<u16> {
        match self {
            Self::AnnouncedPlayerSet { group }
            | Self::OpponentGroup { group }
            | Self::TargetControllers { group }
            | Self::SharedTargetSet { group } => Some(*group),
            _ => None,
        }
    }

    pub fn predicate(&self) -> Option<&ObjectPredicate> {
        match self {
            Self::Battlefield { predicate } => Some(predicate),
            _ => None,
        }
    }

    pub fn is_closed_damage_primary(&self) -> bool {
        matches!(self, Self::Opponents | Self::Battlefield { .. })
    }

    pub fn is_closed_destruction_target(&self) -> bool {
        matches!(
            self,
            Self::AnnouncedTarget { .. } | Self::Battlefield { .. }
        )
    }

    pub fn is_opponent_group(&self) -> bool {
        matches!(self, Self::Opponents)
    }

    pub fn is_multi_player(&self) -> bool {
        matches!(
            self,
            Self::Opponents
                | Self::AllPlayers
                | Self::AnnouncedPlayerSet { .. }
                | Self::OpponentGroup { .. }
                | Self::TargetControllers { .. }
        )
    }

    pub fn is_hand_inspection(&self) -> bool {
        matches!(self, Self::HandOfTarget { .. })
    }

    pub fn is_shared_target_set(&self) -> bool {
        matches!(self, Self::SharedTargetSet { .. })
    }

    pub fn requires_v4(&self) -> bool {
        self.predicate().is_some_and(ObjectPredicate::requires_v4)
    }

    pub fn requires_v6(&self) -> bool {
        matches!(
            self,
            Self::AllPlayers
                | Self::AnnouncedPlayerSet { .. }
                | Self::OpponentGroup { .. }
                | Self::TargetControllers { .. }
                | Self::HandOfTarget { .. }
                | Self::SharedTargetSet { .. }
        )
    }

    pub fn validate(&self) -> Result<(), Error> {
        if let Some(predicate) = self.predicate() {
            validate_predicate_in_zone(predicate, None)
                .map_err(|message| Error::new(ErrorCode::InvalidArtifact, message))?;
        }
        Ok(())
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DamageBatch {
    pub amount: AmountExpr,
    pub recipients: Vec<RecipientRef>,
}

impl DamageBatch {
    /// A second explicit group is presently closed when one group contains
    /// players (`Opponents` or `AllPlayers`) and the other contains
    /// battlefield objects, in either order.
    pub fn has_closed_groups(&self) -> bool {
        match self.recipients.as_slice() {
            [primary] => primary.is_closed_damage_primary(),
            [primary, secondary] => {
                ((primary.is_opponent_group() || *primary == RecipientRef::AllPlayers)
                    && secondary.predicate().is_some())
                    || (primary.predicate().is_some()
                        && (secondary.is_opponent_group()
                            || *secondary == RecipientRef::AllPlayers))
            }
            _ => false,
        }
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum CompanionGain {
    None,
    Simultaneous {
        amount: AmountExpr,
        recipient: RecipientRef,
    },
    CommittedLoss {
        recipient: RecipientRef,
    },
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct LifeBatch {
    pub amount: AmountExpr,
    pub losers: RecipientRef,
    pub gain: CompanionGain,
}

impl LifeBatch {
    /// Admits opponent-group loss in all versions; `Controller` and
    /// `AnnouncedTarget` losers require schema-v6 (enforced by
    /// `Operation::requires_v6()` and `effects/admission.rs`).
    pub fn has_closed_recipients(&self) -> bool {
        (self.losers.is_opponent_group()
            || matches!(
                self.losers,
                RecipientRef::Controller | RecipientRef::AnnouncedTarget { .. }
            ))
            && match &self.gain {
                CompanionGain::None => true,
                CompanionGain::Simultaneous { recipient, .. }
                | CompanionGain::CommittedLoss { recipient } => {
                    *recipient == RecipientRef::Controller
                }
            }
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum RegenerationPolicy {
    Allowed,
    Prohibited,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DestructionBatch {
    pub recipients: RecipientRef,
    pub regeneration: RegenerationPolicy,
}

impl DestructionBatch {
    pub fn has_closed_recipients(&self) -> bool {
        self.recipients.is_closed_destruction_target()
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct OptionalControlled {
    pub actor: RecipientRef,
    pub body: Vec<Operation>,
}

impl OptionalControlled {
    pub fn has_closed_body(&self) -> bool {
        use super::library::LibraryInstruction;
        use super::private_selection::HandSelection;
        self.has_legacy_closed_body()
            || matches!(
                (&self.actor, self.body.as_slice()),
                (
                    RecipientRef::TargetController { slot: 0 },
                    [Operation::Library {
                        instruction: LibraryInstruction::SearchTargetControllerBasic { slot: 0 }
                    }]
                )
            )
            || self.actor == RecipientRef::Controller
                && matches!(
                    self.body.as_slice(),
                    [Operation::AddSourceCounters { count, .. }] if *count > 0
                )
            || self.actor == RecipientRef::Controller
                && matches!(
                    self.body.as_slice(),
                    [Operation::Library {
                        instruction: LibraryInstruction::SearchBasicLand { .. }
                            | LibraryInstruction::Selection { .. }
                            | LibraryInstruction::Shuffle
                    }] | [Operation::ReturnToHand { target: 0 }]
                        | [Operation::Reanimate { .. }]
                        | [Operation::Damage {
                            amount: 1,
                            target: 0
                        }]
                        | [
                            Operation::Draw { amount: 2 },
                            Operation::SelectFromHand {
                                instruction: HandSelection::Discard { count: 1 }
                            }
                        ]
                )
    }

    pub(crate) fn has_legacy_closed_body(&self) -> bool {
        self.actor == RecipientRef::Controller
            && match self.body.as_slice() {
                [Operation::Draw { amount } | Operation::GainLife { amount }] => *amount > 0,
                [Operation::DestructionBatch { batch }] => {
                    batch.recipients == RecipientRef::AnnouncedTarget { slot: 0 }
                        && batch.regeneration == RegenerationPolicy::Allowed
                }
                _ => false,
            }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::state::Zone;

    #[test]
    fn life_batch_has_closed_recipients_covers_v6_losers() {
        for losers in [
            RecipientRef::Opponents,
            RecipientRef::Controller,
            RecipientRef::AnnouncedTarget { slot: 0 },
        ] {
            let batch = LifeBatch {
                amount: AmountExpr::Fixed(2),
                losers,
                gain: CompanionGain::None,
            };
            assert!(batch.has_closed_recipients());
        }
        let with_controller_gain = LifeBatch {
            amount: AmountExpr::Fixed(2),
            losers: RecipientRef::AnnouncedTarget { slot: 0 },
            gain: CompanionGain::CommittedLoss {
                recipient: RecipientRef::Controller,
            },
        };
        assert!(with_controller_gain.has_closed_recipients());
        let bad_gain = LifeBatch {
            amount: AmountExpr::Fixed(2),
            losers: RecipientRef::AnnouncedTarget { slot: 0 },
            gain: CompanionGain::CommittedLoss {
                recipient: RecipientRef::Opponents,
            },
        };
        assert!(!bad_gain.has_closed_recipients());
    }

    #[test]
    fn expanded_recipient_refs_classify_and_round_trip() {
        let cases = [
            RecipientRef::AllPlayers,
            RecipientRef::AnnouncedPlayerSet { group: 0 },
            RecipientRef::OpponentGroup { group: 1 },
            RecipientRef::TargetControllers { group: 2 },
            RecipientRef::HandOfTarget { slot: 0 },
            RecipientRef::SharedTargetSet { group: 3 },
        ];
        for recipient in &cases {
            assert!(recipient.requires_v6());
            assert!(recipient.validate().is_ok());
            let encoded = serde_json::to_string(recipient).expect("serialize recipient");
            let decoded: RecipientRef =
                serde_json::from_str(&encoded).expect("deserialize recipient");
            assert_eq!(&decoded, recipient);
        }

        assert!(RecipientRef::AllPlayers.is_multi_player());
        assert!(RecipientRef::AnnouncedPlayerSet { group: 0 }.is_multi_player());
        assert!(RecipientRef::OpponentGroup { group: 1 }.is_multi_player());
        assert!(RecipientRef::TargetControllers { group: 2 }.is_multi_player());
        assert!(!RecipientRef::OpponentGroup { group: 1 }.is_opponent_group());

        assert!(RecipientRef::HandOfTarget { slot: 1 }.is_hand_inspection());
        assert_eq!(RecipientRef::HandOfTarget { slot: 1 }.announced_slot(), Some(1));
        assert!(RecipientRef::SharedTargetSet { group: 3 }.is_shared_target_set());
        assert_eq!(RecipientRef::SharedTargetSet { group: 3 }.group_id(), Some(3));

        let invalid = RecipientRef::Battlefield {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield, Zone::Battlefield],
                ..ObjectPredicate::default()
            },
        };
        assert!(invalid.validate().is_err());
    }

    #[test]
    fn damage_batch_has_closed_groups_allows_all_players_plus_battlefield() {
        let battlefield = RecipientRef::Battlefield {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..ObjectPredicate::default()
            },
        };
        let batch = DamageBatch {
            amount: AmountExpr::Fixed(3),
            recipients: vec![RecipientRef::AllPlayers, battlefield.clone()],
        };
        assert!(batch.has_closed_groups());

        let opponents_batch = DamageBatch {
            amount: AmountExpr::Fixed(3),
            recipients: vec![RecipientRef::Opponents, battlefield.clone()],
        };
        assert!(opponents_batch.has_closed_groups());

        let reversed_all = DamageBatch {
            amount: AmountExpr::Fixed(3),
            recipients: vec![battlefield.clone(), RecipientRef::AllPlayers],
        };
        assert!(reversed_all.has_closed_groups());

        let reversed_opponents = DamageBatch {
            amount: AmountExpr::Fixed(3),
            recipients: vec![battlefield.clone(), RecipientRef::Opponents],
        };
        assert!(reversed_opponents.has_closed_groups());

        let both_battlefield = DamageBatch {
            amount: AmountExpr::Fixed(3),
            recipients: vec![battlefield.clone(), battlefield],
        };
        assert!(!both_battlefield.has_closed_groups());

        let non_battlefield = DamageBatch {
            amount: AmountExpr::Fixed(3),
            recipients: vec![RecipientRef::AllPlayers, RecipientRef::Controller],
        };
        assert!(!non_battlefield.has_closed_groups());
    }

    #[test]
    fn optional_controlled_has_closed_body_allows_reanimate() {
        let controller_reanimate = OptionalControlled {
            actor: RecipientRef::Controller,
            body: vec![Operation::Reanimate {
                target: 0,
                entry_counter: None,
            }],
        };
        assert!(controller_reanimate.has_closed_body());

        let opponent_reanimate = OptionalControlled {
            actor: RecipientRef::Opponents,
            body: vec![Operation::Reanimate {
                target: 0,
                entry_counter: None,
            }],
        };
        assert!(!opponent_reanimate.has_closed_body());
    }

    #[test]
    fn optional_controlled_has_closed_body_allows_positive_add_source_counters() {
        let positive = OptionalControlled {
            actor: RecipientRef::Controller,
            body: vec![Operation::AddSourceCounters {
                kind: crate::game::artifacts::CounterKind::PlusOnePlusOne,
                count: 1,
            }],
        };
        assert!(positive.has_closed_body());

        let zero = OptionalControlled {
            actor: RecipientRef::Controller,
            body: vec![Operation::AddSourceCounters {
                kind: crate::game::artifacts::CounterKind::PlusOnePlusOne,
                count: 0,
            }],
        };
        assert!(!zero.has_closed_body());

        let non_controller = OptionalControlled {
            actor: RecipientRef::Opponents,
            body: vec![Operation::AddSourceCounters {
                kind: crate::game::artifacts::CounterKind::PlusOnePlusOne,
                count: 1,
            }],
        };
        assert!(!non_controller.has_closed_body());
    }
}
