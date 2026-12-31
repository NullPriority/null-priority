//! Shape-checked event subscriptions over the single committed event stream.

use super::{EventError, EventId, LibraryActionKind, TapManaScope};
use crate::game::artifacts::quantity::{QueryDomain, QueryQuantity, QueryReduction};
use crate::game::artifacts::trigger::{LifeDirection, PlayerRelation};
use crate::game::artifacts::{AbilityId, CardType, Catalog, ObjectPredicate, TriggerEvent};
use crate::game::layers::{CharacteristicFacts, MatchContext, ReadStage, matches, read_quantity};
use crate::game::scheduler::Step;
use crate::game::state::{ObjectRef, SeatId, State, Zone};
use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum SourceRoster {
    Battlefield,
    Graveyard,
    Command,
}

impl SourceRoster {
    pub(super) fn zone(self) -> Zone {
        match self {
            Self::Battlefield => Zone::Battlefield,
            Self::Graveyard => Zone::Graveyard,
            Self::Command => Zone::Command,
        }
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum SubjectRelation {
    Any,
    Source,
    Other,
    OwnedCommander,
}

impl SubjectRelation {
    pub(super) fn matches(self, source: ObjectRef, subject: ObjectRef) -> bool {
        match self {
            Self::Any => true,
            Self::Source => source == subject,
            Self::Other => source != subject,
            Self::OwnedCommander => false,
        }
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ZoneTiming {
    Enter,
    Leave,
    Dies,
    PutIntoGraveyard,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ObservationWindow {
    BeforeDeparture,
    AfterCommit,
}

impl ZoneTiming {
    fn window(self) -> ObservationWindow {
        match self {
            Self::Enter => ObservationWindow::AfterCommit,
            Self::Leave | Self::Dies | Self::PutIntoGraveyard => {
                ObservationWindow::BeforeDeparture
            }
        }
    }
}

/// Event actor relations use the existing controller matcher. Owner-relative
/// upkeep is separate because control is not physical ownership.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", content = "relation", rename_all = "snake_case")]
pub enum StepPlayer {
    Controller(PlayerRelation),
    Owner,
}

impl StepPlayer {
    fn matches(self, observer: Observer, active: SeatId) -> bool {
        match self {
            Self::Controller(relation) => relation.matches(observer.controller, active),
            Self::Owner => observer.owner == active,
        }
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Cardinality {
    EachMember,
    OneOrMore,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum UsageLimit {
    OncePerTurnLiveIncarnation,
    OncePerTurnEventIncarnation,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum Timing {
    Zone {
        transition: ZoneTiming,
        subject: SubjectRelation,
        predicate: ObjectPredicate,
        token: Option<bool>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        mana_value_at_most: Option<u32>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        equipped: Option<bool>,
    },
    Step {
        step: Step,
        player: StepPlayer,
    },
    Draw {
        player: PlayerRelation,
        ordinal: Option<u32>,
    },
    Tap {
        subject: SubjectRelation,
        predicate: ObjectPredicate,
        becomes_tapped: bool,
        mana_scope: TapManaScope,
    },
    Library {
        action: LibraryTiming,
        player: PlayerRelation,
    },
    Attack {
        subject: AttackSubject,
    },
    Block {
        subject: BlockSubject,
    },
    BlockPair {
        #[serde(default, skip_serializing_if = "Option::is_none")]
        attacker: Option<ObjectPredicate>,
    },
    EquippedCombatDamageToPlayer,
    EquippedBlockedByCreature,
    ControlledCombatDamageToPlayer {
        #[serde(default, skip_serializing_if = "Option::is_none")]
        excluded_subtype: Option<String>,
    },
    SelfCombatDamage {
        recipient: SelfCombatDamageRecipient,
        #[serde(default)]
        opponents_only: bool,
    },
    SpellCast {
        subject: SubjectRelation,
        predicate: ObjectPredicate,
    },
    SpellCastOrCopy {
        subject: SubjectRelation,
        predicate: ObjectPredicate,
        #[serde(default)]
        copies_only: bool,
    },
    TurnedFaceUp {
        subject: SubjectRelation,
        predicate: ObjectPredicate,
        #[serde(default)]
        actor: PlayerRelation,
    },
    Sacrificed {
        subject: SubjectRelation,
        predicate: ObjectPredicate,
        #[serde(default)]
        previous_controller: PlayerRelation,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        token: Option<bool>,
        #[serde(default)]
        during_own_turn: bool,
    },
    LeaveGraveyard {
        owner: PlayerRelation,
        predicate: ObjectPredicate,
        #[serde(default)]
        active_player_only: bool,
    },
    SelfDamageDealt {
        recipient: DamageRecipientKind,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        combat: Option<bool>,
        #[serde(default)]
        opponents_only: bool,
    },
    DamageDealtToSelf {
        #[serde(default, skip_serializing_if = "Option::is_none")]
        combat: Option<bool>,
    },
    Discard {
        player: PlayerRelation,
    },
    Life {
        recipient: PlayerRelation,
        direction: LifeDirection,
    },
    CounterPlaced {
        subject: SubjectRelation,
        predicate: ObjectPredicate,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        counter: Option<String>,
    },
    CounterRemoved {
        subject: SubjectRelation,
        predicate: ObjectPredicate,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        counter: Option<String>,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        last_only: bool,
    },
    AttachmentChanged {
        subject: SubjectRelation,
        predicate: ObjectPredicate,
        target_kind: AttachmentTargetKind,
    },
    Echo,
    KickedEntry,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum AttackSubject {
    Source,
    OwnedCommander,
    EquippedCreature,
    AttachedCreature,
    Controlled,
    ControlledAlone,
    SelfWithMinAttackers { minimum: u32 },
    SourceAttackingMostLife,
    SourceWithStrongerCoAttacker,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum BlockSubject {
    Source,
    SourceBlocksOrBecomesBlocked,
    SourceBecomesBlocked,
    Any,
    Controlled,
    AttachedCreature,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum SelfCombatDamageRecipient {
    Player,
    PlayerOrPlaneswalker,
    PlayerOrPlaneswalkerOrBattle,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum DamageRecipientKind {
    Any,
    Player,
    Creature,
    Planeswalker,
    Battle,
    PlayerOrPlaneswalker,
    PlayerOrPlaneswalkerOrBattle,
}

impl DamageRecipientKind {
    pub(super) fn matches(
        self,
        target_is_player: bool,
        target_is_creature: bool,
        target_is_planeswalker: bool,
        target_is_battle: bool,
    ) -> bool {
        match self {
            Self::Any => true,
            Self::Player => target_is_player,
            Self::Creature => target_is_creature,
            Self::Planeswalker => target_is_planeswalker,
            Self::Battle => target_is_battle,
            Self::PlayerOrPlaneswalker => target_is_player || target_is_planeswalker,
            Self::PlayerOrPlaneswalkerOrBattle => {
                target_is_player || target_is_planeswalker || target_is_battle
            }
        }
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum AttachmentTargetKind {
    Any,
    Permanent,
    Player,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum LibraryTiming {
    ScryPlayer,
    Searcher,
    SearchedOwner,
}

impl LibraryTiming {
    pub(super) fn actor(
        self,
        actor: SeatId,
        owner: SeatId,
        action: LibraryActionKind,
    ) -> Option<SeatId> {
        match (self, action) {
            (Self::ScryPlayer, LibraryActionKind::Scry { .. }) => Some(owner),
            (Self::Searcher, LibraryActionKind::Search { searched: true, .. }) => Some(actor),
            (Self::SearchedOwner, LibraryActionKind::Search { searched: true, .. }) => Some(owner),
            _ => None,
        }
    }
}

/// Common subscription for the new entry/departure and actual-step forms.
/// The existing cast, attack and result variants should enter this same
/// envelope at integration instead of creating a second observer registry.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Subscription {
    pub source: SourceRoster,
    pub timing: Timing,
    pub cardinality: Cardinality,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub limit: Option<UsageLimit>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub intervening: Option<InterveningCondition>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", tag = "kind", deny_unknown_fields)]
pub enum InterveningCondition {
    OpponentHasMoreLands,
    SoulbondOwnEntry,
    SoulbondOtherEntry,
    EntrantNameAbsent,
    EvolveEntrantLarger,
    SourceCounterAtLeast {
        counter: String,
        minimum: u32,
    },
    SourceCounterAbsent {
        counter: String,
    },
    BattlefieldCountAtMost {
        quantity: QueryQuantity,
        maximum: i32,
    },
    BattlefieldCountAtLeast {
        quantity: QueryQuantity,
        minimum: i32,
    },
}

fn is_valid_subtype_name(value: &str) -> bool {
    !value.is_empty()
        && value.len() <= 64
        && value
            .bytes()
            .all(|byte| byte.is_ascii_lowercase() || byte == b'-')
}

fn is_valid_counter_name(value: &str) -> bool {
    !value.is_empty()
        && value.len() <= 64
        && value.trim() == value
        && value.to_lowercase() == value
        && value.bytes().all(|byte| {
            byte.is_ascii_lowercase()
                || byte.is_ascii_digit()
                || matches!(byte, b'+' | b'-' | b'/' | b' ')
        })
}

fn valid_live_limit(limit: Option<UsageLimit>) -> bool {
    limit.is_none_or(|value| value == UsageLimit::OncePerTurnLiveIncarnation)
}

fn source_counter_count(state: &State, source: Option<ObjectRef>, counter: &str) -> Option<u32> {
    let card = state.object(source?).ok()?;
    if card.zone != Zone::Battlefield || card.phased_out || card.face_down {
        return None;
    }
    Some(card.counters.get(counter).copied().unwrap_or(0))
}

impl InterveningCondition {
    pub(crate) fn soulbond_other_entry(&self) -> Option<bool> {
        match self {
            Self::SoulbondOwnEntry => Some(false),
            Self::SoulbondOtherEntry => Some(true),
            _ => None,
        }
    }

    pub(super) fn needs_entry_member(&self) -> bool {
        matches!(
            self,
            Self::SoulbondOwnEntry
                | Self::SoulbondOtherEntry
                | Self::EntrantNameAbsent
                | Self::EvolveEntrantLarger
        )
    }

    fn validate(&self) -> Result<(), EventError> {
        let (quantity, bound) = match self {
            Self::OpponentHasMoreLands
            | Self::SoulbondOwnEntry
            | Self::SoulbondOtherEntry
            | Self::EntrantNameAbsent
            | Self::EvolveEntrantLarger => return Ok(()),
            Self::SourceCounterAtLeast { counter, minimum } => {
                if !is_valid_counter_name(counter) || *minimum == 0 {
                    return Err(EventError::Unsupported(
                        "intervening counter condition needs a normalized name and positive bound",
                    ));
                }
                return Ok(());
            }
            Self::SourceCounterAbsent { counter } => {
                if !is_valid_counter_name(counter) {
                    return Err(EventError::Unsupported(
                        "intervening counter absence needs a normalized name",
                    ));
                }
                return Ok(());
            }
            Self::BattlefieldCountAtMost { quantity, maximum } => (quantity, *maximum),
            Self::BattlefieldCountAtLeast { quantity, minimum } => (quantity, *minimum),
        };
        quantity.validate().map_err(EventError::Dependency)?;
        if bound < 0
            || quantity.domain != QueryDomain::Battlefield
            || quantity.reduction != QueryReduction::Count
        {
            return Err(EventError::Unsupported(
                "intervening condition needs a closed battlefield count",
            ));
        }
        Ok(())
    }

    pub(super) fn holds(
        &self,
        state: &State,
        catalog: &Catalog,
        context: MatchContext,
    ) -> Result<bool, EventError> {
        let quantity = match self {
            Self::OpponentHasMoreLands => {
                return opponent_has_more_lands(state, catalog, context.controller);
            }
            Self::SourceCounterAtLeast { counter, minimum } => {
                return Ok(source_counter_count(state, context.source, counter)
                    .is_some_and(|count| count >= *minimum));
            }
            Self::SourceCounterAbsent { counter } => {
                return Ok(source_counter_count(state, context.source, counter)
                    .is_some_and(|count| count == 0));
            }
            Self::SoulbondOwnEntry
            | Self::SoulbondOtherEntry
            | Self::EntrantNameAbsent
            | Self::EvolveEntrantLarger => {
                return Err(EventError::Invalid("intervening entry condition needs its exact subject"));
            }
            Self::BattlefieldCountAtMost { quantity, .. }
            | Self::BattlefieldCountAtLeast { quantity, .. } => quantity,
        };
        let count = read_quantity(state, catalog, quantity, context, ReadStage::Complete)
            .map_err(EventError::Dependency)?
            .ok_or(EventError::Invalid(
                "intervening count has no authorized public facts",
            ))?;
        Ok(match self {
            Self::OpponentHasMoreLands
            | Self::SoulbondOwnEntry
            | Self::SoulbondOtherEntry
            | Self::EntrantNameAbsent
            | Self::EvolveEntrantLarger
            | Self::SourceCounterAtLeast { .. }
            | Self::SourceCounterAbsent { .. } => {
                unreachable!("non-count conditions return before evaluating quantities")
            }
            Self::BattlefieldCountAtMost { maximum, .. } => count <= *maximum,
            Self::BattlefieldCountAtLeast { minimum, .. } => count >= *minimum,
        })
    }
}
fn opponent_has_more_lands(
    state: &State,
    catalog: &Catalog,
    controller: SeatId,
) -> Result<bool, EventError> {
    let read = crate::game::layers::CharacteristicRead::new(state, catalog);
    let mut counts = std::collections::BTreeMap::<SeatId, usize>::new();
    for card in state.battlefield() {
        if card.phased_out || card.face_down {
            continue;
        }
        if let Some(facts) = read
            .current(card.reference())
            .map_err(EventError::Dependency)?
            .filter(|facts| facts.has_type(CardType::Land))
        {
            *counts.entry(facts.controller).or_default() += 1;
        }
    }
    let own = counts.get(&controller).copied().unwrap_or(0);
    Ok(state
        .live_seats()
        .any(|seat| seat != controller && counts.get(&seat).copied().unwrap_or(0) > own))
}

impl Subscription {
    pub fn requires_v6(&self) -> bool {
        self.source == SourceRoster::Command
            || matches!(
            self.timing,
            Timing::EquippedBlockedByCreature
                | Timing::BlockPair { .. }
                | Timing::Block {
                    subject: BlockSubject::SourceBlocksOrBecomesBlocked
                        | BlockSubject::SourceBecomesBlocked
                        | BlockSubject::Any
                        | BlockSubject::Controlled
                        | BlockSubject::AttachedCreature,
                }
                | Timing::ControlledCombatDamageToPlayer { .. }
                | Timing::SelfCombatDamage { .. }
                | Timing::SpellCast { .. }
                | Timing::SpellCastOrCopy { .. }
                | Timing::TurnedFaceUp { .. }
                | Timing::Sacrificed { .. }
                | Timing::LeaveGraveyard { .. }
                | Timing::SelfDamageDealt { .. }
                | Timing::DamageDealtToSelf { .. }
                | Timing::Discard { .. }
                | Timing::Life { .. }
                | Timing::CounterPlaced { .. }
                | Timing::CounterRemoved { .. }
                | Timing::AttachmentChanged { .. }
                | Timing::Attack {
                    subject: AttackSubject::AttachedCreature
                        | AttackSubject::Controlled
                        | AttackSubject::ControlledAlone
                        | AttackSubject::SelfWithMinAttackers { .. }
                        | AttackSubject::SourceAttackingMostLife
                        | AttackSubject::SourceWithStrongerCoAttacker,
                }
                | Timing::Zone {
                    transition: ZoneTiming::PutIntoGraveyard,
                    ..
                }
                | Timing::Zone {
                    equipped: Some(_),
                    ..
                }
        )
            || matches!(
                self.intervening.as_ref(),
                Some(
                    InterveningCondition::SourceCounterAtLeast { .. }
                        | InterveningCondition::SourceCounterAbsent { .. }
                )
            )
            || self.intervening.as_ref().is_some_and(InterveningCondition::needs_entry_member)
            || (matches!(
                self.intervening,
                Some(
                    InterveningCondition::BattlefieldCountAtLeast { .. }
                        | InterveningCondition::BattlefieldCountAtMost { .. }
                )
            ) && matches!(
                self.timing,
                Timing::Zone {
                    transition: ZoneTiming::Enter,
                    ..
                } | Timing::Attack { .. }
            ))
            || matches!(
                (&self.timing, self.cardinality),
                (Timing::Attack { .. }, Cardinality::OneOrMore)
            )
    }
    pub fn requires_v5(&self) -> bool {
        self.intervening == Some(InterveningCondition::OpponentHasMoreLands)
            || matches!(
                self.timing,
                Timing::Attack { .. }
                    | Timing::Block { .. }
                    | Timing::EquippedCombatDamageToPlayer
                    | Timing::KickedEntry
                    | Timing::Echo
                    | Timing::Zone {
                        subject: SubjectRelation::OwnedCommander,
                        ..
                    }
            )
    }

    pub fn requires_v4(&self) -> bool {
        let timing = match &self.timing {
            Timing::Tap { .. } | Timing::Library { .. } => true,
            Timing::Zone {
                transition,
                predicate,
                equipped,
                ..
            } => {
                *transition == ZoneTiming::PutIntoGraveyard
                    || predicate.requires_v4()
                    || equipped.is_some()
            }
            Timing::Step { .. } | Timing::Draw { .. } => false,
            Timing::Attack { .. }
            | Timing::Block { .. }
            | Timing::BlockPair { .. }
            | Timing::EquippedCombatDamageToPlayer
            | Timing::EquippedBlockedByCreature
            | Timing::ControlledCombatDamageToPlayer { .. }
            | Timing::SelfCombatDamage { .. }
            | Timing::SpellCast { .. }
            | Timing::SpellCastOrCopy { .. }
            | Timing::TurnedFaceUp { .. }
            | Timing::Sacrificed { .. }
            | Timing::LeaveGraveyard { .. }
            | Timing::SelfDamageDealt { .. }
            | Timing::DamageDealtToSelf { .. }
            | Timing::Discard { .. }
            | Timing::Life { .. }
            | Timing::CounterPlaced { .. }
            | Timing::CounterRemoved { .. }
            | Timing::AttachmentChanged { .. }
            | Timing::Echo
            | Timing::KickedEntry => true,
        };
        timing
            || self
                .intervening
                .as_ref()
                .is_some_and(|condition| match condition {
                    InterveningCondition::OpponentHasMoreLands
                    | InterveningCondition::SoulbondOwnEntry
                    | InterveningCondition::SoulbondOtherEntry
                    | InterveningCondition::EntrantNameAbsent
                    | InterveningCondition::EvolveEntrantLarger
                    | InterveningCondition::SourceCounterAtLeast { .. }
                    | InterveningCondition::SourceCounterAbsent { .. } => true,
                    InterveningCondition::BattlefieldCountAtMost { quantity, .. }
                    | InterveningCondition::BattlefieldCountAtLeast { quantity, .. } => {
                        quantity.requires_v4()
                    }
                })
    }

    pub fn validate(&self) -> Result<(), EventError> {
        if let Some(condition) = &self.intervening {
            let valid_timing = match condition {
                InterveningCondition::EntrantNameAbsent => self.valid_distinct_named_creature_entry(),
                InterveningCondition::EvolveEntrantLarger => self.valid_evolve_timing(),
                InterveningCondition::SoulbondOwnEntry | InterveningCondition::SoulbondOtherEntry => {
                    self.valid_soulbond_timing(condition.soulbond_other_entry() == Some(true))
                }
                InterveningCondition::OpponentHasMoreLands => matches!(
                    self.timing,
                    Timing::Zone {
                        transition: ZoneTiming::Enter,
                        subject: SubjectRelation::Source,
                        ..
                    }
                ),
                InterveningCondition::SourceCounterAtLeast { .. }
                | InterveningCondition::SourceCounterAbsent { .. } => {
                    matches!(
                        self.timing,
                        Timing::Step { .. }
                            | Timing::Zone {
                                transition: ZoneTiming::Enter
                                    | ZoneTiming::Dies
                                    | ZoneTiming::Leave
                                    | ZoneTiming::PutIntoGraveyard,
                                subject: SubjectRelation::Source,
                                ..
                            }
                            | Timing::Attack {
                                subject: AttackSubject::Source
                                    | AttackSubject::SelfWithMinAttackers { .. },
                            }
                            | Timing::CounterPlaced {
                                subject: SubjectRelation::Source,
                                ..
                            }
                            | Timing::CounterRemoved {
                                subject: SubjectRelation::Source,
                                ..
                            }
                    ) || (matches!(
                        condition,
                        InterveningCondition::SourceCounterAtLeast { .. }
                    ) && matches!(
                        self.timing,
                        Timing::Zone {
                            transition: ZoneTiming::Enter,
                            subject: SubjectRelation::Other,
                            ..
                        }
                    ))
                }
                InterveningCondition::BattlefieldCountAtMost { .. }
                | InterveningCondition::BattlefieldCountAtLeast { .. } => matches!(
                    self.timing,
                    Timing::Step { .. }
                        | Timing::Attack { .. }
                        | Timing::SelfCombatDamage { .. }
                        | Timing::SelfDamageDealt { .. }
                        | Timing::Zone {
                            transition: ZoneTiming::Enter,
                            subject: SubjectRelation::Source,
                            ..
                        }
                ),
            };
            if !valid_timing {
                return Err(EventError::Unsupported(
                    "intervening query does not match its actual timing",
                ));
            }
            condition.validate()?;
        }
        match &self.timing {
            Timing::Zone {
                transition,
                subject,
                predicate,
                mana_value_at_most,
                equipped,
                ..
            } => {
                if equipped.is_some()
                    && !matches!(
                        transition,
                        ZoneTiming::Dies | ZoneTiming::Leave | ZoneTiming::PutIntoGraveyard
                    )
                {
                    return Err(EventError::Unsupported(
                        "equipped filter requires a departure or death timing",
                    ));
                }
                if *subject == SubjectRelation::OwnedCommander && *transition != ZoneTiming::Enter {
                    return Err(EventError::Unsupported(
                        "commander relation requires actual arrival",
                    ));
                }
                if mana_value_at_most.is_some() && *transition != ZoneTiming::Enter {
                    return Err(EventError::Unsupported(
                        "prior mana-value lookback is not represented",
                    ));
                }
                if self.source != SourceRoster::Battlefield
                    || predicate.zones != [Zone::Battlefield]
                {
                    return Err(EventError::Unsupported(
                        "zone trigger requires its fixed observation stage",
                    ));
                }
                predicate.validate().map_err(EventError::Dependency)?;
                let expected = match transition {
                    ZoneTiming::Enter => UsageLimit::OncePerTurnLiveIncarnation,
                    ZoneTiming::Leave | ZoneTiming::Dies | ZoneTiming::PutIntoGraveyard => {
                        UsageLimit::OncePerTurnEventIncarnation
                    }
                };
                if self.limit.is_some_and(|limit| limit != expected) {
                    return Err(EventError::Unsupported(
                        "trigger limit has the wrong source stage",
                    ));
                }
            }
            Timing::Step { step, player } => {
                let valid_limit = if matches!(self.source, SourceRoster::Graveyard | SourceRoster::Command) {
                    self.limit.is_none()
                } else {
                    valid_live_limit(self.limit)
                };
                if *step == Step::Opening
                    || self.cardinality != Cardinality::EachMember
                    || !valid_limit
                    || (self.source == SourceRoster::Graveyard
                        && (*step != Step::Upkeep || !matches!(player, StepPlayer::Owner)))
                {
                    return Err(EventError::Unsupported(
                        "unrepresented actual step subscription",
                    ));
                }
            }
            Timing::Tap {
                subject,
                predicate,
                becomes_tapped,
                mana_scope,
                ..
            } => {
                if self.source != SourceRoster::Battlefield
                    || self.limit.is_some()
                    || self.cardinality != Cardinality::EachMember
                    || predicate.zones.as_slice() != [Zone::Battlefield]
                    || (!*becomes_tapped && *mana_scope != TapManaScope::AnyTap)
                    || *subject == SubjectRelation::OwnedCommander
                {
                    return Err(EventError::Unsupported(
                        "unrepresented committed tap subscription",
                    ));
                }
                predicate.validate().map_err(EventError::Dependency)?;
            }
            Timing::Library { .. } => {
                if self.source != SourceRoster::Battlefield
                    || self.limit.is_some()
                    || self.cardinality != Cardinality::EachMember
                {
                    return Err(EventError::Unsupported(
                        "unrepresented library action subscription",
                    ));
                }
            }
            Timing::Draw { ordinal, .. } => {
                if self.source != SourceRoster::Battlefield
                    || !valid_live_limit(self.limit)
                    || self.cardinality != Cardinality::EachMember
                    || *ordinal == Some(0)
                {
                    return Err(EventError::Unsupported("unrepresented draw subscription"));
                }
            }
            Timing::ControlledCombatDamageToPlayer { excluded_subtype } => {
                let valid_subtype = excluded_subtype.as_deref().is_none_or(is_valid_subtype_name);
                if self.source != SourceRoster::Battlefield
                    || self.limit.is_some()
                    || self.intervening.is_some()
                    || self.cardinality != Cardinality::OneOrMore
                    || !valid_subtype
                {
                    return Err(EventError::Unsupported(
                        "unrepresented grouped combat-damage subscription",
                    ));
                }
            }
            Timing::SelfCombatDamage {
                recipient,
                opponents_only,
            } => {
                if self.source != SourceRoster::Battlefield
                    || self.limit.is_some()
                    || self.cardinality != Cardinality::EachMember
                    || (matches!(
                        recipient,
                        SelfCombatDamageRecipient::PlayerOrPlaneswalker
                            | SelfCombatDamageRecipient::PlayerOrPlaneswalkerOrBattle
                    ) && *opponents_only)
                {
                    return Err(EventError::Unsupported(
                        "unrepresented self combat-damage subscription",
                    ));
                }
            }
            Timing::SpellCast { subject, predicate } => {
                if !matches!(self.source, SourceRoster::Battlefield | SourceRoster::Command)
                    || !valid_live_limit(self.limit)
                    || self.cardinality != Cardinality::EachMember
                    || predicate.zones.as_slice() != [Zone::Stack]
                    || *subject == SubjectRelation::OwnedCommander
                {
                    return Err(EventError::Unsupported(
                        "unrepresented spell-cast subscription",
                    ));
                }
                predicate.validate().map_err(EventError::Dependency)?;
            }
            Timing::SpellCastOrCopy {
                subject, predicate, ..
            } => {
                if self.source != SourceRoster::Battlefield
                    || !valid_live_limit(self.limit)
                    || self.cardinality != Cardinality::EachMember
                    || predicate.zones.as_slice() != [Zone::Stack]
                    || *subject == SubjectRelation::OwnedCommander
                {
                    return Err(EventError::Unsupported(
                        "unrepresented spell-cast-or-copy subscription",
                    ));
                }
                predicate.validate().map_err(EventError::Dependency)?;
            }
            Timing::TurnedFaceUp {
                subject, predicate, ..
            } => {
                if self.source != SourceRoster::Battlefield
                    || !valid_live_limit(self.limit)
                    || self.cardinality != Cardinality::EachMember
                    || predicate.zones.as_slice() != [Zone::Battlefield]
                    || *subject == SubjectRelation::OwnedCommander
                {
                    return Err(EventError::Unsupported(
                        "unrepresented turned-face-up subscription",
                    ));
                }
                predicate.validate().map_err(EventError::Dependency)?;
            }
            Timing::Sacrificed {
                subject, predicate, ..
            } => {
                if self.source != SourceRoster::Battlefield
                    || self
                        .limit
                        .is_some_and(|limit| limit != UsageLimit::OncePerTurnEventIncarnation)
                    || self.cardinality != Cardinality::EachMember
                    || predicate.zones.as_slice() != [Zone::Battlefield]
                    || *subject == SubjectRelation::OwnedCommander
                {
                    return Err(EventError::Unsupported(
                        "unrepresented sacrificed subscription",
                    ));
                }
                predicate.validate().map_err(EventError::Dependency)?;
            }
            Timing::LeaveGraveyard { predicate, .. } => {
                if self.source != SourceRoster::Battlefield
                    || !valid_live_limit(self.limit)
                    || !matches!(
                        self.cardinality,
                        Cardinality::EachMember | Cardinality::OneOrMore
                    )
                    || predicate.zones.as_slice() != [Zone::Graveyard]
                {
                    return Err(EventError::Unsupported(
                        "unrepresented leave-graveyard subscription",
                    ));
                }
                predicate.validate().map_err(EventError::Dependency)?;
            }
            Timing::SelfDamageDealt { .. }
            | Timing::DamageDealtToSelf { .. }
            | Timing::Discard { .. }
            | Timing::Life { .. } => {
                if self.source != SourceRoster::Battlefield
                    || !valid_live_limit(self.limit)
                    || self.cardinality != Cardinality::EachMember
                {
                    return Err(EventError::Unsupported(
                        "unrepresented event subscription",
                    ));
                }
            }
            Timing::CounterPlaced {
                subject,
                predicate,
                counter,
            } => {
                if self.source != SourceRoster::Battlefield
                    || !valid_live_limit(self.limit)
                    || self.cardinality != Cardinality::EachMember
                    || predicate.zones.as_slice() != [Zone::Battlefield]
                    || *subject == SubjectRelation::OwnedCommander
                    || counter
                        .as_deref()
                        .is_some_and(|name| !is_valid_counter_name(name))
                {
                    return Err(EventError::Unsupported(
                        "unrepresented counter-placed subscription",
                    ));
                }
                predicate.validate().map_err(EventError::Dependency)?;
            }
            Timing::CounterRemoved {
                subject,
                predicate,
                counter,
                last_only: _,
            } => {
                if self.source != SourceRoster::Battlefield
                    || !valid_live_limit(self.limit)
                    || self.cardinality != Cardinality::EachMember
                    || predicate.zones.as_slice() != [Zone::Battlefield]
                    || *subject == SubjectRelation::OwnedCommander
                    || counter
                        .as_deref()
                        .is_some_and(|name| !is_valid_counter_name(name))
                {
                    return Err(EventError::Unsupported(
                        "unrepresented counter-removed subscription",
                    ));
                }
                predicate.validate().map_err(EventError::Dependency)?;
            }
            Timing::AttachmentChanged {
                subject, predicate, ..
            } => {
                if self.source != SourceRoster::Battlefield
                    || !valid_live_limit(self.limit)
                    || self.cardinality != Cardinality::EachMember
                    || predicate.zones.as_slice() != [Zone::Battlefield]
                    || *subject == SubjectRelation::OwnedCommander
                {
                    return Err(EventError::Unsupported(
                        "unrepresented attachment-changed subscription",
                    ));
                }
                predicate.validate().map_err(EventError::Dependency)?;
            }
            Timing::Attack { subject } => {
                let valid_min = !matches!(
                    subject,
                    AttackSubject::SelfWithMinAttackers { minimum: 0 }
                );
                let valid_cardinality = match self.cardinality {
                    Cardinality::EachMember => true,
                    Cardinality::OneOrMore => matches!(subject, AttackSubject::Controlled),
                };
                if self.source != SourceRoster::Battlefield
                    || self.limit.is_some()
                    || !valid_cardinality
                    || !valid_min
                {
                    return Err(EventError::Unsupported(
                        "unrepresented attack subscription",
                    ));
                }
            }
            Timing::BlockPair { attacker } => {
                if self.source != SourceRoster::Battlefield
                    || self.limit.is_some()
                    || self.cardinality != Cardinality::EachMember
                {
                    return Err(EventError::Unsupported(
                        "unrepresented block-pair subscription",
                    ));
                }
                if let Some(predicate) = attacker {
                    if predicate.zones.as_slice() != [Zone::Battlefield] {
                        return Err(EventError::Unsupported(
                            "block-pair attacker predicate must target battlefield",
                        ));
                    }
                    predicate.validate().map_err(EventError::Dependency)?;
                }
            }
            Timing::Block { .. }
            | Timing::EquippedCombatDamageToPlayer
            | Timing::EquippedBlockedByCreature
            | Timing::Echo
            | Timing::KickedEntry => {
                if self.source != SourceRoster::Battlefield
                    || self.limit.is_some()
                    || self.cardinality != Cardinality::EachMember
                {
                    return Err(EventError::Unsupported(
                        "unrepresented combat or upkeep subscription",
                    ));
                }
            }
        }
        Ok(())
    }

    fn valid_distinct_named_creature_entry(&self) -> bool {
        use crate::game::artifacts::ControllerRelation;
        let exactly_controlled_creature = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::ContextController,
            types_all: vec![CardType::Creature],
            ..ObjectPredicate::default()
        };
        self.cardinality == Cardinality::EachMember && self.limit.is_none()
            && matches!(&self.timing, Timing::Zone {
                transition: ZoneTiming::Enter, subject: SubjectRelation::Any, predicate,
                token: Some(false), mana_value_at_most: None, equipped: None,
            } if *predicate == exactly_controlled_creature)
    }

    fn valid_evolve_timing(&self) -> bool {
        self.cardinality == Cardinality::EachMember
            && self.limit.is_none()
            && matches!(
                &self.timing,
                Timing::Zone {
                    transition: ZoneTiming::Enter,
                    subject: SubjectRelation::Other,
                    predicate,
                    token: None,
                    mana_value_at_most: None,
                    equipped: None,
                } if predicate.zones.as_slice() == [Zone::Battlefield]
                    && predicate.types_all.contains(&CardType::Creature)
            )
    }

    fn valid_soulbond_timing(&self, other: bool) -> bool {
        use crate::game::artifacts::ControllerRelation;
        let expected = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: if other { ControllerRelation::ContextController } else { ControllerRelation::Any },
            types_all: vec![CardType::Creature],
            ..ObjectPredicate::default()
        };
        self.cardinality == Cardinality::EachMember
            && self.limit.is_none()
            && matches!(&self.timing, Timing::Zone {
                transition: ZoneTiming::Enter, subject, predicate, token: None, mana_value_at_most: None, equipped: None,
            } if *subject == (if other { SubjectRelation::Other } else { SubjectRelation::Source })
                 && *predicate == expected)
    }

    pub fn window(&self) -> ObservationWindow {
        match &self.timing {
            Timing::Zone { transition, .. } => transition.window(),
            Timing::Sacrificed { .. } | Timing::LeaveGraveyard { .. } => {
                ObservationWindow::BeforeDeparture
            }
            Timing::Step { .. }
            | Timing::Draw { .. }
            | Timing::Tap { .. }
            | Timing::Library { .. }
            | Timing::Attack { .. }
            | Timing::Block { .. }
            | Timing::BlockPair { .. }
            | Timing::EquippedCombatDamageToPlayer
            | Timing::EquippedBlockedByCreature
            | Timing::ControlledCombatDamageToPlayer { .. }
            | Timing::SelfCombatDamage { .. }
            | Timing::SpellCast { .. }
            | Timing::SpellCastOrCopy { .. }
            | Timing::TurnedFaceUp { .. }
            | Timing::SelfDamageDealt { .. }
            | Timing::DamageDealtToSelf { .. }
            | Timing::Discard { .. }
            | Timing::Life { .. }
            | Timing::CounterPlaced { .. }
            | Timing::CounterRemoved { .. }
            | Timing::AttachmentChanged { .. }
            | Timing::KickedEntry
            | Timing::Echo => ObservationWindow::AfterCommit,
        }
    }
}

/// Normalize the shipped entry event shape at artifact decode so the live
/// matcher can retire its pre-subscription entry branching.
pub fn normalize_shipped_entry(event: &TriggerEvent) -> Option<Subscription> {
    let (subject, predicate) = match event {
        TriggerEvent::SelfEnteredBattlefield => (
            SubjectRelation::Source,
            ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..Default::default()
            },
        ),
        TriggerEvent::EnteredBattlefield { predicate } => (SubjectRelation::Any, predicate.clone()),
        TriggerEvent::Constellation => (
            SubjectRelation::Any,
            ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: crate::game::artifacts::ControllerRelation::ContextController,
                types_all: vec![CardType::Enchantment],
                ..Default::default()
            },
        ),
        _ => return None,
    };
    Some(Subscription {
        source: SourceRoster::Battlefield,
        timing: Timing::Zone {
            transition: ZoneTiming::Enter,
            subject,
            predicate,
            token: None,
            mana_value_at_most: None,
            equipped: None,
        },
        cardinality: Cardinality::EachMember,
        limit: None,
        intervening: None,
    })
}
/// The caller supplies the source from the correct before/after roster.
/// Current ability access and visibility are checked when building that roster.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct Observer {
    pub source: ObjectRef,
    pub owner: SeatId,
    pub controller: SeatId,
    pub zone: Zone,
}

/// Facts are attached only to actual committed move members. LKI is read
/// from the before window; an entering object uses its new incarnation.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ZoneDetails {
    pub before: Option<CharacteristicFacts>,
    pub token: bool,
    pub mana_value: Option<u32>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub commander: Option<crate::game::combat::DeclaredCommander>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub kicked_entry: Option<EventId>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub equipped: Option<bool>,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub sacrificed: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(super) participants: Option<super::event_context::ZoneChangeParticipants>,
}

impl ZoneDetails {
    pub(super) fn departure(
        participants: Option<super::event_context::ZoneChangeParticipants>,
        before: Option<CharacteristicFacts>,
        token: bool,
        equipped: Option<bool>,
    ) -> Self {
        Self {
            before,
            token,
            mana_value: None,
            commander: None,
            kicked_entry: None,
            equipped,
            sacrificed: false,
            participants,
        }
    }
}
pub struct ZoneMember<'a> {
    pub event: EventId,
    pub origin: Zone,
    pub destination: Zone,
    pub before: Option<&'a CharacteristicFacts>,
    pub arrival: Option<&'a CharacteristicFacts>,
    pub token: bool,
    pub mana_value: Option<u32>,
    pub commander_owner: Option<SeatId>,
    pub kicked_entry: bool,
    pub equipped: Option<bool>,
    pub sacrificed: bool,
    pub participants: Option<super::event_context::ZoneChangeParticipants>,
    pub active_player: Option<SeatId>,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct BoundMember {
    pub event: EventId,
    pub subject: ObjectRef,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum SubscriptionContext {
    Zone {
        members: Vec<BoundMember>,
    },
    ActualStep {
        event: EventId,
        turn: u64,
        active: SeatId,
        step: Step,
    },
}

pub fn match_zone_batch(
    subscription: &Subscription,
    observer: Observer,
    window: ObservationWindow,
    members: &[ZoneMember<'_>],
) -> Result<Vec<SubscriptionContext>, EventError> {
    if !matches!(
        subscription.timing,
        Timing::Zone { .. }
            | Timing::KickedEntry
            | Timing::Sacrificed { .. }
            | Timing::LeaveGraveyard { .. }
    ) {
        return Ok(Vec::new());
    }
    if subscription.window() != window || subscription.source.zone() != observer.zone {
        return Ok(Vec::new());
    }
    let relative = MatchContext {
        controller: observer.controller,
        source: Some(observer.source),
    };
    let mut matched = Vec::new();
    let mut events = BTreeSet::new();
    for member in members {
        if member.event.0 == 0 || !events.insert(member.event) {
            return Err(EventError::Invalid(
                "zone subscription has a missing or repeated committed member",
            ));
        }
        let subject_ref = match &subscription.timing {
            Timing::Zone {
                transition,
                subject,
                predicate,
                token,
                mana_value_at_most,
                equipped,
            } => {
                let facts = match transition {
                    ZoneTiming::Enter
                        if member.origin != Zone::Battlefield
                            && member.destination == Zone::Battlefield =>
                    {
                        member.arrival
                    }
                    ZoneTiming::Leave
                        if member.origin == Zone::Battlefield
                            && member.destination != Zone::Battlefield =>
                    {
                        member.before
                    }
                    ZoneTiming::Dies | ZoneTiming::PutIntoGraveyard
                        if member.origin == Zone::Battlefield
                            && member.destination == Zone::Graveyard =>
                    {
                        member.before
                    }
                    _ => continue,
                }
                .ok_or(EventError::Invalid(
                    "zone subscription is missing its observation-stage facts",
                ))?;
                if *transition == ZoneTiming::Dies && !facts.has_type(CardType::Creature) {
                    continue;
                }
                let ok = mana_value_at_most
                    .is_none_or(|limit| member.mana_value.is_some_and(|value| value <= limit))
                    && token.is_none_or(|value| value == member.token)
                    && equipped.is_none_or(|value| member.equipped == Some(value))
                    && (if *subject == SubjectRelation::OwnedCommander {
                        member.commander_owner == Some(observer.controller)
                    } else {
                        subject.matches(observer.source, facts.reference)
                    })
                    && matches(facts, predicate, relative);
                ok.then_some(facts.reference)
            }
            Timing::KickedEntry => {
                if member.origin == Zone::Battlefield || member.destination != Zone::Battlefield {
                    continue;
                }
                let facts = member.arrival.ok_or(EventError::Invalid(
                    "zone subscription is missing its observation-stage facts",
                ))?;
                (member.kicked_entry
                    && SubjectRelation::Source.matches(observer.source, facts.reference))
                .then_some(facts.reference)
            }
            Timing::Sacrificed {
                subject,
                predicate,
                previous_controller,
                token,
                during_own_turn,
            } => {
                if member.origin != Zone::Battlefield
                    || member.destination == Zone::Battlefield
                    || !member.sacrificed
                {
                    continue;
                }
                let facts = member.before.ok_or(EventError::Invalid(
                    "zone subscription is missing its observation-stage facts",
                ))?;
                let prev_ctrl = member
                    .participants
                    .map(|p| p.controller)
                    .unwrap_or(facts.controller);
                let ok = token.is_none_or(|value| value == member.token)
                    && subject.matches(observer.source, facts.reference)
                    && previous_controller.matches(observer.controller, prev_ctrl)
                    && (!*during_own_turn || member.active_player == Some(observer.controller))
                    && matches(facts, predicate, relative);
                ok.then_some(facts.reference)
            }
            Timing::LeaveGraveyard {
                owner,
                predicate,
                active_player_only,
            } => {
                if member.origin != Zone::Graveyard || member.destination == Zone::Graveyard {
                    continue;
                }
                let facts = member.before.ok_or(EventError::Invalid(
                    "zone subscription is missing its observation-stage facts",
                ))?;
                let owner_ok = *owner == PlayerRelation::Any
                    || member
                        .participants
                        .is_some_and(|p| owner.matches(observer.controller, p.owner));
                let ok = owner_ok
                    && (!*active_player_only || member.active_player == Some(observer.controller))
                    && matches(facts, predicate, relative);
                ok.then_some(facts.reference)
            }
            _ => continue,
        };
        if let Some(subject) = subject_ref {
            matched.push(BoundMember {
                event: member.event,
                subject,
            });
        }
    }
    Ok(match subscription.cardinality {
        Cardinality::EachMember => matched
            .into_iter()
            .map(|member| SubscriptionContext::Zone {
                members: vec![member],
            })
            .collect(),
        Cardinality::OneOrMore if !matched.is_empty() => {
            vec![SubscriptionContext::Zone { members: matched }]
        }
        Cardinality::OneOrMore => Vec::new(),
    })
}

/// The scheduler calls this only for the actual step boundary it committed.
pub fn match_actual_step(
    subscription: &Subscription,
    observer: Observer,
    event: EventId,
    turn: u64,
    active: SeatId,
    actual: Step,
) -> Result<Option<SubscriptionContext>, EventError> {
    if event.0 == 0 {
        return Err(EventError::Invalid("actual step lacks a committed event"));
    }
    let Timing::Step { step, player } = &subscription.timing else {
        return Ok(None);
    };
    Ok((*step == actual
        && subscription.source.zone() == observer.zone
        && player.matches(observer, active))
    .then_some(SubscriptionContext::ActualStep {
        event,
        turn,
        active,
        step: actual,
    }))
}

#[derive(Clone, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(deny_unknown_fields)]
struct UsageKey {
    source: ObjectRef,
    ability: AbilityId,
}

/// Charge admitted occurrences once in the global turn, independently of
/// trigger target placement, later countering or declined optional effects.
#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(default, deny_unknown_fields)]
pub struct TriggerUsage {
    turn: Option<u64>,
    used: Vec<UsageKey>,
}

impl TriggerUsage {
    pub(super) fn is_empty(&self) -> bool {
        self.used.is_empty()
    }

    pub fn validate(&self, committed_turn: u64) -> Result<(), EventError> {
        if self.turn.is_none() != self.used.is_empty()
            || self.turn.is_some_and(|turn| turn > committed_turn)
            || self.used.iter().any(|key| key.ability.is_empty())
            || self.used.windows(2).any(|keys| keys[0] >= keys[1])
        {
            return Err(EventError::Invalid(
                "trigger usage does not match its global turn",
            ));
        }
        Ok(())
    }

    /// Call only after condition and scope admission and in the same staged
    /// transaction as publishing the trigger. Event-incarnation observers
    /// already come from an authenticated prior window; live limits require
    /// the exact current incarnation to be supplied by that owner.
    pub fn claim(
        &mut self,
        limit: UsageLimit,
        turn: u64,
        event_source: ObjectRef,
        live_source: Option<ObjectRef>,
        ability: &str,
    ) -> Result<bool, EventError> {
        if self.turn.is_some_and(|recorded| recorded > turn) || ability.is_empty() {
            return Err(EventError::Invalid(
                "trigger usage source or turn is invalid",
            ));
        }
        if limit == UsageLimit::OncePerTurnLiveIncarnation && live_source != Some(event_source) {
            return Ok(false);
        }
        if self.turn != Some(turn) {
            self.used.clear();
            self.turn = Some(turn);
        }
        let key = UsageKey {
            source: event_source,
            ability: ability.into(),
        };
        let index = match self.used.binary_search(&key) {
            Ok(_) => return Ok(false),
            Err(index) => index,
        };
        self.used.insert(index, key);
        Ok(true)
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum DrawMode {
    Opening,
    DuringPlay,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DrawFacts {
    pub turn: u64,
    pub ordinal: u32,
    pub own_step_ordinal: Option<u32>,
}

#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
struct DrawCounts {
    total: u32,
    own_step: u32,
}

#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(default, deny_unknown_fields)]
pub(super) struct DrawHistory {
    turn: Option<u64>,
    seats: std::collections::BTreeMap<SeatId, DrawCounts>,
}

impl DrawHistory {
    pub fn is_empty(&self) -> bool {
        self.turn.is_none()
    }

    pub fn validate_turn(&self, committed_turn: u64) -> Result<(), EventError> {
        if self.turn.is_some_and(|turn| turn > committed_turn) {
            return Err(EventError::Invalid("draw ordinal refers to a future turn"));
        }
        self.validate()
    }

    pub fn advance(
        &mut self,
        seat: SeatId,
        turn: u64,
        in_own_step: bool,
    ) -> Result<DrawFacts, EventError> {
        if self.turn.is_some_and(|previous| previous > turn) {
            return Err(EventError::Invalid(
                "draw occurrence cannot rewind its turn",
            ));
        }
        if self.turn != Some(turn) {
            self.turn = Some(turn);
            self.seats.clear();
        }
        let counts = self.seats.entry(seat).or_default();
        let total = counts
            .total
            .checked_add(1)
            .ok_or(EventError::Invalid("draw occurrence ordinal overflow"))?;
        let own_step = if in_own_step {
            counts
                .own_step
                .checked_add(1)
                .ok_or(EventError::Invalid("own draw step ordinal overflow"))?
        } else {
            counts.own_step
        };
        *counts = DrawCounts { total, own_step };
        Ok(DrawFacts {
            turn,
            ordinal: total,
            own_step_ordinal: in_own_step.then_some(own_step),
        })
    }

    pub fn validate(&self) -> Result<(), EventError> {
        if self.turn.is_none() != self.seats.is_empty()
            || self
                .seats
                .values()
                .any(|counts| counts.total == 0 || counts.own_step > counts.total)
        {
            return Err(EventError::Invalid(
                "draw history has inconsistent committed ordinals",
            ));
        }
        Ok(())
    }
}

pub fn matches_draw(
    subscription: &Subscription,
    observer: Observer,
    seat: SeatId,
    facts: DrawFacts,
) -> bool {
    let Timing::Draw { player, ordinal } = subscription.timing else {
        return false;
    };
    subscription.source.zone() == observer.zone
        && player.matches(observer.controller, seat)
        && ordinal.is_none_or(|expected| expected == facts.ordinal)
}

pub fn matches_spell_cast_facts(
    timing: &Timing,
    source: ObjectRef,
    controller: SeatId,
    facts: &CharacteristicFacts,
) -> bool {
    let Timing::SpellCast { subject, predicate } = timing else {
        return false;
    };
    let relative = MatchContext {
        controller,
        source: Some(source),
    };
    subject.matches(source, facts.reference) && matches(facts, predicate, relative)
}

pub fn matches_discard(
    subscription: &Subscription,
    observer: Observer,
    owner: SeatId,
) -> bool {
    let Timing::Discard { player } = subscription.timing else {
        return false;
    };
    subscription.source.zone() == observer.zone && player.matches(observer.controller, owner)
}

pub fn matches_counter_placed(
    timing: &Timing,
    source: ObjectRef,
    controller: SeatId,
    subject_facts: &CharacteristicFacts,
    counter: &str,
    amount: u32,
) -> bool {
    let Timing::CounterPlaced {
        subject,
        predicate,
        counter: required,
    } = timing
    else {
        return false;
    };
    if amount == 0 {
        return false;
    }
    let relative = MatchContext {
        controller,
        source: Some(source),
    };
    subject.matches(source, subject_facts.reference)
        && required.as_deref().is_none_or(|expected| expected == counter)
        && matches(subject_facts, predicate, relative)
}

pub fn matches_counter_removed(
    timing: &Timing,
    source: ObjectRef,
    controller: SeatId,
    subject_facts: &CharacteristicFacts,
    counter: &str,
    before: u32,
    after: u32,
) -> bool {
    let Timing::CounterRemoved {
        subject,
        predicate,
        counter: required,
        last_only,
    } = timing
    else {
        return false;
    };
    if after >= before {
        return false;
    }
    if *last_only && after != 0 {
        return false;
    }
    let relative = MatchContext {
        controller,
        source: Some(source),
    };
    subject.matches(source, subject_facts.reference)
        && required.as_deref().is_none_or(|expected| expected == counter)
        && matches(subject_facts, predicate, relative)
}

pub fn matches_attachment_changed(
    timing: &Timing,
    source: ObjectRef,
    controller: SeatId,
    attachment_facts: &CharacteristicFacts,
    target_is_player: bool,
) -> bool {
    let Timing::AttachmentChanged {
        subject,
        predicate,
        target_kind,
    } = timing
    else {
        return false;
    };
    let target_ok = match target_kind {
        AttachmentTargetKind::Any => true,
        AttachmentTargetKind::Permanent => !target_is_player,
        AttachmentTargetKind::Player => target_is_player,
    };
    let relative = MatchContext {
        controller,
        source: Some(source),
    };
    target_ok
        && subject.matches(source, attachment_facts.reference)
        && matches(attachment_facts, predicate, relative)
}
#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::ControllerRelation;
    use crate::game::state::ObjectId;

    fn reference(id: u64, incarnation: u32) -> ObjectRef {
        ObjectRef {
            id: ObjectId(id),
            incarnation,
        }
    }

    fn creature(id: u64, controller: SeatId) -> CharacteristicFacts {
        CharacteristicFacts {
            reference: reference(id, 2),
            zone: Zone::Battlefield,
            controller,
            name: "fixture".into(),
            types: vec![CardType::Creature],
            subtypes: Vec::new(),
            all_creature_types: false,
            basic: false,
            legendary: false,
            colors: Vec::new(),
            power: Some(2),
            toughness: Some(2),
            keywords: Vec::new(),
            protection: Vec::new(),
            declaration_rules: Vec::new(),
            band_qualities: Vec::new(),
            snow: false,
            world: false,
            hexproof_from: Vec::new(),
            hexproof_from_qualities: Vec::new(),
            toxic_value: 0,
            mana_value: None,
        }
    }

    #[test]
    fn prior_death_cohort_uses_actual_graveyard_routes_and_excludes_source() {
        let controller = SeatId(0);
        let observer = Observer {
            source: reference(1, 2),
            owner: SeatId(2),
            controller,
            zone: Zone::Battlefield,
        };
        let subscription = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Zone {
                transition: ZoneTiming::Dies,
                subject: SubjectRelation::Other,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: ControllerRelation::ContextController,
                    ..Default::default()
                },
                token: None,
                mana_value_at_most: None,
                equipped: None,
            },
            cardinality: Cardinality::OneOrMore,
            limit: Some(UsageLimit::OncePerTurnEventIncarnation),
            intervening: None,
        };
        subscription.validate().unwrap();
        let rows = [
            creature(1, controller),
            creature(2, controller),
            creature(3, controller),
            creature(4, SeatId(1)),
            creature(5, controller),
        ];
        let members: Vec<_> = rows
            .iter()
            .enumerate()
            .map(|(index, facts)| ZoneMember {
                event: EventId(index as u64 + 10),
                origin: Zone::Battlefield,
                destination: if index == 2 {
                    Zone::Exile
                } else {
                    Zone::Graveyard
                },
                before: Some(facts),
                arrival: None,
                token: index == 4,
                mana_value: None,
                commander_owner: None,
                kicked_entry: false,
                equipped: None,
                sacrificed: false,
                participants: None,
                active_player: None,
            })
            .collect();
        assert_eq!(
            match_zone_batch(
                &subscription,
                observer,
                ObservationWindow::BeforeDeparture,
                &members
            )
            .unwrap(),
            vec![SubscriptionContext::Zone {
                members: vec![
                    BoundMember {
                        event: EventId(11),
                        subject: reference(2, 2)
                    },
                    BoundMember {
                        event: EventId(14),
                        subject: reference(5, 2)
                    },
                ]
            }],
        );
        assert!(
            match_zone_batch(
                &subscription,
                observer,
                ObservationWindow::AfterCommit,
                &members
            )
            .unwrap()
            .is_empty()
        );
    }

    #[test]
    fn global_turn_usage_distinguishes_incarnation_and_live_from_prior_limit() {
        let old = reference(1, 4);
        let new = reference(1, 6);
        let mut usage = TriggerUsage::default();
        let prior = UsageLimit::OncePerTurnEventIncarnation;
        let live = UsageLimit::OncePerTurnLiveIncarnation;
        assert!(!usage.claim(live, 17, old, Some(new), "ability").unwrap());
        assert!(usage.claim(prior, 17, old, None, "ability").unwrap());
        assert!(!usage.claim(prior, 17, old, None, "ability").unwrap());
        assert!(usage.claim(live, 17, new, Some(new), "ability").unwrap());
        assert!(!usage.claim(live, 17, new, Some(new), "ability").unwrap());
        assert!(usage.claim(live, 18, new, Some(new), "ability").unwrap());
        assert!(usage.validate(17).is_err());
        let restored: TriggerUsage =
            serde_json::from_slice(&serde_json::to_vec(&usage).unwrap()).unwrap();
        restored.validate(18).unwrap();
        assert_eq!(usage, restored);
    }

    #[test]
    fn equipped_death_filter_requires_v6_and_checks_departure_equipment() {
        let controller = SeatId(0);
        let observer = Observer {
            source: reference(1, 2),
            owner: controller,
            controller,
            zone: Zone::Battlefield,
        };
        let subscription = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Zone {
                transition: ZoneTiming::Dies,
                subject: SubjectRelation::Any,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: ControllerRelation::ContextController,
                    types_all: vec![CardType::Creature],
                    ..Default::default()
                },
                token: None,
                mana_value_at_most: None,
                equipped: Some(true),
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };
        subscription.validate().unwrap();
        assert!(subscription.requires_v6());
        let json = serde_json::to_value(&subscription).unwrap();
        assert_eq!(json["timing"]["equipped"], serde_json::json!(true));
        let restored: Subscription = serde_json::from_value(json).unwrap();
        assert_eq!(restored, subscription);

        let mut enter_sub = subscription.clone();
        if let Timing::Zone { transition, .. } = &mut enter_sub.timing {
            *transition = ZoneTiming::Enter;
        }
        assert!(enter_sub.validate().is_err());

        let rows = [
            creature(2, controller),
            creature(3, controller),
            creature(4, controller),
        ];
        let members: Vec<_> = rows
            .iter()
            .enumerate()
            .map(|(index, facts)| ZoneMember {
                event: EventId(index as u64 + 20),
                origin: Zone::Battlefield,
                destination: Zone::Graveyard,
                before: Some(facts),
                arrival: None,
                token: false,
                mana_value: None,
                commander_owner: None,
                kicked_entry: false,
                equipped: match index {
                    0 => Some(true),
                    1 => Some(false),
                    _ => None,
                },
                sacrificed: false,
                participants: None,
                active_player: None,
            })
            .collect();
        assert_eq!(
            match_zone_batch(
                &subscription,
                observer,
                ObservationWindow::BeforeDeparture,
                &members,
            )
            .unwrap(),
            vec![SubscriptionContext::Zone {
                members: vec![BoundMember {
                    event: EventId(20),
                    subject: reference(2, 2),
                }],
            }],
        );

        let absent = ZoneDetails::departure(None, None, false, None);
        let absent_json = serde_json::to_value(&absent).unwrap();
        assert!(absent_json.get("equipped").is_none());
        let present = ZoneDetails::departure(None, None, false, Some(true));
        let present_json = serde_json::to_value(&present).unwrap();
        assert_eq!(present_json["equipped"], serde_json::json!(true));
        let decoded: ZoneDetails = serde_json::from_value(present_json).unwrap();
        assert_eq!(decoded, present);
    }

    #[test]
    fn combat_block_and_self_damage_wire_shapes_round_trip() {
        let block: Subscription = serde_json::from_value(serde_json::json!({
            "source": "battlefield",
            "timing": {"kind": "block", "subject": "source"},
            "cardinality": "each_member"
        }))
        .unwrap();
        block.validate().unwrap();
        assert!(block.requires_v5());
        assert!(!block.requires_v6());
        assert_eq!(
            block.timing,
            Timing::Block {
                subject: BlockSubject::Source,
            }
        );

        let self_opp: Subscription = serde_json::from_value(serde_json::json!({
            "source": "battlefield",
            "timing": {
                "kind": "self_combat_damage",
                "recipient": "player",
                "opponents_only": true
            },
            "cardinality": "each_member"
        }))
        .unwrap();
        self_opp.validate().unwrap();
        assert!(self_opp.requires_v6());

        let self_pw: Subscription = serde_json::from_value(serde_json::json!({
            "source": "battlefield",
            "timing": {
                "kind": "self_combat_damage",
                "recipient": "player_or_planeswalker"
            },
            "cardinality": "each_member"
        }))
        .unwrap();
        self_pw.validate().unwrap();
        assert!(self_pw.requires_v6());
        assert_eq!(
            self_pw.timing,
            Timing::SelfCombatDamage {
                recipient: SelfCombatDamageRecipient::PlayerOrPlaneswalker,
                opponents_only: false,
            }
        );
    }

    #[test]
    fn spell_cast_subscription_supports_prowess_self_and_live_limit() {
        use crate::game::artifacts::ManaColor;
        let controller = SeatId(0);
        let noncreature_spell = CharacteristicFacts {
            reference: reference(10, 1),
            zone: Zone::Stack,
            controller,
            name: "bolt".into(),
            types: vec![CardType::Instant],
            subtypes: vec!["arcane".into()],
            all_creature_types: false,
            basic: false,
            legendary: false,
            colors: vec![ManaColor::Red],
            power: None,
            toughness: None,
            keywords: Vec::new(),
            protection: Vec::new(),
            declaration_rules: Vec::new(),
            band_qualities: Vec::new(),
            snow: false,
            world: false,
            hexproof_from: Vec::new(),
            hexproof_from_qualities: Vec::new(),
            toxic_value: 0,
            mana_value: Some(1),
        };
        let creature_spell = CharacteristicFacts {
            reference: reference(11, 1),
            zone: Zone::Stack,
            controller,
            name: "bear".into(),
            types: vec![CardType::Creature],
            subtypes: Vec::new(),
            all_creature_types: false,
            basic: false,
            legendary: false,
            colors: vec![ManaColor::Green],
            power: Some(2),
            toughness: Some(2),
            keywords: Vec::new(),
            protection: Vec::new(),
            declaration_rules: Vec::new(),
            band_qualities: Vec::new(),
            snow: false,
            world: false,
            hexproof_from: Vec::new(),
            hexproof_from_qualities: Vec::new(),
            toxic_value: 0,
            mana_value: Some(2),
        };
        let prowess = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::SpellCast {
                subject: SubjectRelation::Any,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Stack],
                    controller: ControllerRelation::ContextController,
                    types_none: vec![CardType::Creature],
                    subtypes_any: vec!["arcane".into()],
                    colors_all: vec![ManaColor::Red],
                    ..Default::default()
                },
            },
            cardinality: Cardinality::EachMember,
            limit: Some(UsageLimit::OncePerTurnLiveIncarnation),
            intervening: None,
        };
        prowess.validate().unwrap();
        assert!(prowess.requires_v6());
        assert!(matches_spell_cast_facts(
            &prowess.timing,
            reference(1, 1),
            controller,
            &noncreature_spell,
        ));
        assert!(!matches_spell_cast_facts(
            &prowess.timing,
            reference(1, 1),
            controller,
            &creature_spell,
        ));
        assert!(!matches_spell_cast_facts(
            &prowess.timing,
            reference(1, 1),
            SeatId(1),
            &noncreature_spell,
        ));

        let self_cast = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::SpellCast {
                subject: SubjectRelation::Source,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Stack],
                    ..Default::default()
                },
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };
        self_cast.validate().unwrap();
        assert!(matches_spell_cast_facts(
            &self_cast.timing,
            reference(10, 1),
            controller,
            &noncreature_spell,
        ));
        assert!(!matches_spell_cast_facts(
            &self_cast.timing,
            reference(11, 1),
            controller,
            &noncreature_spell,
        ));

        let mut bad_zone = self_cast;
        if let Timing::SpellCast { predicate, .. } = &mut bad_zone.timing {
            predicate.zones = vec![Zone::Battlefield];
        }
        assert!(bad_zone.validate().is_err());
    }

    #[test]
    fn attack_leave_counter_and_intervening_validation_rules() {
        let battalion = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Attack {
                subject: AttackSubject::SelfWithMinAttackers { minimum: 3 },
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: Some(InterveningCondition::SourceCounterAtLeast {
                counter: "+1/+1".into(),
                minimum: 2,
            }),
        };
        battalion.validate().unwrap();
        assert!(battalion.requires_v6());

        let zero_battalion = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Attack {
                subject: AttackSubject::SelfWithMinAttackers { minimum: 0 },
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };
        assert!(zero_battalion.validate().is_err());

        let upkeep_no_counter = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Step {
                step: Step::Upkeep,
                player: StepPlayer::Controller(PlayerRelation::Controller),
            },
            cardinality: Cardinality::EachMember,
            limit: Some(UsageLimit::OncePerTurnLiveIncarnation),
            intervening: Some(InterveningCondition::SourceCounterAbsent {
                counter: "time".into(),
            }),
        };
        upkeep_no_counter.validate().unwrap();
        assert!(upkeep_no_counter.requires_v6());

        let mut bad_counter = upkeep_no_counter;
        bad_counter.intervening = Some(InterveningCondition::SourceCounterAtLeast {
            counter: "Time".into(),
            minimum: 1,
        });
        assert!(bad_counter.validate().is_err());

        let equipped_leave = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Zone {
                transition: ZoneTiming::Leave,
                subject: SubjectRelation::Any,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    ..Default::default()
                },
                token: None,
                mana_value_at_most: None,
                equipped: Some(true),
            },
            cardinality: Cardinality::EachMember,
            limit: Some(UsageLimit::OncePerTurnEventIncarnation),
            intervening: None,
        };
        equipped_leave.validate().unwrap();
        assert!(equipped_leave.requires_v6());

        let persist = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Zone {
                transition: ZoneTiming::Dies,
                subject: SubjectRelation::Source,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    ..Default::default()
                },
                token: None,
                mana_value_at_most: None,
                equipped: None,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: Some(InterveningCondition::SourceCounterAbsent {
                counter: "-1/-1".into(),
            }),
        };
        persist.validate().unwrap();
        assert!(persist.requires_v6());

        let saga_chapter = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::CounterPlaced {
                subject: SubjectRelation::Source,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    ..Default::default()
                },
                counter: Some("lore".into()),
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: Some(InterveningCondition::SourceCounterAtLeast {
                counter: "lore".into(),
                minimum: 2,
            }),
        };
        saga_chapter.validate().unwrap();
        assert!(saga_chapter.requires_v6());

        let constellation = normalize_shipped_entry(&TriggerEvent::Constellation).unwrap();
        constellation.validate().unwrap();
        assert_eq!(
            constellation.timing,
            Timing::Zone {
                transition: ZoneTiming::Enter,
                subject: SubjectRelation::Any,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: crate::game::artifacts::ControllerRelation::ContextController,
                    types_all: vec![CardType::Enchantment],
                    ..Default::default()
                },
                token: None,
                mana_value_at_most: None,
                equipped: None,
            }
        );
    }

