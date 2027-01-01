//! Immutable recipient bindings and closed simultaneous result batches.

use crate::ObjectPredicate;
use crate::action_targets::validate_predicate_in_zone;
use crate::quantity::AmountExpr;
use np_game_types::error::{Error, ErrorCode};
use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum RelativePowerScope {
    Greater,
    LessThanControlled,
}

/// Replaces the initial instruction-local recipient enum. Its original unit
/// variant keeps the same wire form when it moves to this shared module.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum RecipientRef {
    Controller,
    AnnouncedTarget {
        slot: u8,
    },
    TargetController {
        slot: u8,
    },
    TargetOwner {
        slot: u8,
    },
    DeclaredAttack,
    AttackingPlayer,
    ContextPlayer,
    OccurrenceController,
    OccurrenceOwner,
    ContextPlayerOpponents,
    BattlefieldControllers {
        predicate: ObjectPredicate,
    },
    UniquePlayerMaximum {
        metric: super::quantity::PlayerMaximumMetric,
    },
    Opponents,
    AllPlayers,
    AllPlayersExceptTarget {
        slot: u8,
    },
    AnnouncedPlayerSet {
        group: u16,
    },
    OpponentGroup {
        group: u16,
    },
    TargetControllers {
        group: u16,
    },
    HandOfTarget {
        slot: u8,
    },
    SharedTargetSet {
        group: u16,
    },
    Battlefield {
        predicate: ObjectPredicate,
    },
    CursesAttachedToController,
    BattlefieldSameName {
        slot: u8,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        permanent_type: Option<super::CardType>,
    },
    BattlefieldControlledByTarget {
        slot: u8,
        predicate: ObjectPredicate,
    },
    BattlefieldExpandIfKicked {
        predicate: ObjectPredicate,
    },
    BattlefieldRelativePower {
        slot: u8,
        scope: RelativePowerScope,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        predicate: Option<ObjectPredicate>,
    },
}

