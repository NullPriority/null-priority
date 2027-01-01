//! Closed recipient and result contracts for ordered effect instructions.
//!
//! Note: continuous-effect `RecipientBinding` lives in `artifacts::continuous`.
//! This module extends `RecipientRef` with multi-player, hand-inspection, and
//! shared-target-set bindings while reusing `action_targets` validation helpers.

use super::ObjectPredicate;
use super::instruction::Operation;
use super::quantity::AmountExpr;
use serde::{Deserialize, Serialize};

pub use np_program_targets::recipient::{
    RelativePowerScope, RecipientRef, DamageBatch, DamageBatchFollowup, CompanionGain,
    LifeBatch, RegenerationPolicy, DestructionBatch,
};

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

    pub fn is_optional_declared_attacker_token(&self) -> bool {
        self.actor == RecipientRef::ContextPlayer && matches!(self.body.as_slice(), [
            Operation::CreateDeclaredAttackerToken { attacking: false, .. },
        ])
    }

    pub fn is_counter_controller_draw(&self) -> bool {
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
        use crate::layer_spec::{Duration, Modifier};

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
                restriction: crate::combat_spec::declaration::DeclarationRestriction::SourceBlockPair {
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
                predicate.zones == [np_game_types::object::Zone::Battlefield]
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
        ] if *counter == np_game_types::counter::PlayerCounterName::rad())
    }

    pub(crate) fn has_optional_occurrence_result(&self) -> bool {
        use super::entry::BasicLandType;
        use super::instruction::DestroyAllFollowup;
        use super::object_predicate::CombatStateFilter;
        use super::quantity::{EffectiveStat, ObjectRead};
        use crate::layer_spec::Duration;
        use np_game_types::object::Zone;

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
        use np_game_types::object::ExileLinkLifetime;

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
                            destination: np_game_types::object::Zone::Hand,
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
                                crate::artifacts::instruction::MultiplyStatsTarget::Source
                                | crate::artifacts::instruction::MultiplyStatsTarget::Target {
                                    slot: 0,
                                }
                                | crate::artifacts::instruction::MultiplyStatsTarget::EventPermanent
                                | crate::artifacts::instruction::MultiplyStatsTarget::SourceAttachment {
                                    ..
                                }
                                | crate::artifacts::instruction::MultiplyStatsTarget::Predicate {
                                    ..
                                },
                            ..
                        }]
                        | [Operation::RequireBlockingThisCombat { blocker: 0, .. }]
                        | [Operation::RemoveFromCombat {
                            subject:
                                crate::artifacts::instruction::RemoveFromCombatSubject::EventBlockedAttacker
                                | crate::artifacts::instruction::RemoveFromCombatSubject::Target {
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
                            source: crate::artifacts::instruction::PowerDamageParticipantRef::Source,
                            recipient: crate::artifacts::instruction::PowerDamageParticipantRef::Target { slot: 0 },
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
                            zones: vec![np_game_types::object::Zone::Battlefield],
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
    use np_game_types::object::Zone;

    #[test]
    fn optional_trigger_bodies_require_exact_actor_order_and_operands() {
        use crate::artifacts::instruction::SetLifeTotalValue;
        use crate::artifacts::private_selection::HandSelection;
        use crate::artifacts::{CounterKind, Keyword};
        use crate::layer_spec::{Duration, Modifier};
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
        use crate::artifacts::{CounterKind, quantity::BoundAmountRef};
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
                kind: crate::artifacts::CounterKind::PlusOnePlusOne,
                count: 1,
            }],
        };
        assert!(positive.has_closed_body());

        let zero = OptionalControlled {
            actor: RecipientRef::Controller,
            body: vec![Operation::AddSourceCounters {
                kind: crate::artifacts::CounterKind::PlusOnePlusOne,
                count: 0,
            }],
        };
        assert!(!zero.has_closed_body());

        let non_controller = OptionalControlled {
            actor: RecipientRef::Opponents,
            body: vec![Operation::AddSourceCounters {
                kind: crate::artifacts::CounterKind::PlusOnePlusOne,
                count: 1,
            }],
        };
        assert!(!non_controller.has_closed_body());
    }

    #[test]
    fn optional_controlled_has_closed_body_allows_safe_existing_operations() {
        use crate::artifacts::CounterKind;
        use crate::artifacts::instruction::ManaRetention;
        use crate::artifacts::library::{LibraryInstruction, MillPlayer};
        use crate::artifacts::private_selection::{ApnapAction, ApnapSelection, ApnapZone};
        use crate::artifacts::ManaColor;
        use crate::layer_spec::{Duration, Modifier};
        use np_game_types::object::LibraryPosition;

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
        use crate::artifacts::instruction::{
            LinkedExileSubject, LinkedReturnDestination, OptionalPaymentCost, StackCopySource,
            StackCopyTargetMode,
        };
        use crate::artifacts::library::{LibraryInstruction, MillPlayer};
        use crate::artifacts::private_selection::HandSelection;
        use crate::artifacts::quantity::{BoundAmountRef, EffectiveStat};
        use crate::artifacts::ManaCost;
        use crate::layer_spec::Modifier;
        use np_game_types::object::ExileLinkLifetime;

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
        use crate::artifacts::instruction::{CopySpecOrigin, TokenCopyException};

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
        use crate::artifacts::library::{
            LibraryInstruction, RemainderOrder, RevealUntilSelectedDestination,
            RevealUntilSelection,
        };
        use crate::artifacts::private_selection::LibraryRestDestination;
        use crate::artifacts::{CardType, ObjectPredicate};
        use np_game_types::object::Zone;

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