    #[test]
    fn discard_counter_and_attachment_matchers_validate_and_filter() {
        let controller = SeatId(0);
        let observer = Observer {
            source: reference(1, 1),
            owner: controller,
            controller,
            zone: Zone::Battlefield,
        };
        let discard = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Discard {
                player: PlayerRelation::Opponent,
            },
            cardinality: Cardinality::EachMember,
            limit: Some(UsageLimit::OncePerTurnLiveIncarnation),
            intervening: None,
        };
        discard.validate().unwrap();
        assert!(discard.requires_v6());
        assert!(matches_discard(&discard, observer, SeatId(1)));
        assert!(!matches_discard(&discard, observer, controller));

        let counter_timing = Timing::CounterPlaced {
            subject: SubjectRelation::Source,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..Default::default()
            },
            counter: Some("+1/+1".into()),
        };
        let counter_sub = Subscription {
            source: SourceRoster::Battlefield,
            timing: counter_timing.clone(),
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };
        counter_sub.validate().unwrap();
        let subject_facts = creature(1, controller);
        assert!(matches_counter_placed(
            &counter_timing,
            reference(1, 2),
            controller,
            &subject_facts,
            "+1/+1",
            1,
        ));
        assert!(!matches_counter_placed(
            &counter_timing,
            reference(1, 2),
            controller,
            &subject_facts,
            "-1/-1",
            1,
        ));
        assert!(!matches_counter_placed(
            &counter_timing,
            reference(1, 2),
            controller,
            &subject_facts,
            "+1/+1",
            0,
        ));

        let attach_timing = Timing::AttachmentChanged {
            subject: SubjectRelation::Any,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..Default::default()
            },
            target_kind: AttachmentTargetKind::Permanent,
        };
        let attach_sub = Subscription {
            source: SourceRoster::Battlefield,
            timing: attach_timing.clone(),
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };
        attach_sub.validate().unwrap();
        assert!(matches_attachment_changed(
            &attach_timing,
            reference(2, 1),
            controller,
            &subject_facts,
            false,
        ));
        assert!(!matches_attachment_changed(
            &attach_timing,
            reference(2, 1),
            controller,
            &subject_facts,
            true,
        ));

        let life = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Life {
                recipient: PlayerRelation::Controller,
                direction: LifeDirection::Gain,
            },
            cardinality: Cardinality::EachMember,
            limit: Some(UsageLimit::OncePerTurnLiveIncarnation),
            intervening: None,
        };
        life.validate().unwrap();
        assert!(life.requires_v6());
    }

    #[test]
    fn put_into_graveyard_matches_noncreature_permanents_and_allows_counter_absent() {
        let controller = SeatId(0);
        let observer = Observer {
            source: reference(1, 2),
            owner: controller,
            controller,
            zone: Zone::Battlefield,
        };
        let subscription = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Zone {
                transition: ZoneTiming::PutIntoGraveyard,
                subject: SubjectRelation::Source,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    ..Default::default()
                },
                token: None,
                mana_value_at_most: None,
                equipped: None,
            },
            cardinality: Cardinality::EachMember,
            limit: Some(UsageLimit::OncePerTurnEventIncarnation),
            intervening: Some(InterveningCondition::SourceCounterAbsent {
                counter: "-1/-1".into(),
            }),
        };
        subscription.validate().unwrap();
        assert!(subscription.requires_v6());
        assert!(subscription.requires_v4());
        assert_eq!(subscription.window(), ObservationWindow::BeforeDeparture);

        let mut artifact = creature(1, controller);
        artifact.types = vec![CardType::Artifact];
        let members = [ZoneMember {
            event: EventId(40),
            origin: Zone::Battlefield,
            destination: Zone::Graveyard,
            before: Some(&artifact),
            arrival: None,
            token: false,
            mana_value: None,
            commander_owner: None,
            kicked_entry: false,
            equipped: None,
            sacrificed: false,
            participants: None,
            active_player: None,
        }];
        assert_eq!(
            match_zone_batch(
                &subscription,
                observer,
                ObservationWindow::BeforeDeparture,
                &members,
            )
            .unwrap(),
            vec![SubscriptionContext::Zone {
                members: vec![BoundMember {
                    event: EventId(40),
                    subject: reference(1, 2),
                }],
            }],
        );
        assert!(
            match_zone_batch(
                &subscription,
                observer,
                ObservationWindow::AfterCommit,
                &members,
            )
            .unwrap()
            .is_empty()
        );
    }

    #[test]
    fn v6_attack_block_and_zone_details_sacrificed_wire_shapes() {
        for subject in [
            AttackSubject::SourceAttackingMostLife,
            AttackSubject::SourceWithStrongerCoAttacker,
        ] {
            let sub = Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Attack { subject },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            };
            sub.validate().unwrap();
            assert!(sub.requires_v6());
            let decoded: Subscription =
                serde_json::from_value(serde_json::to_value(&sub).unwrap()).unwrap();
            assert_eq!(decoded, sub);
        }

        for subject in [
            BlockSubject::SourceBlocksOrBecomesBlocked,
            BlockSubject::SourceBecomesBlocked,
            BlockSubject::Any,
            BlockSubject::Controlled,
            BlockSubject::AttachedCreature,
        ] {
            let sub = Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Block { subject },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            };
            sub.validate().unwrap();
            assert!(sub.requires_v6());
            let decoded: Subscription =
                serde_json::from_value(serde_json::to_value(&sub).unwrap()).unwrap();
            assert_eq!(decoded, sub);
        }

        let v5_block = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Block {
                subject: BlockSubject::Source,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };
        assert!(!v5_block.requires_v6());
        assert!(v5_block.requires_v5());

        let legacy_details: ZoneDetails = serde_json::from_value(serde_json::json!({
            "before": null,
            "token": false,
            "mana_value": null
        }))
        .unwrap();
        assert!(!legacy_details.sacrificed);
        let default_json = serde_json::to_value(&legacy_details).unwrap();
        assert!(default_json.get("sacrificed").is_none());

        let mut sac_details = ZoneDetails::departure(None, None, false, None);
        sac_details.sacrificed = true;
        let sac_json = serde_json::to_value(&sac_details).unwrap();
        assert_eq!(sac_json["sacrificed"], serde_json::json!(true));
        let decoded_sac: ZoneDetails = serde_json::from_value(sac_json).unwrap();
        assert_eq!(decoded_sac, sac_details);
    }

    #[test]
    fn v6_new_timings_and_evolve_intervening_validate_and_gate() {
        let bf_predicate = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Creature],
            ..Default::default()
        };
        let stack_predicate = ObjectPredicate {
            zones: vec![Zone::Stack],
            ..Default::default()
        };
        let gy_predicate = ObjectPredicate {
            zones: vec![Zone::Graveyard],
            ..Default::default()
        };

        let turned_face_up = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::TurnedFaceUp {
                subject: SubjectRelation::Source,
                predicate: bf_predicate.clone(),
                actor: PlayerRelation::Controller,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };
        turned_face_up.validate().unwrap();
        assert!(turned_face_up.requires_v6());
        assert_eq!(turned_face_up.window(), ObservationWindow::AfterCommit);

        let sacrificed = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Sacrificed {
                subject: SubjectRelation::Other,
                predicate: bf_predicate.clone(),
                previous_controller: PlayerRelation::Controller,
                token: Some(false),
                during_own_turn: true,
            },
            cardinality: Cardinality::EachMember,
            limit: Some(UsageLimit::OncePerTurnEventIncarnation),
            intervening: None,
        };
        sacrificed.validate().unwrap();
        assert!(sacrificed.requires_v6());
        assert_eq!(sacrificed.window(), ObservationWindow::BeforeDeparture);

        let leave_gy = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::LeaveGraveyard {
                owner: PlayerRelation::Controller,
                predicate: gy_predicate,
                active_player_only: false,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };
        leave_gy.validate().unwrap();
        assert!(leave_gy.requires_v6());
        assert_eq!(leave_gy.window(), ObservationWindow::BeforeDeparture);

        let spell_or_copy = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::SpellCastOrCopy {
                subject: SubjectRelation::Any,
                predicate: stack_predicate,
                copies_only: true,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };
        spell_or_copy.validate().unwrap();
        assert!(spell_or_copy.requires_v6());
        assert_eq!(spell_or_copy.window(), ObservationWindow::AfterCommit);

        let block_pair = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::BlockPair {
                attacker: Some(ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    keywords_all: vec![crate::game::artifacts::Keyword::Flying],
                    ..Default::default()
                }),
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };
        block_pair.validate().unwrap();
        assert!(block_pair.requires_v6());
        assert_eq!(block_pair.window(), ObservationWindow::AfterCommit);

        let mut bad_block_pair = block_pair;
        if let Timing::BlockPair { attacker } = &mut bad_block_pair.timing {
            attacker.as_mut().unwrap().zones = vec![Zone::Stack];
        }
        assert!(bad_block_pair.validate().is_err());

        let evolve = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Zone {
                transition: ZoneTiming::Enter,
                subject: SubjectRelation::Other,
                predicate: bf_predicate,
                token: None,
                mana_value_at_most: None,
                equipped: None,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: Some(InterveningCondition::EvolveEntrantLarger),
        };
        evolve.validate().unwrap();
        assert!(evolve.requires_v6());
        assert!(evolve.requires_v4());

        let mut bad_evolve = evolve;
        if let Timing::Zone { subject, .. } = &mut bad_evolve.timing {
            *subject = SubjectRelation::Source;
        }
        assert!(bad_evolve.validate().is_err());
    }

    #[test]
    fn self_damage_allows_battlefield_count_intervening_conditions() {
        let count_quantity = QueryQuantity {
            domain: QueryDomain::Battlefield,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Artifact],
                ..Default::default()
            },
            reduction: QueryReduction::Count,
        };

        let combat_at_least = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::SelfCombatDamage {
                recipient: SelfCombatDamageRecipient::Player,
                opponents_only: false,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: Some(InterveningCondition::BattlefieldCountAtLeast {
                quantity: count_quantity.clone(),
                minimum: 3,
            }),
        };
        combat_at_least.validate().unwrap();
        assert!(combat_at_least.requires_v6());

        let any_at_most = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::SelfDamageDealt {
                recipient: DamageRecipientKind::Any,
                combat: None,
                opponents_only: false,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: Some(InterveningCondition::BattlefieldCountAtMost {
                quantity: count_quantity,
                maximum: 0,
            }),
        };
        any_at_most.validate().unwrap();
        assert!(any_at_most.requires_v6());

        let mut bad_intervening = combat_at_least;
        bad_intervening.intervening = Some(InterveningCondition::OpponentHasMoreLands);
        assert!(bad_intervening.validate().is_err());
    }

    #[test]
    fn sacrificed_and_leave_graveyard_match_zone_batch() {
        use super::super::event_context::ZoneChangeParticipants;

        let controller = SeatId(0);
        let opponent = SeatId(1);
        let observer = Observer {
            source: reference(1, 2),
            owner: controller,
            controller,
            zone: Zone::Battlefield,
        };
        let sacrificed_sub = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Sacrificed {
                subject: SubjectRelation::Other,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    ..Default::default()
                },
                previous_controller: PlayerRelation::Controller,
                token: Some(false),
                during_own_turn: true,
            },
            cardinality: Cardinality::EachMember,
            limit: Some(UsageLimit::OncePerTurnEventIncarnation),
            intervening: None,
        };
        sacrificed_sub.validate().unwrap();
        assert!(sacrificed_sub.requires_v6());
        assert_eq!(sacrificed_sub.window(), ObservationWindow::BeforeDeparture);

        let src_facts = creature(1, controller);
        let own_sac = creature(2, controller);
        let not_sac = creature(3, controller);
        let opp_sac = creature(4, opponent);
        let token_sac = creature(5, controller);
        let wrong_turn_sac = creature(6, controller);
        let sac_members = [
            ZoneMember {
                event: EventId(100),
                origin: Zone::Battlefield,
                destination: Zone::Graveyard,
                before: Some(&src_facts),
                arrival: None,
                token: false,
                mana_value: None,
                commander_owner: None,
                kicked_entry: false,
                equipped: None,
                sacrificed: true,
                participants: Some(ZoneChangeParticipants {
                    owner: controller,
                    controller,
                }),
                active_player: Some(controller),
            },
            ZoneMember {
                event: EventId(101),
                origin: Zone::Battlefield,
                destination: Zone::Graveyard,
                before: Some(&own_sac),
                arrival: None,
                token: false,
                mana_value: None,
                commander_owner: None,
                kicked_entry: false,
                equipped: None,
                sacrificed: true,
                participants: Some(ZoneChangeParticipants {
                    owner: opponent,
                    controller,
                }),
                active_player: Some(controller),
            },
            ZoneMember {
                event: EventId(102),
                origin: Zone::Battlefield,
                destination: Zone::Graveyard,
                before: Some(&not_sac),
                arrival: None,
                token: false,
                mana_value: None,
                commander_owner: None,
                kicked_entry: false,
                equipped: None,
                sacrificed: false,
                participants: Some(ZoneChangeParticipants {
                    owner: controller,
                    controller,
                }),
                active_player: Some(controller),
            },
            ZoneMember {
                event: EventId(103),
                origin: Zone::Battlefield,
                destination: Zone::Graveyard,
                before: Some(&opp_sac),
                arrival: None,
                token: false,
                mana_value: None,
                commander_owner: None,
                kicked_entry: false,
                equipped: None,
                sacrificed: true,
                participants: Some(ZoneChangeParticipants {
                    owner: opponent,
                    controller: opponent,
                }),
                active_player: Some(controller),
            },
            ZoneMember {
                event: EventId(104),
                origin: Zone::Battlefield,
                destination: Zone::Graveyard,
                before: Some(&token_sac),
                arrival: None,
                token: true,
                mana_value: None,
                commander_owner: None,
                kicked_entry: false,
                equipped: None,
                sacrificed: true,
                participants: Some(ZoneChangeParticipants {
                    owner: controller,
                    controller,
                }),
                active_player: Some(controller),
            },
            ZoneMember {
                event: EventId(105),
                origin: Zone::Battlefield,
                destination: Zone::Graveyard,
                before: Some(&wrong_turn_sac),
                arrival: None,
                token: false,
                mana_value: None,
                commander_owner: None,
                kicked_entry: false,
                equipped: None,
                sacrificed: true,
                participants: Some(ZoneChangeParticipants {
                    owner: controller,
                    controller,
                }),
                active_player: Some(opponent),
            },
        ];
        assert_eq!(
            match_zone_batch(
                &sacrificed_sub,
                observer,
                ObservationWindow::BeforeDeparture,
                &sac_members,
            )
            .unwrap(),
            vec![SubscriptionContext::Zone {
                members: vec![BoundMember {
                    event: EventId(101),
                    subject: reference(2, 2),
                }],
            }],
        );
        assert!(
            match_zone_batch(
                &sacrificed_sub,
                observer,
                ObservationWindow::AfterCommit,
                &sac_members,
            )
            .unwrap()
            .is_empty()
        );

        let leave_gy_sub = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::LeaveGraveyard {
                owner: PlayerRelation::Controller,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    types_all: vec![CardType::Creature],
                    ..Default::default()
                },
                active_player_only: true,
            },
            cardinality: Cardinality::OneOrMore,
            limit: None,
            intervening: None,
        };
        leave_gy_sub.validate().unwrap();
        assert!(leave_gy_sub.requires_v6());
        let mut gy_a = creature(10, controller);
        gy_a.zone = Zone::Graveyard;
        let mut gy_b = creature(11, controller);
        gy_b.zone = Zone::Graveyard;
        let mut gy_opp = creature(12, opponent);
        gy_opp.zone = Zone::Graveyard;
        let mut gy_unknown = creature(13, controller);
        gy_unknown.zone = Zone::Graveyard;
        let mut gy_other_turn = creature(14, controller);
        gy_other_turn.zone = Zone::Graveyard;
        let gy_members = [
            ZoneMember {
                event: EventId(200),
                origin: Zone::Graveyard,
                destination: Zone::Exile,
                before: Some(&gy_a),
                arrival: None,
                token: false,
                mana_value: None,
                commander_owner: None,
                kicked_entry: false,
                equipped: None,
                sacrificed: false,
                participants: Some(ZoneChangeParticipants {
                    owner: controller,
                    controller,
                }),
                active_player: Some(controller),
            },
            ZoneMember {
                event: EventId(201),
                origin: Zone::Graveyard,
                destination: Zone::Battlefield,
                before: Some(&gy_b),
                arrival: None,
                token: false,
                mana_value: None,
                commander_owner: None,
                kicked_entry: false,
                equipped: None,
                sacrificed: false,
                participants: Some(ZoneChangeParticipants {
                    owner: controller,
                    controller,
                }),
                active_player: Some(controller),
            },
            ZoneMember {
                event: EventId(202),
                origin: Zone::Graveyard,
                destination: Zone::Hand,
                before: Some(&gy_opp),
                arrival: None,
                token: false,
                mana_value: None,
                commander_owner: None,
                kicked_entry: false,
                equipped: None,
                sacrificed: false,
                participants: Some(ZoneChangeParticipants {
                    owner: opponent,
                    controller: opponent,
                }),
                active_player: Some(controller),
            },
            ZoneMember {
                event: EventId(203),
                origin: Zone::Graveyard,
                destination: Zone::Exile,
                before: Some(&gy_unknown),
                arrival: None,
                token: false,
                mana_value: None,
                commander_owner: None,
                kicked_entry: false,
                equipped: None,
                sacrificed: false,
                participants: None,
                active_player: Some(controller),
            },
            ZoneMember {
                event: EventId(204),
                origin: Zone::Graveyard,
                destination: Zone::Exile,
                before: Some(&gy_other_turn),
                arrival: None,
                token: false,
                mana_value: None,
                commander_owner: None,
                kicked_entry: false,
                equipped: None,
                sacrificed: false,
                participants: Some(ZoneChangeParticipants {
                    owner: controller,
                    controller,
                }),
                active_player: Some(opponent),
            },
        ];
        assert_eq!(
            match_zone_batch(
                &leave_gy_sub,
                observer,
                ObservationWindow::BeforeDeparture,
                &gy_members,
            )
            .unwrap(),
            vec![SubscriptionContext::Zone {
                members: vec![
                    BoundMember {
                        event: EventId(200),
                        subject: reference(10, 2),
                    },
                    BoundMember {
                        event: EventId(201),
                        subject: reference(11, 2),
                    },
                ],
            }],
        );
    }

    #[test]
    fn attack_attached_creature_and_one_or_more_controlled_validate_and_gate() {
        let attached = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Attack {
                subject: AttackSubject::AttachedCreature,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };
        attached.validate().unwrap();
        assert!(attached.requires_v6());
        let decoded: Subscription =
            serde_json::from_value(serde_json::to_value(&attached).unwrap()).unwrap();
        assert_eq!(decoded, attached);

        let batch_attack = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Attack {
                subject: AttackSubject::Controlled,
            },
            cardinality: Cardinality::OneOrMore,
            limit: None,
            intervening: None,
        };
        batch_attack.validate().unwrap();
        assert!(batch_attack.requires_v6());
        let decoded_batch: Subscription =
            serde_json::from_value(serde_json::to_value(&batch_attack).unwrap()).unwrap();
        assert_eq!(decoded_batch, batch_attack);

        for single_subject in [
            AttackSubject::Source,
            AttackSubject::ControlledAlone,
            AttackSubject::AttachedCreature,
            AttackSubject::SelfWithMinAttackers { minimum: 2 },
        ] {
            let invalid = Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Attack {
                    subject: single_subject,
                },
                cardinality: Cardinality::OneOrMore,
                limit: None,
                intervening: None,
            };
            assert!(invalid.validate().is_err());
        }
    }

    #[test]
    fn counter_removed_validates_round_trips_and_matches_last_only() {
        let controller = SeatId(0);
        let subject_facts = creature(1, controller);
        let vanishing_timing = Timing::CounterRemoved {
            subject: SubjectRelation::Source,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..Default::default()
            },
            counter: Some("time".into()),
            last_only: true,
        };
        let vanishing = Subscription {
            source: SourceRoster::Battlefield,
            timing: vanishing_timing.clone(),
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: Some(InterveningCondition::SourceCounterAbsent {
                counter: "time".into(),
            }),
        };
        vanishing.validate().unwrap();
        assert!(vanishing.requires_v6());
        assert!(vanishing.requires_v4());
        assert_eq!(vanishing.window(), ObservationWindow::AfterCommit);
        let json = serde_json::to_value(&vanishing).unwrap();
        assert_eq!(json["timing"]["last_only"], serde_json::json!(true));
        let restored: Subscription = serde_json::from_value(json).unwrap();
        assert_eq!(restored, vanishing);

        let any_removed: Subscription = serde_json::from_value(serde_json::json!({
            "source": "battlefield",
            "timing": {
                "kind": "counter_removed",
                "subject": "source",
                "predicate": {"zones": ["battlefield"]},
                "counter": "+1/+1"
            },
            "cardinality": "each_member"
        }))
        .unwrap();
        any_removed.validate().unwrap();
        let any_json = serde_json::to_value(&any_removed).unwrap();
        assert!(any_json["timing"].get("last_only").is_none());

        assert!(matches_counter_removed(
            &vanishing_timing,
            reference(1, 2),
            controller,
            &subject_facts,
            "time",
            1,
            0,
        ));
        assert!(matches_counter_removed(
            &vanishing_timing,
            reference(1, 2),
            controller,
            &subject_facts,
            "time",
            2,
            0,
        ));
        assert!(!matches_counter_removed(
            &vanishing_timing,
            reference(1, 2),
            controller,
            &subject_facts,
            "time",
            2,
            1,
        ));
        assert!(!matches_counter_removed(
            &vanishing_timing,
            reference(1, 2),
            controller,
            &subject_facts,
            "time",
            0,
            0,
        ));
        assert!(!matches_counter_removed(
            &vanishing_timing,
            reference(1, 2),
            controller,
            &subject_facts,
            "time",
            1,
            2,
        ));
        assert!(!matches_counter_removed(
            &vanishing_timing,
            reference(1, 2),
            controller,
            &subject_facts,
            "ice",
            1,
            0,
        ));
        assert!(matches_counter_removed(
            &any_removed.timing,
            reference(1, 2),
            controller,
            &subject_facts,
            "+1/+1",
            3,
            1,
        ));
        assert!(!matches_counter_removed(
            &any_removed.timing,
            reference(9, 2),
            controller,
            &subject_facts,
            "+1/+1",
            3,
            1,
        ));

        let mut bad_name = any_removed;
        if let Timing::CounterRemoved { counter, .. } = &mut bad_name.timing {
            *counter = Some("Time".into());
        }
        assert!(bad_name.validate().is_err());
    }

    #[test]
    fn graft_source_counter_at_least_allows_other_entry_only() {
        let graft = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Zone {
                transition: ZoneTiming::Enter,
                subject: SubjectRelation::Other,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    ..Default::default()
                },
                token: None,
                mana_value_at_most: None,
                equipped: None,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: Some(InterveningCondition::SourceCounterAtLeast {
                counter: "+1/+1".into(),
                minimum: 1,
            }),
        };
        graft.validate().unwrap();
        assert!(graft.requires_v6());
        assert!(graft.requires_v4());

        let mut absent_on_other_enter = graft.clone();
        absent_on_other_enter.intervening = Some(InterveningCondition::SourceCounterAbsent {
            counter: "+1/+1".into(),
        });
        assert!(absent_on_other_enter.validate().is_err());

        let mut on_other_dies = graft.clone();
        if let Timing::Zone { transition, .. } = &mut on_other_dies.timing {
            *transition = ZoneTiming::Dies;
        }
        assert!(on_other_dies.validate().is_err());

        let mut on_any_enter = graft;
        if let Timing::Zone { subject, .. } = &mut on_any_enter.timing {
            *subject = SubjectRelation::Any;
        }
        assert!(on_any_enter.validate().is_err());
    }

    #[test]
    fn attack_allows_battlefield_count_intervening_conditions() {
        let count_quantity = QueryQuantity {
            domain: QueryDomain::Battlefield,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Artifact],
                ..Default::default()
            },
            reduction: QueryReduction::Count,
        };

        let attack_at_least = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Attack {
                subject: AttackSubject::Source,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: Some(InterveningCondition::BattlefieldCountAtLeast {
                quantity: count_quantity.clone(),
                minimum: 3,
            }),
        };
        attack_at_least.validate().unwrap();
        assert!(attack_at_least.requires_v6());

        let attack_at_most = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Attack {
                subject: AttackSubject::Source,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: Some(InterveningCondition::BattlefieldCountAtMost {
                quantity: count_quantity,
                maximum: 0,
            }),
        };
        attack_at_most.validate().unwrap();
        assert!(attack_at_most.requires_v6());

        let mut bad_quantity = attack_at_least;
        bad_quantity.intervening = Some(InterveningCondition::BattlefieldCountAtLeast {
            quantity: QueryQuantity {
                domain: QueryDomain::Graveyard {
                    scope: crate::game::artifacts::quantity::ZoneScope::Controller,
                },
                predicate: ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    ..Default::default()
                },
                reduction: QueryReduction::Count,
            },
            minimum: 1,
        });
        assert!(bad_quantity.validate().is_err());

        let mut wrong_domain_attack = attack_at_most;
        wrong_domain_attack.intervening = Some(InterveningCondition::OpponentHasMoreLands);
        assert!(wrong_domain_attack.validate().is_err());
    }

    #[test]
    fn self_enter_allows_battlefield_count_intervening_conditions() {
        use crate::game::artifacts::{ControllerRelation, PowerBound};

        let self_enter = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Zone {
                transition: ZoneTiming::Enter,
                subject: SubjectRelation::Source,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    ..Default::default()
                },
                token: None,
                mana_value_at_most: None,
                equipped: None,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };

        let controlled_artifacts = QueryQuantity {
            domain: QueryDomain::Battlefield,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                types_all: vec![CardType::Artifact],
                ..Default::default()
            },
            reduction: QueryReduction::Count,
        };

        // Positive: Metalcraft (3+ artifacts) on self-enter.
        let mut metalcraft = self_enter.clone();
        metalcraft.intervening = Some(InterveningCondition::BattlefieldCountAtLeast {
            quantity: controlled_artifacts.clone(),
            minimum: 3,
        });
        metalcraft.validate().unwrap();
        assert!(metalcraft.requires_v6());
        assert!(!metalcraft.requires_v5());

        // Positive: BattlefieldCountAtMost on self-enter.
        let mut at_most = self_enter.clone();
        at_most.intervening = Some(InterveningCondition::BattlefieldCountAtMost {
            quantity: controlled_artifacts.clone(),
            maximum: 0,
        });
        at_most.validate().unwrap();
        assert!(at_most.requires_v6());
        assert!(!at_most.requires_v5());

        // Positive: existing self-entry power-count shape stays valid under v6.
        let mut power_count = self_enter.clone();
        power_count.intervening = Some(InterveningCondition::BattlefieldCountAtLeast {
            quantity: QueryQuantity {
                domain: QueryDomain::Battlefield,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: ControllerRelation::ContextController,
                    types_all: vec![CardType::Creature],
                    power: Some(PowerBound::AtLeast(4)),
                    ..Default::default()
                },
                reduction: QueryReduction::Count,
            },
            minimum: 1,
        });
        power_count.validate().unwrap();
        assert!(power_count.requires_v6());
        assert!(!power_count.requires_v5());

        // Negative: non-Source subjects rejected on Enter.
        let mut other_enter = metalcraft.clone();
        if let Timing::Zone { subject, .. } = &mut other_enter.timing {
            *subject = SubjectRelation::Other;
        }
        assert!(other_enter.validate().is_err());

        let mut any_enter = at_most.clone();
        if let Timing::Zone { subject, .. } = &mut any_enter.timing {
            *subject = SubjectRelation::Any;
        }
        assert!(any_enter.validate().is_err());

        // Negative: non-Enter transitions rejected for BattlefieldCount intervening.
        let mut self_dies = metalcraft.clone();
        if let Timing::Zone { transition, .. } = &mut self_dies.timing {
            *transition = ZoneTiming::Dies;
        }
        assert!(self_dies.validate().is_err());

        let mut self_leave = at_most.clone();
        if let Timing::Zone { transition, .. } = &mut self_leave.timing {
            *transition = ZoneTiming::Leave;
        }
        assert!(self_leave.validate().is_err());

        // Negative: non-Battlefield query domain rejected.
        let mut bad_domain = self_enter.clone();
        bad_domain.intervening = Some(InterveningCondition::BattlefieldCountAtLeast {
            quantity: QueryQuantity {
                domain: QueryDomain::Graveyard {
                    scope: crate::game::artifacts::quantity::ZoneScope::Controller,
                },
                predicate: ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    ..Default::default()
                },
                reduction: QueryReduction::Count,
            },
            minimum: 1,
        });
        assert!(bad_domain.validate().is_err());

        // Negative: negative bound rejected.
        let mut bad_bound = self_enter;
        bad_bound.intervening = Some(InterveningCondition::BattlefieldCountAtLeast {
            quantity: controlled_artifacts,
            minimum: -1,
        });
        assert!(bad_bound.validate().is_err());
    }

    #[test]
    fn source_roster_command_maps_to_command_zone_and_requires_v6() {
        assert_eq!(SourceRoster::Battlefield.zone(), Zone::Battlefield);
        assert_eq!(SourceRoster::Graveyard.zone(), Zone::Graveyard);
        assert_eq!(SourceRoster::Command.zone(), Zone::Command);

        let encoded = serde_json::to_string(&SourceRoster::Command).unwrap();
        assert_eq!(encoded, "\"command\"");
        let decoded: SourceRoster = serde_json::from_str(&encoded).unwrap();
        assert_eq!(decoded, SourceRoster::Command);

        let spell_cast_command = Subscription {
            source: SourceRoster::Command,
            timing: Timing::SpellCast {
                subject: SubjectRelation::Any,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Stack],
                    ..Default::default()
                },
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };
        assert!(spell_cast_command.requires_v6());
        assert!(spell_cast_command.validate().is_ok());

        let mut step_sub = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Step {
                step: Step::Upkeep,
                player: StepPlayer::Owner,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };
        assert!(!step_sub.requires_v6());
        step_sub.source = SourceRoster::Graveyard;
        assert!(!step_sub.requires_v6());
        step_sub.source = SourceRoster::Command;
        assert!(step_sub.requires_v6());
        assert!(step_sub.validate().is_ok());
    }
}