impl RecipientRef {
    pub fn announced_slot(&self) -> Option<usize> {
        match self {
            Self::AnnouncedTarget { slot }
            | Self::AllPlayersExceptTarget { slot }
            | Self::TargetController { slot }
            | Self::TargetOwner { slot }
            | Self::HandOfTarget { slot }
            | Self::BattlefieldSameName { slot, .. }
            | Self::BattlefieldControlledByTarget { slot, .. }
            | Self::BattlefieldRelativePower { slot, .. } => Some(usize::from(*slot)),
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
        matches!(
            self,
            Self::Opponents | Self::AllPlayers | Self::Battlefield { .. }
        )
    }

    pub fn is_closed_destruction_target(&self) -> bool {
        matches!(
            self,
            Self::AnnouncedTarget { .. }
                | Self::Battlefield { .. }
                | Self::CursesAttachedToController
                | Self::BattlefieldSameName { .. }
                | Self::BattlefieldControlledByTarget { .. }
                | Self::BattlefieldExpandIfKicked { .. }
                | Self::BattlefieldRelativePower { .. }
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
                | Self::AllPlayersExceptTarget { .. }
                | Self::AnnouncedPlayerSet { .. }
                | Self::OpponentGroup { .. }
                | Self::TargetControllers { .. }
                | Self::ContextPlayerOpponents
                | Self::BattlefieldControllers { .. }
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
                | Self::AllPlayersExceptTarget { .. }
                | Self::AnnouncedPlayerSet { .. }
                | Self::OpponentGroup { .. }
                | Self::TargetControllers { .. }
                | Self::HandOfTarget { .. }
                | Self::SharedTargetSet { .. }
                | Self::CursesAttachedToController
                | Self::BattlefieldSameName { .. }
                | Self::BattlefieldControlledByTarget { .. }
                | Self::BattlefieldExpandIfKicked { .. }
                | Self::BattlefieldRelativePower { .. }
                | Self::ContextPlayer
                | Self::AttackingPlayer
                | Self::UniquePlayerMaximum { .. }
                | Self::OccurrenceOwner
                | Self::OccurrenceController
                | Self::ContextPlayerOpponents
                | Self::BattlefieldControllers { .. }
        )
    }

    pub fn validate(&self) -> Result<(), Error> {
        if let Some(predicate) = self.predicate() {
            validate_predicate_in_zone(predicate, None)
                .map_err(|message| Error::new(ErrorCode::InvalidArtifact, message))?;
        }
        if let Self::BattlefieldRelativePower {
            predicate: Some(predicate),
            ..
        } = self
        {
            validate_predicate_in_zone(predicate, None)
                .map_err(|message| Error::new(ErrorCode::InvalidArtifact, message))?;
        }
        if let Self::BattlefieldExpandIfKicked { predicate } = self {
            validate_predicate_in_zone(predicate, Some(np_game_types::object::Zone::Battlefield))
                .map_err(|message| Error::new(ErrorCode::InvalidArtifact, message))?;
            if predicate.controller != super::ControllerRelation::ContextController
                || predicate.controller_seat.is_some()
            {
                return Err(Error::new(
                    ErrorCode::InvalidArtifact,
                    "kicked set requires an unambiguous controller-relative cohort",
                ));
            }
        }
        if let Self::BattlefieldControlledByTarget { predicate, .. } = self {
            use super::ControllerRelation;
            validate_predicate_in_zone(predicate, Some(np_game_types::object::Zone::Battlefield))
                .map_err(|message| Error::new(ErrorCode::InvalidArtifact, message))?;
            if predicate.controller != ControllerRelation::Any
                || predicate.controller_seat.is_some()
            {
                return Err(Error::new(
                    ErrorCode::InvalidArtifact,
                    "target-controlled set repeats its controller binding",
                ));
            }
        }
        if let Self::BattlefieldControllers { predicate } = self {
            validate_predicate_in_zone(predicate, Some(np_game_types::object::Zone::Battlefield))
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

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum DamageBatchFollowup {
    GainLifeEqualToDealt,
    GainLifeEqualToExcessDealt,
    ExileDealtCreaturesOnDeath,
    TapOriginalRecipients,
    BoostSourceOnDinosaurDamage,
}

impl DamageBatch {
    pub fn admits_followup(&self, followup: DamageBatchFollowup) -> bool {
        use super::CardType;
        use np_game_types::object::Zone;

        matches!(self.amount, AmountExpr::Fixed(1..))
            && match followup {
                DamageBatchFollowup::GainLifeEqualToDealt => {
                    self.recipients == [RecipientRef::Opponents]
                }
                // Only the separately admitted single-target damage operation can request this result.
                DamageBatchFollowup::GainLifeEqualToExcessDealt
                | DamageBatchFollowup::BoostSourceOnDinosaurDamage => false,
                DamageBatchFollowup::TapOriginalRecipients => {
                    self.amount == AmountExpr::Fixed(1)
                        && matches!(self.recipients.as_slice(), [RecipientRef::Battlefield { predicate }]
                        if *predicate == (ObjectPredicate {
                            zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
                            controller: super::ControllerRelation::Opponent,
                            keywords_all: vec![super::Keyword::Flying], ..Default::default()
                        }))
                }
                DamageBatchFollowup::ExileDealtCreaturesOnDeath => {
                    matches!(self.recipients.as_slice(),
                    [RecipientRef::Battlefield { predicate }] if *predicate == ObjectPredicate {
                        zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
                        ..ObjectPredicate::default()
                    })
                }
            }
    }

    pub fn targets_player_and_permanents(&self) -> bool {
        use super::{CardType, object_predicate::ControllerSeatBinding};
        use np_game_types::object::Zone;
        let [
            RecipientRef::AnnouncedTarget { slot: 0 },
            RecipientRef::Battlefield { predicate },
        ] = self.recipients.as_slice()
        else {
            return false;
        };
        matches!(self.amount, AmountExpr::Fixed(1..))
            && matches!(
                predicate.types_any.as_slice(),
                [CardType::Creature] | [CardType::Creature, CardType::Planeswalker]
            )
            && predicate
                == &(ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_any: predicate.types_any.clone(),
                    controller_seat: Some(ControllerSeatBinding::TargetPlayer),
                    ..ObjectPredicate::default()
                })
    }

    pub fn binds_announced_controller(&self) -> bool {
        use super::{CardType, object_predicate::ControllerSeatBinding, quantity::BoundAmountRef};
        use np_game_types::object::Zone;

        let controlled_creatures = |predicate: &ObjectPredicate| {
            [
                ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller_seat: Some(ControllerSeatBinding::TargetPlayer),
                    types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                },
                ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller_seat: Some(ControllerSeatBinding::TargetPlayer),
                    types_any: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                },
            ]
            .contains(predicate)
        };
        self.targets_player_and_permanents()
            || match self.recipients.as_slice() {
                [RecipientRef::Battlefield { predicate }] => {
                    matches!(self.amount, AmountExpr::Fixed(1..)) && controlled_creatures(predicate)
                }
                [
                    RecipientRef::AnnouncedTarget { slot: 0 },
                    RecipientRef::Battlefield { predicate },
                ] => {
                    matches!(
                        self.amount,
                        AmountExpr::Fixed(1..) | AmountExpr::Captured(BoundAmountRef::AnnouncedX)
                    ) && controlled_creatures(predicate)
                }
                _ => false,
            }
    }

    /// Two battlefield clauses of the same effect select one union. A permanent
    /// satisfying both clauses receives one dose.
    pub fn is_battlefield_union(recipients: &[RecipientRef]) -> bool {
        use super::CardType;
        use np_game_types::object::Zone;

        let [
            RecipientRef::Battlefield { predicate: first },
            RecipientRef::Battlefield { predicate: second },
        ] = recipients
        else {
            return false;
        };
        let damageable = |kind: &CardType| {
            matches!(
                kind,
                CardType::Creature | CardType::Planeswalker | CardType::Battle
            )
        };
        first != second
            && [first, second].into_iter().all(|predicate| {
                predicate.zones == [Zone::Battlefield]
                    && predicate.controller_seat.is_none()
                    && !predicate.include_phased_out
                    && (predicate.types_all.iter().any(damageable)
                        || (!predicate.types_any.is_empty()
                            && predicate.types_any.iter().all(damageable)))
            })
    }

    /// A second explicit group can also combine a player cohort (`Opponents` or `AllPlayers`) and the other contains
    /// battlefield objects, in either order.
    pub fn has_closed_groups(&self) -> bool {
        if self.recipients.iter().any(|r| {
            r.predicate().is_some_and(|p| {
                p.controller_seat
                    == Some(super::object_predicate::ControllerSeatBinding::TargetPlayer)
            })
        }) {
            return self.binds_announced_controller();
        }
        match self.recipients.as_slice() {
            [primary] => primary.is_closed_damage_primary(),
            [primary, secondary] => {
                Self::is_battlefield_union(&self.recipients)
                    || ((primary.is_opponent_group() || *primary == RecipientRef::AllPlayers)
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
    /// Admits opponent-group loss in all versions, plus `DeclaredAttack`
    /// (verified against the attack occurrence binding by `effects/admission.rs`);
    /// `Controller`, `AllPlayers`, `AnnouncedTarget`, and `TargetController`
    /// losers require schema-v6 (enforced by `Operation::requires_v6()` and
    /// `effects/admission.rs`).
    pub fn has_closed_recipients(&self) -> bool {
        if matches!(self.losers, RecipientRef::AnnouncedPlayerSet { group: 0 }) {
            return matches!((&self.amount, &self.gain),
                (AmountExpr::Fixed(loss), CompanionGain::Simultaneous { amount: AmountExpr::Fixed(gain),
                    recipient: RecipientRef::Controller }) if *loss > 0 && loss == gain);
        }
        (self.losers.is_opponent_group()
            || matches!(
                self.losers,
                RecipientRef::Controller
                    | RecipientRef::AllPlayers
                    | RecipientRef::AnnouncedTarget { .. }
                    | RecipientRef::TargetController { .. }
                    | RecipientRef::DeclaredAttack
                    | RecipientRef::ContextPlayer
                    | RecipientRef::OccurrenceOwner
                    | RecipientRef::OccurrenceController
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

    pub fn matches_same_name_anchor(
        permanent_type: Option<super::CardType>,
        requirement: &super::TargetRequirement,
    ) -> bool {
        use super::{CardType, TargetRequirement};
        use np_game_types::object::Zone;
        match (permanent_type, requirement) {
            (Some(CardType::Creature), TargetRequirement::Creature)
            | (Some(CardType::Planeswalker), TargetRequirement::Planeswalker)
            | (Some(CardType::Battle), TargetRequirement::Battle) => true,
            (permanent_type, TargetRequirement::Object { predicate })
                if predicate.zones == [Zone::Battlefield] =>
            {
                match permanent_type {
                    Some(card_type) => {
                        predicate.types_any == [card_type]
                            || predicate.types_all.contains(&card_type)
                    }
                    None => predicate.types_none.contains(&CardType::Land),
                }
            }
            _ => false,
        }
    }
}

pub fn is_player_recipient(recipient: &RecipientRef) -> bool {
    matches!(
        recipient,
        RecipientRef::Controller
            | RecipientRef::AnnouncedTarget { .. }
            | RecipientRef::TargetController { .. }
            | RecipientRef::TargetOwner { .. }
            | RecipientRef::Opponents
            | RecipientRef::AllPlayers
            | RecipientRef::AnnouncedPlayerSet { .. }
            | RecipientRef::OpponentGroup { .. }
            | RecipientRef::TargetControllers { .. }
            | RecipientRef::ContextPlayer
            | RecipientRef::OccurrenceController
            | RecipientRef::ContextPlayerOpponents
            | RecipientRef::BattlefieldControllers { .. }
            | RecipientRef::DeclaredAttack
            | RecipientRef::AttackingPlayer
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    use np_game_types::object::Zone;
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
    fn life_batch_has_closed_recipients_admits_declared_attack() {
        for gain in [
            CompanionGain::None,
            CompanionGain::Simultaneous {
                amount: AmountExpr::Fixed(1),
                recipient: RecipientRef::Controller,
            },
            CompanionGain::CommittedLoss {
                recipient: RecipientRef::Controller,
            },
        ] {
            let batch = LifeBatch {
                amount: AmountExpr::Fixed(1),
                losers: RecipientRef::DeclaredAttack,
                gain,
            };
            assert!(batch.has_closed_recipients());
        }

        for bad_gain in [
            CompanionGain::Simultaneous {
                amount: AmountExpr::Fixed(1),
                recipient: RecipientRef::DeclaredAttack,
            },
            CompanionGain::CommittedLoss {
                recipient: RecipientRef::Opponents,
            },
        ] {
            let batch = LifeBatch {
                amount: AmountExpr::Fixed(1),
                losers: RecipientRef::DeclaredAttack,
                gain: bad_gain,
            };
            assert!(!batch.has_closed_recipients());
        }
    }
    #[test]
    fn life_batch_has_closed_recipients_admits_target_controller() {
        for (slot, gain) in [
            (0, CompanionGain::None),
            (
                0,
                CompanionGain::Simultaneous {
                    amount: AmountExpr::Fixed(2),
                    recipient: RecipientRef::Controller,
                },
            ),
            (
                1,
                CompanionGain::CommittedLoss {
                    recipient: RecipientRef::Controller,
                },
            ),
        ] {
            let batch = LifeBatch {
                amount: AmountExpr::Fixed(2),
                losers: RecipientRef::TargetController { slot },
                gain,
            };
            assert!(batch.has_closed_recipients());
        }

        for bad_gain in [
            CompanionGain::Simultaneous {
                amount: AmountExpr::Fixed(2),
                recipient: RecipientRef::TargetController { slot: 0 },
            },
            CompanionGain::CommittedLoss {
                recipient: RecipientRef::TargetController { slot: 0 },
            },
            CompanionGain::CommittedLoss {
                recipient: RecipientRef::Opponents,
            },
        ] {
            let batch = LifeBatch {
                amount: AmountExpr::Fixed(2),
                losers: RecipientRef::TargetController { slot: 0 },
                gain: bad_gain,
            };
            assert!(!batch.has_closed_recipients());
        }
    }
    #[test]
    fn expanded_recipient_refs_classify_and_round_trip() {
        let cases = [
            RecipientRef::AllPlayers,
            RecipientRef::ContextPlayerOpponents,
            RecipientRef::BattlefieldControllers {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    ..ObjectPredicate::default()
                },
            },
            RecipientRef::AnnouncedPlayerSet { group: 0 },
            RecipientRef::OpponentGroup { group: 1 },
            RecipientRef::TargetControllers { group: 2 },
            RecipientRef::HandOfTarget { slot: 0 },
            RecipientRef::SharedTargetSet { group: 3 },
            RecipientRef::OccurrenceController,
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
        assert!(RecipientRef::ContextPlayerOpponents.is_multi_player());
        assert!(
            RecipientRef::BattlefieldControllers {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    ..ObjectPredicate::default()
                },
            }
            .is_multi_player()
        );
        assert!(!RecipientRef::OpponentGroup { group: 1 }.is_opponent_group());
        let bad_controllers = RecipientRef::BattlefieldControllers {
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                ..ObjectPredicate::default()
            },
        };
        assert!(bad_controllers.validate().is_err());

        assert!(RecipientRef::HandOfTarget { slot: 1 }.is_hand_inspection());
        assert_eq!(
            RecipientRef::HandOfTarget { slot: 1 }.announced_slot(),
            Some(1)
        );
        assert!(RecipientRef::SharedTargetSet { group: 3 }.is_shared_target_set());
        assert_eq!(
            RecipientRef::SharedTargetSet { group: 3 }.group_id(),
            Some(3)
        );
        assert!(
            LifeBatch {
                amount: AmountExpr::Fixed(2),
                losers: RecipientRef::OccurrenceController,
                gain: CompanionGain::None,
            }
            .has_closed_recipients()
        );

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
}
