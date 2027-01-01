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
    AnnouncedTarget { slot: u8 },
    TargetController { slot: u8 },
    TargetOwner { slot: u8 },
    DeclaredAttack,
    AttackingPlayer,
    ContextPlayer,
    OccurrenceController,
    OccurrenceOwner,
    ContextPlayerOpponents,
    BattlefieldControllers { predicate: ObjectPredicate },
    UniquePlayerMaximum { metric: super::quantity::PlayerMaximumMetric },
    Opponents,
    AllPlayers,
    AllPlayersExceptTarget { slot: u8 },
    AnnouncedPlayerSet { group: u16 },
    OpponentGroup { group: u16 },
    TargetControllers { group: u16 },
    HandOfTarget { slot: u8 },
    SharedTargetSet { group: u16 },
    Battlefield { predicate: ObjectPredicate },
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
            validate_predicate_in_zone(predicate, Some(crate::game::state::Zone::Battlefield))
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
            validate_predicate_in_zone(predicate, Some(crate::game::state::Zone::Battlefield))
                .map_err(|message| Error::new(ErrorCode::InvalidArtifact, message))?;
            if predicate.controller != ControllerRelation::Any || predicate.controller_seat.is_some() {
                return Err(Error::new(
                    ErrorCode::InvalidArtifact,
                    "target-controlled set repeats its controller binding",
                ));
            }
        }
        if let Self::BattlefieldControllers { predicate } = self {
            validate_predicate_in_zone(predicate, Some(crate::game::state::Zone::Battlefield))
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
        use crate::game::state::Zone;

        matches!(self.amount, AmountExpr::Fixed(1..)) && match followup {
            DamageBatchFollowup::GainLifeEqualToDealt => self.recipients == [RecipientRef::Opponents],
            // Only the separately admitted single-target damage operation can request this result.
            DamageBatchFollowup::GainLifeEqualToExcessDealt | DamageBatchFollowup::BoostSourceOnDinosaurDamage => false,
            DamageBatchFollowup::TapOriginalRecipients => self.amount == AmountExpr::Fixed(1)
                && matches!(self.recipients.as_slice(), [RecipientRef::Battlefield { predicate }]
                    if *predicate == (ObjectPredicate {
                        zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
                        controller: super::ControllerRelation::Opponent,
                        keywords_all: vec![super::Keyword::Flying], ..Default::default()
                    })),
            DamageBatchFollowup::ExileDealtCreaturesOnDeath => matches!(self.recipients.as_slice(),
                [RecipientRef::Battlefield { predicate }] if *predicate == ObjectPredicate {
                    zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                }),
        }
    }

    pub fn targets_player_and_permanents(&self) -> bool {
        use super::{CardType, object_predicate::ControllerSeatBinding};
        use crate::game::state::Zone;
        let [RecipientRef::AnnouncedTarget { slot: 0 }, RecipientRef::Battlefield { predicate }]
            = self.recipients.as_slice() else { return false };
        matches!(self.amount, AmountExpr::Fixed(1..))
            && matches!(predicate.types_any.as_slice(),
                [CardType::Creature] | [CardType::Creature, CardType::Planeswalker])
            && predicate == &(ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_any: predicate.types_any.clone(),
                controller_seat: Some(ControllerSeatBinding::TargetPlayer),
                ..ObjectPredicate::default()
            })
    }

    pub fn binds_announced_controller(&self) -> bool {
        use super::{CardType, object_predicate::ControllerSeatBinding, quantity::BoundAmountRef};
        use crate::game::state::Zone;

        let controlled_creatures = |predicate: &ObjectPredicate| {
            [ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller_seat: Some(ControllerSeatBinding::TargetPlayer),
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            }, ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller_seat: Some(ControllerSeatBinding::TargetPlayer),
                types_any: vec![CardType::Creature],
                ..ObjectPredicate::default()
            }].contains(predicate)
        };
        self.targets_player_and_permanents() || match self.recipients.as_slice() {
            [RecipientRef::Battlefield { predicate }] => matches!(self.amount, AmountExpr::Fixed(1..))
                && controlled_creatures(predicate),
            [RecipientRef::AnnouncedTarget { slot: 0 }, RecipientRef::Battlefield { predicate }] =>
                matches!(self.amount, AmountExpr::Fixed(1..) | AmountExpr::Captured(BoundAmountRef::AnnouncedX))
                    && controlled_creatures(predicate),
            _ => false,
        }
    }

    /// Two battlefield clauses of the same effect select one union. A permanent
    /// satisfying both clauses receives one dose.
    pub fn is_battlefield_union(recipients: &[RecipientRef]) -> bool {
        use super::CardType;
        use crate::game::state::Zone;

        let [RecipientRef::Battlefield { predicate: first }, RecipientRef::Battlefield { predicate: second }]
            = recipients else { return false };
        let damageable = |kind: &CardType| {
            matches!(kind, CardType::Creature | CardType::Planeswalker | CardType::Battle)
        };
        first != second && [first, second].into_iter().all(|predicate| {
            predicate.zones == [Zone::Battlefield]
                && predicate.controller_seat.is_none()
                && !predicate.include_phased_out
                && (predicate.types_all.iter().any(damageable)
                    || (!predicate.types_any.is_empty() && predicate.types_any.iter().all(damageable)))
        })
    }

    /// A second explicit group can also combine a player cohort (`Opponents` or `AllPlayers`) and the other contains
    /// battlefield objects, in either order.
    pub fn has_closed_groups(&self) -> bool {
        if self.recipients.iter().any(|r| r.predicate().is_some_and(|p| p.controller_seat ==
            Some(super::object_predicate::ControllerSeatBinding::TargetPlayer))) {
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
        use crate::game::state::Zone;
        match (permanent_type, requirement) {
            (Some(CardType::Creature), TargetRequirement::Creature)
            | (Some(CardType::Planeswalker), TargetRequirement::Planeswalker)
            | (Some(CardType::Battle), TargetRequirement::Battle) => true,
            (permanent_type, TargetRequirement::Object { predicate })
                if predicate.zones == [Zone::Battlefield] =>
            {
                match permanent_type {
                    Some(card_type) => predicate.types_any == [card_type]
                        || predicate.types_all.contains(&card_type),
                    None => predicate.types_none.contains(&CardType::Land),
                }
            }
            _ => false,
        }
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct OptionalControlled {
    pub actor: RecipientRef,
    pub body: Vec<Operation>,
}

impl OptionalControlled {
    pub(crate) fn is_defender_draw_and_remove_source(&self) -> bool {
        self.actor == RecipientRef::ContextPlayer
            && matches!(self.body.as_slice(), [
                Operation::Draw { amount: 1 },
                Operation::RemoveFromCombat {
                    subject: super::instruction::RemoveFromCombatSubject::AttackingSource,
                    untap_before: true, untap_after: false,
                },
            ])
    }

    pub(crate) fn is_optional_declared_attacker_token(&self) -> bool {
        self.actor == RecipientRef::ContextPlayer && matches!(self.body.as_slice(), [
            Operation::CreateDeclaredAttackerToken { attacking: false, .. },
        ])
    }

    pub(crate) fn is_counter_controller_draw(&self) -> bool {
        self.actor == (RecipientRef::TargetController { slot: 0 })
            && matches!(self.body.as_slice(), [Operation::DrawFor {
                amount: 1, recipient: RecipientRef::TargetController { slot: 0 },
            }])
    }

    pub(crate) fn is_optional_creature_reveal_draw(&self) -> bool {
        self.actor == RecipientRef::Controller
            && matches!(self.body.as_slice(), [Operation::Library {
                instruction: super::library::LibraryInstruction::RevealTopDrawIfCreature,
            }])
    }

    pub(crate) fn is_optional_current_turn_creature_return(&self) -> bool {
        use super::instruction::{CurrentTurnGraveyardReturn, PublicZoneSelection};
        self.actor == RecipientRef::Controller && matches!(self.body.as_slice(), [
            Operation::MovePublicZoneSet {
                selection: PublicZoneSelection::CurrentTurnGraveyard {
                    scope: CurrentTurnGraveyardReturn::OwnCreaturesToHand,
                },
            },
        ])
    }

    pub(crate) fn optional_single_clue_candidate(&self) -> Option<&str> {
        if self.actor != RecipientRef::Controller {
            return None;
        }
        let [Operation::InvestigateSequential {
            clue_token, count: super::instruction::InvestigateCount::Amount {
                expr: super::quantity::AmountExpr::Fixed(1),
            },
        }] = self.body.as_slice() else { return None; };
        Some(clue_token.as_str())
    }

    /// These V6 branches resolve under one controller approval. A later
    /// instruction outside the branch still runs when the player declines.
    pub(crate) fn has_controller_trigger_body(&self) -> bool {
        if self.optional_single_clue_candidate().is_some() {
            return true;
        }
        if self.actor == RecipientRef::Controller && matches!(self.body.as_slice(),
            [Operation::DamageFromBlockedAttacker { target: 0 }, Operation::SuppressOccurrenceCombatDamage]
            | [Operation::Draw { amount: 1 }, Operation::SuppressOccurrenceCombatDamage],
        ) {
            return true;
        }
        use super::instruction::SetLifeTotalValue;
        use super::private_selection::HandSelection;
        use super::{CounterKind, Keyword};
        use crate::game::layers::{Duration, Modifier};

        if self.actor != RecipientRef::Controller {
            return false;
        }
        match self.body.as_slice() {
            [Operation::Discover {
                amount: AmountExpr::SourceStat {
                    characteristic: super::quantity::EffectiveStat::Toughness,
                    read: super::quantity::ObjectRead::CurrentOrDeparture,
                },
                tapped_treasure_difference: None,
            }] => true,
            [Operation::FlipSourcePermanent | Operation::AttachTargetEquipment { to_source: false }] => true,
            [Operation::ApplyDelayedReferredObject {
                action: super::instruction::DelayedFixedObjectAction::ReturnWhileSourcePresent,
            }] => true,
            [Operation::SelectFromHand {
                instruction: HandSelection::Discard { count: 1 },
            }] => true,
            [Operation::SetLifeTotal {
                recipient: RecipientRef::Controller,
                value: SetLifeTotalValue::ControlledCreatureTotalToughness
                    | SetLifeTotalValue::SourceChargeCounters,
            }] => true,
            [Operation::GrantDeclarationRestriction {
                target: 0,
                restriction: crate::game::combat::declaration_rules::DeclarationRestriction::SourceBlockPair {
                    required: true,
                },
            }] => true,
            [
                Operation::LifeBatch {
                    batch: LifeBatch {
                        losers: RecipientRef::AnnouncedTarget { slot: 0 },
                        amount: AmountExpr::Fixed(3),
                        gain: CompanionGain::None,
                    },
                },
                Operation::AddSourceCounters {
                    kind: CounterKind::PlusOnePlusOne,
                    count: 3,
                },
            ] => true,
            [Operation::AddEventObjectCounters {
                binding: super::instruction::EventCounterBinding::EntryObject, count: 2,
                kind: CounterKind::PlusOnePlusOne,
            }] | [Operation::AddEventObjectCounters {
                binding: super::instruction::EventCounterBinding::CounterObject, count: 1,
                kind: CounterKind::PlusOnePlusOne,
            }] => true,
            [Operation::PlaceCountersOnSet { predicate, kind: CounterKind::PlusOnePlusOne, count: 1 }] =>
                predicate.zones == [crate::game::state::Zone::Battlefield]
                    && predicate.types_all == [super::CardType::Creature]
                    && predicate.controller == super::ControllerRelation::ContextController
                    && predicate.subtypes_all.len() == 1 && !predicate.exclude_source
                    && predicate.validate().is_ok(),
            [
                Operation::GainControl {
                    target: 0,
                    duration: Duration::UntilEndOfTurn,
                    source_bound: false,
                },
                Operation::UntapTarget { target: 0 },
                Operation::ModifyTarget { target: 0, condition: None, modifier },
            ] => modifier == &Modifier {
                keywords: vec![Keyword::Haste],
                ..Modifier::default()
            },
            _ => false,
        }
    }

    pub(crate) fn is_optional_entry_creature_bounce(&self) -> bool {
        self.actor == RecipientRef::Controller
            && matches!(self.body.as_slice(), [Operation::ReturnToHandTargets { targets }]
                if targets == &[0, 1])
    }

    pub(crate) fn is_optional_controller_rad(&self) -> bool {
        self.actor == RecipientRef::Controller && matches!(self.body.as_slice(), [
            Operation::PlacePlayerCounters { recipient: RecipientRef::Controller, counter, amount: 2 }
        ] if *counter == crate::game::state::PlayerCounterName::rad())
    }

    pub(crate) fn has_optional_occurrence_result(&self) -> bool {
        use super::entry::BasicLandType;
        use super::instruction::DestroyAllFollowup;
        use super::object_predicate::CombatStateFilter;
        use super::quantity::{EffectiveStat, ObjectRead};
        use crate::game::layers::Duration;
        use crate::game::state::Zone;

        self.actor == RecipientRef::Controller && match self.body.as_slice() {
            [Operation::DestroyForControllerTokens {
                destroyed_only: true, graveyard_only: true, ..
            }] => true,
            [Operation::DestroyAllWithFollowup { batch, scope,
                followup: DestroyAllFollowup::GainLifeEqualToDestroyedCreatureToughness,
            }] => batch.recipients == (RecipientRef::AnnouncedTarget { slot: 0 })
                && batch.regeneration == RegenerationPolicy::Allowed
                && *scope == (ObjectPredicate {
                    zones: vec![Zone::Battlefield], types_any: vec![super::CardType::Creature],
                    ..Default::default()
                }),
            [Operation::SetTargetBasicLandType {
                target: 0, basic: BasicLandType::Plains, duration: Duration::UntilSourceBattlefieldExit,
            }] => true,
            [Operation::ModifySelectionDynamic {
                predicate,
                amount: AmountExpr::SourceStat { characteristic: EffectiveStat::Power, read: ObjectRead::CurrentOrDeparture },
                keywords,
            }] => keywords.is_empty() && *predicate == (ObjectPredicate {
                zones: vec![Zone::Battlefield], types_all: vec![super::CardType::Creature],
                combat_state: Some(CombatStateFilter::Attacking), exclude_source: true,
                ..Default::default()
            }),
            _ => false,
        }
    }

    pub fn has_closed_body(&self) -> bool {
        if self.is_optional_controller_rad() {
            return true;
        }
        use super::instruction::{
            CopySpecOrigin, LinkedExileSubject, LinkedReturnDestination, StackCopySource,
        };
        use super::library::{LibraryInstruction, MillPlayer};
        use super::private_selection::{ApnapAction, HandSelection};
        use super::quantity::{BoundAmountRef, ObjectRead, PaidObjectCharacteristic};
        use super::CounterKind;
        use crate::game::state::ExileLinkLifetime;

        let valid_linked_exile_setup =
            |lifetime: &ExileLinkLifetime, subject: &LinkedExileSubject| match subject {
                LinkedExileSubject::SourceObject => {
                    *lifetime != ExileLinkLifetime::ReturnOnSourceDeparture
                }
                LinkedExileSubject::BattlefieldSet { .. }
                | LinkedExileSubject::ZoneEntrant
                | LinkedExileSubject::CombatDamageSource
                | LinkedExileSubject::AnnouncedOpponentNonlands
                | LinkedExileSubject::AnnouncedNonSagaNonlands
                | LinkedExileSubject::DelayedBlinkSet { .. }
                | LinkedExileSubject::GraveyardCreatures
                | LinkedExileSubject::SameNameNonlands { .. } => false,
                LinkedExileSubject::Targets { slots } => {
                    !slots.is_empty()
                        && slots
                            .iter()
                            .enumerate()
                            .all(|(index, slot)| !slots[..index].contains(slot))
                }
            };

        self.has_legacy_closed_body()
            || self.is_counter_controller_draw()
            || self.is_defender_draw_and_remove_source()
            || self.has_controller_trigger_body()
            || self.is_optional_current_turn_creature_return()
            || self.is_optional_creature_reveal_draw()
            || self.is_optional_entry_creature_bounce()
            || self.has_optional_occurrence_result()
            || (self.actor == RecipientRef::Controller && matches!(self.body.as_slice(),
                [Operation::ReturnGraveyardAuraAttached { minimum_mana_value: 1.. }]))
            || (self.actor == RecipientRef::Controller && matches!(self.body.as_slice(),
                [Operation::ExileGraveyardGroupWithLife {
                    outcome: super::instruction::GraveyardExileLife::GainTwoIfCreatureOtherwiseBoostSource,
                }]))
            || (self.actor == RecipientRef::Controller && matches!(self.body.as_slice(),
                [Operation::RemoveChosenCounters { target: 0, up_to_three: false }]))
            || matches!(
                (&self.actor, self.body.as_slice()),
                (
                    RecipientRef::TargetController { slot: 0 },
                    [Operation::Library {
                        instruction: LibraryInstruction::SearchTargetControllerBasic { slot: 0, .. }
                            | LibraryInstruction::SearchTargetControllerLandWithBasicType { slot: 0 }
                    }]
                )
            )
            || matches!(
                (&self.actor, self.body.as_slice()),
                (
                    RecipientRef::ContextPlayer,
                    [Operation::DrawFor {
                        amount,
                        recipient: RecipientRef::ContextPlayer,
                    }]
                ) if *amount > 0
            )
            || self.is_optional_declared_attacker_token()
            || (self.actor == RecipientRef::OccurrenceController
                && matches!(self.body.as_slice(), [Operation::DrawFor {
                    amount: 1, recipient: RecipientRef::OccurrenceController,
                }]))
            || self.actor == RecipientRef::Controller
                && matches!(
                    self.body.as_slice(),
                    [Operation::AddSourceCountersAmount {
                        kind: CounterKind::PlusOnePlusOne,
                        amount: AmountExpr::Captured(BoundAmountRef::EventObjectCharacteristic {
                            characteristic: PaidObjectCharacteristic::Power,
                            read: ObjectRead::CurrentOrDeparture,
                        }),
                    }] | [Operation::AddSourceCountersAmount {
                        kind: CounterKind::Charge | CounterKind::PlusOnePlusOne,
                        amount: AmountExpr::Captured(BoundAmountRef::CommittedEventAmount),
                    }]
                )
            || self.actor == RecipientRef::Controller
                && matches!(
                    self.body.as_slice(),
                    [Operation::AddSourceCounters { count, .. }]
                        | [Operation::AddCounters {
                            target: 0,
                            count,
                            ..
                        }] if *count > 0
                )
            || self.actor == RecipientRef::Controller
                && matches!(
                    self.body.as_slice(),
                    [Operation::Library {
                        instruction: LibraryInstruction::SearchBasicLand { .. }
                            | LibraryInstruction::Selection { .. }
                            | LibraryInstruction::RevealUntil { .. }
                            | LibraryInstruction::Shuffle
                    }]
                )
            || self.actor == RecipientRef::Controller
                && matches!(
                    self.body.as_slice(),
                    [Operation::Library {
                        instruction: LibraryInstruction::Scry { count }
                            | LibraryInstruction::Mill {
                                count,
                                player: MillPlayer::Controller | MillPlayer::Target { slot: 0 },
                            }
                    }] if *count > 0
                )
            || self.actor == RecipientRef::Controller
                && matches!(
                    self.body.as_slice(),
                    [Operation::Library {
                        instruction: LibraryInstruction::MillAmount {
                            player: MillPlayer::Controller | MillPlayer::Target { slot: 0 },
                            ..
                        }
                    }]
                )
            || self.actor == RecipientRef::Controller
                && matches!(
                    self.body.as_slice(),
                    [Operation::ReturnToHand { target: 0 }]
                        | [Operation::ReturnSourceToHand]
                        | [Operation::MoveSourceToOwnerZone {
                            destination: crate::game::state::Zone::Hand,
                            position: None,
                        }]
                        | [Operation::ReanimateSourceUntapped]
                        | [Operation::AttachSourceToEntry]
                        | [Operation::AttachEntryToTarget { target: 0 }]
                        | [Operation::SwitchPowerToughness {
                            target: None,
                            predicate: None,
                        }]
                        | [Operation::MultiplyStats {
                            target:
                                crate::game::artifacts::instruction::MultiplyStatsTarget::Source
                                | crate::game::artifacts::instruction::MultiplyStatsTarget::Target {
                                    slot: 0,
                                }
                                | crate::game::artifacts::instruction::MultiplyStatsTarget::EventPermanent
                                | crate::game::artifacts::instruction::MultiplyStatsTarget::SourceAttachment {
                                    ..
                                }
                                | crate::game::artifacts::instruction::MultiplyStatsTarget::Predicate {
                                    ..
                                },
                            ..
                        }]
                        | [Operation::RequireBlockingThisCombat { blocker: 0, .. }]
                        | [Operation::RemoveFromCombat {
                            subject:
                                crate::game::artifacts::instruction::RemoveFromCombatSubject::EventBlockedAttacker
                                | crate::game::artifacts::instruction::RemoveFromCombatSubject::Target {
                                    slot: 0
                                },
                            ..
                        }]
                        | [Operation::Exile { target: 0 }]
                        | [Operation::Reanimate { .. }]
                        | [Operation::ReanimateWithFollowup { .. }]
                        | [Operation::MoveEventCardToOwnerZone { .. }]
                        | [Operation::ExileDiscardedCardForPlay { .. }]
                        | [Operation::ExileTopAndChooseForPlay { .. }]
                        | [Operation::GrantCastPermission { .. }]
                        | [Operation::Transform { .. }]
                        | [Operation::UntapSource]
                        | [Operation::UntapTarget { target: 0 }]
                        | [Operation::TapTarget { target: 0 }]
                        | [Operation::Goad { target: 0, .. }]
                        | [Operation::ModifyTarget { target: 0, .. }]
                        | [Operation::ModifyTargetDynamic { target: 0, .. }]
                        | [Operation::ModifySourceCharacteristics { .. }]
                        | [Operation::ModifySelectionCharacteristics { .. }]
                        | [Operation::ModifyTargetCharacteristics { target: 0, .. }]
                        | [Operation::ModifySourceAttachment { .. }]
                        | [Operation::InspectHandAndAct { .. }]
                        | [Operation::InspectTargetLibrary { target: 0, .. }]
                        | [Operation::MoveToOwnerLibrary { target: 0, .. }]
                        | [Operation::GainControl { target: 0, .. }]
                        | [Operation::DamageAmount { target: 0, .. }]
                        | [Operation::FightWithEnchantedCreature { target: Some(0) }]
                        | [Operation::CreaturePowerDamageBy {
                            source: crate::game::artifacts::instruction::PowerDamageParticipantRef::Source,
                            recipient: crate::game::artifacts::instruction::PowerDamageParticipantRef::Target { slot: 0 },
                            ..
                        }]
                        | [Operation::DrawAmount { .. }]
                        | [Operation::CounterStackTarget { target: 0, .. }]
                        | [Operation::CounterUnlessPaid { target: 0, .. }]
                        | [Operation::CounterUnlessPaidAmount { target: 0, .. }]
                        | [Operation::CopyStackItem {
                            source: StackCopySource::EventSpellCopySource
                                | StackCopySource::Target { slot: 0 },
                            ..
                        }]
                )
            || self.actor == RecipientRef::Controller
                && match self.body.as_slice() {
                    [Operation::Damage { amount, target: 0 }] => *amount > 0,
                    [Operation::DamageFromOccurrence { amount: super::quantity::AmountExpr::Fixed(1..), target: 0 }] => true,
                    [Operation::DamageTo { recipient: RecipientRef::ContextPlayer, amount }] => *amount > 0,
                    [Operation::DamageBatch { batch }] => batch.has_closed_groups(),
                    [Operation::GainLifeAmount {
                        amount,
                        recipient: RecipientRef::Controller,
                    }] => !matches!(
                        amount,
                        AmountExpr::Captured(BoundAmountRef::PriorZoneTargetStat { .. })
                    ),
                    [Operation::PlaceCountersOnSetAmount { predicate, kind: super::CounterKind::PlusOnePlusOne,
                        amount: AmountExpr::Captured(BoundAmountRef::CommittedEventAmount) }] =>
                        *predicate == (super::ObjectPredicate {
                            zones: vec![crate::game::state::Zone::Battlefield],
                            controller: super::ControllerRelation::ContextController,
                            types_all: vec![super::CardType::Creature],
                            ..Default::default()
                        }),
                    [Operation::ModifySelection { modifier, .. }] => modifier.is_valid(),
                    [Operation::ReanimateTargets { targets, .. }] => {
                        !targets.is_empty()
                            && targets
                                .iter()
                                .enumerate()
                                .all(|(index, slot)| !targets[..index].contains(slot))
                    }
                    [Operation::LinkedExileSetup { lifetime, subject }] => {
                        valid_linked_exile_setup(lifetime, subject)
                    }
                    [
                        Operation::LinkedExileSetup {
                            lifetime: ExileLinkLifetime::LinkedSourceEffect,
                            subject: LinkedExileSubject::CombatDamageSource,
                        },
                        Operation::ReturnLinkedExiled {
                            lifetime: ExileLinkLifetime::LinkedSourceEffect,
                            destination: LinkedReturnDestination::BattlefieldOwner,
                            tapped: false, delayed_next_end_step: false,
                            entry_counters, transformed: false,
                        },
                    ] => entry_counters.is_empty(),
                    [
                        Operation::LinkedExileSetup { lifetime, subject },
                        Operation::ReturnLinkedExiled {
                            lifetime: return_lifetime,
                            destination,
                            tapped,
                            transformed,
                            ..
                        },
                    ] => {
                        valid_linked_exile_setup(lifetime, subject)
                            && lifetime == return_lifetime
                            && !(*tapped && *destination == LinkedReturnDestination::Hand)
                            && !(*transformed && *destination == LinkedReturnDestination::Hand)
                    }
                    [Operation::OfferOptionalPayment {
                        payer: RecipientRef::Controller,
                        then_body,
                        else_body,
                        ..
                    }]
                    | [Operation::OfferOptionalManaPayment {
                        payer: RecipientRef::Controller,
                        then_body,
                        else_body,
                        ..
                    }] => !(then_body.is_empty() && else_body.is_empty()),
                    [Operation::DiscardHands {
                        players: RecipientRef::AnnouncedTarget { slot: 0 },
                        random_count,
                    }] => random_count.is_none_or(|count| count > 0),
                    [Operation::DiscardHandsThenDraw {
                        players: RecipientRef::Controller,
                        draw_offset,
                    }] => (0..=1).contains(draw_offset),
                    [Operation::ExchangePermanentControl {
                        left: super::instruction::ExchangePermanentRef::Target { slot: left },
                        right: super::instruction::ExchangePermanentRef::Target { slot: right },
                    }] => left != right,
                    [Operation::ExchangeLifeTotals {
                        first: RecipientRef::AnnouncedTarget { slot: first },
                        second: RecipientRef::AnnouncedTarget { slot: second },
                    }] => first != second,
                    [Operation::ExileDeathForReflexive { .. }]
                    | [Operation::ExileDeathArrivalsThenReturnTargetToHand { target: 0 }] => true,
                    [Operation::DrawFor {
                        amount,
                        recipient: RecipientRef::AnnouncedTarget { slot: 0 },
                    }] => *amount > 0,
                    [Operation::LifeBatch { batch }] => batch.has_closed_recipients(),
                    [Operation::CreateToken {
                        count, recipient, ..
                    }] => {
                        *count > 0
                            && recipient
                                .as_ref()
                                .is_none_or(|value| *value == RecipientRef::Controller)
                    }
                    [Operation::CreateTokenAmount {
                        amount, recipient, ..
                    }] => {
                        !matches!(amount, AmountExpr::Fixed(value) if *value <= 0)
                            && recipient
                                .as_ref()
                                .is_none_or(|value| *value == RecipientRef::Controller)
                    }
                    [Operation::CreateTokenCopy {
                        target: 0,
                        origin: CopySpecOrigin::Source,
                        amount,
                        recipient,
                        copy_exception,
                        ..
                    }] => {
                        !matches!(amount, AmountExpr::Fixed(value) if *value <= 0)
                            && recipient
                                .as_ref()
                                .is_none_or(|value| *value == RecipientRef::Controller)
                            && copy_exception
                                .as_ref()
                                .is_none_or(|exception| exception.validate().is_ok())
                    }
                    [Operation::Sequence { body }] => {
                        !body.is_empty()
                            && body.iter().enumerate().all(|(index, child)| {
                                let Some(slot) = (match child {
                                    Operation::TapTarget { target }
                                    | Operation::UntapTarget { target } => Some(*target),
                                    _ => None,
                                }) else {
                                    return false;
                                };
                                usize::from(slot) < body.len()
                                    && !body[..index].iter().any(|prev| {
                                        matches!(
                                            prev,
                                            Operation::TapTarget { target }
                                                | Operation::UntapTarget { target }
                                                if *target == slot
                                        )
                                    })
                            })
                    }
                    [Operation::AddMana { recipient, .. }] => recipient
                        .as_ref()
                        .is_none_or(|value| *value == RecipientRef::Controller),
                    [Operation::ChooseCardsApnap { selection }] => {
                        selection.count > 0
                            && selection.players == RecipientRef::AnnouncedTarget { slot: 0 }
                    }
                    [
                        Operation::Draw { amount },
                        Operation::SelectFromHand {
                            instruction: HandSelection::Discard { count },
                        },
                    ] => *amount > 0 && *count > 0,
                    [
                        Operation::DrawAmount { .. },
                        Operation::SelectFromHand {
                            instruction: HandSelection::Discard { count },
                        },
                    ] => *count > 0,
                    [
                        Operation::Draw { amount },
                        Operation::ChooseCardsApnap { selection },
                    ] => {
                        *amount > 0
                            && selection.count > 0
                            && selection.players == RecipientRef::Controller
                            && selection.action == ApnapAction::Discard
                    }
                    _ => false,
                }
    }

    pub(crate) fn has_legacy_closed_body(&self) -> bool {
        self.actor == RecipientRef::Controller
            && match self.body.as_slice() {
                [Operation::Draw { amount } | Operation::GainLife { amount }] => *amount > 0,
                [Operation::DestroyCreatureIf {
                    target: 0, condition: super::instruction::CreatureDestructionCondition::Tapped,
                }] => true,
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
    fn optional_trigger_bodies_require_exact_actor_order_and_operands() {
        use crate::game::artifacts::instruction::SetLifeTotalValue;
        use crate::game::artifacts::private_selection::HandSelection;
        use crate::game::artifacts::{CounterKind, Keyword};
        use crate::game::layers::{Duration, Modifier};
        let body = |body| OptionalControlled { actor: RecipientRef::Controller, body };
        let discard = Operation::SelectFromHand {
            instruction: HandSelection::Discard { count: 1 },
        };
        let set = Operation::SetLifeTotal {
            recipient: RecipientRef::Controller,
            value: SetLifeTotalValue::ControlledCreatureTotalToughness,
        };
        let lose = Operation::LifeBatch { batch: LifeBatch {
            losers: RecipientRef::AnnouncedTarget { slot: 0 },
            amount: AmountExpr::Fixed(3),
            gain: CompanionGain::None,
        }};
        let counters = Operation::AddSourceCounters { kind: CounterKind::PlusOnePlusOne, count: 3 };
        let gain = Operation::GainControl {
            target: 0, duration: Duration::UntilEndOfTurn, source_bound: false,
        };
        let untap = Operation::UntapTarget { target: 0 };
        let haste = Operation::ModifyTarget {
            target: 0, condition: None,
            modifier: Modifier { keywords: vec![Keyword::Haste], ..Modifier::default() },
        };
        for mut optional in [
            body(vec![discard.clone()]),
            body(vec![set]),
            body(vec![lose.clone(), counters.clone()]),
            body(vec![gain.clone(), untap.clone(), haste.clone()]),
        ] {
            assert!(optional.has_closed_body());
            assert!(Operation::OptionalControlled { optional: optional.clone() }.requires_v6());
            optional.actor = RecipientRef::ContextPlayer;
            assert!(!optional.has_closed_body());
            optional.actor = RecipientRef::Controller;
            optional.body.push(discard.clone());
            assert!(!optional.has_closed_body());
        }
        for invalid in [
            vec![Operation::SelectFromHand { instruction: HandSelection::Discard { count: 2 } }],
            vec![Operation::SetLifeTotal {
                recipient: RecipientRef::Controller,
                value: SetLifeTotalValue::ControlledCreatureMaxToughness,
            }],
            vec![counters, lose.clone()],
            vec![lose, Operation::AddSourceCounters { kind: CounterKind::PlusOnePlusOne, count: 2 }],
            vec![gain.clone(), haste.clone(), untap],
            vec![gain, Operation::UntapTarget { target: 1 }, haste],
        ] {
            assert!(!body(invalid).has_closed_body());
        }
    }

    #[test]
    fn optional_context_player_draw_is_closed_and_positive() {
        let valid = OptionalControlled {
            actor: RecipientRef::ContextPlayer,
            body: vec![Operation::DrawFor {
                amount: 1,
                recipient: RecipientRef::ContextPlayer,
            }],
        };
        assert!(valid.has_closed_body());

        let zero = OptionalControlled {
            actor: RecipientRef::ContextPlayer,
            body: vec![Operation::DrawFor {
                amount: 0,
                recipient: RecipientRef::ContextPlayer,
            }],
        };
        assert!(!zero.has_closed_body());

        let mismatched = OptionalControlled {
            actor: RecipientRef::ContextPlayer,
            body: vec![Operation::DrawFor {
                amount: 1,
                recipient: RecipientRef::Controller,
            }],
        };
        assert!(!mismatched.has_closed_body());
    }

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
        assert_eq!(RecipientRef::HandOfTarget { slot: 1 }.announced_slot(), Some(1));
        assert!(RecipientRef::SharedTargetSet { group: 3 }.is_shared_target_set());
        assert_eq!(RecipientRef::SharedTargetSet { group: 3 }.group_id(), Some(3));
        assert!(LifeBatch {
            amount: AmountExpr::Fixed(2),
            losers: RecipientRef::OccurrenceController,
            gain: CompanionGain::None,
        }
        .has_closed_recipients());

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

        let controller_reanimate_targets = OptionalControlled {
            actor: RecipientRef::Controller,
            body: vec![Operation::ReanimateTargets {
                targets: vec![0],
                tapped: false,
                entry_counter: None,
            }],
        };
        assert!(controller_reanimate_targets.has_closed_body());

        let empty_reanimate_targets = OptionalControlled {
            actor: RecipientRef::Controller,
            body: vec![Operation::ReanimateTargets {
                targets: vec![],
                tapped: false,
                entry_counter: None,
            }],
        };
        assert!(!empty_reanimate_targets.has_closed_body());

        let duplicate_reanimate_targets = OptionalControlled {
            actor: RecipientRef::Controller,
            body: vec![Operation::ReanimateTargets {
                targets: vec![0, 0],
                tapped: false,
                entry_counter: None,
            }],
        };
        assert!(!duplicate_reanimate_targets.has_closed_body());

        let opponent_reanimate_targets = OptionalControlled {
            actor: RecipientRef::Opponents,
            body: vec![Operation::ReanimateTargets {
                targets: vec![0],
                tapped: false,
                entry_counter: None,
            }],
        };
        assert!(!opponent_reanimate_targets.has_closed_body());
    }

    #[test]
    fn optional_dynamic_source_counter_body_is_typed_and_controller_only() {
        use crate::game::artifacts::{CounterKind, quantity::BoundAmountRef};
        for kind in [CounterKind::Charge, CounterKind::PlusOnePlusOne] {
            let mut optional = OptionalControlled {
                actor: RecipientRef::Controller,
                body: vec![Operation::AddSourceCountersAmount {
                    kind,
                    amount: AmountExpr::Captured(BoundAmountRef::CommittedEventAmount),
                }],
            };
            assert!(optional.has_closed_body());
            optional.actor = RecipientRef::ContextPlayer;
            assert!(!optional.has_closed_body());
            optional.actor = RecipientRef::Controller;
            optional.body[0] = Operation::AddSourceCountersAmount {
                kind,
                amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
            };
            assert!(!optional.has_closed_body());
        }
        let quest = OptionalControlled {
            actor: RecipientRef::Controller,
            body: vec![Operation::AddSourceCountersAmount {
                kind: CounterKind::Quest,
                amount: AmountExpr::Captured(BoundAmountRef::CommittedEventAmount),
            }],
        };
        assert!(!quest.has_closed_body());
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

    #[test]
    fn optional_controlled_has_closed_body_allows_safe_existing_operations() {
        use crate::game::artifacts::CounterKind;
        use crate::game::artifacts::instruction::ManaRetention;
        use crate::game::artifacts::library::{LibraryInstruction, MillPlayer};
        use crate::game::artifacts::private_selection::{ApnapAction, ApnapSelection, ApnapZone};
        use crate::game::artifacts::ManaColor;
        use crate::game::layers::{Duration, Modifier};
        use crate::game::state::LibraryPosition;

        let hand_predicate = ObjectPredicate {
            zones: vec![Zone::Hand],
            ..ObjectPredicate::default()
        };
        let controller_discard = ApnapSelection {
            players: RecipientRef::Controller,
            zone: ApnapZone::Hand,
            predicate: hand_predicate.clone(),
            count: 1,
            count_expr: None,
            alternative_discard: None,
            minimum: None,
            hidden: true,
            action: ApnapAction::Discard,
        };
        let target_discard = ApnapSelection {
            players: RecipientRef::AnnouncedTarget { slot: 0 },
            zone: ApnapZone::Hand,
            predicate: hand_predicate,
            count: 1,
            count_expr: None,
            alternative_discard: None,
            minimum: None,
            hidden: true,
            action: ApnapAction::Discard,
        };

        let accepted = [
            vec![Operation::CreateToken {
                token: String::from("token:rat"),
                count: 1,
                recipient: Some(RecipientRef::Controller),
                tapped: false,
                attacking: false,
                cleanup: None,
            }],
            vec![Operation::CreateToken {
                token: String::from("token:rat"),
                count: 1,
                recipient: None,
                tapped: false,
                attacking: false,
                cleanup: None,
            }],
            vec![Operation::UntapSource],
            vec![Operation::UntapTarget { target: 0 }],
            vec![Operation::TapTarget { target: 0 }],
            vec![Operation::ReturnSourceToHand],
            vec![Operation::ModifyTarget {
                target: 0,
                modifier: Modifier {
                    granted_abilities: Vec::new(),
                    power: 2,
                    toughness: 0,
                    keywords: Vec::new(),
                    remove_keywords: Vec::new(),
                    protection: Vec::new(),
                },
                condition: None,
            }],
            vec![Operation::MoveToOwnerLibrary {
                target: 0,
                position: LibraryPosition::Top,
            }],
            vec![Operation::AddCounters {
                target: 0,
                kind: CounterKind::PlusOnePlusOne,
                count: 1,
            }],
            vec![Operation::Library {
                instruction: LibraryInstruction::Mill {
                    count: 2,
                    player: MillPlayer::Controller,
                },
            }],
            vec![Operation::Library {
                instruction: LibraryInstruction::Scry { count: 2 },
            }],
            vec![Operation::Damage {
                amount: 4,
                target: 0,
            }],
            vec![Operation::DamageAmount {
                amount: AmountExpr::Fixed(3),
                target: 0,
            }],
            vec![Operation::LifeBatch {
                batch: LifeBatch {
                    amount: AmountExpr::Fixed(1),
                    losers: RecipientRef::AnnouncedTarget { slot: 0 },
                    gain: CompanionGain::None,
                },
            }],
            vec![Operation::DrawFor {
                amount: 1,
                recipient: RecipientRef::AnnouncedTarget { slot: 0 },
            }],
            vec![Operation::GainControl {
                target: 0,
                duration: Duration::UntilSourceControlChanges,
                source_bound: true,
            }],
            vec![Operation::AddMana {
                color: ManaColor::Red,
                amount: AmountExpr::Fixed(2),
                retain_until: ManaRetention::EndOfStep,
                spend_restriction: None,
                recipient: Some(RecipientRef::Controller),
            }],
            vec![Operation::ChooseCardsApnap {
                selection: target_discard,
            }],
            vec![
                Operation::Draw { amount: 1 },
                Operation::ChooseCardsApnap {
                    selection: controller_discard.clone(),
                },
            ],
        ];
        for body in accepted {
            let opt = OptionalControlled {
                actor: RecipientRef::Controller,
                body,
            };
            assert!(opt.has_closed_body(), "expected closed body: {:?}", opt.body);
        }

        let rejected = [
            vec![Operation::CreateToken {
                token: String::from("token:rat"),
                count: 0,
                recipient: Some(RecipientRef::Controller),
                tapped: false,
                attacking: false,
                cleanup: None,
            }],
            vec![Operation::CreateToken {
                token: String::from("token:rat"),
                count: 1,
                recipient: Some(RecipientRef::Opponents),
                tapped: false,
                attacking: false,
                cleanup: None,
            }],
            vec![Operation::AddCounters {
                target: 0,
                kind: CounterKind::PlusOnePlusOne,
                count: 0,
            }],
            vec![Operation::AddCounters {
                target: 1,
                kind: CounterKind::PlusOnePlusOne,
                count: 1,
            }],
            vec![Operation::Library {
                instruction: LibraryInstruction::Mill {
                    count: 1,
                    player: MillPlayer::Target { slot: 1 },
                },
            }],
            vec![Operation::Library {
                instruction: LibraryInstruction::Mill {
                    count: 0,
                    player: MillPlayer::Target { slot: 0 },
                },
            }],
            vec![Operation::Library {
                instruction: LibraryInstruction::Scry { count: 0 },
            }],
            vec![Operation::Damage {
                amount: 0,
                target: 0,
            }],
            vec![Operation::DrawFor {
                amount: 0,
                recipient: RecipientRef::AnnouncedTarget { slot: 0 },
            }],
            vec![Operation::LifeBatch {
                batch: LifeBatch {
                    amount: AmountExpr::Fixed(1),
                    losers: RecipientRef::Opponents,
                    gain: CompanionGain::CommittedLoss {
                        recipient: RecipientRef::Opponents,
                    },
                },
            }],
            vec![Operation::AddMana {
                color: ManaColor::Red,
                amount: AmountExpr::Fixed(1),
                retain_until: ManaRetention::EndOfStep,
                spend_restriction: None,
                recipient: Some(RecipientRef::Opponents),
            }],
            vec![Operation::ChooseCardsApnap {
                selection: controller_discard,
            }],
            vec![Operation::UntapTarget { target: 1 }],
            vec![Operation::TapTarget { target: 1 }],
        ];
        for body in rejected {
            let opt = OptionalControlled {
                actor: RecipientRef::Controller,
                body,
            };
            assert!(!opt.has_closed_body(), "expected rejected body: {:?}", opt.body);
        }

        let non_controller = OptionalControlled {
            actor: RecipientRef::Opponents,
            body: vec![Operation::UntapSource],
        };
        assert!(!non_controller.has_closed_body());
    }

    #[test]
    fn optional_controlled_has_closed_body_covers_wave8_shapes_and_gates() {
        use crate::game::artifacts::instruction::{
            LinkedExileSubject, LinkedReturnDestination, OptionalPaymentCost, StackCopySource,
            StackCopyTargetMode,
        };
        use crate::game::artifacts::library::{LibraryInstruction, MillPlayer};
        use crate::game::artifacts::private_selection::HandSelection;
        use crate::game::artifacts::quantity::{BoundAmountRef, EffectiveStat};
        use crate::game::artifacts::ManaCost;
        use crate::game::layers::Modifier;
        use crate::game::state::ExileLinkLifetime;

        let hand_predicate = ObjectPredicate {
            zones: vec![Zone::Hand],
            ..ObjectPredicate::default()
        };
        let battlefield_predicate = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            ..ObjectPredicate::default()
        };
        let discard_one = OptionalPaymentCost::Discard {
            predicate: hand_predicate,
            amount: 1,
        };
        let valid_modifier = Modifier {
            granted_abilities: Vec::new(),
            power: 1,
            toughness: 0,
            keywords: Vec::new(),
            remove_keywords: Vec::new(),
            protection: Vec::new(),
        };
        let invalid_modifier = Modifier {
            granted_abilities: Vec::new(),
            power: 0,
            toughness: 0,
            keywords: Vec::new(),
            remove_keywords: Vec::new(),
            protection: Vec::new(),
        };

        let accepted_v6 = [
            vec![
                Operation::DrawAmount {
                    amount: AmountExpr::Fixed(2),
                },
                Operation::SelectFromHand {
                    instruction: HandSelection::Discard { count: 1 },
                },
            ],
            vec![Operation::DrawAmount {
                amount: AmountExpr::Fixed(1),
            }],
            vec![Operation::OfferOptionalPayment {
                payer: RecipientRef::Controller,
                cost: discard_one.clone(),
                mandatory: false,
                then_body: vec![Operation::Draw { amount: 1 }],
                else_body: Vec::new(),
            }],
            vec![Operation::OfferOptionalManaPayment {
                payer: RecipientRef::Controller,
                price: ManaCost {
                    generic: 1,
                    colored: [0; 6],
                },
                then_body: vec![Operation::Draw { amount: 1 }],
                else_body: Vec::new(),
            }],
            vec![Operation::CopyStackItem {
                source: StackCopySource::EventSpellCopySource,
                target_mode: StackCopyTargetMode::Retarget,
            }],
            vec![Operation::CopyStackItem {
                source: StackCopySource::Target { slot: 0 },
                target_mode: StackCopyTargetMode::RetainTargetsOnly,
            }],
            vec![Operation::LinkedExileSetup {
                lifetime: ExileLinkLifetime::LinkedSourceEffect,
                subject: LinkedExileSubject::Targets { slots: vec![0] },
            }],
            vec![Operation::LinkedExileSetup {
                lifetime: ExileLinkLifetime::ReturnOnSourceDeparture,
                subject: LinkedExileSubject::Targets { slots: vec![0] },
            }],
            vec![
                Operation::LinkedExileSetup {
                    lifetime: ExileLinkLifetime::LinkedSourceEffect,
                    subject: LinkedExileSubject::SourceObject,
                },
                Operation::ReturnLinkedExiled {
                    lifetime: ExileLinkLifetime::LinkedSourceEffect,
                    destination: LinkedReturnDestination::BattlefieldOwner,
                    tapped: false,
                    delayed_next_end_step: false,
                    entry_counters: Vec::new(),
                    transformed: false,
                },
            ],
            vec![Operation::DiscardHands {
                players: RecipientRef::AnnouncedTarget { slot: 0 },
                random_count: Some(1),
            }],
        ];
        for body in accepted_v6 {
            let opt = OptionalControlled {
                actor: RecipientRef::Controller,
                body,
            };
            assert!(opt.has_closed_body(), "expected closed v6 body: {:?}", opt.body);
            assert!(!opt.has_legacy_closed_body(), "new body must not enter legacy v4");
            let op = Operation::OptionalControlled { optional: opt };
            assert!(op.requires_v5(), "new body must require v5+: {op:?}");
            assert!(op.requires_v6(), "v6 body must require v6: {op:?}");
        }

        let accepted_v5_plus = [
            vec![
                Operation::Draw { amount: 1 },
                Operation::SelectFromHand {
                    instruction: HandSelection::Discard { count: 1 },
                },
            ],
            vec![Operation::ModifySelection {
                predicate: battlefield_predicate.clone(),
                modifier: valid_modifier.clone(),
            }],
            vec![Operation::DamageBatch {
                batch: DamageBatch {
                    amount: AmountExpr::Fixed(1),
                    recipients: vec![RecipientRef::Battlefield {
                        predicate: battlefield_predicate.clone(),
                    }],
                },
            }],
            vec![Operation::Library {
                instruction: LibraryInstruction::Mill {
                    count: 1,
                    player: MillPlayer::Target { slot: 0 },
                },
            }],
            vec![Operation::GainLifeAmount {
                amount: AmountExpr::Fixed(3),
                recipient: RecipientRef::Controller,
            }],
        ];
        for body in accepted_v5_plus {
            let opt = OptionalControlled {
                actor: RecipientRef::Controller,
                body,
            };
            assert!(opt.has_closed_body(), "expected closed body: {:?}", opt.body);
            assert!(!opt.has_legacy_closed_body(), "new body must not enter legacy v4");
            let op = Operation::OptionalControlled { optional: opt };
            assert!(op.requires_v5(), "new body must require v5+: {op:?}");
        }

        let rejected = [
            vec![
                Operation::Draw { amount: 0 },
                Operation::SelectFromHand {
                    instruction: HandSelection::Discard { count: 1 },
                },
            ],
            vec![
                Operation::Draw { amount: 1 },
                Operation::SelectFromHand {
                    instruction: HandSelection::Discard { count: 0 },
                },
            ],
            vec![
                Operation::DrawAmount {
                    amount: AmountExpr::Fixed(1),
                },
                Operation::SelectFromHand {
                    instruction: HandSelection::Discard { count: 0 },
                },
            ],
            vec![Operation::OfferOptionalPayment {
                payer: RecipientRef::Opponents,
                cost: discard_one.clone(),
                mandatory: false,
                then_body: vec![Operation::Draw { amount: 1 }],
                else_body: Vec::new(),
            }],
            vec![Operation::OfferOptionalPayment {
                payer: RecipientRef::Controller,
                cost: discard_one,
                mandatory: false,
                then_body: Vec::new(),
                else_body: Vec::new(),
            }],
            vec![Operation::OfferOptionalManaPayment {
                payer: RecipientRef::Controller,
                price: ManaCost {
                    generic: 1,
                    colored: [0; 6],
                },
                then_body: Vec::new(),
                else_body: Vec::new(),
            }],
            vec![Operation::CopyStackItem {
                source: StackCopySource::ActivationCopySource,
                target_mode: StackCopyTargetMode::Retarget,
            }],
            vec![Operation::CopyStackItem {
                source: StackCopySource::DeclaredAttackCopySource,
                target_mode: StackCopyTargetMode::Retarget,
            }],
            vec![Operation::CopyStackItem {
                source: StackCopySource::Target { slot: 1 },
                target_mode: StackCopyTargetMode::Retarget,
            }],
            vec![Operation::LinkedExileSetup {
                lifetime: ExileLinkLifetime::ReturnOnSourceDeparture,
                subject: LinkedExileSubject::SourceObject,
            }],
            vec![Operation::LinkedExileSetup {
                lifetime: ExileLinkLifetime::LinkedSourceEffect,
                subject: LinkedExileSubject::Targets { slots: Vec::new() },
            }],
            vec![Operation::LinkedExileSetup {
                lifetime: ExileLinkLifetime::LinkedSourceEffect,
                subject: LinkedExileSubject::Targets { slots: vec![0, 0] },
            }],
            vec![
                Operation::LinkedExileSetup {
                    lifetime: ExileLinkLifetime::LinkedSourceEffect,
                    subject: LinkedExileSubject::Targets { slots: vec![0] },
                },
                Operation::ReturnLinkedExiled {
                    lifetime: ExileLinkLifetime::ReturnOnSourceDeparture,
                    destination: LinkedReturnDestination::BattlefieldOwner,
                    tapped: false,
                    delayed_next_end_step: false,
                    entry_counters: Vec::new(),
                    transformed: false,
                },
            ],
            vec![
                Operation::LinkedExileSetup {
                    lifetime: ExileLinkLifetime::LinkedSourceEffect,
                    subject: LinkedExileSubject::Targets { slots: vec![0] },
                },
                Operation::ReturnLinkedExiled {
                    lifetime: ExileLinkLifetime::LinkedSourceEffect,
                    destination: LinkedReturnDestination::Hand,
                    tapped: true,
                    delayed_next_end_step: false,
                    entry_counters: Vec::new(),
                    transformed: false,
                },
            ],
            vec![Operation::DiscardHands {
                players: RecipientRef::Controller,
                random_count: Some(1),
            }],
            vec![Operation::DiscardHands {
                players: RecipientRef::AnnouncedTarget { slot: 0 },
                random_count: Some(0),
            }],
            vec![Operation::ModifySelection {
                predicate: battlefield_predicate,
                modifier: invalid_modifier,
            }],
            vec![Operation::DamageBatch {
                batch: DamageBatch {
                    amount: AmountExpr::Fixed(1),
                    recipients: vec![RecipientRef::Controller],
                },
            }],
            vec![Operation::GainLifeAmount {
                amount: AmountExpr::Fixed(3),
                recipient: RecipientRef::Opponents,
            }],
            vec![Operation::GainLifeAmount {
                amount: AmountExpr::Captured(BoundAmountRef::PriorZoneTargetStat {
                    slot: 0,
                    characteristic: EffectiveStat::Power,
                }),
                recipient: RecipientRef::Controller,
            }],
        ];
        for body in rejected {
            let opt = OptionalControlled {
                actor: RecipientRef::Controller,
                body,
            };
            assert!(!opt.has_closed_body(), "expected rejected body: {:?}", opt.body);
        }

        let wrong_actor = OptionalControlled {
            actor: RecipientRef::Opponents,
            body: vec![
                Operation::Draw { amount: 1 },
                Operation::SelectFromHand {
                    instruction: HandSelection::Discard { count: 1 },
                },
            ],
        };
        assert!(!wrong_actor.has_closed_body());
    }

    #[test]
    fn optional_controlled_has_closed_body_covers_exile_source_copy_and_tap_sequence() {
        use crate::game::artifacts::instruction::{CopySpecOrigin, TokenCopyException};

        let make_copy = |target, origin, amount, recipient, copy_exception| {
            Operation::CreateTokenCopy {
                target,
                amount,
                recipient,
                tapped: false,
                attacking: false,
                cleanup: None,
                origin,
                copy_exception,
                temporary_keywords: Vec::new(),
                keyword_duration: None,
            }
        };

        let accepted = [
            vec![Operation::Exile { target: 0 }],
            vec![make_copy(
                0,
                CopySpecOrigin::Source,
                AmountExpr::Fixed(1),
                None,
                None,
            )],
            vec![make_copy(
                0,
                CopySpecOrigin::Source,
                AmountExpr::Fixed(2),
                Some(RecipientRef::Controller),
                Some(TokenCopyException {
                    name: Some("Phytohydra Copy".into()),
                    ..TokenCopyException::default()
                }),
            )],
            vec![Operation::Sequence {
                body: vec![Operation::TapTarget { target: 0 }],
            }],
            vec![Operation::Sequence {
                body: vec![
                    Operation::TapTarget { target: 0 },
                    Operation::TapTarget { target: 1 },
                ],
            }],
            vec![Operation::Sequence {
                body: vec![
                    Operation::UntapTarget { target: 0 },
                    Operation::UntapTarget { target: 1 },
                ],
            }],
            vec![Operation::Sequence {
                body: vec![
                    Operation::TapTarget { target: 0 },
                    Operation::UntapTarget { target: 1 },
                ],
            }],
        ];
        for body in accepted {
            let opt = OptionalControlled {
                actor: RecipientRef::Controller,
                body,
            };
            assert!(opt.has_closed_body(), "expected closed body: {:?}", opt.body);
            assert!(
                !opt.has_legacy_closed_body(),
                "new body must not enter legacy v4"
            );
            let op = Operation::OptionalControlled { optional: opt };
            assert!(op.requires_v5(), "new body must require v5+: {op:?}");
        }

        let source_copy_op = Operation::OptionalControlled {
            optional: OptionalControlled {
                actor: RecipientRef::Controller,
                body: vec![make_copy(
                    0,
                    CopySpecOrigin::Source,
                    AmountExpr::Fixed(1),
                    None,
                    None,
                )],
            },
        };
        assert!(source_copy_op.requires_v6());

        let rejected = [
            vec![Operation::Exile { target: 1 }],
            vec![
                Operation::Exile { target: 0 },
                Operation::Draw { amount: 1 },
            ],
            vec![make_copy(
                1,
                CopySpecOrigin::Source,
                AmountExpr::Fixed(1),
                None,
                None,
            )],
            vec![make_copy(
                0,
                CopySpecOrigin::Target,
                AmountExpr::Fixed(1),
                None,
                None,
            )],
            vec![make_copy(
                0,
                CopySpecOrigin::Source,
                AmountExpr::Fixed(0),
                None,
                None,
            )],
            vec![make_copy(
                0,
                CopySpecOrigin::Source,
                AmountExpr::Fixed(1),
                Some(RecipientRef::Opponents),
                None,
            )],
            vec![make_copy(
                0,
                CopySpecOrigin::Source,
                AmountExpr::Fixed(1),
                None,
                Some(TokenCopyException {
                    name: Some("   ".into()),
                    ..TokenCopyException::default()
                }),
            )],
            vec![Operation::Sequence { body: Vec::new() }],
            vec![Operation::Sequence {
                body: vec![Operation::TapTarget { target: 1 }],
            }],
            vec![Operation::Sequence {
                body: vec![
                    Operation::TapTarget { target: 0 },
                    Operation::TapTarget { target: 0 },
                ],
            }],
            vec![Operation::Sequence {
                body: vec![
                    Operation::TapTarget { target: 0 },
                    Operation::UntapTarget { target: 2 },
                ],
            }],
            vec![Operation::Sequence {
                body: vec![
                    Operation::TapTarget { target: 0 },
                    Operation::Draw { amount: 1 },
                ],
            }],
        ];
        for body in rejected {
            let opt = OptionalControlled {
                actor: RecipientRef::Controller,
                body,
            };
            assert!(
                !opt.has_closed_body(),
                "expected rejected body: {:?}",
                opt.body
            );
        }

        let wrong_actor = OptionalControlled {
            actor: RecipientRef::Opponents,
            body: vec![Operation::Exile { target: 0 }],
        };
        assert!(!wrong_actor.has_closed_body());
    }

    #[test]
    fn optional_controlled_has_closed_body_allows_reveal_until() {
        use crate::game::artifacts::library::{
            LibraryInstruction, RemainderOrder, RevealUntilSelectedDestination,
            RevealUntilSelection,
        };
        use crate::game::artifacts::private_selection::LibraryRestDestination;
        use crate::game::artifacts::{CardType, ObjectPredicate};
        use crate::game::state::Zone;

        let reveal = Operation::Library {
            instruction: LibraryInstruction::RevealUntil {
                predicate_groups: vec![vec![ObjectPredicate {
                    zones: vec![Zone::Library],
                    types_any: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                }]],
                selection: RevealUntilSelection::Matching,
                stop_count: 1,
                stop_count_expr: None,
                selected_destination: RevealUntilSelectedDestination::Hand,
                entry_tapped: false,
                remainder_destination: LibraryRestDestination::Bottom,
                remainder_order: RemainderOrder::Random,
            },
        };
        assert!(OptionalControlled {
            actor: RecipientRef::Controller,
            body: vec![reveal.clone()],
        }
        .has_closed_body());
        assert!(!OptionalControlled {
            actor: RecipientRef::Opponents,
            body: vec![reveal],
        }
        .has_closed_body());
    }
}
