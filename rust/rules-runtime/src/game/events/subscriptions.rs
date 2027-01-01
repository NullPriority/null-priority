//! Shape-checked event subscriptions over the single committed event stream.

use super::{EventError, EventId, LibraryActionKind, TapManaScope};
use crate::game::artifacts::quantity::{
    ConditionSubject, PublicCondition, QueryDomain, QueryQuantity, QueryReduction,
};
use crate::game::artifacts::trigger::{LifeDirection, PlayerRelation};
use crate::game::artifacts::{
    AbilityId, CardType, Catalog, ManaColor, ObjectPredicate, TriggerEvent,
};
use crate::game::layers::predicates::matches_with_state;
use crate::game::layers::{
    CharacteristicFacts, MatchContext, ReadStage, matches, public_condition_holds, read_quantity,
};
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
    Exile,
}

impl SourceRoster {
    pub(in crate::game) fn zone(self) -> Zone {
        match self {
            Self::Battlefield => Zone::Battlefield,
            Self::Graveyard => Zone::Graveyard,
            Self::Command => Zone::Command,
            Self::Exile => Zone::Exile,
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
    SourceNotBlocking,
    ControlledByEnchantedPlayer,
}

impl SubjectRelation {
    pub(super) fn matches(self, source: ObjectRef, subject: ObjectRef) -> bool {
        match self {
            Self::Any => true,
            Self::Source => source == subject,
            Self::Other => source != subject,
            Self::OwnedCommander | Self::SourceNotBlocking | Self::ControlledByEnchantedPlayer => false,
        }
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ZoneTiming {
    Enter,
    EnterGraveyard,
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
            Self::Enter | Self::EnterGraveyard => ObservationWindow::AfterCommit,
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
    AttachedPermanentController {
        #[serde(default, skip_serializing_if = "Option::is_none")]
        required_type: Option<CardType>,
    },
    AttachedPlayer,
    ChosenOpponent,
}

impl StepPlayer {
    fn matches(self, observer: Observer, active: SeatId) -> bool {
        match self {
            Self::Controller(relation) => relation.matches(observer.controller, active),
            Self::Owner => observer.owner == active,
            Self::AttachedPermanentController { .. }
            | Self::AttachedPlayer
            | Self::ChosenOpponent => false,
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
    /// The trigger remains repeatable. A committed affirmative reply consumes usage.
    OncePerTurnOptionalResult,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum Timing {
    DayNightChanged,
    FirstInvestigation,
    ChosenTypeEntry { recipient: ChosenTypeEntryRecipient },
    LandEnteredOutsideOwnHand,
    CastOutsideOwnHand,
    CastFromExile,
    OwnedAttackingSubtypeDeath { subtypes: Vec<String> },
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
    /// Additive v6 variant extending `Zone` with optional origin, destination,
    /// and active-player filters while preserving `Timing::Zone` backwards compatibility.
    ZoneFiltered {
        transition: ZoneTiming,
        subject: SubjectRelation,
        predicate: ObjectPredicate,
        token: Option<bool>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        mana_value_at_most: Option<u32>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        equipped: Option<bool>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        from_zone: Option<Zone>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        exclude_from_zone: Option<Zone>,
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        to_zones: Vec<Zone>,
        #[serde(default)]
        active_player_only: bool,
    },
    Step {
        step: Step,
        player: StepPlayer,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        only_first_postcombat_main: bool,
    },
    AttachedPlayerDraw,
    AttachedOpponentDraw,
    ActivePlayerSecondDraw,
    OpponentDrawExceptFirstDrawStep,
    OpponentOffTurnDraw,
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
    /// CR 509.1h: Triggered when an attacking creature has no blockers assigned (distinct from `Attack`).
    Unblocked {
        subject: AttackSubject,
    },
    Block {
        subject: BlockSubject,
    },
    BecomesBlocked {
        subject: BecomesBlockedSubject,
    },
    /// CR 509.1h: Triggered once per matching blocker declared against source attacker.
    BecomesBlockedBy {
        #[serde(default, skip_serializing_if = "Option::is_none")]
        blocker: Option<ObjectPredicate>,
    },
    BlockPair {
        #[serde(default, skip_serializing_if = "Option::is_none")]
        attacker: Option<ObjectPredicate>,
    },
    BlockCounterpartPair {
        #[serde(default, skip_serializing_if = "Option::is_none")]
        counterpart: Option<ObjectPredicate>,
    },
    EquippedCombatDamageToPlayer,
    EquippedBlockedByCreature,
    GoadedCombatDamageToOpponent,
    SourceReceivesCombatDamage,
    ControlledCombatDamageToPlayer {
        #[serde(default, skip_serializing_if = "Option::is_none")]
        excluded_subtype: Option<String>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        required_subtype: Option<String>,
    },
    SelfCombatDamage {
        recipient: SelfCombatDamageRecipient,
        #[serde(default)]
        opponents_only: bool,
    },
    SpellCast {
        subject: SubjectRelation,
        predicate: ObjectPredicate,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        from_zone: Option<Zone>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        exclude_from_zone: Option<Zone>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        qualified_spell_cast_number: Option<u32>,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        creature_target_controllers: bool,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        kicked: bool,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        matches_source_chosen_color: bool,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        creature_target_controlled_by_source: bool,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        increment_paid_mana_exceeds_source_size: bool,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        zero_mana_spent: bool,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        no_colored_mana_spent: bool,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        paid_with_treasure_mana: bool,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        own_turn: bool,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        off_turn: bool,
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        phases: Vec<super::EventTimePhase>,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        matches_source_chosen_creature_type: bool,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        has_adventure: bool,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        min_mana_spent: Option<u32>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        qualified_spell_cast_number_ne: Option<u32>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        cast_mana_value_matches_source_counter: Option<String>,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        cast_mana_value_exceeds_source_controller_experience: bool,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        opposing_noncreature_cast_below_source_power: bool,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        cast_paid_mana_exceeds_source_power: bool,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        source_attacking_at_controller_cast: bool,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        controller_cast_creature_spell_power_min: Option<u32>,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        has_x_cost: bool,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        caster_x_cost_spell_number: Option<u32>,
    },
    Expend {
        threshold: u32,
    },
    SpellCastOrCopy {
        subject: SubjectRelation,
        predicate: ObjectPredicate,
        #[serde(default)]
        copies_only: bool,
    },
    Transformed { predicate: ObjectPredicate },
    SourceTransformedInto { name: String },
    Renowned { self_only: bool },
    TokensCreated {
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        creatures_only: bool,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        first_this_turn: bool,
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
        #[serde(default, skip_serializing_if = "Option::is_none")]
        destination: Option<Zone>,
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
    PermanentAbilityActivated {
        player: PlayerRelation,
        types_any: Vec<CardType>,
    },
    /// CR 702.29a: Triggered when this card is cycled (distinct from `Discard`).
    Cycled,
    /// CR 702.29a: Battlefield observer triggered when a matching player cycles a card (distinct from `Discard` and self `Cycled`).
    CardCycled {
        #[serde(default)]
        player: PlayerRelation,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        exclude_self: bool,
    },
    /// DSK Room door unlock: triggered when a Room controlled by `actor` becomes fully unlocked.
    RoomFullyUnlocked {
        #[serde(default)]
        actor: PlayerRelation,
    },
    /// CR 601.2c / 602.2b / 603.3d: triggered when a matching object becomes the target of a matching spell or ability.
    BecameTarget {
        subject: BecameTargetSubject,
        #[serde(default)]
        stack_controller: PlayerRelation,
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        stack_kinds: Vec<StackKindFilter>,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        first_time_each_turn: bool,
    },
    /// CR 700.13: triggered when a qualifying player commits a crime.
    CommittedCrime {
        #[serde(default)]
        actor: PlayerRelation,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        during_controller_turn: bool,
    },
    Life {
        recipient: PlayerRelation,
        direction: LifeDirection,
    },
    LifeGain {
        scope: LifeGainScope,
    },
    DungeonCompleted,
    ControllerRolledDice,
    ControllerActivatedLoyalty,
    CounterPlaced {
        subject: SubjectRelation,
        predicate: ObjectPredicate,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        counter: Option<String>,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        per_counter: bool,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        threshold: Option<u32>,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        actor_controller: bool,
    },
    CounterRemoved {
        subject: SubjectRelation,
        predicate: ObjectPredicate,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        counter: Option<String>,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        last_only: bool,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        exile_source: bool,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        owner_only: bool,
    },
    AttachmentChanged {
        subject: SubjectRelation,
        predicate: ObjectPredicate,
        target_kind: AttachmentTargetKind,
    },
    /// CR 702.110b/c: fires when the source creature exploits a creature.
    /// Distinct from `Timing::Sacrificed` and `ZoneTiming::Dies`.
    SelfExploited,
    /// CR 701.31a: Triggered when this permanent becomes monstrous
    /// (transitions from `!monstrous` to `monstrous`).
    SelfBecameMonstrous,
    /// CR 701.39: Triggered when this permanent is exerted via the exact
    /// linked optional attack cost `linked_program`.
    SelfExerted {
        linked_program: String,
    },
    /// The reflexive trigger additionally binds the paid instance by its program.
    SelfEnlisted { reflexive: bool },
    /// CR 305.1: dedicated committed land-play observer subscription.
    LandPlayed {
        #[serde(default)]
        player: PlayerRelation,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        exclude_self: bool,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        legendary_only: bool,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        from_zone: Option<Zone>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        exclude_from_zone: Option<Zone>,
    },
    Echo,
    KickedEntry,
    /// CR 702.175 Offspring / CR 702.157 Squad paid self-entry trigger.
    FaceDownEntry { predicate: ObjectPredicate },
    PaidEntryCopyEntry {
        instance_id: String,
    },
    /// CR 603.8: state-triggered ability that fires while a public state condition holds.
    StateCondition {
        condition: PublicCondition,
    },
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum PlayerAttackedAttacker {
    Any,
    Controller,
    Opponent,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum PlayerAttackedDefender {
    AnyPlayer,
    InitiativeHolder,
    ControllerOrPlaneswalker,
    OpponentWithMoreLife,
    Controller,
    Opponent,
    AttachedPlayer,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum AttackSubject {
    Source,
    OwnedCommander,
    EquippedCreature,
    AttachedCreature,
    SealedAttachedCreature,
    SourceOrAttachedCreature,
    Controlled,
    ControlledAlone,
    SelfWithMinAttackers { minimum: u32 },
    SourceAttackingMostLife,
    SourceFirstAttackAtMostLife,
    SourceWithStrongerCoAttacker,
    ControlledWithMinAttackers { minimum: u8 },
    SourceWithMinTotalPower { minimum: u32 },
    SourceAttackingAlone,
    SourceAttackingOpponentWithMostLife,
    AttachedAttackingAlone,
    DefendingRecipient { opponent_only: bool },
    DirectPlayerAttack {
        opponent_only: bool,
        minimum_power: Option<i32>,
        has_counter: bool,
    },
    SourceAttackingBattle,
    TwoLegendaryAttackers,
    TwoFlyingAttackers,
    DefendingPlayerOrPlaneswalker,
    QualifiedControlled { predicate: ObjectPredicate },
    ControlledChosenType,
    QualifiedControlledAlone { predicate: ObjectPredicate },
    /// One representative per attacked player among matching controlled attackers.
    QualifiedPlayerBatch { predicate: ObjectPredicate },
    QualifiedBatch { predicate: ObjectPredicate, controller_only: bool },
    /// First member of a controlled declaration matching a sealed creature filter.
    QualifiedDeclaration { predicate: ObjectPredicate, minimum: u32 },
    /// First qualifying attacker per distinct player or planeswalker actually attacked.
    QualifiedPlayerOrPlaneswalker { predicate: ObjectPredicate },
    /// An entire declared cohort attacking one opponent or one of their planeswalkers.
    OpponentAttackRecipientGroup,
    SourceSaddled,
    ControlledFirstCombat { minimum: u8 },
    AttachedFirstCombat,
    SourceFirstDeclaredAttackThisTurn,
    AttackingAttachedPlayer,
    AttachedWithMinAttackers { minimum: u8 },
    SelfWithLegendaryCoAttacker,
    SourceOrControlledCommanderAlone,
    SourceOrControlledCommander,
    SelfWithoutOtherControlledSubtype { subtype: String },
    PlayerAttacked {
        attacker: PlayerAttackedAttacker,
        defender: PlayerAttackedDefender,
        min_attackers: u32,
        per_player: bool,
    },
    /// CR 508.3c / CR 508.3d: fires once per attack declaration when a matching
    /// player declares at least `min_attackers` total attacking creatures
    /// regardless of defending player, planeswalker, or battle.
    PlayerAttacks {
        attacker: PlayerAttackedAttacker,
        min_attackers: u32,
    },
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum BlockSubject {
    Source,
    SourceBlocksOrBecomesBlocked,
    SourceBecomesBlocked,
    Any,
    Controlled,
    ControlledWithKeyword { keyword: crate::game::artifacts::Keyword },
    AttachedCreature,
    AttachedBlocker,
}

/// Subject scope for per-attacker `creature.becomes_blocked` triggers (CR 509.1h).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum BecomesBlockedSubject {
    Source,
    Controlled,
    AttachedCreature,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum SelfCombatDamageRecipient {
    Player,
    PlayerOrBattle,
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
    PlayerOrBattle,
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
            Self::PlayerOrBattle => target_is_player || target_is_battle,
            Self::PlayerOrPlaneswalker => target_is_player || target_is_planeswalker,
            Self::PlayerOrPlaneswalkerOrBattle => {
                target_is_player || target_is_planeswalker || target_is_battle
            }
        }
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum StackKindFilter {
    Spell,
    SpellCopy,
    ActivatedAbility,
    ActivatedAbilityCopy,
    TriggeredAbility,
    TriggeredAbilityCopy,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case")]
pub enum BecameTargetSubject {
    Source,
    AttachedObject,
    Predicate {
        #[serde(default)]
        exclude_source: bool,
        predicate: ObjectPredicate,
    },
    AnyOf {
        branches: Vec<BecameTargetSubject>,
    },
}

impl BecameTargetSubject {
    fn validate(&self) -> Result<(), EventError> {
        match self {
            Self::Source | Self::AttachedObject => Ok(()),
            Self::Predicate { predicate, .. } => {
                if predicate.zones.as_slice() != [Zone::Battlefield] {
                    return Err(EventError::Unsupported(
                        "became-target predicate must target battlefield",
                    ));
                }
                predicate.validate().map_err(EventError::Dependency)
            }
            Self::AnyOf { branches } => {
                if branches.is_empty() {
                    return Err(EventError::Unsupported(
                        "became-target any_of subject must not be empty",
                    ));
                }
                for branch in branches {
                    branch.validate()?;
                }
                Ok(())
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
    SurveilPlayer,
    FirstSurveilPlayer,
    ConnivingCreatureController,
    ScryOrSurveilPlayer,
    ExploringCreatureController,
    ExploringCreatureControllerLand,
    ExploringCreatureControllerNonland,
    Searcher,
    SearchedOwner,
    OwnLibrarySearcher,
}

impl LibraryTiming {
    pub(super) fn actor(
        self,
        actor: SeatId,
        owner: SeatId,
        action: LibraryActionKind,
    ) -> Option<SeatId> {
        match (self, action) {
            (Self::ScryPlayer | Self::ScryOrSurveilPlayer, LibraryActionKind::Scry { .. })
            | (Self::SurveilPlayer | Self::FirstSurveilPlayer | Self::ScryOrSurveilPlayer, LibraryActionKind::Surveil { .. }) => {
                Some(owner)
            }
            (Self::ExploringCreatureController, LibraryActionKind::Explore { creature: true, .. })
            | (Self::ExploringCreatureControllerLand, LibraryActionKind::Explore {
                creature: true, revealed_land: true, ..
            })
            | (Self::ExploringCreatureControllerNonland, LibraryActionKind::Explore {
                creature: true, revealed_nonland: true, ..
            })
            | (Self::ConnivingCreatureController, LibraryActionKind::Connive { creature: true, .. }) => Some(actor),
            (Self::Searcher, LibraryActionKind::Search { searched: true, .. }) => Some(actor),
            (Self::SearchedOwner, LibraryActionKind::Search { searched: true, .. }) => Some(owner),
            (Self::OwnLibrarySearcher, LibraryActionKind::Search { searched: true, .. })
                if actor == owner => Some(actor),
            _ => None,
        }
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum LifeGainScope {
    FirstForController,
    FirstOnControllerTurn,
    Opponent,
}

#[cfg(test)]
#[test]
fn library_action_timing_separates_surveil_from_scry_and_mill() {
    let seat = SeatId(1);
    let scry = LibraryActionKind::Scry { requested: 2, looked: 0, bottom: 0 };
    let surveil = LibraryActionKind::Surveil { requested: 2, looked: 2, graveyard: 0 };
    let mill = LibraryActionKind::Mill { requested: 2, milled: 2 };
    assert_eq!(LibraryTiming::SurveilPlayer.actor(seat, seat, scry), None);
    assert_eq!(LibraryTiming::ScryPlayer.actor(seat, seat, surveil), None);
    assert_eq!(LibraryTiming::SurveilPlayer.actor(seat, seat, surveil), Some(seat));
    for action in [scry, surveil] {
        assert_eq!(LibraryTiming::ScryOrSurveilPlayer.actor(seat, seat, action), Some(seat));
    }
    assert_eq!(LibraryTiming::ScryOrSurveilPlayer.actor(seat, seat, mill), None);
}

#[cfg(test)]
#[test]
fn own_library_search_observes_the_committed_searcher_only() {
    let searcher = SeatId(1);
    let other = SeatId(2);
    let action = LibraryActionKind::Search { searched: true, moved: 0, shuffled: true };
    let timing = LibraryTiming::OwnLibrarySearcher;
    assert_eq!(timing.actor(searcher, searcher, action), Some(searcher));
    assert_eq!(timing.actor(searcher, other, action), None);
    let skipped = LibraryActionKind::Search { searched: false, moved: 0, shuffled: true };
    assert_eq!(timing.actor(searcher, searcher, skipped), None);
    assert_eq!(serde_json::from_str::<LibraryTiming>(&serde_json::to_string(&timing).unwrap()).unwrap(), timing);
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

/// Who cast the spell that became the source permanent.
#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CasterScope {
    #[default]
    Any,
    Controller,
    Opponent,
}

impl CasterScope {
    pub(super) fn matches(self, controller: SeatId, caster: SeatId) -> bool {
        match self {
            Self::Any => true,
            Self::Controller => caster == controller,
            Self::Opponent => caster != controller,
        }
    }
}

/// Conditions whose subject is one committed zone member. Mutable
/// comparisons are evaluated again when the corresponding trigger resolves.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum EntryComparison {
    OtherGreaterPower,
    ControlledOneOne,
    TwoOtherCreatures,
    SelfOrControlledHigherToughness,
    SelfOrControlledNonhandCast,
    OtherUncastNontoken,
    ControlledNontokenNotCastFromOwnHand,
}

impl EntryComparison {
    pub fn subscription(self) -> Subscription {
        use crate::game::artifacts::ControllerRelation;
        let mut predicate = ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() };
        let mut subject = SubjectRelation::Any;
        let mut token = None;
        match self {
            Self::ControlledOneOne | Self::OtherGreaterPower | Self::OtherUncastNontoken => {
                predicate.types_all.push(CardType::Creature);
                predicate.controller = ControllerRelation::ContextController;
                if self != Self::ControlledOneOne { subject = SubjectRelation::Other; }
                if self == Self::OtherUncastNontoken { token = Some(false); }
            }
            Self::ControlledNontokenNotCastFromOwnHand => {
                predicate.types_all.push(CardType::Creature);
                predicate.controller = ControllerRelation::ContextController;
                token = Some(false);
            }
            Self::TwoOtherCreatures => predicate.types_all.push(CardType::Creature),
            Self::SelfOrControlledHigherToughness | Self::SelfOrControlledNonhandCast => {}
        }
        Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Zone {
                transition: ZoneTiming::Enter, subject, predicate, token, mana_value_at_most: None, equipped: None,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: Some(InterveningCondition::EntryComparison { comparison: self }),
        }
    }
}

/// Population sampled at trigger discovery and again before resolution, after an exact cast.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum EntryCastPopulation {
    OtherBattlefieldCreatures { minimum: u32 },
    ControllerGraveyardSubtypes { minimum: u32, subtypes: Vec<String> },
}

/// Public facts admitted for a Case's own end-step solve check.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", tag = "kind", deny_unknown_fields)]
pub enum CaseSolveCondition {
    InstantOrSorcerySpellsCast { minimum: u16 },
    LifeGained { minimum: u16 },
    ControlledLands { minimum: u16 },
    ControlledArtifacts { minimum: u16 },
    ControlledDetectives { minimum: u16 },
    ControlledCreaturePower { minimum: u16 },
    DistinctCreaturesAttacked { minimum: u16 },
    ControlledPermanentColors { minimum: u8 },
}

impl CaseSolveCondition {
    pub fn is_valid(self) -> bool {
        match self {
            Self::ControlledPermanentColors { minimum } => (1..=5).contains(&minimum),
            Self::InstantOrSorcerySpellsCast { minimum }
            | Self::LifeGained { minimum }
            | Self::ControlledLands { minimum }
            | Self::ControlledArtifacts { minimum }
            | Self::ControlledDetectives { minimum }
            | Self::ControlledCreaturePower { minimum }
            | Self::DistinctCreaturesAttacked { minimum } => minimum > 0,
        }
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", tag = "kind", deny_unknown_fields)]
pub enum InterveningCondition {
    OpponentHasMoreLands,
    EnteringOpponentHasMoreLands,
    EnteringOpponentHadOtherLand,
    ControllerHasMoreCardsThanEachOpponent,
    AnyOpponentHasEmptyHand,
    ControllerPutCounterOnCreatureThisTurn,
    SoulbondOwnEntry,
    SoulbondOtherEntry,
    EntrantNameAbsent,
    OtherEnteredLandSubtypeCount { subtype: String, minimum: i32 },
    EvolveEntrantLarger,
    EntryComparison { comparison: EntryComparison },
    ControllerOwnMainPhase,
    SourceNotRenowned,
    SourceRenowned,
    ToSolveEmptyHand,
    ToSolveGraveyardCount { minimum: u16 },
    ToSolveCase { condition: CaseSolveCondition },
    CaseSolved,
    SourceInZone {
        zone: Zone,
    },
    SourceHasTypes {
        zone: Zone,
        types_all: Vec<CardType>,
    },
    SourceEntryCastPopulation { population: EntryCastPopulation },
    SourceEntryCast {
        #[serde(default, skip_serializing_if = "Option::is_none")]
        origin: Option<Zone>,
        #[serde(default)]
        caster: CasterScope,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        spent_color: Option<ManaColor>,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        paid_treasure: bool,
    },
    /// Read X from the exact cast that became this permanent.
    RavenousEntry,
    /// The canonical "tribute" link was declined on this arrival.
    TributeUnpaid,
    SourceMadnessPaid,
    SourceEvoked,
    SourceSurgePaid,
    SourceGiftPromised,
    SourceEntryDeclaredCastCost {
        instance_ids: Vec<String>,
    },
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
    Public {
        condition: PublicCondition,
    },
}

pub(super) fn exact_source_attack_power(condition: &PublicCondition) -> Option<i32> {
    use crate::game::artifacts::quantity::EffectiveStat;
    let PublicCondition::All { conditions } = condition else { return None; };
    let [PublicCondition::ObjectMatches { subject: ConditionSubject::Source, predicate },
        PublicCondition::QuantityAtLeast { subject: ConditionSubject::Source, quantity, minimum }] =
        conditions.as_slice() else { return None; };
    (*minimum > 0 && *predicate == (ObjectPredicate { zones: vec![Zone::Battlefield],
        types_all: vec![CardType::Creature], ..ObjectPredicate::default() })
        && *quantity == (QueryQuantity { domain: QueryDomain::SourceStat { characteristic: EffectiveStat::Power },
            predicate: ObjectPredicate::default(), reduction: QueryReduction::Count })).then_some(*minimum)
}

fn exact_opponent_creature_power_exists(condition: &PublicCondition) -> Option<&QueryQuantity> {
    use crate::game::artifacts::object_predicate::{ControllerRelation, PowerBound};
    let PublicCondition::QuantityAtLeast { subject: ConditionSubject::Source, quantity, minimum: 1 } =
        condition else { return None; };
    let power = quantity.predicate.power?;
    let expected = ObjectPredicate { zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
        controller: ControllerRelation::Opponent, power: Some(power), ..ObjectPredicate::default() };
    (matches!(power, PowerBound::AtLeast(_)) && quantity.domain == QueryDomain::Battlefield
        && quantity.reduction == QueryReduction::Count && quantity.predicate == expected).then_some(quantity)
}

fn validate_public_intervening(condition: &PublicCondition) -> Result<(), EventError> {
    condition.validate().map_err(EventError::Dependency)?;
    match condition {
        // Negating a condition cannot grant access to a forbidden context.
        PublicCondition::Not { condition } => validate_public_intervening(condition),
        PublicCondition::ObjectMatches { subject, predicate } => {
            if *subject != ConditionSubject::Source {
                return Err(EventError::Unsupported(
                    "intervening public condition cannot bind a recipient",
                ));
            }
            if predicate.needs_completed_facts() {
                return Err(EventError::Unsupported(
                    "intervening public condition cannot read completed characteristics",
                ));
            }
            Ok(())
        }
        PublicCondition::QuantityAtLeast {
            subject,
            quantity,
            minimum,
        } => {
            if *subject == ConditionSubject::Recipient || *minimum < 0 {
                return Err(EventError::Unsupported(
                    "intervening public quantity condition needs a source/global scope and non-negative bound",
                ));
            }
            quantity.validate().map_err(EventError::Dependency)
        }
        PublicCondition::QuantityAtMost { quantity, maximum } => {
            if *maximum < 0 {
                return Err(EventError::Unsupported(
                    "intervening public quantity condition needs a non-negative bound",
                ));
            }
            quantity.validate().map_err(EventError::Dependency)
        }
        PublicCondition::SourceCounterAtLeast { minimum, .. }
        | PublicCondition::SourceTotalCountersAtLeast { minimum } => {
            if *minimum == 0 {
                return Err(EventError::Unsupported(
                    "intervening counter condition needs a positive bound",
                ));
            }
            Ok(())
        }
        PublicCondition::All { conditions } | PublicCondition::Any { conditions } => {
            if conditions.is_empty() {
                return Err(EventError::Unsupported(
                    "intervening public combinator cannot be empty",
                ));
            }
            for child in conditions {
                validate_public_intervening(child)?;
            }
            Ok(())
        }
        PublicCondition::AttachedControllerHasOtherCreature { .. } => Err(EventError::Unsupported(
            "attached-controller count is not a trigger condition",
        )),
        PublicCondition::ControllerCreatedTokenThisTurn
        | PublicCondition::ControllerControlsOwnCommander
        | PublicCondition::ControllerTurn
        | PublicCondition::OtherTurn
        | PublicCondition::OpponentPoisonAtLeast { .. }
        | PublicCondition::ControllerHasCitysBlessing
        | PublicCondition::ControllerMaxSpeed
        | PublicCondition::SourceRenowned
        | PublicCondition::SourceEnteredThisTurn
        | PublicCondition::ControllerIsMonarch
        | PublicCondition::ControllerLifeAtLeast { .. }
        | PublicCondition::ControllerLifeAtMost { .. }
        | PublicCondition::OpponentLifeAtMost { .. }
        | PublicCondition::AllPlayersLifeAtMost { .. }
        | PublicCondition::ControllerGraveyardReceivedPermanentTypeThisTurn { .. }
        | PublicCondition::ControllerControlsGreatestCreatureStat { .. }
        | PublicCondition::ControllerAttackedThisTurn
        | PublicCondition::UpkeepParticipantHandCount { .. }
        | PublicCondition::ControllerControlsDistinctCreaturePowersAtLeast { .. }
        | PublicCondition::ControllerCreatureNumericExists { .. }
        | PublicCondition::PublicPowerAggregateAtLeast { .. }
        | PublicCondition::SourceAttackedBattleThisTurn
        | PublicCondition::ControllerAttackedWithSubtypeAtLeast { .. }
        | PublicCondition::ControllerAttackedWithDistinctCreaturesAtLeast { .. }
        | PublicCondition::SourceAttackedThisTurn
        | PublicCondition::PermanentColorIsMostCommon { .. }
        | PublicCondition::ControllerMoreLifeThanOpponent
        | PublicCondition::UniquePlayerMaximum { .. }
        | PublicCondition::AbilityResolutionOrdinal { .. }
        | PublicCondition::ControllerLostLifePreviousTurn
        | PublicCondition::PreviousTurnSpellCondition { .. }
        | PublicCondition::IsNight
        | PublicCondition::ControllerDevotionAtLeastLibrarySize { .. }
        | PublicCondition::SourceDealtDamageToOpponentThisTurn { .. }
        | PublicCondition::SourceEnteredBeforeThisTurn
        | PublicCondition::ControllerLifeAboveStartingAtLeast { .. }
        | PublicCondition::OpponentIsMonarch
        | PublicCondition::AnyOpponentCreatureCountAtLeast { .. }
        | PublicCondition::SourceReceivedCounterThisTurn
        | PublicCondition::OtherCreatureEnteredThisTurnAtLeast { .. }
        | PublicCondition::ControlsGreatestManaValueArtifact
        | PublicCondition::ControlsEachGreatestPowerCreature
        | PublicCondition::ControllerBelowStartingLife
        | PublicCondition::ControllerAtOrBelowHalfStartingLife
        | PublicCondition::OpponentHasGreaterMetric { .. }
        | PublicCondition::AttachedCreatureHasGreatestPower
        | PublicCondition::ControllerLacksRingBearer
        | PublicCondition::NoCurrentMonarch
        | PublicCondition::ControllerHasTheInitiative
        | PublicCondition::SourceSiegeModeEquals { .. }
        | PublicCondition::ControllerCompletedDungeon
        | PublicCondition::SourceCaseSolved
        | PublicCondition::ControllerAttackedWithTwoDistinctCreatures
        | PublicCondition::CurrentCombatAfterBlockers
        | PublicCondition::FirstCombatBeforeDamage
        | PublicCondition::ControlledCreatureCounterTotalAtLeast { .. }
        | PublicCondition::OpponentHasEmptyHand
        | PublicCondition::ControllerUnlockedRoomDoorsAtLeast { .. }
        | PublicCondition::OpponentHasLargerHand
        | PublicCondition::AnyLibraryCountAtMost { .. }
        | PublicCondition::AnyHandCountAtMost { .. }
        | PublicCondition::OpponentGraveyardCountAtLeast { .. }
        | PublicCondition::OpponentLandCountAtLeast { .. }
        | PublicCondition::AnyGraveyardCountAtLeast { .. }
        | PublicCondition::ControllerHasLargestHand
        | PublicCondition::ControllerPutPlusOneOnSourceThisTurn
        | PublicCondition::ControllerPutPlusOneOnCreatureThisTurn
        | PublicCondition::ActivePlayerControlsMoreOfTypeThanController { .. } => Ok(()),
        PublicCondition::ControllerLargestCreatureTypeGroup { minimum } => {
            if *minimum == 0 {
                return Err(EventError::Unsupported(
                    "intervening creature type group threshold must be positive",
                ));
            }
            Ok(())
        }
        PublicCondition::ControllerPutPlusOneOnRecipientThisTurn => Err(EventError::Unsupported(
            "counter placement recipient requires a continuous modifier receiver",
        )),
        PublicCondition::NamedEquipmentOnControlledCreature { .. } => Err(EventError::Unsupported(
            "named Equipment condition is limited to continuous effects",
        )),
        PublicCondition::ControllerHasOtherNamedCreature { name } => {
            if !crate::game::artifacts::quantity::is_valid_card_name(name) {
                return Err(EventError::Unsupported(
                    "intervening named creature condition requires a non-empty trimmed name",
                ));
            }
            Ok(())
        }
        PublicCondition::ControlledSubtypeEnteredThisTurn { subtype }
        | PublicCondition::OtherPermanentSubtypeEnteredThisTurn { subtype }
        | PublicCondition::OtherPermanentSubtypeDiedThisTurn { subtype }
        | PublicCondition::ArtifactSubtypeSacrificedThisTurn { subtype } => {
            if !is_valid_subtype_name(subtype) {
                return Err(EventError::Unsupported(
                    "intervening subtype condition must use a normalized lowercase name",
                ));
            }
            Ok(())
        }
        PublicCondition::ManaSpentAtLeast { .. }
        | PublicCondition::CastDuringOwnMainPhase
        | PublicCondition::CastFromOrigin { .. }
        | PublicCondition::PaidSacrificeCharacteristic { .. }
        | PublicCondition::DeclaredCastCost { .. }
        | PublicCondition::TargetMatches { .. }
        | PublicCondition::TargetEnteredThisTurn { .. }
        | PublicCondition::TargetCharacteristicAtMost { .. }
        | PublicCondition::OriginalTargetControllerEqualsResolver { .. } => Err(EventError::Unsupported(
            "intervening trigger condition cannot read spell cast facts",
        )),
    }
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
            Self::EnteringOpponentHadOtherLand
                | Self::EnteringOpponentHasMoreLands
                | Self::SoulbondOwnEntry
                | Self::SoulbondOtherEntry
                | Self::EntrantNameAbsent
                | Self::OtherEnteredLandSubtypeCount { .. }
                | Self::EvolveEntrantLarger
            | Self::EntryComparison { .. }
                | Self::SourceEntryCast { .. }
                | Self::SourceEntryCastPopulation { .. }
                | Self::SourceEntryDeclaredCastCost { .. }
                | Self::RavenousEntry
                | Self::TributeUnpaid | Self::SourceMadnessPaid | Self::SourceEvoked | Self::SourceSurgePaid | Self::SourceGiftPromised
        )
    }

    pub(crate) fn validate(&self) -> Result<(), EventError> {
        let (quantity, bound) = match self {
            Self::OtherEnteredLandSubtypeCount { subtype, minimum } => {
                if subtype.is_empty() || !subtype.bytes().all(|b| b.is_ascii_lowercase() || b == b'-')
                    || *minimum <= 0
                {
                    return Err(EventError::Unsupported("invalid other-land entry condition"));
                }
                return Ok(());
            }
            Self::ToSolveCase { condition } => {
                return if condition.is_valid() { Ok(()) } else {
                    Err(EventError::Unsupported("Case solve condition has invalid bounds"))
                };
            }
            Self::EnteringOpponentHasMoreLands
            | Self::EnteringOpponentHadOtherLand
            | Self::OpponentHasMoreLands
            | Self::SoulbondOwnEntry
            | Self::SoulbondOtherEntry
            | Self::EntrantNameAbsent
            | Self::EvolveEntrantLarger
            | Self::EntryComparison { .. }
            | Self::ControllerOwnMainPhase
            | Self::SourceNotRenowned
            | Self::SourceRenowned
            | Self::ToSolveEmptyHand | Self::ToSolveGraveyardCount { .. }
            | Self::CaseSolved
            | Self::ControllerHasMoreCardsThanEachOpponent
            | Self::AnyOpponentHasEmptyHand
            | Self::ControllerPutCounterOnCreatureThisTurn
            | Self::RavenousEntry
            | Self::TributeUnpaid | Self::SourceMadnessPaid | Self::SourceEvoked | Self::SourceSurgePaid | Self::SourceGiftPromised
            | Self::SourceInZone { .. } => return Ok(()),
            Self::SourceHasTypes { types_all, .. } => {
                if types_all.is_empty() {
                    return Err(EventError::Unsupported(
                        "intervening source-type condition requires at least one card type",
                    ));
                }
                return Ok(());
            }
            Self::SourceEntryCastPopulation { population } => {
                let valid = match population {
                    EntryCastPopulation::OtherBattlefieldCreatures { minimum } => *minimum > 0,
                    EntryCastPopulation::ControllerGraveyardSubtypes { minimum, subtypes } =>
                        *minimum > 0 && (1..=4).contains(&subtypes.len())
                            && subtypes.windows(2).all(|pair| pair[0] < pair[1])
                            && subtypes.iter().all(|name| !name.is_empty()
                                && name.bytes().all(|byte| byte.is_ascii_lowercase() || byte == b'-')),
                };
                return if valid { Ok(()) } else {
                    Err(EventError::Unsupported("entry cast population requires positive bounds and canonical subtypes"))
                };
            }
            Self::SourceEntryCast { origin, .. } => {
                if origin.is_some_and(|zone| {
                    !matches!(
                        zone,
                        Zone::Library | Zone::Hand | Zone::Graveyard | Zone::Exile | Zone::Command
                    )
                }) {
                    return Err(EventError::Unsupported(
                        "intervening source entry cast origin must be a castable non-battlefield zone",
                    ));
                }
                return Ok(());
            }
            Self::SourceEntryDeclaredCastCost { instance_ids } => {
                if instance_ids.is_empty() || instance_ids.iter().any(|id| id.is_empty()) {
                    return Err(EventError::Unsupported(
                        "intervening source entry declared-cost condition requires non-empty instance ids",
                    ));
                }
                return Ok(());
            }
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
            Self::Public { condition } => {
                if exact_source_attack_power(condition).is_some() { return Ok(()); }
                return validate_public_intervening(condition);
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
            Self::ControllerPutCounterOnCreatureThisTurn => {
                return super::turn_occurrences::put_counter_on_creature_this_turn(state, context.controller);
            }
            Self::ControllerHasMoreCardsThanEachOpponent | Self::AnyOpponentHasEmptyHand => {
                let own = state.objects_in(context.controller, Zone::Hand).len();
                let mut opponents = state.live_seats().filter(|&seat| seat != context.controller).peekable();
                return Ok(if matches!(self, Self::AnyOpponentHasEmptyHand) {
                    opponents.any(|seat| state.objects_in(seat, Zone::Hand).is_empty())
                } else {
                    opponents.peek().is_some()
                        && opponents.all(|seat| state.objects_in(seat, Zone::Hand).len() < own)
                });
            }
            Self::EnteringOpponentHasMoreLands | Self::EnteringOpponentHadOtherLand => {
                return Err(EventError::Invalid("land entry guard needs the committed entering land"));
            }
            Self::OpponentHasMoreLands => {
                return opponent_has_more_lands(state, catalog, context.controller);
            }
            Self::ControllerOwnMainPhase => {
                let turn = crate::game::scheduler::turn(state);
                return Ok(turn.active == context.controller
                    && matches!(turn.step, Step::PrecombatMain | Step::PostcombatMain));
            }
            Self::SourceNotRenowned => {
                return Ok(context
                    .source
                    .is_some_and(|source| !state.is_renowned(source)));
            }
            Self::ToSolveEmptyHand | Self::ToSolveGraveyardCount { .. }
            | Self::ToSolveCase { .. } | Self::CaseSolved => {
                let Some(card) = context.source.and_then(|source| state.object(source).ok())
                    .filter(|card| card.zone == Zone::Battlefield && !card.face_down && !card.phased_out)
                else { return Ok(false); };
                if !crate::game::effects::cases::is_case(catalog, card) {
                    return Ok(false);
                }
                let solved = card.permanent_statuses().case_solved;
                return Ok(match self {
                    Self::ToSolveEmptyHand => !solved && state.objects_in(context.controller, Zone::Hand).is_empty(),
                    Self::ToSolveGraveyardCount { minimum } => !solved && *minimum > 0
                        && state.objects_in(context.controller, Zone::Graveyard).len() >= usize::from(*minimum),
                    Self::ToSolveCase { condition } => !solved && condition.is_valid()
                        && crate::game::effects::cases::solve_condition_holds(
                            state, catalog, card.reference(), context.controller, *condition,
                        )?,
                    Self::CaseSolved => solved,
                    _ => unreachable!(),
                });
            }
            Self::SourceRenowned => {
                return Ok(context
                    .source
                    .is_some_and(|source| state.is_renowned(source)));
            }
            Self::SourceInZone { zone } => {
                return Ok(context.source.is_some_and(|source| {
                    state.object(source).is_ok_and(|card| {
                        card.zone == *zone && !card.phased_out
                            && (*zone != Zone::Graveyard || card.owner == context.controller)
                    })
                }));
            }
            Self::SourceHasTypes { zone, types_all } => {
                return Ok(match context.source {
                    Some(source) => {
                        let ok_zone = state.object(source).is_ok_and(|card| {
                            card.zone == *zone && !card.face_down && !card.phased_out
                        });
                        if !ok_zone {
                            false
                        } else {
                            crate::game::layers::current_characteristics(state, catalog, source)
                                .map_err(EventError::Dependency)?
                                .is_some_and(|facts| {
                                    types_all.iter().all(|ty| facts.has_type(*ty))
                                })
                        }
                    }
                    None => false,
                });
            }
            Self::SourceCounterAtLeast { counter, minimum } => {
                return Ok(source_counter_count(state, context.source, counter)
                    .is_some_and(|count| count >= *minimum));
            }
            Self::SourceCounterAbsent { counter } => {
                return Ok(source_counter_count(state, context.source, counter)
                    .is_some_and(|count| count == 0));
            }
            Self::Public { condition } => {
                if let Some(minimum) = exact_source_attack_power(condition) {
                    let Some(source) = context.source else { return Ok(false); };
                    let current = crate::game::layers::current_characteristics(state, catalog, source)
                        .map_err(EventError::Dependency)?;
                    let facts = current.as_ref().or_else(|| super::departure(state, source).and_then(|row| row.effective()));
                    return Ok(facts.is_some_and(|facts| facts.reference == source && facts.zone == Zone::Battlefield
                        && facts.has_type(CardType::Creature) && facts.power.is_some_and(|power| power >= minimum)));
                }
                return public_condition_holds(state, catalog, condition, context, None)
                    .map_err(EventError::Dependency);
            }
            Self::SoulbondOwnEntry
            | Self::SoulbondOtherEntry
            | Self::EntrantNameAbsent
            | Self::OtherEnteredLandSubtypeCount { .. }
            | Self::EvolveEntrantLarger
            | Self::EntryComparison { .. } => {
                return Err(EventError::Invalid("intervening entry condition needs its exact subject"));
            }
            Self::SourceEntryCast { .. } | Self::SourceEntryCastPopulation { .. } => {
                return Err(EventError::Invalid(
                    "intervening entry-cast condition needs its originating cast facts",
                ));
            }
            Self::RavenousEntry | Self::TributeUnpaid | Self::SourceMadnessPaid | Self::SourceEvoked | Self::SourceSurgePaid | Self::SourceGiftPromised => {
                return Err(EventError::Invalid("entry condition needs its committed arrival"));
            }
            Self::SourceEntryDeclaredCastCost { .. } => {
                return Err(EventError::Invalid(
                    "intervening entry declared-cost condition needs its originating cast facts",
                ));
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
            Self::EnteringOpponentHasMoreLands
            | Self::EnteringOpponentHadOtherLand
            | Self::OpponentHasMoreLands
            | Self::SoulbondOwnEntry
            | Self::SoulbondOtherEntry
            | Self::EntrantNameAbsent
            | Self::OtherEnteredLandSubtypeCount { .. }
            | Self::EvolveEntrantLarger
            | Self::EntryComparison { .. }
            | Self::ControllerOwnMainPhase
            | Self::SourceNotRenowned
            | Self::SourceRenowned
            | Self::ToSolveEmptyHand | Self::ToSolveGraveyardCount { .. }
            | Self::ToSolveCase { .. } | Self::CaseSolved
            | Self::ControllerHasMoreCardsThanEachOpponent
            | Self::AnyOpponentHasEmptyHand
            | Self::ControllerPutCounterOnCreatureThisTurn
            | Self::SourceInZone { .. }
            | Self::SourceHasTypes { .. }
            | Self::SourceEntryCast { .. }
            | Self::SourceEntryCastPopulation { .. }
            | Self::SourceEntryDeclaredCastCost { .. }
            | Self::RavenousEntry
            | Self::TributeUnpaid | Self::SourceMadnessPaid | Self::SourceEvoked | Self::SourceSurgePaid | Self::SourceGiftPromised
            | Self::SourceCounterAtLeast { .. }
            | Self::SourceCounterAbsent { .. }
            | Self::Public { .. } => {
                unreachable!("non-count conditions return before evaluating quantities")
            }
            Self::BattlefieldCountAtMost { maximum, .. } => count <= *maximum,
            Self::BattlefieldCountAtLeast { minimum, .. } => count >= *minimum,
        })
    }
}
pub(crate) fn opponent_has_more_lands(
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

impl Timing {
    pub fn opponent_casts_a_spell() -> Self {
        let mut timing = Self::case_controller_instant_or_sorcery_cast();
        if let Self::SpellCast { predicate, .. } = &mut timing {
            predicate.types_any.clear();
            predicate.controller = crate::game::artifacts::ControllerRelation::Opponent;
        }
        timing
    }

    pub fn case_controller_instant_or_sorcery_cast() -> Self {
        let mut timing = Self::case_controller_nonlegendary_creature_cast();
        if let Self::SpellCast { predicate, .. } = &mut timing {
            predicate.types_any = vec![CardType::Instant, CardType::Sorcery];
            predicate.legendary = None;
        }
        timing
    }

    pub fn case_controller_nonlegendary_creature_cast() -> Self {
        use crate::game::artifacts::ControllerRelation;
        Self::SpellCast {
            subject: SubjectRelation::Any,
            predicate: ObjectPredicate {
                zones: vec![Zone::Stack],
                controller: ControllerRelation::ContextController,
                types_any: vec![CardType::Creature],
                legendary: Some(false),
                ..ObjectPredicate::default()
            },
            from_zone: None, exclude_from_zone: None, qualified_spell_cast_number: None,
            creature_target_controllers: false, kicked: false, matches_source_chosen_color: false,
            creature_target_controlled_by_source: false, increment_paid_mana_exceeds_source_size: false,
            zero_mana_spent: false, no_colored_mana_spent: false, paid_with_treasure_mana: false,
            own_turn: false, off_turn: false, phases: vec![], matches_source_chosen_creature_type: false,
            has_adventure: false, min_mana_spent: None, qualified_spell_cast_number_ne: None,
            cast_mana_value_matches_source_counter: None, cast_mana_value_exceeds_source_controller_experience: false,
            opposing_noncreature_cast_below_source_power: false, cast_paid_mana_exceeds_source_power: false,
            source_attacking_at_controller_cast: false, controller_cast_creature_spell_power_min: None,
            has_x_cost: false, caster_x_cost_spell_number: None,
        }
    }

    /// Intervening condition uses the committed payment and both live stats.
    pub fn increment_cast() -> Self {
        Self::controller_cast(SubjectRelation::Any, Vec::new(), true)
    }

    pub fn paid_noncreature_cast_by_controller(minimum: u32) -> Self {
        let mut timing = Self::controller_cast(SubjectRelation::Any, Vec::new(), false);
        if let Timing::SpellCast { predicate, min_mana_spent, .. } = &mut timing {
            predicate.types_none.push(CardType::Creature);
            *min_mana_spent = Some(minimum);
        }
        timing
    }

    pub fn any_spell_cast_by_controller() -> Self {
        Self::controller_cast(SubjectRelation::Any, Vec::new(), false)
    }

    pub fn colored_cast_by_controller(color: crate::game::artifacts::ManaColor) -> Self {
        let mut timing = Self::controller_cast(SubjectRelation::Any, Vec::new(), false);
        if let Timing::SpellCast { predicate, .. } = &mut timing {
            predicate.colors_any.push(color);
        }
        timing
    }

    pub fn other_subtype_spell_by_controller(subtype: &str) -> Self {
        Self::controller_cast(SubjectRelation::Other, vec![subtype.to_owned()], false)
    }

    fn controller_cast(
        subject: SubjectRelation, subtypes_any: Vec<String>, increment_paid_mana_exceeds_source_size: bool,
    ) -> Self {
        Timing::SpellCast {
                subject,
                predicate: ObjectPredicate {
                    subtypes_any,
                    zones: vec![Zone::Stack],
                    controller: crate::game::artifacts::object_predicate::ControllerRelation::ContextController,
                    ..Default::default()
                },
                from_zone: None,
                exclude_from_zone: None,
                qualified_spell_cast_number: None,
                creature_target_controllers: false,
                kicked: false,
                matches_source_chosen_color: false,
                creature_target_controlled_by_source: false,
                increment_paid_mana_exceeds_source_size,
                zero_mana_spent: false,
                no_colored_mana_spent: false,
                paid_with_treasure_mana: false,
                own_turn: false,
                off_turn: false,
                phases: Vec::new(),
                matches_source_chosen_creature_type: false,
                has_adventure: false,
                min_mana_spent: None,
                qualified_spell_cast_number_ne: None,
                cast_mana_value_matches_source_counter: None,
                cast_mana_value_exceeds_source_controller_experience: false,
                opposing_noncreature_cast_below_source_power: false,
                cast_paid_mana_exceeds_source_power: false,
                source_attacking_at_controller_cast: false,
                controller_cast_creature_spell_power_min: None,
                has_x_cost: false,
                caster_x_cost_spell_number: None,
            }
    }
}

impl Subscription {
    pub(crate) fn state_condition_holds(
        &self, state: &State, catalog: &Catalog, context: MatchContext,
    ) -> Result<bool, crate::game::wire::Error> {
        let Timing::StateCondition { condition } = &self.timing else { return Ok(false); };
        if let Some(quantity) = exact_opponent_creature_power_exists(condition) {
            return Ok(read_quantity(state, catalog, quantity, context, ReadStage::Complete)?
                .is_some_and(|count| count > 0));
        }
        public_condition_holds(state, catalog, condition, context, None)
    }

    pub fn is_graveyard_self_return(&self) -> bool {
        self.source == SourceRoster::Graveyard
            && self.cardinality == Cardinality::EachMember
            && self.limit.is_none()
            && self.intervening.is_none()
            && matches!(&self.timing, Timing::LeaveGraveyard {
                owner: PlayerRelation::Controller,
                predicate,
                active_player_only: false,
                destination: Some(Zone::Hand),
            } if predicate == &ObjectPredicate {
                zones: vec![Zone::Graveyard],
                is_source: true,
                ..ObjectPredicate::default()
            })
    }

    pub fn is_graveyard_clue_sacrifice_return(&self) -> bool {
        self.source == SourceRoster::Graveyard
            && self.cardinality == Cardinality::EachMember
            && self.limit.is_none()
            && self.intervening.is_none()
            && matches!(&self.timing, Timing::Sacrificed {
                subject: SubjectRelation::Any,
                predicate,
                previous_controller: PlayerRelation::Controller,
                token: None,
                during_own_turn: false,
            } if *predicate == ObjectPredicate {
                zones: vec![Zone::Battlefield],
                subtypes_any: vec!["clue".into()],
                ..Default::default()
            })
    }

    pub fn is_graveyard_power_combat_step(&self) -> bool {
        use crate::game::artifacts::object_predicate::{ControllerRelation, PowerBound};

        self.source == SourceRoster::Graveyard
            && self.cardinality == Cardinality::EachMember
            && self.limit.is_none()
            && matches!(&self.timing, Timing::Step {
                step: Step::BeginningCombat,
                player: StepPlayer::Owner,
                only_first_postcombat_main: false,
            })
            && matches!(&self.intervening, Some(InterveningCondition::BattlefieldCountAtLeast {
                quantity: QueryQuantity { domain: QueryDomain::Battlefield,
                    predicate, reduction: QueryReduction::Count }, minimum: 1,
            }) if matches!(predicate.power, Some(PowerBound::AtLeast(_)))
                && predicate == &ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: ControllerRelation::ContextController,
                    types_all: vec![CardType::Creature],
                    power: predicate.power,
                    ..ObjectPredicate::default()
                })
    }

    fn is_graveyard_end_step_with_owned_arrival(&self) -> bool {
        self.source == SourceRoster::Graveyard
            && matches!(self.timing, Timing::Step {
                step: Step::End,
                player: StepPlayer::Controller(PlayerRelation::Any),
                only_first_postcombat_main: false,
            })
            && matches!(self.intervening, Some(InterveningCondition::Public {
                condition: PublicCondition::ControllerGraveyardReceivedPermanentTypeThisTurn { .. },
            }))
    }

    fn valid_graveyard_step(&self, step: Step) -> bool {
        use crate::game::artifacts::quantity::{TurnMetric, ZoneScope};
        if step == Step::Upkeep || (step == Step::PrecombatMain && self.intervening.is_none())
            || (step == Step::BeginningCombat && self.is_graveyard_power_combat_step())
        {
            return true;
        }
        let Some(InterveningCondition::Public {
            condition: PublicCondition::QuantityAtLeast {
                subject: ConditionSubject::Source,
                quantity: QueryQuantity {
                    domain: QueryDomain::TurnHistory(metric), reduction: QueryReduction::Count, ..
                }, minimum,
            }
        }) = &self.intervening else { return false };
        matches!((step, metric, *minimum),
            (Step::End, TurnMetric::LifeGained { scope: ZoneScope::Controller }, 3)
            | (Step::BeginningCombat, TurnMetric::CreaturesDied { scope: ZoneScope::AllPlayers }, 2))
    }

    pub fn requires_v6(&self) -> bool {
        self.source == SourceRoster::Command
            || matches!(self.timing, Timing::DayNightChanged | Timing::FirstInvestigation | Timing::Expend { .. }
                | Timing::OpponentDrawExceptFirstDrawStep | Timing::OpponentOffTurnDraw
                | Timing::ChosenTypeEntry { .. }
                | Timing::OwnedAttackingSubtypeDeath { .. }
                | Timing::Attack { subject: AttackSubject::ControlledChosenType })
            || matches!(self.timing, Timing::Zone {
                subject: SubjectRelation::SourceNotBlocking | SubjectRelation::ControlledByEnchantedPlayer, ..
            })
            || matches!(self.timing, Timing::AttachedPlayerDraw | Timing::AttachedOpponentDraw | Timing::ActivePlayerSecondDraw)
            || (matches!(self.timing, Timing::Draw { .. })
                && (self.source == SourceRoster::Graveyard || self.intervening.is_some()))
            || (self.source == SourceRoster::Graveyard
                && matches!(self.timing, Timing::Step {
                    step: Step::End | Step::BeginningCombat | Step::PrecombatMain, ..
                }))
            || matches!(
            self.timing,
            Timing::Library {
                action: LibraryTiming::SurveilPlayer | LibraryTiming::ScryOrSurveilPlayer
                    | LibraryTiming::ExploringCreatureController
                    | LibraryTiming::ExploringCreatureControllerLand
                    | LibraryTiming::ExploringCreatureControllerNonland
                    | LibraryTiming::OwnLibrarySearcher
                    | LibraryTiming::FirstSurveilPlayer | LibraryTiming::ConnivingCreatureController,
                ..
            }
                | Timing::Tap {
                    mana_scope: TapManaScope::ExceptAttackDeclaration,
                    ..
                }
                | Timing::EquippedBlockedByCreature
                | Timing::BlockPair { .. }
                | Timing::BlockCounterpartPair { .. }
                | Timing::Block {
                    subject: BlockSubject::SourceBlocksOrBecomesBlocked
                        | BlockSubject::SourceBecomesBlocked
                        | BlockSubject::Any
                        | BlockSubject::Controlled
                        | BlockSubject::ControlledWithKeyword { .. }
                        | BlockSubject::AttachedCreature
                        | BlockSubject::AttachedBlocker,
                }
                | Timing::BecomesBlocked { .. }
                | Timing::BecomesBlockedBy { .. }
                | Timing::GoadedCombatDamageToOpponent | Timing::ControlledCombatDamageToPlayer { .. } | Timing::SourceReceivesCombatDamage
                | Timing::SelfCombatDamage { .. }
                | Timing::SpellCast { .. }
                | Timing::Expend { .. }
            | Timing::SpellCastOrCopy { .. }
                | Timing::Transformed { .. }
                | Timing::SourceTransformedInto { .. }
                | Timing::TokensCreated { .. }
                | Timing::Renowned { .. }
                | Timing::TurnedFaceUp { .. }
                | Timing::Sacrificed { .. }
                | Timing::LeaveGraveyard { .. }
                | Timing::SelfDamageDealt { .. }
                | Timing::DamageDealtToSelf { .. }
                | Timing::Discard { .. }
                | Timing::Cycled
                | Timing::PermanentAbilityActivated { .. }
                | Timing::CardCycled { .. }
                | Timing::SelfExploited
                | Timing::SelfBecameMonstrous
                | Timing::SelfExerted { .. }
                | Timing::SelfEnlisted { .. }
                | Timing::LandPlayed { .. }
                | Timing::RoomFullyUnlocked { .. }
                | Timing::BecameTarget { .. }
                | Timing::CommittedCrime { .. }
                | Timing::Life { .. }
                | Timing::LifeGain { .. }
                | Timing::DungeonCompleted
                | Timing::ControllerRolledDice | Timing::ControllerActivatedLoyalty
            | Timing::LandEnteredOutsideOwnHand | Timing::CastOutsideOwnHand | Timing::CastFromExile
                | Timing::CounterPlaced { .. }
                | Timing::CounterRemoved { .. }
                | Timing::AttachmentChanged { .. }
                | Timing::Step {
                    player: StepPlayer::AttachedPermanentController { .. }
                    | StepPlayer::AttachedPlayer
                    | StepPlayer::ChosenOpponent,
                    ..
                }
                | Timing::Step {
                    only_first_postcombat_main: true,
                    ..
                }
                | Timing::Attack {
                    subject: AttackSubject::AttachedCreature
                        | AttackSubject::SourceOrAttachedCreature
                        | AttackSubject::SealedAttachedCreature
                        | AttackSubject::Controlled
                        | AttackSubject::ControlledAlone
                        | AttackSubject::SelfWithMinAttackers { .. }
                        | AttackSubject::SourceAttackingMostLife
                        | AttackSubject::SourceFirstAttackAtMostLife
                        | AttackSubject::SourceWithStrongerCoAttacker
                        | AttackSubject::ControlledWithMinAttackers { .. }
                        | AttackSubject::SourceWithMinTotalPower { .. }
                        | AttackSubject::SourceAttackingAlone
                        | AttackSubject::SourceAttackingOpponentWithMostLife
                        | AttackSubject::AttachedAttackingAlone
                        | AttackSubject::DefendingRecipient { .. }
                        | AttackSubject::DirectPlayerAttack { .. }
                        | AttackSubject::SourceAttackingBattle
                        | AttackSubject::TwoLegendaryAttackers | AttackSubject::TwoFlyingAttackers
                        | AttackSubject::DefendingPlayerOrPlaneswalker
                        | AttackSubject::QualifiedControlled { .. }
                        | AttackSubject::QualifiedControlledAlone { .. }
                        | AttackSubject::QualifiedBatch { .. }
                        | AttackSubject::QualifiedPlayerBatch { .. }
                        | AttackSubject::QualifiedDeclaration { .. }
                        | AttackSubject::QualifiedPlayerOrPlaneswalker { .. }
                        | AttackSubject::OpponentAttackRecipientGroup
                        | AttackSubject::SourceSaddled
                        | AttackSubject::ControlledFirstCombat { .. }
                        | AttackSubject::AttachedFirstCombat
                        | AttackSubject::SourceFirstDeclaredAttackThisTurn
                        | AttackSubject::AttackingAttachedPlayer
                        | AttackSubject::AttachedWithMinAttackers { .. }
                        | AttackSubject::SelfWithLegendaryCoAttacker
                        | AttackSubject::SourceOrControlledCommanderAlone
                        | AttackSubject::SourceOrControlledCommander
                        | AttackSubject::SelfWithoutOtherControlledSubtype { .. }
                        | AttackSubject::PlayerAttacked { .. }
                        | AttackSubject::PlayerAttacks { .. },
                }
                | Timing::Unblocked { .. }
                | Timing::Zone {
                    transition: ZoneTiming::PutIntoGraveyard | ZoneTiming::EnterGraveyard,
                    ..
                }
                | Timing::Zone {
                    equipped: Some(_),
                    ..
                }
                | Timing::ZoneFiltered { .. }
                | Timing::FaceDownEntry { .. }
                | Timing::PaidEntryCopyEntry { .. }
                | Timing::StateCondition { .. }
        )
            || matches!(
                self.intervening.as_ref(),
                Some(
                    InterveningCondition::SourceEntryCast { .. }
                        | InterveningCondition::SourceEntryCastPopulation { .. }
                        | InterveningCondition::SourceEntryDeclaredCastCost { .. }
                        | InterveningCondition::RavenousEntry
                        | InterveningCondition::TributeUnpaid | InterveningCondition::SourceMadnessPaid | InterveningCondition::SourceEvoked | InterveningCondition::SourceSurgePaid | InterveningCondition::SourceGiftPromised
                        | InterveningCondition::SourceCounterAtLeast { .. }
                        | InterveningCondition::SourceCounterAbsent { .. }
                        | InterveningCondition::ControllerOwnMainPhase
                        | InterveningCondition::SourceNotRenowned
                        | InterveningCondition::SourceRenowned
                        | InterveningCondition::ToSolveEmptyHand | InterveningCondition::ToSolveGraveyardCount { .. } | InterveningCondition::ToSolveCase { .. }
                        | InterveningCondition::CaseSolved
                        | InterveningCondition::ControllerHasMoreCardsThanEachOpponent
                        | InterveningCondition::AnyOpponentHasEmptyHand
                        | InterveningCondition::ControllerPutCounterOnCreatureThisTurn
                        | InterveningCondition::SourceInZone { .. }
                        | InterveningCondition::SourceHasTypes { .. }
                )
            )
            || matches!(
                self.intervening.as_ref(),
                Some(InterveningCondition::Public { condition }) if condition.requires_v6()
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
                } | Timing::ZoneFiltered {
                    transition: ZoneTiming::Enter,
                    ..
                } | Timing::Attack { .. }
                | Timing::Block { .. }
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
            Timing::AttachedPlayerDraw | Timing::AttachedOpponentDraw | Timing::Tap { .. } | Timing::Library { .. } => true,
            Timing::Zone {
                transition,
                predicate,
                equipped,
                ..
            } => {
                matches!(
                    transition,
                    ZoneTiming::PutIntoGraveyard | ZoneTiming::EnterGraveyard
                ) || predicate.requires_v4()
                    || equipped.is_some()
            }
            Timing::Step { .. } | Timing::Draw { .. } | Timing::ActivePlayerSecondDraw
            | Timing::DayNightChanged | Timing::FirstInvestigation => false,
            Timing::Attack { .. }
            | Timing::Unblocked { .. }
            | Timing::Block { .. }
            | Timing::BlockPair { .. }
            | Timing::BlockCounterpartPair { .. }
            | Timing::BecomesBlocked { .. }
            | Timing::BecomesBlockedBy { .. }
            | Timing::EquippedCombatDamageToPlayer
            | Timing::EquippedBlockedByCreature
            | Timing::GoadedCombatDamageToOpponent | Timing::ControlledCombatDamageToPlayer { .. } | Timing::SourceReceivesCombatDamage
            | Timing::SelfCombatDamage { .. }
            | Timing::SpellCast { .. }
            | Timing::Expend { .. }
            | Timing::SpellCastOrCopy { .. }
            | Timing::Transformed { .. }
            | Timing::SourceTransformedInto { .. }
            | Timing::TokensCreated { .. }
            | Timing::OpponentDrawExceptFirstDrawStep
            | Timing::OpponentOffTurnDraw
            | Timing::Renowned { .. }
            | Timing::TurnedFaceUp { .. }
            | Timing::Sacrificed { .. }
            | Timing::LeaveGraveyard { .. }
            | Timing::SelfDamageDealt { .. }
            | Timing::DamageDealtToSelf { .. }
            | Timing::Discard { .. }
            | Timing::Cycled
            | Timing::PermanentAbilityActivated { .. }
            | Timing::CardCycled { .. }
            | Timing::SelfExploited
            | Timing::SelfBecameMonstrous
            | Timing::SelfExerted { .. }
            | Timing::SelfEnlisted { .. }
            | Timing::LandPlayed { .. }
            | Timing::RoomFullyUnlocked { .. }
            | Timing::BecameTarget { .. }
            | Timing::CommittedCrime { .. }
            | Timing::Life { .. }
            | Timing::LifeGain { .. }
            | Timing::DungeonCompleted
            | Timing::ControllerRolledDice | Timing::ControllerActivatedLoyalty
            | Timing::LandEnteredOutsideOwnHand | Timing::CastOutsideOwnHand | Timing::CastFromExile
            | Timing::CounterPlaced { .. }
            | Timing::CounterRemoved { .. }
            | Timing::AttachmentChanged { .. }
            | Timing::Echo
            | Timing::KickedEntry
            | Timing::FaceDownEntry { .. }
            | Timing::PaidEntryCopyEntry { .. }
            | Timing::ZoneFiltered { .. }
            | Timing::ChosenTypeEntry { .. }
            | Timing::OwnedAttackingSubtypeDeath { .. }
            | Timing::StateCondition { .. } => true,
        };
        timing
            || self
                .intervening
                .as_ref()
                .is_some_and(|condition| match condition {
                    InterveningCondition::EnteringOpponentHadOtherLand
                    | InterveningCondition::EnteringOpponentHasMoreLands
                    | InterveningCondition::OpponentHasMoreLands
                    | InterveningCondition::SoulbondOwnEntry
                    | InterveningCondition::SoulbondOtherEntry
                    | InterveningCondition::EntrantNameAbsent
                    | InterveningCondition::OtherEnteredLandSubtypeCount { .. }
                    | InterveningCondition::EvolveEntrantLarger
                    | InterveningCondition::EntryComparison { .. }
                    | InterveningCondition::SourceEntryCast { .. }
                    | InterveningCondition::SourceEntryCastPopulation { .. }
                    | InterveningCondition::SourceEntryDeclaredCastCost { .. }
                    | InterveningCondition::RavenousEntry
                    | InterveningCondition::TributeUnpaid | InterveningCondition::SourceMadnessPaid | InterveningCondition::SourceEvoked | InterveningCondition::SourceSurgePaid | InterveningCondition::SourceGiftPromised
                    | InterveningCondition::SourceCounterAtLeast { .. }
                    | InterveningCondition::SourceCounterAbsent { .. }
                    | InterveningCondition::ControllerOwnMainPhase
                    | InterveningCondition::SourceNotRenowned
                    | InterveningCondition::SourceRenowned
                    | InterveningCondition::ToSolveEmptyHand | InterveningCondition::ToSolveGraveyardCount { .. } | InterveningCondition::ToSolveCase { .. }
                    | InterveningCondition::CaseSolved
                    | InterveningCondition::ControllerHasMoreCardsThanEachOpponent
                    | InterveningCondition::AnyOpponentHasEmptyHand
                    | InterveningCondition::ControllerPutCounterOnCreatureThisTurn
                    | InterveningCondition::SourceInZone { .. }
                    | InterveningCondition::SourceHasTypes { .. } => true,
                    InterveningCondition::BattlefieldCountAtMost { quantity, .. }
                    | InterveningCondition::BattlefieldCountAtLeast { quantity, .. } => {
                        quantity.requires_v4()
                    }
                    InterveningCondition::Public { condition } => condition.requires_v4(),
                })
    }

    pub fn validate(&self) -> Result<(), EventError> {
        if self.limit == Some(UsageLimit::OncePerTurnOptionalResult)
            && !matches!(self.timing, Timing::CounterPlaced { .. }
                | Timing::Life { recipient: PlayerRelation::Controller, direction: LifeDirection::Gain })
        {
            return Err(EventError::Unsupported("optional result limit lacks its committed event kind"));
        }
        if matches!(self.timing, Timing::SpellCast { increment_paid_mana_exceeds_source_size: true, .. })
            && (self.source != SourceRoster::Battlefield
                || self.timing != Timing::increment_cast()
                || self.limit.is_some()
                || self.intervening.is_some())
        {
            return Err(EventError::Unsupported("invalid Increment cast subscription"));
        }
        if let Some(condition) = &self.intervening {
            let valid_timing = match condition {
                InterveningCondition::EntrantNameAbsent => self.valid_distinct_named_creature_entry(),
                InterveningCondition::OtherEnteredLandSubtypeCount { subtype, .. } => {
                    self.source == SourceRoster::Battlefield
                        && self.cardinality == Cardinality::EachMember
                        && self.limit.is_none()
                        && matches!(&self.timing, Timing::Zone {
                            transition: ZoneTiming::Enter, subject: SubjectRelation::Any, predicate,
                            token: None, mana_value_at_most: None, equipped: None,
                        } if predicate == &ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            controller: crate::game::artifacts::ControllerRelation::ContextController,
                            types_all: vec![CardType::Land], subtypes_all: vec![subtype.clone()],
                            ..ObjectPredicate::default()
                        })
                }
                InterveningCondition::EvolveEntrantLarger => self.valid_evolve_timing(),
                InterveningCondition::EntryComparison { comparison } => self == &comparison.subscription(),
                InterveningCondition::SoulbondOwnEntry | InterveningCondition::SoulbondOtherEntry => {
                    self.valid_soulbond_timing(condition.soulbond_other_entry() == Some(true))
                }
                InterveningCondition::EnteringOpponentHadOtherLand
                | InterveningCondition::EnteringOpponentHasMoreLands => {
                    let land = ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        controller: crate::game::artifacts::ControllerRelation::Opponent,
                        types_all: vec![CardType::Land],
                        ..Default::default()
                    };
                    self.source == SourceRoster::Battlefield && self.cardinality == Cardinality::EachMember
                        && self.limit.is_none() && matches!(&self.timing, Timing::Zone {
                            transition: ZoneTiming::Enter, subject: SubjectRelation::Any,
                            predicate, token: None, mana_value_at_most: None, equipped: None,
                        } if predicate == &land)
                }
                InterveningCondition::ControllerPutCounterOnCreatureThisTurn => {
                    self.source == SourceRoster::Battlefield && self.limit.is_none()
                        && matches!(self.timing, Timing::Step {
                            step: Step::End, player: StepPlayer::Controller(PlayerRelation::Any), ..
                        })
                }
                InterveningCondition::ControllerHasMoreCardsThanEachOpponent
                | InterveningCondition::AnyOpponentHasEmptyHand => {
                    self.source == SourceRoster::Graveyard
                        && matches!(self.timing, Timing::Step {
                            step: Step::Upkeep, player: StepPlayer::Owner, ..
                        })
                }
                InterveningCondition::OpponentHasMoreLands => matches!(
                    self.timing,
                    Timing::Step {
                        step: Step::Upkeep,
                        ..
                    } | Timing::Zone {
                        transition: ZoneTiming::Enter,
                        subject: SubjectRelation::Source,
                        ..
                    } | Timing::ZoneFiltered {
                        transition: ZoneTiming::Enter,
                        subject: SubjectRelation::Source,
                        ..
                    }
                ),
                InterveningCondition::RavenousEntry | InterveningCondition::TributeUnpaid | InterveningCondition::SourceMadnessPaid | InterveningCondition::SourceEvoked | InterveningCondition::SourceSurgePaid | InterveningCondition::SourceGiftPromised =>
                    self.source == SourceRoster::Battlefield
                        && self.cardinality == Cardinality::EachMember
                        && self.limit.is_none()
                        && matches!(self.timing, Timing::Zone {
                            transition: ZoneTiming::Enter, subject: SubjectRelation::Source, ..
                        }),
                InterveningCondition::SourceEntryCastPopulation { .. } =>
                    self.source == SourceRoster::Battlefield && self.cardinality == Cardinality::EachMember
                    && self.limit.is_none() && matches!(&self.timing, Timing::Zone {
                        transition: ZoneTiming::Enter, subject: SubjectRelation::Source,
                        predicate, token: None, mana_value_at_most: None, equipped: None,
                    } if *predicate == ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() }),
                InterveningCondition::SourceEntryCast { .. }
                | InterveningCondition::SourceEntryDeclaredCastCost { .. } => matches!(
                    self.timing,
                    Timing::Zone {
                        transition: ZoneTiming::Enter,
                        subject: SubjectRelation::Source,
                        ..
                    } | Timing::ZoneFiltered {
                        transition: ZoneTiming::Enter,
                        subject: SubjectRelation::Source,
                        ..
                    }
                ),
                InterveningCondition::ControllerOwnMainPhase =>
                    self.source == SourceRoster::Battlefield && self.cardinality == Cardinality::EachMember
                    && self.limit.is_none() && matches!(&self.timing, Timing::Zone {
                        transition: ZoneTiming::Enter, subject: SubjectRelation::Source,
                        predicate, token: None, mana_value_at_most: None, equipped: None,
                    } if *predicate == ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() }),
                InterveningCondition::SourceNotRenowned => matches!(
                    self.timing,
                    Timing::SelfCombatDamage {
                        recipient: SelfCombatDamageRecipient::Player,
                        ..
                    }
                ),
                InterveningCondition::ToSolveEmptyHand
                | InterveningCondition::ToSolveGraveyardCount { .. }
                | InterveningCondition::ToSolveCase { .. }
                | InterveningCondition::CaseSolved => {
                    let solved = matches!(condition, InterveningCondition::CaseSolved);
                    let expected = if solved { Step::Upkeep } else { Step::End };
                    self.source == SourceRoster::Battlefield && self.cardinality == Cardinality::EachMember
                        && self.limit.is_none()
                        && !matches!(condition, InterveningCondition::ToSolveGraveyardCount { minimum: 0 })
                        && (matches!(&self.timing, Timing::Step {
                            step, player: StepPlayer::Controller(PlayerRelation::Controller),
                            only_first_postcombat_main: false,
                        } if *step == expected)
                        || (solved && (self.timing == Timing::case_controller_nonlegendary_creature_cast()
                            || self.timing == Timing::case_controller_instant_or_sorcery_cast()
                            || matches!(self.timing, Timing::Step {
                                step: Step::BeginningCombat,
                                player: StepPlayer::Controller(PlayerRelation::Controller),
                                only_first_postcombat_main: false,
                            }))))
                }
                InterveningCondition::SourceRenowned => matches!(
                    self.timing,
                    Timing::Attack {
                        subject: AttackSubject::Source
                            | AttackSubject::SelfWithMinAttackers { .. },
                    } | Timing::SpellCast { .. }
                ),
                InterveningCondition::SourceInZone { zone }
                    if matches!(self.timing, Timing::Attack {
                        subject: AttackSubject::QualifiedDeclaration { minimum: 1, .. },
                    }) =>
                {
                    matches!(zone, Zone::Battlefield | Zone::Command)
                        && *zone == self.source.zone()
                        && self.limit.is_none()
                        && self.cardinality == Cardinality::OneOrMore
                }
                InterveningCondition::SourceInZone { zone: Zone::Command } => {
                    self.source == SourceRoster::Command
                        && self.limit.is_none()
                        && (matches!(&self.timing, Timing::SpellCast {
                            subject: SubjectRelation::Other, predicate, ..
                        } if matches!(predicate.subtypes_any.as_slice(), [name] if !name.is_empty()
                            && self.timing == Timing::other_subtype_spell_by_controller(name)))
                            || matches!(&self.timing, Timing::Step {
                                step: Step::Upkeep,
                                player: StepPlayer::Controller(PlayerRelation::Controller),
                                only_first_postcombat_main: false,
                            }))
                }
                InterveningCondition::SourceInZone { .. }
                | InterveningCondition::SourceHasTypes { .. } => false,
                InterveningCondition::SourceCounterAtLeast { .. }
                | InterveningCondition::SourceCounterAbsent { .. } => {
                    matches!(
                        self.timing,
                        Timing::Step { .. }
                            | Timing::Zone {
                                transition: ZoneTiming::Enter
                                    | ZoneTiming::EnterGraveyard
                                    | ZoneTiming::Dies
                                    | ZoneTiming::Leave
                                    | ZoneTiming::PutIntoGraveyard,
                                subject: SubjectRelation::Source,
                                ..
                            }
                            | Timing::ZoneFiltered {
                                transition: ZoneTiming::Enter
                                    | ZoneTiming::EnterGraveyard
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
                            subject: SubjectRelation::Other | SubjectRelation::Any,
                            ..
                        } | Timing::ZoneFiltered {
                            transition: ZoneTiming::Enter,
                            subject: SubjectRelation::Other | SubjectRelation::Any,
                            ..
                        } | Timing::Zone {
                            transition: ZoneTiming::EnterGraveyard,
                            ..
                        } | Timing::ZoneFiltered {
                            transition: ZoneTiming::EnterGraveyard,
                            ..
                        }
                    ))
                }
                InterveningCondition::BattlefieldCountAtLeast { minimum: 1, .. }
                    if matches!(self.timing, Timing::Draw {
                        player: PlayerRelation::Controller | PlayerRelation::Opponent, ordinal: None,
                    }) => self.source == SourceRoster::Battlefield && self.limit.is_none(),
                InterveningCondition::BattlefieldCountAtMost { .. }
                | InterveningCondition::BattlefieldCountAtLeast { .. } => matches!(
                    self.timing,
                    Timing::Step { .. }
                        | Timing::Attack { .. }
                        | Timing::Block { .. }
                        | Timing::SelfCombatDamage { .. }
                        | Timing::SelfDamageDealt { .. }
                        | Timing::Zone {
                            transition: ZoneTiming::Enter,
                            subject: SubjectRelation::Source,
                            ..
                        }
                        | Timing::ZoneFiltered {
                            transition: ZoneTiming::Enter,
                            subject: SubjectRelation::Source,
                            ..
                        }
                ),
                InterveningCondition::Public { condition } if exact_source_attack_power(condition).is_some() =>
                    self.source == SourceRoster::Battlefield && self.cardinality == Cardinality::EachMember
                        && self.limit.is_none()
                        && matches!(self.timing, Timing::Attack { subject: AttackSubject::Source }),
                InterveningCondition::Public { .. } => matches!(
                    self.timing,
                    Timing::Step { .. }
                        | Timing::Attack { .. }
                        | Timing::SelfCombatDamage { .. }
                        | Timing::SelfDamageDealt { .. }
                        | Timing::SpellCast { .. }
                        | Timing::TurnedFaceUp { .. }
                        | Timing::Sacrificed { .. }
                        | Timing::StateCondition { .. }
                        | Timing::Zone {
                            transition: ZoneTiming::Enter,
                            ..
                        }
                        | Timing::ZoneFiltered {
                            transition: ZoneTiming::Enter,
                            ..
                        }
                        | Timing::Zone {
                            transition: ZoneTiming::Dies,
                            ..
                        }
                        | Timing::ZoneFiltered {
                            transition: ZoneTiming::Dies,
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
            Timing::OwnedAttackingSubtypeDeath { subtypes } => {
                if self.source != SourceRoster::Battlefield || self.cardinality != Cardinality::EachMember
                    || self.limit.is_some() || self.intervening.is_some()
                    || subtypes.is_empty() || subtypes.len() > 4
                    || subtypes.windows(2).any(|pair| pair[0] >= pair[1])
                    || subtypes.iter().any(|subtype| !super::chosen_type::is_known(subtype)
                        || subtype != &subtype.to_ascii_lowercase())
                {
                    return Err(EventError::Unsupported("attacking death needs a closed owned subtype filter"));
                }
            }
            Timing::ChosenTypeEntry { .. } => {
                if self.source != SourceRoster::Battlefield || self.cardinality != Cardinality::EachMember
                    || self.limit.is_some() || self.intervening.is_some()
                {
                    return Err(EventError::Unsupported("chosen-type entry requires a battlefield per-member subscription"));
                }
            }
            Timing::Zone {
                transition,
                subject,
                predicate,
                mana_value_at_most,
                equipped,
                ..
            } => {
                self.validate_zone_common(
                    *transition,
                    *subject,
                    predicate,
                    *mana_value_at_most,
                    *equipped,
                )?;
            }
            Timing::ZoneFiltered {
                transition,
                subject,
                predicate,
                mana_value_at_most,
                equipped,
                from_zone,
                exclude_from_zone,
                to_zones,
                ..
            } => {
                self.validate_zone_common(
                    *transition,
                    *subject,
                    predicate,
                    *mana_value_at_most,
                    *equipped,
                )?;
                if let Some(origin) = from_zone {
                    let valid_origin = match transition {
                        ZoneTiming::Enter => !matches!(origin, Zone::Battlefield | Zone::Outside),
                        ZoneTiming::EnterGraveyard => *origin != Zone::Graveyard,
                        ZoneTiming::Leave | ZoneTiming::Dies | ZoneTiming::PutIntoGraveyard => {
                            *origin == Zone::Battlefield
                        }
                    };
                    if !valid_origin {
                        return Err(EventError::Unsupported(
                            "zone trigger origin does not match its transition",
                        ));
                    }
                }
                if let Some(excluded) = exclude_from_zone {
                    if *transition != ZoneTiming::EnterGraveyard
                        || *excluded == Zone::Graveyard
                        || *from_zone == Some(*excluded)
                    {
                        return Err(EventError::Unsupported(
                            "zone trigger excluded origin does not match its transition",
                        ));
                    }
                }
                if to_zones
                    .iter()
                    .enumerate()
                    .any(|(idx, zone)| to_zones[idx + 1..].contains(zone))
                {
                    return Err(EventError::Unsupported(
                        "zone trigger destination filter must not repeat zones",
                    ));
                }
                if to_zones.iter().any(|dest| match transition {
                    ZoneTiming::Enter => *dest != Zone::Battlefield,
                    ZoneTiming::Leave => matches!(dest, Zone::Battlefield | Zone::Outside),
                    ZoneTiming::Dies | ZoneTiming::PutIntoGraveyard | ZoneTiming::EnterGraveyard => {
                        *dest != Zone::Graveyard
                    }
                }) {
                    return Err(EventError::Unsupported(
                        "zone trigger destination does not match its transition",
                    ));
                }
            }
            Timing::StateCondition { condition } => {
                if self.source != SourceRoster::Battlefield
                    || !valid_live_limit(self.limit)
                    || self.cardinality != Cardinality::EachMember
                {
                    return Err(EventError::Unsupported(
                        "unrepresented state-condition subscription",
                    ));
                }
                if let Some(quantity) = exact_opponent_creature_power_exists(condition) {
                    if !matches!(&self.intervening, Some(InterveningCondition::Public {
                        condition: PublicCondition::ObjectMatches { subject: ConditionSubject::Source, predicate }
                    }) if *predicate == (ObjectPredicate { zones: vec![Zone::Battlefield],
                        types_all: vec![CardType::Enchantment], ..ObjectPredicate::default() })) {
                        return Err(EventError::Unsupported("state power trigger requires an exact source enchantment guard"));
                    }
                    quantity.validate().map_err(EventError::Dependency)?;
                } else {
                    validate_public_intervening(condition)?;
                }
            }
            Timing::Step {
                step,
                player,
                only_first_postcombat_main,
            } => {
                let valid_limit = if matches!(self.source, SourceRoster::Graveyard | SourceRoster::Command) {
                    self.limit.is_none()
                } else {
                    valid_live_limit(self.limit)
                };
                if *step == Step::Opening
                    || (*only_first_postcombat_main && *step != Step::PostcombatMain)
                    || self.cardinality != Cardinality::EachMember
                    || !valid_limit
                    || (self.source == SourceRoster::Graveyard
                        && !self.is_graveyard_end_step_with_owned_arrival()
                        && (!matches!(player, StepPlayer::Owner)
                            || !self.valid_graveyard_step(*step)))
                    || (self.source == SourceRoster::Command
                        && matches!(
                            player,
                            StepPlayer::AttachedPermanentController { .. }
                                | StepPlayer::AttachedPlayer
                                | StepPlayer::ChosenOpponent
                        ))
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
                    || !valid_live_limit(self.limit)
                    || self.cardinality != Cardinality::EachMember
                    || predicate.zones.as_slice() != [Zone::Battlefield]
                    || (!*becomes_tapped && *mana_scope != TapManaScope::AnyTap)
                    || matches!(subject, SubjectRelation::OwnedCommander
                        | SubjectRelation::ControlledByEnchantedPlayer | SubjectRelation::SourceNotBlocking)
                {
                    return Err(EventError::Unsupported(
                        "unrepresented committed tap subscription",
                    ));
                }
                predicate.validate().map_err(EventError::Dependency)?;
            }
            Timing::Library { action, player } => {
                let source_ok = self.source == SourceRoster::Battlefield
                    || (self.source == SourceRoster::Graveyard && *action == LibraryTiming::SurveilPlayer
                        && *player == PlayerRelation::Controller
                        && self.limit.is_none() && self.intervening.is_none());
                if !source_ok || !valid_live_limit(self.limit)
                    || self.cardinality != Cardinality::EachMember
                    || (matches!(action, LibraryTiming::FirstSurveilPlayer | LibraryTiming::ConnivingCreatureController)
                        && (*player != PlayerRelation::Controller || self.limit.is_some() || self.intervening.is_some()))
                    || (*action == LibraryTiming::OwnLibrarySearcher
                        && (*player != PlayerRelation::Opponent || self.limit.is_some()
                            || self.intervening.is_some()))
                    || (matches!(action, LibraryTiming::ExploringCreatureControllerLand
                            | LibraryTiming::ExploringCreatureControllerNonland)
                        && (*player != PlayerRelation::Controller || self.limit.is_some()
                            || self.intervening.is_some()))
                {
                    return Err(EventError::Unsupported(
                        "unrepresented library action subscription",
                    ));
                }
            }
            Timing::FirstInvestigation => {
                if self.source != SourceRoster::Battlefield || self.limit.is_some()
                    || self.intervening.is_some() || self.cardinality != Cardinality::EachMember
                {
                    return Err(EventError::Unsupported("first investigation needs one battlefield observer"));
                }
            }
            Timing::DayNightChanged => {
                if self.source != SourceRoster::Battlefield || self.limit.is_some()
                    || self.intervening.is_some() || self.cardinality != Cardinality::EachMember
                {
                    return Err(EventError::Unsupported("day/night toggle requires one battlefield observer"));
                }
            }
            Timing::AttachedPlayerDraw | Timing::AttachedOpponentDraw | Timing::ActivePlayerSecondDraw => {
                if self.source != SourceRoster::Battlefield || self.intervening.is_some()
                    || self.limit.is_some() || self.cardinality != Cardinality::EachMember
                {
                    return Err(EventError::Unsupported("unrepresented attached-player draw"));
                }
            }
            Timing::Draw { player, ordinal } => {
                let graveyard_draw = self.source == SourceRoster::Graveyard
                    && matches!((player, ordinal),
                        (PlayerRelation::Controller, Some(3)) | (PlayerRelation::Opponent, Some(2)))
                    && self.limit.is_none() && self.intervening.is_none();
                if (self.source != SourceRoster::Battlefield && !graveyard_draw)
                    || !valid_live_limit(self.limit)
                    || self.cardinality != Cardinality::EachMember
                    || *ordinal == Some(0)
                {
                    return Err(EventError::Unsupported("unrepresented draw subscription"));
                }
            }
            Timing::SourceReceivesCombatDamage => {
                if self.source!=SourceRoster::Battlefield || self.cardinality!=Cardinality::OneOrMore
                    || self.limit.is_some() || self.intervening.is_some()
                {
                    return Err(EventError::Unsupported("combat damage received requires the exact battlefield cohort"));
                }
            }
            Timing::GoadedCombatDamageToOpponent => {
                if self.source != SourceRoster::Battlefield
                    || self.limit.is_some()
                    || self.intervening.is_some()
                    || self.cardinality != Cardinality::OneOrMore
                {
                    return Err(EventError::Unsupported("invalid goaded damage cohort"));
                }
            }
            Timing::ControlledCombatDamageToPlayer {
                excluded_subtype,
                required_subtype,
            } => {
                let valid_excluded = excluded_subtype.as_deref().is_none_or(is_valid_subtype_name);
                let valid_required = required_subtype.as_deref().is_none_or(is_valid_subtype_name);
                let disjoint = !matches!(
                    (excluded_subtype.as_deref(), required_subtype.as_deref()),
                    (Some(a), Some(b)) if a == b
                );
                if self.source != SourceRoster::Battlefield
                    || self.limit.is_some()
                    || self.intervening.is_some()
                    || self.cardinality != Cardinality::OneOrMore
                    || !valid_excluded
                    || !valid_required
                    || !disjoint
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
                    || !valid_live_limit(self.limit)
                    || self.cardinality != Cardinality::EachMember
                    || (matches!(
                        recipient,
                        SelfCombatDamageRecipient::PlayerOrBattle
                            | SelfCombatDamageRecipient::PlayerOrPlaneswalker
                            | SelfCombatDamageRecipient::PlayerOrPlaneswalkerOrBattle
                    ) && *opponents_only)
                {
                    return Err(EventError::Unsupported(
                        "unrepresented self combat-damage subscription",
                    ));
                }
            }
            Timing::SpellCast {
                subject,
                predicate,
                qualified_spell_cast_number,
                own_turn,
                off_turn,
                phases,
                min_mana_spent,
                qualified_spell_cast_number_ne,
                cast_mana_value_matches_source_counter,
                has_x_cost,
                caster_x_cost_spell_number,
                ..
            } => {
                if !matches!(
                    self.source,
                    SourceRoster::Battlefield | SourceRoster::Command | SourceRoster::Graveyard
                )
                    || !valid_live_limit(self.limit)
                    || self.cardinality != Cardinality::EachMember
                    || predicate.zones.as_slice() != [Zone::Stack]
                    || matches!(subject, SubjectRelation::OwnedCommander
                        | SubjectRelation::ControlledByEnchantedPlayer | SubjectRelation::SourceNotBlocking)
                    || *qualified_spell_cast_number == Some(0)
                    || *qualified_spell_cast_number_ne == Some(0)
                    || (qualified_spell_cast_number.is_some()
                        && qualified_spell_cast_number_ne.is_some())
                    || *caster_x_cost_spell_number == Some(0)
                    || (caster_x_cost_spell_number.is_some() && !*has_x_cost)
                    || cast_mana_value_matches_source_counter
                        .as_deref()
                        .is_some_and(|name| !is_valid_counter_name(name))
                    || (*own_turn && *off_turn)
                    || *min_mana_spent == Some(0)
                    || phases.iter().any(|p| *p == super::EventTimePhase::Setup)
                    || phases
                        .iter()
                        .enumerate()
                        .any(|(idx, p)| phases[idx + 1..].contains(p))
                {
                    return Err(EventError::Unsupported(
                        "unrepresented spell-cast subscription",
                    ));
                }
                predicate.validate().map_err(EventError::Dependency)?;
            }
            Timing::Expend { threshold } => {
                if *threshold == 0
                    || self.source != SourceRoster::Battlefield
                    || self.cardinality != Cardinality::EachMember
                    || self.limit.is_some()
                    || self.intervening.is_some()
                {
                    return Err(EventError::Unsupported("unsupported expend timing"));
                }
            }
            Timing::SpellCastOrCopy {
                subject, predicate, ..
            } => {
                if self.source != SourceRoster::Battlefield
                    || !valid_live_limit(self.limit)
                    || self.cardinality != Cardinality::EachMember
                    || predicate.zones.as_slice() != [Zone::Stack]
                    || matches!(subject, SubjectRelation::OwnedCommander
                        | SubjectRelation::ControlledByEnchantedPlayer | SubjectRelation::SourceNotBlocking)
                {
                    return Err(EventError::Unsupported(
                        "unrepresented spell-cast-or-copy subscription",
                    ));
                }
                predicate.validate().map_err(EventError::Dependency)?;
            }
            Timing::OpponentOffTurnDraw => {
                if self.source != SourceRoster::Battlefield || self.cardinality != Cardinality::EachMember
                    || self.limit != Some(UsageLimit::OncePerTurnLiveIncarnation) || self.intervening.is_some()
                {
                    return Err(EventError::Unsupported("opponent off-turn draw needs its exact once-per-turn observer"));
                }
            }
            Timing::Renowned { .. } | Timing::OpponentDrawExceptFirstDrawStep => {
                if self.source != SourceRoster::Battlefield
                    || self.cardinality != Cardinality::EachMember
                    || self.limit.is_some() || self.intervening.is_some()
                {
                    return Err(EventError::Unsupported("invalid committed renown or opposing extra draw subscription"));
                }
            }
            Timing::TokensCreated { creatures_only, first_this_turn } => {
                let supported = match self.cardinality {
                    Cardinality::EachMember => !*creatures_only && !*first_this_turn,
                    Cardinality::OneOrMore => *creatures_only != *first_this_turn,
                };
                if self.source != SourceRoster::Battlefield
                    || !supported || self.limit.is_some() || self.intervening.is_some()
                {
                    return Err(EventError::Unsupported("invalid token creation subscription"));
                }
            }
            Timing::SourceTransformedInto { name } => {
                if self.source != SourceRoster::Battlefield
                    || self.cardinality != Cardinality::EachMember
                    || self.limit.is_some()
                    || self.intervening.is_some()
                    || name.is_empty()
                    || name.trim() != name
                    || name.chars().any(char::is_control)
                {
                    return Err(EventError::Unsupported("invalid source transformation subscription"));
                }
            }
            Timing::Transformed { predicate } => {
                let controlled = ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: crate::game::artifacts::ControllerRelation::ContextController,
                    ..Default::default()
                };
                let supported = *predicate == ObjectPredicate {
                    types_all: vec![CardType::Creature],
                    subtypes_none: vec!["human".into()],
                    ..controlled.clone()
                } || *predicate == ObjectPredicate {
                    subtypes_any: vec!["phyrexian".into()],
                    ..controlled
                };
                if self.source != SourceRoster::Battlefield
                    || self.cardinality != Cardinality::EachMember
                    || self.limit.is_some()
                    || self.intervening.is_some()
                    || !supported
                {
                    return Err(EventError::Unsupported("unrepresented transform subscription"));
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
                    || matches!(subject, SubjectRelation::OwnedCommander
                        | SubjectRelation::ControlledByEnchantedPlayer | SubjectRelation::SourceNotBlocking)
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
                if (self.source != SourceRoster::Battlefield && !self.is_graveyard_clue_sacrifice_return())
                    || self
                        .limit
                        .is_some_and(|limit| limit != UsageLimit::OncePerTurnEventIncarnation)
                    || self.cardinality != Cardinality::EachMember
                    || predicate.zones.as_slice() != [Zone::Battlefield]
                    || matches!(subject, SubjectRelation::OwnedCommander
                        | SubjectRelation::ControlledByEnchantedPlayer | SubjectRelation::SourceNotBlocking)
                {
                    return Err(EventError::Unsupported(
                        "unrepresented sacrificed subscription",
                    ));
                }
                predicate.validate().map_err(EventError::Dependency)?;
            }
            Timing::LeaveGraveyard { predicate, destination, .. } => {
                let battlefield_observer = self.source == SourceRoster::Battlefield
                    && valid_live_limit(self.limit)
                    && matches!(self.cardinality, Cardinality::EachMember | Cardinality::OneOrMore)
                    && predicate.zones.as_slice() == [Zone::Graveyard]
                    && matches!(destination, None | Some(Zone::Exile));
                if !battlefield_observer && !self.is_graveyard_self_return() {
                    return Err(EventError::Unsupported(
                        "unrepresented leave-graveyard subscription",
                    ));
                }
                predicate.validate().map_err(EventError::Dependency)?;
            }
            Timing::Discard { player: PlayerRelation::Controller }
                if self.cardinality == Cardinality::OneOrMore =>
            {
                if self.source != SourceRoster::Battlefield
                    || self.limit.is_some()
                    || self.intervening.is_some()
                {
                    return Err(EventError::Unsupported("invalid controller discard batch"));
                }
            }
            Timing::ControllerRolledDice | Timing::ControllerActivatedLoyalty
            | Timing::LandEnteredOutsideOwnHand | Timing::CastOutsideOwnHand | Timing::CastFromExile => {
                if self.source != SourceRoster::Battlefield || self.cardinality != Cardinality::EachMember
                    || self.limit.is_some() || self.intervening.is_some()
                {
                    return Err(EventError::Unsupported("unrepresented committed action observer"));
                }
            }
            Timing::DungeonCompleted => {
                if !matches!(self.source, SourceRoster::Battlefield | SourceRoster::Graveyard)
                    || self.cardinality != Cardinality::EachMember
                    || self.limit.is_some() || self.intervening.is_some()
                {
                    return Err(EventError::Unsupported("unrepresented dungeon completion subscription"));
                }
            }
            Timing::LifeGain { scope } => {
                let source_ok = match scope {
                    LifeGainScope::FirstForController =>
                        matches!(self.source, SourceRoster::Graveyard | SourceRoster::Battlefield),
                    LifeGainScope::Opponent => self.source == SourceRoster::Graveyard,
                    LifeGainScope::FirstOnControllerTurn =>
                        self.source == SourceRoster::Battlefield,
                };
                if !source_ok || self.cardinality != Cardinality::EachMember
                    || self.limit.is_some() || self.intervening.is_some()
                {
                    return Err(EventError::Unsupported("unrepresented committed life gain subscription"));
                }
            }
            Timing::Life { recipient: PlayerRelation::Controller, direction: LifeDirection::Gain }
                if self.limit == Some(UsageLimit::OncePerTurnOptionalResult) =>
            {
                if self.source != SourceRoster::Battlefield
                    || self.cardinality != Cardinality::EachMember || self.intervening.is_some()
                {
                    return Err(EventError::Unsupported("unrepresented optional committed life gain"));
                }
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
            Timing::Cycled => {
                if self.source != SourceRoster::Graveyard
                    || self.limit.is_some()
                    || self.cardinality != Cardinality::EachMember
                {
                    return Err(EventError::Unsupported(
                        "unrepresented cycling subscription",
                    ));
                }
            }
            Timing::PermanentAbilityActivated { player, types_any } => {
                let recognized = matches!((*player, types_any.as_slice()),
                    (PlayerRelation::Opponent, [CardType::Artifact, CardType::Creature, CardType::Land])
                    | (PlayerRelation::Opponent, [CardType::Creature, CardType::Land])
                    | (PlayerRelation::Controller, [CardType::Artifact, CardType::Creature]));
                if !recognized || self.source != SourceRoster::Battlefield
                    || self.cardinality != Cardinality::EachMember
                    || self.limit.is_some() || self.intervening.is_some()
                {
                    return Err(EventError::Unsupported("unsupported permanent activation timing"));
                }
            }
            Timing::CardCycled { .. } => {
                if self.source != SourceRoster::Battlefield
                    || !valid_live_limit(self.limit)
                    || self.cardinality != Cardinality::EachMember
                {
                    return Err(EventError::Unsupported(
                        "unrepresented public cycling subscription",
                    ));
                }
            }
            Timing::SelfExploited => {
                if self.source != SourceRoster::Battlefield
                    || self.limit.is_some()
                    || self.cardinality != Cardinality::EachMember
                {
                    return Err(EventError::Unsupported(
                        "unrepresented self-exploited subscription",
                    ));
                }
            }
            Timing::SelfBecameMonstrous => {
                if self.source != SourceRoster::Battlefield
                    || self.limit.is_some()
                    || self.cardinality != Cardinality::EachMember
                {
                    return Err(EventError::Unsupported(
                        "unrepresented self-became-monstrous subscription",
                    ));
                }
            }
            Timing::SelfEnlisted { .. } => {
                if self.source != SourceRoster::Battlefield || self.limit.is_some()
                    || self.intervening.is_some() || self.cardinality != Cardinality::EachMember
                {
                    return Err(EventError::Unsupported("Enlist requires a direct battlefield subscription"));
                }
            }
            Timing::SelfExerted { linked_program } => {
                if self.source != SourceRoster::Battlefield
                    || self.limit.is_some()
                    || self.cardinality != Cardinality::EachMember
                    || linked_program.is_empty()
                    || linked_program != linked_program.trim()
                {
                    return Err(EventError::Unsupported(
                        "unrepresented self-exerted subscription",
                    ));
                }
            }
            Timing::LandPlayed {
                from_zone,
                exclude_from_zone,
                ..
            } => {
                let valid_zone = |zone: Option<Zone>| {
                    zone.is_none_or(|z| !matches!(z, Zone::Battlefield | Zone::Outside))
                };
                if self.source != SourceRoster::Battlefield
                    || !valid_live_limit(self.limit)
                    || self.cardinality != Cardinality::EachMember
                    || !valid_zone(*from_zone)
                    || !valid_zone(*exclude_from_zone)
                    || from_zone.zip(*exclude_from_zone).is_some_and(|(a, b)| a == b)
                {
                    return Err(EventError::Unsupported(
                        "unrepresented land-played subscription",
                    ));
                }
            }
            Timing::RoomFullyUnlocked { .. } => {
                if !matches!(self.source, SourceRoster::Battlefield | SourceRoster::Graveyard)
                    || !valid_live_limit(self.limit)
                    || self.cardinality != Cardinality::EachMember
                {
                    return Err(EventError::Unsupported(
                        "unrepresented room-fully-unlocked subscription",
                    ));
                }
            }
            Timing::BecameTarget { subject, .. } => {
                if self.source != SourceRoster::Battlefield
                    || !valid_live_limit(self.limit)
                    || self.cardinality != Cardinality::EachMember
                {
                    return Err(EventError::Unsupported(
                        "unrepresented became-target subscription",
                    ));
                }
                subject.validate()?;
            }
            Timing::CommittedCrime { .. } => {
                if !matches!(self.source, SourceRoster::Battlefield | SourceRoster::Graveyard)
                    || !valid_live_limit(self.limit)
                    || self.cardinality != Cardinality::EachMember
                {
                    return Err(EventError::Unsupported(
                        "unrepresented committed-crime subscription",
                    ));
                }
            }
            Timing::CounterPlaced {
                subject,
                predicate,
                counter,
                per_counter,
                threshold,
                actor_controller,
            } => {
                let optional_result = self.limit == Some(UsageLimit::OncePerTurnOptionalResult)
                    && *actor_controller && !*per_counter && threshold.is_none()
                    && counter.as_deref() == Some("+1/+1") && self.intervening.is_none();
                if (*per_counter && threshold.is_some())
                    || self.source != SourceRoster::Battlefield
                    || (!optional_result && !valid_live_limit(self.limit))
                    || self.cardinality != Cardinality::EachMember
                    || predicate.zones.as_slice() != [Zone::Battlefield]
                    || matches!(subject, SubjectRelation::OwnedCommander
                        | SubjectRelation::ControlledByEnchantedPlayer | SubjectRelation::SourceNotBlocking)
                    || *threshold == Some(0)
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
                last_only,
                exile_source,
                owner_only,
            } => {
                let valid_zone = if *exile_source {
                    self.source == SourceRoster::Exile
                        && *subject == SubjectRelation::Source
                        && predicate.zones.as_slice() == [Zone::Exile]
                } else {
                    self.source == SourceRoster::Battlefield
                        && predicate.zones.as_slice() == [Zone::Battlefield]
                };
                if !valid_zone
                    || (*owner_only && (!*exile_source || *last_only || counter.as_deref() != Some("time")
                        || self.limit.is_some() || self.intervening.is_some()))
                    || !valid_live_limit(self.limit)
                    || self.cardinality != Cardinality::EachMember
                    || matches!(subject, SubjectRelation::OwnedCommander
                        | SubjectRelation::ControlledByEnchantedPlayer | SubjectRelation::SourceNotBlocking)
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
                    || matches!(subject, SubjectRelation::OwnedCommander
                        | SubjectRelation::ControlledByEnchantedPlayer | SubjectRelation::SourceNotBlocking)
                {
                    return Err(EventError::Unsupported(
                        "unrepresented attachment-changed subscription",
                    ));
                }
                predicate.validate().map_err(EventError::Dependency)?;
            }
            Timing::Attack { subject } => {
                if let AttackSubject::PlayerAttacked {
                    attacker, defender: PlayerAttackedDefender::ControllerOrPlaneswalker,
                    min_attackers, per_player,
                } = subject
                    && (!matches!(attacker, PlayerAttackedAttacker::Opponent)
                        || !matches!(*min_attackers, 1 | 2)
                        || *per_player || self.limit.is_some() || self.intervening.is_some())
                {
                    return Err(EventError::Unsupported("unsupported defended attack grouping"));
                }
                if let AttackSubject::PlayerAttacked {
                    attacker, defender: PlayerAttackedDefender::OpponentWithMoreLife,
                    min_attackers, per_player,
                } = subject
                    && (!matches!(attacker, PlayerAttackedAttacker::Any) || *min_attackers != 1
                        || !*per_player || self.limit.is_some() || self.intervening.is_some())
                {
                    return Err(EventError::Unsupported("unsupported opponent life grouping"));
                }
                if let AttackSubject::PlayerAttacked {
                    attacker, defender: PlayerAttackedDefender::InitiativeHolder,
                    min_attackers, per_player,
                } = subject
                    && (!matches!(attacker, PlayerAttackedAttacker::Controller) || *min_attackers != 1
                        || !*per_player || self.limit.is_some() || self.intervening.is_some()
                        || self.source != SourceRoster::Battlefield
                        || self.cardinality != Cardinality::EachMember)
                {
                    return Err(EventError::Unsupported("invalid initiative-holder attack observer"));
                }
                let valid_min = !matches!(
                    subject,
                    AttackSubject::SelfWithMinAttackers { minimum: 0 }
                        | AttackSubject::ControlledWithMinAttackers { minimum: 0 }
                        | AttackSubject::SourceWithMinTotalPower { minimum: 0 }
                        | AttackSubject::ControlledFirstCombat { minimum: 0 }
                        | AttackSubject::AttachedWithMinAttackers { minimum: 0 }
                        | AttackSubject::PlayerAttacked { min_attackers: 0, .. }
                        | AttackSubject::PlayerAttacks { min_attackers: 0, .. }
                );
                let valid_subtype = match subject {
                    AttackSubject::SelfWithoutOtherControlledSubtype { subtype } => {
                        (1..=64).contains(&subtype.len())
                            && subtype
                                .bytes()
                                .all(|byte| byte.is_ascii_lowercase() || byte == b'-')
                    }
                    _ => true,
                };
                let valid_cardinality = match self.cardinality {
                    Cardinality::EachMember => !matches!(
                        subject,
                        AttackSubject::PlayerAttacked { per_player: false, .. }
                            | AttackSubject::PlayerAttacks { .. }
                            | AttackSubject::ControlledFirstCombat { .. }
                            | AttackSubject::QualifiedDeclaration { .. }
                            | AttackSubject::SourceOrControlledCommander
                    ),
                    Cardinality::OneOrMore => matches!(
                        subject,
                        AttackSubject::Controlled
                            | AttackSubject::SourceOrControlledCommander
                            | AttackSubject::ControlledWithMinAttackers { .. }
                            | AttackSubject::ControlledFirstCombat { .. }
                            | AttackSubject::DefendingRecipient { .. }
                            | AttackSubject::QualifiedControlled { .. }
                            | AttackSubject::QualifiedBatch { .. }
                            | AttackSubject::QualifiedDeclaration { .. }
                            | AttackSubject::PlayerAttacked { per_player: false, .. }
                            | AttackSubject::PlayerAttacks { .. }
                    ),
                };
                let battlefield_only = matches!(
                    subject,
                    AttackSubject::SourceSaddled
                        | AttackSubject::DirectPlayerAttack { .. }
                        | AttackSubject::SourceAttackingBattle
                        | AttackSubject::TwoLegendaryAttackers | AttackSubject::TwoFlyingAttackers
                        | AttackSubject::DefendingPlayerOrPlaneswalker
                        | AttackSubject::SourceOrAttachedCreature
                        | AttackSubject::QualifiedPlayerBatch { .. }
                        | AttackSubject::QualifiedPlayerOrPlaneswalker { .. }
                        | AttackSubject::OpponentAttackRecipientGroup
                        | AttackSubject::PlayerAttacked { .. }
                        | AttackSubject::PlayerAttacks { .. }
                        | AttackSubject::ControlledFirstCombat { .. }
                        | AttackSubject::AttachedFirstCombat
                        | AttackSubject::SourceFirstDeclaredAttackThisTurn
                        | AttackSubject::AttackingAttachedPlayer
                        | AttackSubject::AttachedWithMinAttackers { .. }
                        | AttackSubject::SelfWithLegendaryCoAttacker
                        | AttackSubject::SourceOrControlledCommanderAlone
                        | AttackSubject::SourceOrControlledCommander
                        | AttackSubject::SelfWithoutOtherControlledSubtype { .. }
                );
                let command_declaration = self.source == SourceRoster::Command
                    && self.intervening == Some(InterveningCondition::SourceInZone { zone: Zone::Command })
                    && matches!(subject, AttackSubject::QualifiedDeclaration { minimum: 1, .. });
                if (!matches!(self.source, SourceRoster::Battlefield | SourceRoster::Graveyard)
                    && !command_declaration)
                    || !valid_live_limit(self.limit)
                    || !valid_cardinality
                    || !valid_min
                    || !valid_subtype
                    || (battlefield_only && self.source != SourceRoster::Battlefield)
                {
                    return Err(EventError::Unsupported(
                        "unrepresented attack subscription",
                    ));
                }
                match subject {
                    AttackSubject::QualifiedDeclaration { predicate, minimum } => {
                        // Every filter used for count or representative selection must
                        // be readable from the saved declaration, even after departures.
                        let sealed = ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            types_all: vec![CardType::Creature],
                            subtypes_all: predicate.subtypes_all.clone(),
                            keywords_all: predicate.keywords_all.clone(),
                            ..ObjectPredicate::default()
                        };
                        let presence_guard = self.intervening == Some(
                            InterveningCondition::SourceInZone { zone: self.source.zone() },
                        );
                        if predicate != &sealed || *minimum == 0
                            || (*minimum < 3 && !presence_guard)
                            || (presence_guard && (predicate.subtypes_all.len() != 1
                                || !predicate.keywords_all.is_empty()))
                            || self.source == SourceRoster::Graveyard
                            || self.limit.is_some()
                            || (self.intervening.is_some() && !presence_guard)
                        {
                            return Err(EventError::Unsupported("unsupported counted attack declaration"));
                        }
                        predicate.validate().map_err(EventError::Dependency)?;
                    }
                    AttackSubject::OpponentAttackRecipientGroup => {
                        if self.limit.is_some() || self.intervening.is_some() {
                            return Err(EventError::Unsupported("invalid opponent attack recipient group"));
                        }
                    }
                    AttackSubject::QualifiedPlayerOrPlaneswalker { predicate } => {
                        use crate::game::artifacts::object_predicate::PowerBound;
                        let sealed = ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            types_all: vec![CardType::Creature],
                            power: predicate.power,
                            ..ObjectPredicate::default()
                        };
                        if predicate != &sealed
                            || !matches!(predicate.power, Some(PowerBound::AtMost(_)))
                            || self.limit.is_some() || self.intervening.is_some()
                        {
                            return Err(EventError::Unsupported("unsupported player or planeswalker attack filter"));
                        }
                        predicate.validate().map_err(EventError::Dependency)?;
                    }
                    AttackSubject::ControlledChosenType => {
                        if self.source != SourceRoster::Battlefield || self.cardinality != Cardinality::EachMember
                            || self.limit.is_some() || self.intervening.is_some()
                        {
                            return Err(EventError::Unsupported("chosen-type attack requires a battlefield per-attacker subscription"));
                        }
                    }
                    AttackSubject::QualifiedControlled { predicate }
                    | AttackSubject::QualifiedControlledAlone { predicate }
                    | AttackSubject::QualifiedPlayerBatch { predicate }
                    | AttackSubject::QualifiedBatch { predicate, .. } => {
                        if matches!(subject, AttackSubject::QualifiedPlayerBatch { .. }) {
                            // Only facts sealed on the declaration may influence grouping.
                            let allowed = ObjectPredicate {
                                zones: vec![Zone::Battlefield],
                                types_all: vec![CardType::Creature],
                                subtypes_all: predicate.subtypes_all.clone(),
                                token: predicate.token,
                                power: predicate.power,
                                ..ObjectPredicate::default()
                            };
                            if predicate != &allowed
                                || predicate.subtypes_all.len() > 1
                                || !matches!(predicate.power, None | Some(crate::game::artifacts::object_predicate::PowerBound::AtLeast(_)))
                                || self.limit.is_some()
                                || self.intervening.is_some()
                            {
                                return Err(EventError::Unsupported("unsupported per-player attack filter"));
                            }
                        }
                        if predicate.zones.as_slice() != [Zone::Battlefield] {
                            return Err(EventError::Unsupported(
                                "attack subject predicate must target battlefield",
                            ));
                        }
                        predicate.validate().map_err(EventError::Dependency)?;
                    }
                    _ => {}
                }
            }
            Timing::Unblocked { subject } => {
                if self.source != SourceRoster::Battlefield
                    || !valid_live_limit(self.limit)
                    || self.cardinality != Cardinality::EachMember
                    || !matches!(subject, AttackSubject::Source)
                {
                    return Err(EventError::Unsupported(
                        "unrepresented unblocked subscription",
                    ));
                }
            }
            Timing::BlockPair { attacker } => {
                if self.source != SourceRoster::Battlefield
                    || !valid_live_limit(self.limit)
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
            Timing::BlockCounterpartPair { counterpart } => {
                if self.source != SourceRoster::Battlefield
                    || !valid_live_limit(self.limit)
                    || self.cardinality != Cardinality::EachMember
                {
                    return Err(EventError::Unsupported(
                        "unrepresented block-counterpart-pair subscription",
                    ));
                }
                if let Some(predicate) = counterpart {
                    if predicate.zones.as_slice() != [Zone::Battlefield] {
                        return Err(EventError::Unsupported(
                            "block-counterpart-pair predicate must target battlefield",
                        ));
                    }
                    predicate.validate().map_err(EventError::Dependency)?;
                }
            }
            Timing::BecomesBlockedBy { blocker } => {
                if self.source != SourceRoster::Battlefield
                    || !valid_live_limit(self.limit)
                    || self.cardinality != Cardinality::EachMember
                {
                    return Err(EventError::Unsupported(
                        "unrepresented becomes-blocked-by subscription",
                    ));
                }
                if let Some(predicate) = blocker {
                    if predicate.zones.as_slice() != [Zone::Battlefield] {
                        return Err(EventError::Unsupported(
                            "becomes-blocked-by predicate must target battlefield",
                        ));
                    }
                    predicate.validate().map_err(EventError::Dependency)?;
                }
            }
            Timing::Block { .. }
            | Timing::BecomesBlocked { .. }
            | Timing::EquippedCombatDamageToPlayer
            | Timing::EquippedBlockedByCreature
            | Timing::Echo
            | Timing::KickedEntry => {
                if self.source != SourceRoster::Battlefield
                    || !valid_live_limit(self.limit)
                    || self.cardinality != Cardinality::EachMember
                {
                    return Err(EventError::Unsupported(
                        "unrepresented combat or upkeep subscription",
                    ));
                }
            }
            Timing::FaceDownEntry { predicate } => {
                let controlled = ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: crate::game::artifacts::ControllerRelation::ContextController,
                    ..ObjectPredicate::default()
                };
                let creatures = ObjectPredicate {
                    types_any: vec![CardType::Creature],
                    ..controlled.clone()
                };
                if self.source != SourceRoster::Battlefield
                    || self.cardinality != Cardinality::EachMember
                    || !valid_live_limit(self.limit)
                    || self.intervening.is_some()
                    || ![controlled, creatures].contains(predicate)
                {
                    return Err(EventError::Unsupported("invalid face-down entry subscription"));
                }
            }
            Timing::PaidEntryCopyEntry { instance_id } => {
                if instance_id.trim().is_empty() {
                    return Err(EventError::Invalid(
                        "paid entry copy subscription requires a non-empty instance_id",
                    ));
                }
                if self.source != SourceRoster::Battlefield
                    || !valid_live_limit(self.limit)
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

    fn validate_zone_common(
        &self,
        transition: ZoneTiming,
        subject: SubjectRelation,
        predicate: &ObjectPredicate,
        mana_value_at_most: Option<u32>,
        equipped: Option<bool>,
    ) -> Result<(), EventError> {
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
        if matches!(subject, SubjectRelation::SourceNotBlocking | SubjectRelation::ControlledByEnchantedPlayer) {
            let exact = match subject {
                SubjectRelation::SourceNotBlocking => {
                    transition == ZoneTiming::Dies && *predicate == ObjectPredicate {
                        zones: vec![Zone::Battlefield], ..Default::default()
                    }
                }
                SubjectRelation::ControlledByEnchantedPlayer => {
                    transition == ZoneTiming::Enter && [CardType::Land, CardType::Creature].into_iter()
                        .any(|kind| *predicate == ObjectPredicate {
                            zones: vec![Zone::Battlefield], types_all: vec![kind], ..Default::default()
                        })
                }
                _ => false,
            };
            if !exact || self.cardinality != Cardinality::EachMember || self.source != SourceRoster::Battlefield
                || self.intervening.is_some() || self.limit.is_some()
                || !matches!(self.timing, Timing::Zone {
                    token: None, mana_value_at_most: None, equipped: None, ..
                })
            {
                return Err(EventError::Unsupported("zone fact requires its exact battlefield subscription"));
            }
        }
        if subject == SubjectRelation::OwnedCommander && transition != ZoneTiming::Enter {
            return Err(EventError::Unsupported(
                "commander relation requires actual arrival",
            ));
        }
        if mana_value_at_most.is_some() && transition != ZoneTiming::Enter {
            return Err(EventError::Unsupported(
                "prior mana-value lookback is not represented",
            ));
        }
        let valid_source = match transition {
            ZoneTiming::Enter | ZoneTiming::EnterGraveyard => {
                matches!(
                    self.source,
                    SourceRoster::Battlefield | SourceRoster::Graveyard
                )
            }
            _ => self.source == SourceRoster::Battlefield,
        };
        let expected_zone = match transition {
            ZoneTiming::EnterGraveyard => Zone::Graveyard,
            _ => Zone::Battlefield,
        };
        if !valid_source || predicate.zones != [expected_zone] {
            return Err(EventError::Unsupported(
                "zone trigger requires its fixed observation stage",
            ));
        }
        predicate.validate().map_err(EventError::Dependency)?;
        let expected = match transition {
            ZoneTiming::Enter | ZoneTiming::EnterGraveyard => UsageLimit::OncePerTurnLiveIncarnation,
            ZoneTiming::Leave | ZoneTiming::Dies | ZoneTiming::PutIntoGraveyard => {
                UsageLimit::OncePerTurnEventIncarnation
            }
        };
        if self.limit.is_some_and(|limit| limit != expected) {
            return Err(EventError::Unsupported(
                "trigger limit has the wrong source stage",
            ));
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
            Timing::Zone { transition, .. } | Timing::ZoneFiltered { transition, .. } => {
                transition.window()
            }
            Timing::ChosenTypeEntry { .. } => ObservationWindow::AfterCommit,
            Timing::Sacrificed { .. } | Timing::LeaveGraveyard { .. }
            | Timing::OwnedAttackingSubtypeDeath { .. } => {
                ObservationWindow::BeforeDeparture
            }
            Timing::Step { .. }
            | Timing::Draw { .. }
            | Timing::AttachedPlayerDraw
            | Timing::AttachedOpponentDraw
            | Timing::ActivePlayerSecondDraw
            | Timing::DayNightChanged
            | Timing::FirstInvestigation
            | Timing::Tap { .. }
            | Timing::Library { .. }
            | Timing::Attack { .. }
            | Timing::Unblocked { .. }
            | Timing::Block { .. }
            | Timing::BlockPair { .. }
            | Timing::BlockCounterpartPair { .. }
            | Timing::BecomesBlocked { .. }
            | Timing::BecomesBlockedBy { .. }
            | Timing::EquippedCombatDamageToPlayer
            | Timing::EquippedBlockedByCreature
            | Timing::GoadedCombatDamageToOpponent | Timing::ControlledCombatDamageToPlayer { .. } | Timing::SourceReceivesCombatDamage
            | Timing::SelfCombatDamage { .. }
            | Timing::SpellCast { .. }
            | Timing::Expend { .. }
            | Timing::SpellCastOrCopy { .. }
            | Timing::Transformed { .. }
            | Timing::SourceTransformedInto { .. }
            | Timing::TokensCreated { .. }
            | Timing::OpponentDrawExceptFirstDrawStep
            | Timing::OpponentOffTurnDraw
            | Timing::Renowned { .. }
            | Timing::TurnedFaceUp { .. }
            | Timing::SelfDamageDealt { .. }
            | Timing::DamageDealtToSelf { .. }
            | Timing::Discard { .. }
            | Timing::Cycled
            | Timing::PermanentAbilityActivated { .. }
            | Timing::CardCycled { .. }
            | Timing::RoomFullyUnlocked { .. }
            | Timing::BecameTarget { .. }
            | Timing::CommittedCrime { .. }
            | Timing::Life { .. }
            | Timing::LifeGain { .. }
            | Timing::DungeonCompleted
            | Timing::ControllerRolledDice | Timing::ControllerActivatedLoyalty
            | Timing::LandEnteredOutsideOwnHand | Timing::CastOutsideOwnHand | Timing::CastFromExile
            | Timing::CounterPlaced { .. }
            | Timing::CounterRemoved { .. }
            | Timing::AttachmentChanged { .. }
            | Timing::KickedEntry
            | Timing::FaceDownEntry { .. }
            | Timing::PaidEntryCopyEntry { .. }
            | Timing::Echo
            | Timing::SelfExploited
            | Timing::SelfBecameMonstrous
            | Timing::SelfExerted { .. }
            | Timing::SelfEnlisted { .. }
            | Timing::LandPlayed { .. }
            | Timing::StateCondition { .. } => ObservationWindow::AfterCommit,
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

/// Verified paid Offspring / Squad cast-cost count carried onto the entering
/// permanent's `ZoneChanged` event (CR 702.175 / CR 702.157).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PaidEntryCopyReceipt {
    pub instance_id: String,
    pub count: u32,
}

/// An alternate casting method proved on the exact permanent-spell arrival.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum EntryPaidMethod {
    Surge(EventId),
    Escape(EventId),
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ChosenTypeEntryRecipient {
    Creature,
    AnotherCreature,
    Permanent,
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
    pub paid_entry_copy: Option<PaidEntryCopyReceipt>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub unpaid_tribute_link: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub madness_cast: Option<EventId>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub entry_paid_method: Option<EntryPaidMethod>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub promised_gift: Option<(EventId, SeatId)>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub equipped: Option<bool>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub blocking_before: Option<bool>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub controller_attachments: Vec<ObjectRef>,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub sacrificed: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub milled: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub entered_face_down: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub entered_tapped: Option<bool>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) chosen_entry_type: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(super) participants: Option<super::event_context::ZoneChangeParticipants>,
}

impl ZoneDetails {
    pub(crate) fn departing_controller(&self) -> Option<SeatId> {
        self.participants.map(|roles| roles.controller)
            .or_else(|| self.before.as_ref().map(|facts| facts.controller))
    }

    pub(crate) fn committed_owner(&self) -> Option<SeatId> {
        self.participants.map(|roles| roles.owner)
    }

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
            paid_entry_copy: None,
            unpaid_tribute_link: None,
            madness_cast: None,
            entry_paid_method: None,
            promised_gift: None,
            equipped,
            blocking_before: None,
            controller_attachments: Vec::new(),
            sacrificed: false,
            milled: false,
            entered_face_down: false,
            entered_tapped: None,
            chosen_entry_type: None,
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
    pub paid_entry_copy: Option<&'a PaidEntryCopyReceipt>,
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
    match_zone_batch_with_counters(subscription, observer, window, members, |_, _| None)
}

pub(super) fn match_zone_batch_with_counters<'a>(
    subscription: &Subscription,
    observer: Observer,
    window: ObservationWindow,
    members: &[ZoneMember<'_>],
    counters_before: impl Fn(EventId, ObjectRef) -> Option<&'a std::collections::BTreeMap<String, u32>>,
) -> Result<Vec<SubscriptionContext>, EventError> {
    if !matches!(
        subscription.timing,
        Timing::Zone { .. }
            | Timing::ZoneFiltered { .. }
            | Timing::KickedEntry
            | Timing::PaidEntryCopyEntry { .. }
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
            }
            | Timing::ZoneFiltered {
                transition,
                subject,
                predicate,
                token,
                mana_value_at_most,
                equipped,
                ..
            } => {
                let (from_zone, exclude_from_zone, to_zones, active_player_only) =
                    match &subscription.timing {
                        Timing::ZoneFiltered {
                            from_zone,
                            exclude_from_zone,
                            to_zones,
                            active_player_only,
                            ..
                        } => (
                            *from_zone,
                            *exclude_from_zone,
                            to_zones.as_slice(),
                            *active_player_only,
                        ),
                        _ => (None, None, &[][..], false),
                    };
                let facts = match transition {
                    ZoneTiming::Enter
                        if member.origin != Zone::Battlefield
                            && member.destination == Zone::Battlefield =>
                    {
                        member.arrival
                    }
                    ZoneTiming::EnterGraveyard
                        if member.origin != Zone::Graveyard
                            && member.destination == Zone::Graveyard =>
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
                let owner_meta = matches!(*transition, ZoneTiming::EnterGraveyard
                    | ZoneTiming::Enter | ZoneTiming::Leave | ZoneTiming::PutIntoGraveyard);
                let owner_ok = if owner_meta {
                    predicate.owner.is_none_or(|relation| {
                        member
                            .participants
                            .map(|participants| participants.owner)
                            .is_some_and(|actual_owner| {
                                relation.matches(
                                    observer.controller,
                                    Some(observer.owner),
                                    None,
                                    actual_owner,
                                )
                            })
                    })
                } else {
                    true
                };
                let zone_has_meta = matches!(
                    *transition,
                    ZoneTiming::EnterGraveyard | ZoneTiming::Enter | ZoneTiming::Leave
                );
                let commander_ok = if zone_has_meta {
                    predicate
                        .commander
                        .is_none_or(|required| required == member.commander_owner.is_some())
                } else {
                    true
                };
                let uses_counters = matches!(transition, ZoneTiming::Leave | ZoneTiming::Dies)
                    && predicate.state_predicate.as_ref().is_some_and(|filter|
                        filter.has_any_counter.is_some() || filter.counter_minimum.is_some());
                let predicate_ok = if uses_counters
                    || (owner_meta && predicate.owner.is_some())
                    || (zone_has_meta && predicate.commander.is_some())
                {
                    let mut stripped = predicate.clone();
                    if owner_meta { stripped.owner = None; }
                    if zone_has_meta { stripped.commander = None; }
                    if uses_counters && let Some(filter) = stripped.state_predicate.take() {
                        use crate::game::artifacts::object_predicate::ObjectStateFacts;
                        if !filter.matches(ObjectStateFacts {
                            counters: counters_before(member.event, facts.reference),
                            ..Default::default()
                        }) {
                            continue;
                        }
                    }
                    matches(facts, &stripped, relative)
                } else {
                    matches(facts, predicate, relative)
                };
                let ok = from_zone.is_none_or(|expected| member.origin == expected)
                    && exclude_from_zone.is_none_or(|excluded| member.origin != excluded)
                    && (to_zones.is_empty() || to_zones.contains(&member.destination))
                    && (!active_player_only || member.active_player == Some(observer.controller))
                    && mana_value_at_most
                        .is_none_or(|limit| member.mana_value.is_some_and(|value| value <= limit))
                    && token.is_none_or(|value| value == member.token)
                    && equipped.is_none_or(|value| member.equipped == Some(value))
                    && (if *subject == SubjectRelation::OwnedCommander {
                        member.commander_owner == Some(observer.controller)
                    } else {
                        subject.matches(observer.source, facts.reference)
                    })
                    && owner_ok
                    && commander_ok
                    && predicate_ok;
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
            Timing::PaidEntryCopyEntry { instance_id } => {
                if member.origin == Zone::Battlefield || member.destination != Zone::Battlefield {
                    continue;
                }
                let facts = member.arrival.ok_or(EventError::Invalid(
                    "zone subscription is missing its observation-stage facts",
                ))?;
                (member.paid_entry_copy.is_some_and(|receipt| {
                    receipt.instance_id == *instance_id && receipt.count > 0
                }) && SubjectRelation::Source.matches(observer.source, facts.reference))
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
                destination,
            } => {
                if member.origin != Zone::Graveyard || member.destination == Zone::Graveyard
                    || destination.is_some_and(|expected| member.destination != expected)
                {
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

/// Whether `event` is the first committed `StepBegan { active, step: Step::PostcombatMain }`
/// emitted during `turn` in the game's event journal.
pub(crate) fn is_first_postcombat_main_of_turn(
    state: &State,
    event: EventId,
    turn: u64,
    active: SeatId,
) -> bool {
    if event.0 == 0 || turn == 0 {
        return false;
    }
    let mut current_turn: Option<u64> = None;
    let mut seen_target = false;
    for row in super::journal(state) {
        if row.id > event {
            break;
        }
        match row.kind {
            super::EventKind::Scheduler(crate::game::scheduler::SchedulerEvent::TurnBegan {
                number,
                ..
            }) => {
                current_turn = Some(number);
            }
            super::EventKind::Scheduler(crate::game::scheduler::SchedulerEvent::StepBegan {
                active: step_active,
                step: Step::PostcombatMain,
            }) => {
                if current_turn == Some(turn) && step_active == active {
                    if row.id == event {
                        seen_target = true;
                        break;
                    }
                    return false;
                }
            }
            _ => {}
        }
    }
    seen_target
}

/// State-aware variant of [`match_actual_step`] that enforces
/// `only_first_postcombat_main` against committed journal receipts.
pub(crate) fn match_actual_step_in_state(
    state: &State,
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
    let Timing::Step {
        step,
        player,
        only_first_postcombat_main,
    } = &subscription.timing
    else {
        return Ok(None);
    };
    if *only_first_postcombat_main
        && (actual != Step::PostcombatMain
            || !is_first_postcombat_main_of_turn(state, event, turn, active))
    {
        return Ok(None);
    }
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

/// The scheduler calls this only for the actual step boundary it committed.
///
/// Subscriptions with `only_first_postcombat_main: true` fail closed here
/// because verifying the postcombat main-phase ordinal requires journal state;
/// callers with `&State` should use [`match_actual_step_in_state`].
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
    let Timing::Step {
        step,
        player,
        only_first_postcombat_main,
    } = &subscription.timing
    else {
        return Ok(None);
    };
    if *only_first_postcombat_main {
        return Ok(None);
    }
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

    pub(crate) fn was_used(&self, turn: u64, source: ObjectRef, ability: &str) -> bool {
        self.turn == Some(turn) && self.used.binary_search_by(|key| {
            key.source.cmp(&source).then_with(|| key.ability.as_str().cmp(ability))
        }).is_ok()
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
        && (if observer.zone == Zone::Graveyard {
            observer.owner == observer.controller && player.matches(observer.owner, seat)
        } else {
            player.matches(observer.controller, seat)
        })
        && ordinal.is_none_or(|expected| expected == facts.ordinal)
}

pub(super) fn matches_spell_cast_base(
    timing: &Timing,
    source: ObjectRef,
    controller: SeatId,
    facts: &CharacteristicFacts,
) -> bool {
    let Timing::SpellCast {
        subject,
        predicate,
        ..
    } = timing
    else {
        return false;
    };
    let relative = MatchContext {
        controller,
        source: Some(source),
    };
    subject.matches(source, facts.reference) && matches(facts, predicate, relative)
}

/// State-aware variant of [`matches_spell_cast_base`] that evaluates
/// `ObjectPredicate::owner` (and other live state fields) against the exact
/// live object incarnation via [`matches_with_state`]. Falls back to `matches`
/// (failing closed on `owner: Some(_)`) when that incarnation is no longer live.
pub(super) fn matches_spell_cast_base_with_state(
    state: &State,
    catalog: &Catalog,
    timing: &Timing,
    source: ObjectRef,
    controller: SeatId,
    facts: &CharacteristicFacts,
) -> bool {
    let Timing::SpellCast {
        subject,
        predicate,
        ..
    } = timing
    else {
        return false;
    };
    if !subject.matches(source, facts.reference) {
        return false;
    }
    let relative = MatchContext {
        controller,
        source: Some(source),
    };
    if let Ok(card) = state.object(facts.reference) {
        return matches_with_state(state, catalog, card, facts, predicate, relative);
    }
    matches(facts, predicate, relative)
}

pub fn matches_spell_cast_facts(
    timing: &Timing,
    source: ObjectRef,
    controller: SeatId,
    facts: &CharacteristicFacts,
) -> bool {
    let Timing::SpellCast {
        from_zone,
        exclude_from_zone,
        qualified_spell_cast_number,
        creature_target_controllers,
        kicked,
        matches_source_chosen_color,
        creature_target_controlled_by_source,
        increment_paid_mana_exceeds_source_size,
        zero_mana_spent,
        no_colored_mana_spent,
        paid_with_treasure_mana,
        own_turn,
        off_turn,
        phases,
        matches_source_chosen_creature_type,
        has_adventure,
        min_mana_spent,
        qualified_spell_cast_number_ne,
        cast_mana_value_matches_source_counter,
        cast_mana_value_exceeds_source_controller_experience,
        opposing_noncreature_cast_below_source_power,
        cast_paid_mana_exceeds_source_power,
        source_attacking_at_controller_cast,
        controller_cast_creature_spell_power_min,
        has_x_cost,
        caster_x_cost_spell_number,
        ..
    } = timing
    else {
        return false;
    };
    if from_zone.is_some()
        || exclude_from_zone.is_some()
        || qualified_spell_cast_number.is_some()
        || qualified_spell_cast_number_ne.is_some()
        || cast_mana_value_matches_source_counter.is_some()
        || *cast_mana_value_exceeds_source_controller_experience
        || *opposing_noncreature_cast_below_source_power
        || *cast_paid_mana_exceeds_source_power
        || *source_attacking_at_controller_cast
        || controller_cast_creature_spell_power_min.is_some()
        || *has_x_cost
        || caster_x_cost_spell_number.is_some()
        || *creature_target_controllers
        || *kicked
        || *matches_source_chosen_color
        || *creature_target_controlled_by_source
        || *increment_paid_mana_exceeds_source_size
        || *zero_mana_spent
        || *no_colored_mana_spent
        || *paid_with_treasure_mana
        || *own_turn
        || *off_turn
        || !phases.is_empty()
        || *matches_source_chosen_creature_type
        || *has_adventure
        || min_mana_spent.is_some()
    {
        return false;
    }
    matches_spell_cast_base(timing, source, controller, facts)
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

/// Match a dedicated `Timing::Cycled` subscription against a committed
/// `ActivationAccess::CyclingHand` departure. Never matches `Timing::Discard`.
pub fn matches_cycled(
    subscription: &Subscription,
    observer: Observer,
    cycled_by: SeatId,
    cycled_source: ObjectRef,
) -> bool {
    let Timing::Cycled = subscription.timing else {
        return false;
    };
    subscription.source.zone() == observer.zone
        && observer.owner == cycled_by
        && observer.source == cycled_source
}

/// Match a dedicated `Timing::CardCycled` battlefield observer subscription
/// against a committed `EventKind::Cycled` activation. Never matches
/// `Timing::Discard` or self-only `Timing::Cycled`.
pub fn matches_card_cycled(
    subscription: &Subscription,
    observer: Observer,
    cycled_by: SeatId,
    cycled_source: ObjectRef,
) -> bool {
    let Timing::CardCycled {
        player,
        exclude_self,
    } = subscription.timing
    else {
        return false;
    };
    subscription.source.zone() == observer.zone
        && player.matches(observer.controller, cycled_by)
        && (!exclude_self || observer.source != cycled_source)
}

/// Match a dedicated `Timing::SelfExploited` subscription against a committed
/// exploit sacrifice (CR 702.110b/c). Never matches `Timing::Sacrificed` or
/// `ZoneTiming::Dies`.
pub fn matches_self_exploited(
    subscription: &Subscription,
    observer: Observer,
    controller: SeatId,
    exploiter: ObjectRef,
) -> bool {
    let Timing::SelfExploited = subscription.timing else {
        return false;
    };
    subscription.source.zone() == observer.zone
        && observer.zone == Zone::Battlefield
        && observer.source == exploiter
        && observer.controller == controller
}

/// Match a dedicated `Timing::SelfBecameMonstrous` subscription against a
/// committed monstrous transition (CR 701.31a). Fails closed on any other
/// timing, zone, controller, or permanent.
pub fn matches_self_became_monstrous(
    subscription: &Subscription,
    observer: Observer,
    controller: SeatId,
    permanent: ObjectRef,
) -> bool {
    let Timing::SelfBecameMonstrous = subscription.timing else {
        return false;
    };
    subscription.source.zone() == observer.zone
        && observer.zone == Zone::Battlefield
        && observer.source == permanent
        && observer.controller == controller
}

/// Match a dedicated `Timing::SelfExerted` subscription against a committed
/// exert action (CR 701.39). Fails closed on any other timing, zone,
/// controller, permanent, or linked program identity.
pub fn matches_self_exerted(
    subscription: &Subscription,
    observer: Observer,
    controller: SeatId,
    permanent: ObjectRef,
    linked_program: &str,
) -> bool {
    let Timing::SelfExerted {
        linked_program: expected,
    } = &subscription.timing
    else {
        return false;
    };
    subscription.source.zone() == observer.zone
        && observer.zone == Zone::Battlefield
        && observer.source == permanent
        && observer.controller == controller
        && expected == linked_program
}

/// Match a dedicated `Timing::LandPlayed` subscription against a committed
/// land play (CR 305.1). Never aliases `ZoneTiming::Enter`.
pub fn matches_land_played(
    subscription: &Subscription,
    observer: Observer,
    actor: SeatId,
    land: ObjectRef,
    origin: Zone,
    legendary: bool,
) -> bool {
    let Timing::LandPlayed {
        player,
        exclude_self,
        legendary_only,
        from_zone,
        exclude_from_zone,
    } = subscription.timing
    else {
        return false;
    };
    subscription.source.zone() == observer.zone
        && observer.zone == Zone::Battlefield
        && player.matches(observer.controller, actor)
        && (!exclude_self || observer.source != land)
        && (!legendary_only || legendary)
        && from_zone.is_none_or(|zone| zone == origin)
        && exclude_from_zone.is_none_or(|zone| zone != origin)
}

pub fn matches_counter_placed(
    timing: &Timing,
    source: ObjectRef,
    controller: SeatId,
    subject_facts: &CharacteristicFacts,
    counter: &str,
    amount: u32,
    actor: Option<SeatId>,
) -> bool {
    let Timing::CounterPlaced {
        subject,
        predicate,
        counter: required,
        per_counter: _,
        threshold: _,
        actor_controller,
    } = timing
    else {
        return false;
    };
    if amount == 0 {
        return false;
    }
    if *actor_controller && actor != Some(controller) {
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
        ..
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
    use crate::game::events::event_context::ZoneChangeParticipants;
    use crate::game::state::ObjectId;

    fn reference(id: u64, incarnation: u32) -> ObjectRef {
        ObjectRef {
            id: ObjectId(id),
            incarnation,
        }
    }

    #[test]
    fn owner_draw_checks_live_zone_and_ordinal() {
        let owner = SeatId(0);
        let observer = Observer { source: reference(1, 2), owner, controller: owner, zone: Zone::Graveyard };
        let facts = DrawFacts { turn: 1, ordinal: 3, own_step_ordinal: None };
        let mut sub = Subscription {
            source: SourceRoster::Graveyard,
            timing: Timing::Draw { player: PlayerRelation::Controller, ordinal: Some(3) },
            cardinality: Cardinality::EachMember, limit: None, intervening: None,
        };
        assert!(sub.requires_v6() && sub.validate().is_ok());
        assert!(matches_draw(&sub, observer, owner, facts));
        assert!(!matches_draw(&sub, observer, SeatId(1), facts));
        assert!(!matches_draw(&sub, observer, owner, DrawFacts { ordinal: 2, ..facts }));
        assert!(!matches_draw(&sub, Observer { zone: Zone::Battlefield, ..observer }, owner, facts));
        sub.timing = Timing::Draw { player: PlayerRelation::Any, ordinal: None };
        assert!(sub.validate().is_err());
        sub.timing = Timing::AttachedPlayerDraw;
        assert!(sub.validate().is_err());
        sub.source = SourceRoster::Battlefield;
        assert!(sub.validate().is_ok() && sub.requires_v6());
        assert!(!matches_draw(&sub, observer, owner, facts));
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
    fn departure_counter_snapshot_is_member_specific_and_missing_is_not_empty() {
        use crate::game::artifacts::object_predicate::{CounterMinimumFilter, ObjectStatePredicate};
        use std::collections::BTreeMap;
        let observer = Observer {
            source: reference(1, 2), controller: SeatId(0), owner: SeatId(0), zone: Zone::Battlefield,
        };
        let rows = [creature(2, SeatId(0)), creature(3, SeatId(0)), creature(4, SeatId(0))];
        let members: Vec<_> = rows.iter().enumerate().map(|(i, facts)| ZoneMember {
            event: EventId(10 + i as u64), origin: Zone::Battlefield, destination: Zone::Graveyard,
            before: Some(facts), arrival: None, token: false, mana_value: None, commander_owner: None,
            kicked_entry: false, paid_entry_copy: None, equipped: None, sacrificed: false,
            participants: None, active_player: None,
        }).collect();
        let coin = BTreeMap::from([("coin".to_owned(), 1u32)]);
        let empty = BTreeMap::new();
        for (filter, expected) in [
            (ObjectStatePredicate { has_any_counter: Some(true), ..Default::default() }, Some(10)),
            (ObjectStatePredicate { has_any_counter: Some(false), ..Default::default() }, Some(11)),
            (ObjectStatePredicate { counter_minimum: Some(CounterMinimumFilter {
                counter_name: "coin".into(), minimum: 1,
            }), ..Default::default() }, Some(10)),
            (ObjectStatePredicate { counter_minimum: Some(CounterMinimumFilter {
                counter_name: "+1/+1".into(), minimum: 1,
            }), ..Default::default() }, None),
        ] {
            let subscription = Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Zone {
                    transition: ZoneTiming::Leave, subject: SubjectRelation::Other,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield], state_predicate: Some(filter), ..Default::default()
                    },
                    token: None, mana_value_at_most: None, equipped: None,
                },
                cardinality: Cardinality::EachMember, limit: None, intervening: None,
            };
            subscription.validate().unwrap();
            let window = ObservationWindow::BeforeDeparture;
            let result = match_zone_batch_with_counters(&subscription, observer, window, &members,
                |event, prior| match event.0 {
                    10 if prior == rows[0].reference => Some(&coin),
                    11 if prior == rows[1].reference => Some(&empty),
                    _ => None,
                }).unwrap();
            let expected: Vec<_> = expected.into_iter().map(|id| SubscriptionContext::Zone {
                members: vec![BoundMember { event: EventId(id), subject: rows[(id - 10) as usize].reference }],
            }).collect();
            assert_eq!(result, expected);
            assert!(match_zone_batch(&subscription, observer, window, &members).unwrap().is_empty());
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
            paid_entry_copy: None,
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
            paid_entry_copy: None,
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
                from_zone: None,
                exclude_from_zone: None,
                qualified_spell_cast_number: None,
                creature_target_controllers: false,
                kicked: false,
                matches_source_chosen_color: false,
                creature_target_controlled_by_source: false,
                increment_paid_mana_exceeds_source_size: false,
                zero_mana_spent: false,
                no_colored_mana_spent: false,
                paid_with_treasure_mana: false,
                own_turn: false,
                off_turn: false,
                phases: Vec::new(),
                matches_source_chosen_creature_type: false,
                has_adventure: false,
                min_mana_spent: None,
                qualified_spell_cast_number_ne: None,
                cast_mana_value_matches_source_counter: None,
                cast_mana_value_exceeds_source_controller_experience: false,
                opposing_noncreature_cast_below_source_power: false,
                cast_paid_mana_exceeds_source_power: false,
                source_attacking_at_controller_cast: false,
                controller_cast_creature_spell_power_min: None,
                has_x_cost: false,
                caster_x_cost_spell_number: None,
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
                from_zone: None,
                exclude_from_zone: None,
                qualified_spell_cast_number: None,
                creature_target_controllers: false,
                kicked: false,
                matches_source_chosen_color: false,
                creature_target_controlled_by_source: false,
                increment_paid_mana_exceeds_source_size: false,
                zero_mana_spent: false,
                no_colored_mana_spent: false,
                paid_with_treasure_mana: false,
                own_turn: false,
                off_turn: false,
                phases: Vec::new(),
                matches_source_chosen_creature_type: false,
                has_adventure: false,
                min_mana_spent: None,
                qualified_spell_cast_number_ne: None,
                cast_mana_value_matches_source_counter: None,
                cast_mana_value_exceeds_source_controller_experience: false,
                opposing_noncreature_cast_below_source_power: false,
                cast_paid_mana_exceeds_source_power: false,
                source_attacking_at_controller_cast: false,
                controller_cast_creature_spell_power_min: None,
                has_x_cost: false,
                caster_x_cost_spell_number: None,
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
    fn negated_intervening_preserves_the_inner_binding_requirements() {
        let negate = |condition| PublicCondition::Not { condition: Box::new(condition) };
        for condition in [
            PublicCondition::AnyHandCountAtMost { maximum: 0 },
            PublicCondition::OpponentGraveyardCountAtLeast { minimum: 1 },
        ] {
            assert!(validate_public_intervening(&condition).is_ok());
            assert!(validate_public_intervening(&negate(condition)).is_ok());
        }
        assert!(validate_public_intervening(&negate(
            PublicCondition::CastDuringOwnMainPhase,
        )).is_err());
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
                only_first_postcombat_main: false,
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
                per_counter: false,
                threshold: None,
                actor_controller: false,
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
            per_counter: false,
            threshold: None,
            actor_controller: false,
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
            None,
        ));
        assert!(!matches_counter_placed(
            &counter_timing,
            reference(1, 2),
            controller,
            &subject_facts,
            "-1/-1",
            1,
            None,
        ));
        assert!(!matches_counter_placed(
            &counter_timing,
            reference(1, 2),
            controller,
            &subject_facts,
            "+1/+1",
            0,
            None,
        ));
        let actor_timing = Timing::CounterPlaced {
            subject: SubjectRelation::Any,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..Default::default()
            },
            counter: Some("+1/+1".into()),
            per_counter: false,
            threshold: None,
            actor_controller: true,
        };
        assert!(matches_counter_placed(
            &actor_timing,
            reference(9, 1),
            controller,
            &subject_facts,
            "+1/+1",
            1,
            Some(controller),
        ));
        assert!(!matches_counter_placed(
            &actor_timing,
            reference(9, 1),
            controller,
            &subject_facts,
            "+1/+1",
            1,
            Some(SeatId(1)),
        ));
        assert!(!matches_counter_placed(
            &actor_timing,
            reference(9, 1),
            controller,
            &subject_facts,
            "+1/+1",
            1,
            None,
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
            paid_entry_copy: None,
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
            AttackSubject::SourceAttackingBattle,
            AttackSubject::DirectPlayerAttack { opponent_only: false, minimum_power: Some(4), has_counter: false },
            AttackSubject::TwoLegendaryAttackers,
            AttackSubject::TwoFlyingAttackers,
            AttackSubject::DefendingPlayerOrPlaneswalker,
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
            BlockSubject::AttachedBlocker,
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
                destination: None,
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

        let becomes_blocked_by: Subscription = serde_json::from_value(serde_json::json!({
            "source": "battlefield",
            "timing": {
                "kind": "becomes_blocked_by",
                "blocker": {
                    "zones": ["battlefield"],
                    "types_all": ["creature"]
                }
            },
            "cardinality": "each_member"
        }))
        .unwrap();
        becomes_blocked_by.validate().unwrap();
        assert!(becomes_blocked_by.requires_v6());
        assert_eq!(becomes_blocked_by.window(), ObservationWindow::AfterCommit);

        let unfiltered_becomes_blocked_by: Subscription = serde_json::from_value(serde_json::json!({
            "source": "battlefield",
            "timing": { "kind": "becomes_blocked_by" },
            "cardinality": "each_member"
        }))
        .unwrap();
        unfiltered_becomes_blocked_by.validate().unwrap();
        assert_eq!(
            unfiltered_becomes_blocked_by.timing,
            Timing::BecomesBlockedBy { blocker: None }
        );

        let mut bad_becomes_blocked_by = becomes_blocked_by.clone();
        if let Timing::BecomesBlockedBy { blocker } = &mut bad_becomes_blocked_by.timing {
            blocker.as_mut().unwrap().zones = vec![Zone::Graveyard];
        }
        assert!(bad_becomes_blocked_by.validate().is_err());

        let mut bad_source_becomes_blocked_by = becomes_blocked_by.clone();
        bad_source_becomes_blocked_by.source = SourceRoster::Graveyard;
        assert!(bad_source_becomes_blocked_by.validate().is_err());

        let mut bad_card_becomes_blocked_by = becomes_blocked_by;
        bad_card_becomes_blocked_by.cardinality = Cardinality::OneOrMore;
        assert!(bad_card_becomes_blocked_by.validate().is_err());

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
            paid_entry_copy: None,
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
            paid_entry_copy: None,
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
            paid_entry_copy: None,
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
            paid_entry_copy: None,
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
            paid_entry_copy: None,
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
            paid_entry_copy: None,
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
                destination: None,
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
            paid_entry_copy: None,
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
            paid_entry_copy: None,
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
            paid_entry_copy: None,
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
            paid_entry_copy: None,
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
            paid_entry_copy: None,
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
            AttackSubject::SourceOrAttachedCreature,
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
            owner_only: false,
            subject: SubjectRelation::Source,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..Default::default()
            },
            counter: Some("time".into()),
            last_only: true,
            exile_source: false,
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
        // Gatewatch Beacon / W4B-OtherEntry: SourceCounterAtLeast is valid on any battlefield entry.
        assert!(on_any_enter.validate().is_ok());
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
                from_zone: None,
                exclude_from_zone: None,
                qualified_spell_cast_number: None,
                creature_target_controllers: false,
                kicked: false,
                matches_source_chosen_color: false,
                creature_target_controlled_by_source: false,
                increment_paid_mana_exceeds_source_size: false,
                zero_mana_spent: false,
                no_colored_mana_spent: false,
                paid_with_treasure_mana: false,
                own_turn: false,
                off_turn: false,
                phases: Vec::new(),
                matches_source_chosen_creature_type: false,
                has_adventure: false,
                min_mana_spent: None,
                qualified_spell_cast_number_ne: None,
                cast_mana_value_matches_source_counter: None,
                cast_mana_value_exceeds_source_controller_experience: false,
                opposing_noncreature_cast_below_source_power: false,
                cast_paid_mana_exceeds_source_power: false,
                source_attacking_at_controller_cast: false,
                controller_cast_creature_spell_power_min: None,
                has_x_cost: false,
                caster_x_cost_spell_number: None,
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
                only_first_postcombat_main: false,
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

    #[test]
    fn graveyard_main_phase_subscription_requires_owner_and_first_main() {
        let mut sub = Subscription {
            source: SourceRoster::Graveyard,
            timing: Timing::Step {
                step: Step::PrecombatMain, player: StepPlayer::Owner,
                only_first_postcombat_main: false,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };
        assert!(sub.validate().is_ok());
        assert!(sub.requires_v6());
        let Timing::Step { step, .. } = &mut sub.timing else { panic!("expected step") };
        *step = Step::PostcombatMain;
        assert!(sub.validate().is_err());
        sub.timing = Timing::Step {
            step: Step::PrecombatMain, player: StepPlayer::Controller(PlayerRelation::Any),
            only_first_postcombat_main: false,
        };
        assert!(sub.validate().is_err());
    }

    #[test]
    fn guarded_graveyard_steps_require_owner_and_matching_history() {
        use crate::game::artifacts::quantity::{TurnMetric, ZoneScope};
        let mut sub = Subscription {
            source: SourceRoster::Graveyard,
            timing: Timing::Step {
                step: Step::End, player: StepPlayer::Owner, only_first_postcombat_main: false,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: Some(InterveningCondition::Public {
                condition: PublicCondition::QuantityAtLeast {
                    subject: ConditionSubject::Source, minimum: 3,
                    quantity: QueryQuantity {
                        domain: QueryDomain::TurnHistory(TurnMetric::LifeGained { scope: ZoneScope::Controller }),
                        predicate: ObjectPredicate::default(),
                        reduction: QueryReduction::Count,
                    },
                },
            }),
        };
        assert!(sub.requires_v6());
        assert!(sub.validate().is_ok());
        sub.timing = Timing::Step {
            step: Step::End, player: StepPlayer::Controller(PlayerRelation::Any),
            only_first_postcombat_main: false,
        };
        assert!(sub.validate().is_err());
        sub.timing = Timing::Step {
            step: Step::BeginningCombat, player: StepPlayer::Owner, only_first_postcombat_main: false,
        };
        assert!(sub.validate().is_err());
        sub.intervening = None;
        assert!(sub.validate().is_err());
    }

    #[test]
    fn cycled_timing_is_distinct_from_discard_and_v6_gated() {
        let controller = SeatId(0);
        let opponent = SeatId(1);
        let card_gy = reference(42, 2);
        let other_gy = reference(42, 1);

        let cycled = Subscription {
            source: SourceRoster::Graveyard,
            timing: Timing::Cycled,
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };
        assert!(cycled.requires_v4());
        assert!(!cycled.requires_v5());
        assert!(cycled.requires_v6());
        assert_eq!(cycled.window(), ObservationWindow::AfterCommit);
        cycled.validate().unwrap();

        let encoded = serde_json::to_string(&cycled.timing).unwrap();
        assert_eq!(encoded, r#"{"kind":"cycled"}"#);
        let decoded: Timing = serde_json::from_str(&encoded).unwrap();
        assert_eq!(decoded, Timing::Cycled);

        let discard = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Discard {
                player: PlayerRelation::Any,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };
        discard.validate().unwrap();

        let gy_observer = Observer {
            source: card_gy,
            owner: controller,
            controller,
            zone: Zone::Graveyard,
        };
        let bf_observer = Observer {
            source: card_gy,
            owner: controller,
            controller,
            zone: Zone::Battlefield,
        };

        // Positive: exact graveyard incarnation owned by the cycling seat.
        assert!(matches_cycled(&cycled, gy_observer, controller, card_gy));
        // Negative: never aliases Timing::Discard in either direction.
        assert!(!matches_cycled(&discard, gy_observer, controller, card_gy));
        assert!(!matches_cycled(&discard, bf_observer, controller, card_gy));
        assert!(!matches_discard(&cycled, gy_observer, controller));
        assert!(!matches_discard(&cycled, bf_observer, controller));
        // Negative: wrong zone, wrong seat, or wrong incarnation.
        assert!(!matches_cycled(&cycled, bf_observer, controller, card_gy));
        assert!(!matches_cycled(&cycled, gy_observer, opponent, card_gy));
        assert!(!matches_cycled(&cycled, gy_observer, controller, other_gy));

        // Validation rejects non-graveyard roster, limits, and OneOrMore cardinality.
        let mut wrong_zone = cycled.clone();
        wrong_zone.source = SourceRoster::Battlefield;
        assert!(wrong_zone.validate().is_err());

        let mut wrong_command = cycled.clone();
        wrong_command.source = SourceRoster::Command;
        assert!(wrong_command.validate().is_err());

        let mut with_limit = cycled.clone();
        with_limit.limit = Some(UsageLimit::OncePerTurnLiveIncarnation);
        assert!(with_limit.validate().is_err());

        let mut one_or_more = cycled.clone();
        one_or_more.cardinality = Cardinality::OneOrMore;
        assert!(one_or_more.validate().is_err());

        // Battlefield public cycling (`Timing::CardCycled`).
        let bf_perm = reference(77, 1);
        let bf_perm_observer = Observer {
            source: bf_perm,
            owner: controller,
            controller,
            zone: Zone::Battlefield,
        };
        let card_cycled_any = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::CardCycled {
                player: PlayerRelation::Any,
                exclude_self: false,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };
        assert!(card_cycled_any.requires_v4());
        assert!(!card_cycled_any.requires_v5());
        assert!(card_cycled_any.requires_v6());
        assert_eq!(card_cycled_any.window(), ObservationWindow::AfterCommit);
        card_cycled_any.validate().unwrap();
        let cc_encoded = serde_json::to_string(&card_cycled_any.timing).unwrap();
        let cc_decoded: Timing = serde_json::from_str(&cc_encoded).unwrap();
        assert_eq!(cc_decoded, card_cycled_any.timing);

        let card_cycled_you = Subscription {
            timing: Timing::CardCycled {
                player: PlayerRelation::Controller,
                exclude_self: true,
            },
            ..card_cycled_any.clone()
        };
        let card_cycled_opp = Subscription {
            timing: Timing::CardCycled {
                player: PlayerRelation::Opponent,
                exclude_self: false,
            },
            ..card_cycled_any.clone()
        };
        // Positive: matching player and zone.
        assert!(matches_card_cycled(&card_cycled_any, bf_perm_observer, controller, card_gy));
        assert!(matches_card_cycled(&card_cycled_any, bf_perm_observer, opponent, card_gy));
        assert!(matches_card_cycled(&card_cycled_you, bf_perm_observer, controller, card_gy));
        assert!(matches_card_cycled(&card_cycled_opp, bf_perm_observer, opponent, card_gy));
        // Negative: wrong player, self excluded, wrong zone, or cross-alias.
        assert!(!matches_card_cycled(&card_cycled_you, bf_perm_observer, opponent, card_gy));
        assert!(!matches_card_cycled(&card_cycled_you, bf_perm_observer, controller, bf_perm));
        assert!(!matches_card_cycled(&card_cycled_opp, bf_perm_observer, controller, card_gy));
        assert!(!matches_card_cycled(&card_cycled_any, gy_observer, controller, card_gy));
        assert!(!matches_card_cycled(&discard, bf_perm_observer, controller, card_gy));
        assert!(!matches_card_cycled(&cycled, bf_perm_observer, controller, card_gy));
        assert!(!matches_discard(&card_cycled_any, bf_perm_observer, controller));
        assert!(!matches_cycled(&card_cycled_any, gy_observer, controller, card_gy));

        // Validation rejects Graveyard roster and OneOrMore cardinality for CardCycled.
        let mut cc_wrong_zone = card_cycled_any.clone();
        cc_wrong_zone.source = SourceRoster::Graveyard;
        assert!(cc_wrong_zone.validate().is_err());
        let mut cc_batch = card_cycled_any;
        cc_batch.cardinality = Cardinality::OneOrMore;
        assert!(cc_batch.validate().is_err());
    }

    #[test]
    fn graveyard_enter_spell_cast_and_dies_public_intervening_validate() {
        let graveyard_enter = Subscription {
            source: SourceRoster::Graveyard,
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
            intervening: None,
        };
        graveyard_enter.validate().unwrap();

        let mut graveyard_leave = graveyard_enter.clone();
        if let Timing::Zone { transition, .. } = &mut graveyard_leave.timing {
            *transition = ZoneTiming::Leave;
        }
        assert!(graveyard_leave.validate().is_err());

        let graveyard_spell_cast = Subscription {
            source: SourceRoster::Graveyard,
            timing: Timing::SpellCast {
                subject: SubjectRelation::Any,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Stack],
                    ..Default::default()
                },
                from_zone: None,
                exclude_from_zone: None,
                qualified_spell_cast_number: None,
                creature_target_controllers: false,
                kicked: false,
                matches_source_chosen_color: false,
                creature_target_controlled_by_source: false,
                increment_paid_mana_exceeds_source_size: false,
                zero_mana_spent: false,
                no_colored_mana_spent: false,
                paid_with_treasure_mana: false,
                own_turn: false,
                off_turn: false,
                phases: Vec::new(),
                matches_source_chosen_creature_type: false,
                has_adventure: false,
                min_mana_spent: None,
                qualified_spell_cast_number_ne: None,
                cast_mana_value_matches_source_counter: None,
                cast_mana_value_exceeds_source_controller_experience: false,
                opposing_noncreature_cast_below_source_power: false,
                cast_paid_mana_exceeds_source_power: false,
                source_attacking_at_controller_cast: false,
                controller_cast_creature_spell_power_min: None,
                has_x_cost: false,
                caster_x_cost_spell_number: None,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };
        graveyard_spell_cast.validate().unwrap();

        let dies_max_speed = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Zone {
                transition: ZoneTiming::Dies,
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
            intervening: Some(InterveningCondition::Public {
                condition: PublicCondition::ControllerMaxSpeed,
            }),
        };
        dies_max_speed.validate().unwrap();
    }

    #[test]
    fn wave_5a_attack_subjects_validate_gate_and_round_trip() {
        let qualified = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Attack {
                subject: AttackSubject::QualifiedControlled {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_all: vec![CardType::Creature],
                        ..Default::default()
                    },
                },
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };
        qualified.validate().unwrap();
        assert!(qualified.requires_v6());
        assert!(qualified.requires_v5());
        assert!(qualified.requires_v4());
        let decoded: Subscription =
            serde_json::from_value(serde_json::to_value(&qualified).unwrap()).unwrap();
        assert_eq!(decoded, qualified);

        let mut qualified_batch = qualified.clone();
        qualified_batch.cardinality = Cardinality::OneOrMore;
        qualified_batch.validate().unwrap();

        let mut bad_zone = qualified;
        if let Timing::Attack {
            subject: AttackSubject::QualifiedControlled { predicate },
        } = &mut bad_zone.timing
        {
            predicate.zones = vec![Zone::Graveyard];
        }
        assert!(bad_zone.validate().is_err());

        let saddled = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Attack {
                subject: AttackSubject::SourceSaddled,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };
        saddled.validate().unwrap();
        assert!(saddled.requires_v6());
        assert!(saddled.requires_v5());
        assert!(saddled.requires_v4());
        let decoded_saddled: Subscription =
            serde_json::from_value(serde_json::to_value(&saddled).unwrap()).unwrap();
        assert_eq!(decoded_saddled, saddled);

        let mut saddled_batch = saddled.clone();
        saddled_batch.cardinality = Cardinality::OneOrMore;
        assert!(saddled_batch.validate().is_err());

        let mut saddled_graveyard = saddled;
        saddled_graveyard.source = SourceRoster::Graveyard;
        assert!(saddled_graveyard.validate().is_err());
    }

    #[test]
    fn wave_5a_state_condition_timing_validates_gates_and_round_trips() {
        let state_cond = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::StateCondition {
                condition: PublicCondition::QuantityAtMost {
                    quantity: QueryQuantity {
                        domain: QueryDomain::Battlefield,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            types_all: vec![CardType::Land],
                            ..Default::default()
                        },
                        reduction: QueryReduction::Count,
                    },
                    maximum: 0,
                },
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };
        state_cond.validate().unwrap();
        assert!(state_cond.requires_v6());
        assert!(!state_cond.requires_v5());
        assert!(state_cond.requires_v4());
        assert_eq!(state_cond.window(), ObservationWindow::AfterCommit);
        let decoded: Subscription =
            serde_json::from_value(serde_json::to_value(&state_cond).unwrap()).unwrap();
        assert_eq!(decoded, state_cond);

        let mut gy_source = state_cond.clone();
        gy_source.source = SourceRoster::Graveyard;
        assert!(gy_source.validate().is_err());

        let mut bad_card = state_cond.clone();
        bad_card.cardinality = Cardinality::OneOrMore;
        assert!(bad_card.validate().is_err());

        let mut spell_cast_cond = state_cond;
        spell_cast_cond.timing = Timing::StateCondition {
            condition: PublicCondition::CastDuringOwnMainPhase,
        };
        assert!(spell_cast_cond.validate().is_err());
    }

    #[test]
    fn wave_5a_source_entry_cast_validates_gates_and_round_trips() {
        let controller = SeatId(0);
        let opponent = SeatId(1);
        assert!(CasterScope::Any.matches(controller, controller));
        assert!(CasterScope::Any.matches(controller, opponent));
        assert!(CasterScope::Controller.matches(controller, controller));
        assert!(!CasterScope::Controller.matches(controller, opponent));
        assert!(CasterScope::Opponent.matches(controller, opponent));
        assert!(!CasterScope::Opponent.matches(controller, controller));

        let entry_cast = Subscription {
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
            intervening: Some(InterveningCondition::SourceEntryCast {
                origin: Some(Zone::Hand),
                caster: CasterScope::Controller,
                spent_color: Some(ManaColor::Red),
                paid_treasure: true,
            }),
        };
        entry_cast.validate().unwrap();
        assert!(entry_cast.requires_v6());
        assert!(!entry_cast.requires_v5());
        assert!(entry_cast.requires_v4());
        let json = serde_json::to_value(&entry_cast).unwrap();
        let decoded: Subscription = serde_json::from_value(json).unwrap();
        assert_eq!(decoded, entry_cast);

        let default_ic: InterveningCondition = serde_json::from_value(serde_json::json!({
            "kind": "source_entry_cast"
        }))
        .unwrap();
        assert_eq!(
            default_ic,
            InterveningCondition::SourceEntryCast {
                origin: None,
                caster: CasterScope::Any,
                spent_color: None,
                paid_treasure: false,
            }
        );

        let mut bad_origin = entry_cast.clone();
        bad_origin.intervening = Some(InterveningCondition::SourceEntryCast {
            origin: Some(Zone::Battlefield),
            caster: CasterScope::Any,
            spent_color: None,
            paid_treasure: false,
        });
        assert!(bad_origin.validate().is_err());

        let mut other_subject = entry_cast;
        if let Timing::Zone { subject, .. } = &mut other_subject.timing {
            *subject = SubjectRelation::Other;
        }
        assert!(other_subject.validate().is_err());
    }

    #[test]
    fn source_entry_declared_cast_cost_validates_and_roundtrips() {
        let mut sub = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Zone {
                transition: ZoneTiming::Enter,
                subject: SubjectRelation::Source,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    ..ObjectPredicate::default()
                },
                token: None,
                mana_value_at_most: None,
                equipped: None,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: Some(InterveningCondition::SourceEntryDeclaredCastCost {
                instance_ids: vec!["front:bargain:1".into()],
            }),
        };
        sub.validate().unwrap();
        assert!(sub.requires_v6());
        assert!(!sub.requires_v5());
        assert!(sub.requires_v4());
        let json = serde_json::to_value(&sub).unwrap();
        let decoded: Subscription = serde_json::from_value(json).unwrap();
        assert_eq!(decoded, sub);

        sub.intervening = Some(InterveningCondition::SourceEntryDeclaredCastCost {
            instance_ids: vec![],
        });
        assert!(sub.validate().is_err());

        sub.intervening = Some(InterveningCondition::SourceEntryDeclaredCastCost {
            instance_ids: vec![String::new()],
        });
        assert!(sub.validate().is_err());

        sub.intervening = Some(InterveningCondition::SourceEntryDeclaredCastCost {
            instance_ids: vec!["front:bargain:1".into()],
        });
        if let Timing::Zone { subject, .. } = &mut sub.timing {
            *subject = SubjectRelation::Other;
        }
        assert!(sub.validate().is_err());
    }

    #[test]
    fn wave_5a_zone_filtered_validates_round_trips_and_matches_batch() {
        let controller = SeatId(0);
        let opponent = SeatId(1);
        let observer = Observer {
            source: reference(1, 2),
            owner: controller,
            controller,
            zone: Zone::Battlefield,
        };
        let sub = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::ZoneFiltered {
                transition: ZoneTiming::Leave,
                subject: SubjectRelation::Other,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    ..Default::default()
                },
                token: Some(false),
                mana_value_at_most: None,
                equipped: None,
                from_zone: Some(Zone::Battlefield),
                exclude_from_zone: None,
                to_zones: vec![Zone::Graveyard, Zone::Exile],
                active_player_only: true,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };
        sub.validate().unwrap();
        assert!(sub.requires_v6());
        assert!(!sub.requires_v5());
        assert!(sub.requires_v4());
        assert_eq!(sub.window(), ObservationWindow::BeforeDeparture);
        let decoded: Subscription =
            serde_json::from_value(serde_json::to_value(&sub).unwrap()).unwrap();
        assert_eq!(decoded, sub);

        let a = creature(2, controller);
        let b = creature(3, controller);
        let c = creature(4, controller);
        let d = creature(5, controller);
        let members = [
            ZoneMember {
                event: EventId(300),
                origin: Zone::Battlefield,
                destination: Zone::Exile,
                before: Some(&a),
                arrival: None,
                token: false,
                mana_value: None,
                commander_owner: None,
                kicked_entry: false,
            paid_entry_copy: None,
                equipped: None,
                sacrificed: false,
                participants: None,
                active_player: Some(controller),
            },
            ZoneMember {
                event: EventId(301),
                origin: Zone::Battlefield,
                destination: Zone::Hand,
                before: Some(&b),
                arrival: None,
                token: false,
                mana_value: None,
                commander_owner: None,
                kicked_entry: false,
            paid_entry_copy: None,
                equipped: None,
                sacrificed: false,
                participants: None,
                active_player: Some(controller),
            },
            ZoneMember {
                event: EventId(302),
                origin: Zone::Battlefield,
                destination: Zone::Graveyard,
                before: Some(&c),
                arrival: None,
                token: false,
                mana_value: None,
                commander_owner: None,
                kicked_entry: false,
            paid_entry_copy: None,
                equipped: None,
                sacrificed: false,
                participants: None,
                active_player: Some(opponent),
            },
            ZoneMember {
                event: EventId(303),
                origin: Zone::Battlefield,
                destination: Zone::Graveyard,
                before: Some(&d),
                arrival: None,
                token: false,
                mana_value: None,
                commander_owner: None,
                kicked_entry: false,
            paid_entry_copy: None,
                equipped: None,
                sacrificed: false,
                participants: None,
                active_player: None,
            },
        ];
        assert_eq!(
            match_zone_batch(
                &sub,
                observer,
                ObservationWindow::BeforeDeparture,
                &members,
            )
            .unwrap(),
            vec![SubscriptionContext::Zone {
                members: vec![BoundMember {
                    event: EventId(300),
                    subject: reference(2, 2),
                }],
            }],
        );

        let mut dup_dest = sub.clone();
        if let Timing::ZoneFiltered { to_zones, .. } = &mut dup_dest.timing {
            *to_zones = vec![Zone::Exile, Zone::Exile];
        }
        assert!(dup_dest.validate().is_err());

        let mut bad_dest = sub.clone();
        if let Timing::ZoneFiltered { to_zones, .. } = &mut bad_dest.timing {
            *to_zones = vec![Zone::Battlefield];
        }
        assert!(bad_dest.validate().is_err());

        let mut bad_origin = sub;
        if let Timing::ZoneFiltered { from_zone, .. } = &mut bad_origin.timing {
            *from_zone = Some(Zone::Hand);
        }
        assert!(bad_origin.validate().is_err());
    }

    #[test]
    fn spell_cast_base_without_state_fails_closed_on_owner_filter() {
        use crate::game::artifacts::SeatRelation;
        let controller = SeatId(0);
        let spell = CharacteristicFacts {
            reference: reference(77, 1),
            zone: Zone::Stack,
            controller,
            name: "spell".into(),
            types: vec![CardType::Instant],
            subtypes: Vec::new(),
            all_creature_types: false,
            basic: false,
            legendary: false,
            colors: Vec::new(),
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
        let timing = Timing::SpellCast {
            subject: SubjectRelation::Any,
            predicate: ObjectPredicate {
                zones: vec![Zone::Stack],
                owner: Some(SeatRelation::ContextController),
                ..Default::default()
            },
            from_zone: None,
            exclude_from_zone: None,
            qualified_spell_cast_number: None,
            creature_target_controllers: false,
            kicked: false,
            matches_source_chosen_color: false,
            creature_target_controlled_by_source: false,
            increment_paid_mana_exceeds_source_size: false,
            zero_mana_spent: false,
            no_colored_mana_spent: false,
            paid_with_treasure_mana: false,
            own_turn: false,
            off_turn: false,
            phases: Vec::new(),
            matches_source_chosen_creature_type: false,
            has_adventure: false,
            min_mana_spent: None,
            qualified_spell_cast_number_ne: None,
            cast_mana_value_matches_source_counter: None,
            cast_mana_value_exceeds_source_controller_experience: false,
            opposing_noncreature_cast_below_source_power: false,
            cast_paid_mana_exceeds_source_power: false,
            source_attacking_at_controller_cast: false,
            controller_cast_creature_spell_power_min: None,
            has_x_cost: false,
            caster_x_cost_spell_number: None,
        };
        assert!(!matches_spell_cast_base(
            &timing,
            reference(1, 1),
            controller,
            &spell,
        ));
    }

    #[test]
    fn enter_graveyard_matches_mill_discard_dies_and_filters_origin_and_owner() {
        use crate::game::artifacts::SeatRelation;
        use super::super::event_context::ZoneChangeParticipants;

        let controller = SeatId(0);
        let opponent = SeatId(1);
        let observer = Observer {
            source: reference(1, 1),
            owner: controller,
            controller,
            zone: Zone::Battlefield,
        };
        let gy_creature = |id: u64, seat: SeatId| CharacteristicFacts {
            reference: reference(id, 2),
            zone: Zone::Graveyard,
            controller: seat,
            name: "creature".into(),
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
            mana_value: Some(2),
        };
        let mill_opp = gy_creature(10, opponent);
        let discard_opp = gy_creature(11, opponent);
        let dies_opp = gy_creature(12, opponent);
        let mill_own = gy_creature(13, controller);
        let members = [
            ZoneMember {
                event: EventId(500),
                origin: Zone::Library,
                destination: Zone::Graveyard,
                before: None,
                arrival: Some(&mill_opp),
                token: false,
                mana_value: None,
                commander_owner: None,
                kicked_entry: false,
            paid_entry_copy: None,
                equipped: None,
                sacrificed: false,
                participants: Some(ZoneChangeParticipants {
                    owner: opponent,
                    controller: opponent,
                }),
                active_player: Some(controller),
            },
            ZoneMember {
                event: EventId(501),
                origin: Zone::Hand,
                destination: Zone::Graveyard,
                before: None,
                arrival: Some(&discard_opp),
                token: false,
                mana_value: None,
                commander_owner: None,
                kicked_entry: false,
            paid_entry_copy: None,
                equipped: None,
                sacrificed: false,
                participants: Some(ZoneChangeParticipants {
                    owner: opponent,
                    controller: opponent,
                }),
                active_player: Some(controller),
            },
            ZoneMember {
                event: EventId(502),
                origin: Zone::Battlefield,
                destination: Zone::Graveyard,
                before: None,
                arrival: Some(&dies_opp),
                token: false,
                mana_value: None,
                commander_owner: None,
                kicked_entry: false,
            paid_entry_copy: None,
                equipped: None,
                sacrificed: false,
                participants: Some(ZoneChangeParticipants {
                    owner: opponent,
                    controller: opponent,
                }),
                active_player: Some(controller),
            },
            ZoneMember {
                event: EventId(503),
                origin: Zone::Library,
                destination: Zone::Graveyard,
                before: None,
                arrival: Some(&mill_own),
                token: false,
                mana_value: None,
                commander_owner: None,
                kicked_entry: false,
            paid_entry_copy: None,
                equipped: None,
                sacrificed: false,
                participants: Some(ZoneChangeParticipants {
                    owner: controller,
                    controller,
                }),
                active_player: Some(controller),
            },
        ];

        // Vulturous Zombie: opponent-owned card from anywhere (rejects controller's own mill).
        let opp_any = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Zone {
                transition: ZoneTiming::EnterGraveyard,
                subject: SubjectRelation::Any,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    owner: Some(SeatRelation::Opponent),
                    ..Default::default()
                },
                token: Some(false),
                mana_value_at_most: None,
                equipped: None,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };
        opp_any.validate().unwrap();
        assert!(opp_any.requires_v6());
        assert_eq!(opp_any.window(), ObservationWindow::AfterCommit);
        let decoded: Subscription =
            serde_json::from_value(serde_json::to_value(&opp_any).unwrap()).unwrap();
        assert_eq!(decoded, opp_any);
        assert_eq!(
            match_zone_batch(&opp_any, observer, ObservationWindow::AfterCommit, &members).unwrap(),
            vec![
                SubscriptionContext::Zone {
                    members: vec![BoundMember {
                        event: EventId(500),
                        subject: reference(10, 2),
                    }],
                },
                SubscriptionContext::Zone {
                    members: vec![BoundMember {
                        event: EventId(501),
                        subject: reference(11, 2),
                    }],
                },
                SubscriptionContext::Zone {
                    members: vec![BoundMember {
                        event: EventId(502),
                        subject: reference(12, 2),
                    }],
                },
            ],
        );

        // Library origin filter (Sidisi / Dreadhound / Pedantic Learning).
        let from_lib = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::ZoneFiltered {
                transition: ZoneTiming::EnterGraveyard,
                subject: SubjectRelation::Any,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    types_all: vec![CardType::Creature],
                    owner: Some(SeatRelation::ContextController),
                    ..Default::default()
                },
                token: Some(false),
                mana_value_at_most: None,
                equipped: None,
                from_zone: Some(Zone::Library),
                exclude_from_zone: None,
                to_zones: Vec::new(),
                active_player_only: false,
            },
            cardinality: Cardinality::OneOrMore,
            limit: None,
            intervening: None,
        };
        from_lib.validate().unwrap();
        assert_eq!(
            match_zone_batch(&from_lib, observer, ObservationWindow::AfterCommit, &members)
                .unwrap(),
            vec![SubscriptionContext::Zone {
                members: vec![BoundMember {
                    event: EventId(503),
                    subject: reference(13, 2),
                }],
            }],
        );

        // Excluded battlefield origin (Syr Konrad non-battlefield creature branch).
        let excl_bf = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::ZoneFiltered {
                transition: ZoneTiming::EnterGraveyard,
                subject: SubjectRelation::Any,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    types_all: vec![CardType::Creature],
                    ..Default::default()
                },
                token: Some(false),
                mana_value_at_most: None,
                equipped: None,
                from_zone: None,
                exclude_from_zone: Some(Zone::Battlefield),
                to_zones: Vec::new(),
                active_player_only: false,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };
        excl_bf.validate().unwrap();
        assert_eq!(
            match_zone_batch(&excl_bf, observer, ObservationWindow::AfterCommit, &members).unwrap(),
            vec![
                SubscriptionContext::Zone {
                    members: vec![BoundMember {
                        event: EventId(500),
                        subject: reference(10, 2),
                    }],
                },
                SubscriptionContext::Zone {
                    members: vec![BoundMember {
                        event: EventId(501),
                        subject: reference(11, 2),
                    }],
                },
                SubscriptionContext::Zone {
                    members: vec![BoundMember {
                        event: EventId(503),
                        subject: reference(13, 2),
                    }],
                },
            ],
        );

        // Invalid origin/destination filters fail validation.
        let mut bad_from = from_lib.clone();
        if let Timing::ZoneFiltered { from_zone, .. } = &mut bad_from.timing {
            *from_zone = Some(Zone::Graveyard);
        }
        assert!(bad_from.validate().is_err());

        let mut bad_dest = from_lib;
        if let Timing::ZoneFiltered { to_zones, .. } = &mut bad_dest.timing {
            *to_zones = vec![Zone::Hand];
        }
        assert!(bad_dest.validate().is_err());

        let mut bad_excl = excl_bf;
        if let Timing::ZoneFiltered {
            from_zone,
            exclude_from_zone,
            ..
        } = &mut bad_excl.timing
        {
            *from_zone = Some(Zone::Library);
            *exclude_from_zone = Some(Zone::Library);
        }
        assert!(bad_excl.validate().is_err());
    }

    #[test]
    fn unique_player_maximum_and_max_player_life_lost_step_subscriptions_validate() {
        use crate::game::artifacts::quantity::{PlayerMaximumMetric, TurnMetric, ZoneScope};

        let unique = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Step {
                step: Step::Upkeep,
                player: StepPlayer::Controller(PlayerRelation::Controller),
                only_first_postcombat_main: false,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: Some(InterveningCondition::Public {
                condition: PublicCondition::UniquePlayerMaximum {
                    metric: PlayerMaximumMetric::Subtype {
                        subtype: "wizard".to_string(),
                    },
                },
            }),
        };
        assert!(unique.validate().is_ok());
        assert!(unique.requires_v6());
        assert!(!unique.requires_v4());

        let mut bad_subtype = unique;
        bad_subtype.intervening = Some(InterveningCondition::Public {
            condition: PublicCondition::UniquePlayerMaximum {
                metric: PlayerMaximumMetric::Subtype {
                    subtype: "Wizard".to_string(),
                },
            },
        });
        assert!(bad_subtype.validate().is_err());

        let max_life_lost = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Step {
                step: Step::End,
                player: StepPlayer::Controller(PlayerRelation::Any),
                only_first_postcombat_main: false,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: Some(InterveningCondition::Public {
                condition: PublicCondition::QuantityAtLeast {
                    subject: ConditionSubject::Source,
                    quantity: QueryQuantity {
                        domain: QueryDomain::TurnHistory(TurnMetric::MaxPlayerLifeLost {
                            scope: ZoneScope::AllPlayers,
                        }),
                        predicate: ObjectPredicate::default(),
                        reduction: QueryReduction::Count,
                    },
                    minimum: 4,
                },
            }),
        };
        assert!(max_life_lost.validate().is_ok());
        assert!(max_life_lost.requires_v6());
    }

    #[test]
    fn self_exploited_subscription_validation_and_non_aliasing() {
        let controller = SeatId(0);
        let opponent = SeatId(1);
        let exploiter = ObjectRef {
            id: ObjectId(10),
            incarnation: 1,
        };
        let other = ObjectRef {
            id: ObjectId(11),
            incarnation: 1,
        };
        let exploited = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::SelfExploited,
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };
        assert!(exploited.validate().is_ok());
        assert!(exploited.requires_v6());
        assert!(exploited.requires_v4());
        assert_eq!(exploited.window(), ObservationWindow::AfterCommit);

        let bf_observer = Observer {
            source: exploiter,
            owner: controller,
            controller,
            zone: Zone::Battlefield,
        };
        let gy_observer = Observer {
            source: exploiter,
            owner: controller,
            controller,
            zone: Zone::Graveyard,
        };

        assert!(matches_self_exploited(&exploited, bf_observer, controller, exploiter));
        assert!(!matches_self_exploited(&exploited, gy_observer, controller, exploiter));
        assert!(!matches_self_exploited(&exploited, bf_observer, opponent, exploiter));
        assert!(!matches_self_exploited(&exploited, bf_observer, controller, other));

        // Never aliases Timing::Sacrificed or ZoneTiming::Dies.
        let sacrificed = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Sacrificed {
                subject: SubjectRelation::Any,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    ..ObjectPredicate::default()
                },
                previous_controller: PlayerRelation::Controller,
                token: None,
                during_own_turn: false,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };
        assert!(!matches_self_exploited(&sacrificed, bf_observer, controller, exploiter));

        let dies = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Zone {
                transition: ZoneTiming::Dies,
                subject: SubjectRelation::Source,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    ..ObjectPredicate::default()
                },
                token: None,
                mana_value_at_most: None,
                equipped: None,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };
        assert!(!matches_self_exploited(&dies, bf_observer, controller, exploiter));

        let mut wrong_roster = exploited.clone();
        wrong_roster.source = SourceRoster::Graveyard;
        assert!(wrong_roster.validate().is_err());

        let mut with_limit = exploited.clone();
        with_limit.limit = Some(UsageLimit::OncePerTurnLiveIncarnation);
        assert!(with_limit.validate().is_err());

        let monstrous = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::SelfBecameMonstrous,
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };
        assert!(monstrous.validate().is_ok());
        assert!(monstrous.requires_v6());
        assert_eq!(monstrous.window(), ObservationWindow::AfterCommit);
        assert!(matches_self_became_monstrous(&monstrous, bf_observer, controller, exploiter));
        assert!(!matches_self_became_monstrous(&monstrous, gy_observer, controller, exploiter));
        assert!(!matches_self_became_monstrous(&monstrous, bf_observer, opponent, exploiter));
        assert!(!matches_self_became_monstrous(&monstrous, bf_observer, controller, other));
        assert!(!matches_self_became_monstrous(&exploited, bf_observer, controller, exploiter));
        let mut bad_monstrous = monstrous.clone();
        bad_monstrous.source = SourceRoster::Graveyard;
        assert!(bad_monstrous.validate().is_err());
        let mut limited_monstrous = monstrous.clone();
        limited_monstrous.limit = Some(UsageLimit::OncePerTurnLiveIncarnation);
        assert!(limited_monstrous.validate().is_err());

        let exerted = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::SelfExerted {
                linked_program: "card:trigger:front:n1".to_owned(),
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };
        assert!(exerted.validate().is_ok());
        assert!(exerted.requires_v6());
        assert_eq!(exerted.window(), ObservationWindow::AfterCommit);
        assert!(matches_self_exerted(
            &exerted,
            bf_observer,
            controller,
            exploiter,
            "card:trigger:front:n1",
        ));
        assert!(!matches_self_exerted(
            &exerted,
            bf_observer,
            controller,
            exploiter,
            "card:trigger:front:n2",
        ));
        assert!(!matches_self_exerted(
            &exerted,
            gy_observer,
            controller,
            exploiter,
            "card:trigger:front:n1",
        ));
        assert!(!matches_self_exerted(
            &exerted,
            bf_observer,
            opponent,
            exploiter,
            "card:trigger:front:n1",
        ));
        assert!(!matches_self_exerted(
            &exerted,
            bf_observer,
            controller,
            other,
            "card:trigger:front:n1",
        ));
        let mut blank_exert = exerted.clone();
        blank_exert.timing = Timing::SelfExerted {
            linked_program: " ".to_owned(),
        };
        assert!(blank_exert.validate().is_err());

        let mut batch = exploited;
        batch.cardinality = Cardinality::OneOrMore;
        assert!(batch.validate().is_err());
    }

    #[test]
    fn zone_filtered_leave_matches_owner_relation_from_participants() {
        use super::super::event_context::ZoneChangeParticipants;
        use crate::game::artifacts::SeatRelation;

        let controller = SeatId(1);
        let opponent = SeatId(2);
        let source = reference(10, 1);
        let observer = Observer {
            source,
            owner: controller,
            controller,
            zone: Zone::Battlefield,
        };
        let subscription = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::ZoneFiltered {
                transition: ZoneTiming::Leave,
                subject: SubjectRelation::Any,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    owner: Some(SeatRelation::ContextController),
                    ..ObjectPredicate::default()
                },
                token: None,
                mana_value_at_most: None,
                equipped: None,
                from_zone: None,
                exclude_from_zone: None,
                to_zones: vec![Zone::Hand],
                active_player_only: false,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };
        assert!(subscription.validate().is_ok());

        let bouncing = CharacteristicFacts {
            reference: reference(11, 1),
            zone: Zone::Battlefield,
            controller: opponent,
            name: "bouncing".into(),
            types: vec![CardType::Creature],
            subtypes: Vec::new(),
            all_creature_types: false,
            basic: false,
            legendary: false,
            snow: false,
            world: false,
            colors: Vec::new(),
            mana_value: Some(2),
            power: Some(2),
            toughness: Some(2),
            keywords: Vec::new(),
            protection: Vec::new(),
            hexproof_from: Vec::new(),
            hexproof_from_qualities: Vec::new(),
            declaration_rules: Vec::new(),
            band_qualities: Vec::new(),
            toxic_value: 0,
        };
        let owned_member = ZoneMember {
            event: EventId(1),
            origin: Zone::Battlefield,
            destination: Zone::Hand,
            before: Some(&bouncing),
            arrival: None,
            token: false,
            mana_value: None,
            commander_owner: None,
            kicked_entry: false,
            paid_entry_copy: None,
            equipped: None,
            active_player: Some(controller),
            participants: Some(ZoneChangeParticipants {
                owner: controller,
                controller: opponent,
            }),
            sacrificed: false,
        };
        let matched = match_zone_batch(
            &subscription,
            observer,
            ObservationWindow::BeforeDeparture,
            &[owned_member],
        )
        .unwrap();
        assert_eq!(matched.len(), 1);

        let opponent_owned = ZoneMember {
            event: EventId(2),
            origin: Zone::Battlefield,
            destination: Zone::Hand,
            before: Some(&bouncing),
            arrival: None,
            token: false,
            mana_value: None,
            commander_owner: None,
            kicked_entry: false,
            paid_entry_copy: None,
            equipped: None,
            active_player: Some(controller),
            participants: Some(ZoneChangeParticipants {
                owner: opponent,
                controller: opponent,
            }),
            sacrificed: false,
        };
        assert!(
            match_zone_batch(
                &subscription,
                observer,
                ObservationWindow::BeforeDeparture,
                &[opponent_owned],
            )
            .unwrap()
            .is_empty()
        );
    }

    #[test]
    fn enter_allows_public_intervening_on_non_source_subjects_and_validates_required_subtype() {
        let non_source_enter = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Zone {
                transition: ZoneTiming::Enter,
                subject: SubjectRelation::Other,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: crate::game::artifacts::object_predicate::ControllerRelation::ContextController,
                    types_any: vec![CardType::Land],
                    exclude_source: true,
                    ..ObjectPredicate::default()
                },
                token: None,
                mana_value_at_most: None,
                equipped: None,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: Some(InterveningCondition::Public {
                condition: PublicCondition::QuantityAtLeast {
                    subject: ConditionSubject::Source,
                    quantity: QueryQuantity {
                        domain: QueryDomain::Battlefield,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            controller: crate::game::artifacts::object_predicate::ControllerRelation::ContextController,
                            types_all: vec![CardType::Land],
                            ..ObjectPredicate::default()
                        },
                        reduction: QueryReduction::DistinctPublicNames,
                    },
                    minimum: 7,
                },
            }),
        };
        assert!(non_source_enter.validate().is_ok());

        let required_combat = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::ControlledCombatDamageToPlayer {
                excluded_subtype: None,
                required_subtype: Some("assassin".into()),
            },
            cardinality: Cardinality::OneOrMore,
            limit: None,
            intervening: None,
        };
        assert!(required_combat.validate().is_ok());
        let mut goaded = Subscription {
            timing: Timing::GoadedCombatDamageToOpponent,
            ..required_combat.clone()
        };
        assert!(goaded.requires_v6());
        assert!(goaded.validate().is_ok());
        goaded.cardinality = Cardinality::EachMember;
        assert!(goaded.validate().is_err());

        let invalid_required = Subscription {
            timing: Timing::ControlledCombatDamageToPlayer {
                excluded_subtype: None,
                required_subtype: Some("Assassin".into()),
            },
            ..required_combat.clone()
        };
        assert!(invalid_required.validate().is_err());

        let conflicting = Subscription {
            timing: Timing::ControlledCombatDamageToPlayer {
                excluded_subtype: Some("assassin".into()),
                required_subtype: Some("assassin".into()),
            },
            ..required_combat
        };
        assert!(conflicting.validate().is_err());
    }

    #[test]
    fn controlled_commander_enter_matches_non_owned_commander_and_rejects_non_commander() {
        let controller = SeatId(0);
        let opponent = SeatId(1);
        let source = reference(1, 2);
        let observer = Observer {
            source,
            owner: controller,
            controller,
            zone: Zone::Battlefield,
        };
        let subscription = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Zone {
                transition: ZoneTiming::Enter,
                subject: SubjectRelation::Any,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: crate::game::artifacts::object_predicate::ControllerRelation::ContextController,
                    commander: Some(true),
                    ..ObjectPredicate::default()
                },
                token: None,
                mana_value_at_most: None,
                equipped: None,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };
        assert!(subscription.validate().is_ok());

        let stolen_commander = creature(2, controller);
        let member_ok = ZoneMember {
            event: EventId(10),
            origin: Zone::Command,
            destination: Zone::Battlefield,
            before: None,
            arrival: Some(&stolen_commander),
            token: false,
            mana_value: Some(3),
            commander_owner: Some(opponent),
            kicked_entry: false,
            paid_entry_copy: None,
            equipped: None,
            active_player: Some(controller),
            participants: Some(ZoneChangeParticipants {
                owner: opponent,
                controller,
            }),
            sacrificed: false,
        };
        assert_eq!(
            match_zone_batch(
                &subscription,
                observer,
                ObservationWindow::AfterCommit,
                &[member_ok],
            )
            .unwrap()
            .len(),
            1
        );

        let non_commander = ZoneMember {
            event: EventId(11),
            origin: Zone::Hand,
            destination: Zone::Battlefield,
            before: None,
            arrival: Some(&stolen_commander),
            token: false,
            mana_value: Some(3),
            commander_owner: None,
            kicked_entry: false,
            paid_entry_copy: None,
            equipped: None,
            active_player: Some(controller),
            participants: Some(ZoneChangeParticipants {
                owner: opponent,
                controller,
            }),
            sacrificed: false,
        };
        assert!(
            match_zone_batch(
                &subscription,
                observer,
                ObservationWindow::AfterCommit,
                &[non_commander],
            )
            .unwrap()
            .is_empty()
        );
    }

    #[test]
    fn paid_entry_copy_subscription_matches_only_paid_stack_entry_with_matching_instance() {
        let controller = SeatId(0);
        let source = ObjectRef {
            id: crate::game::state::ObjectId(7),
            incarnation: 2,
        };
        let other = ObjectRef {
            id: crate::game::state::ObjectId(8),
            incarnation: 1,
        };
        let facts = |reference: ObjectRef| CharacteristicFacts {
            reference,
            zone: Zone::Battlefield,
            controller,
            name: "paid-entry-copy-test".into(),
            types: vec![CardType::Creature],
            subtypes: Vec::new(),
            all_creature_types: false,
            basic: false,
            legendary: false,
            snow: false,
            world: false,
            colors: Vec::new(),
            mana_value: Some(2),
            power: Some(2),
            toughness: Some(2),
            keywords: Vec::new(),
            protection: Vec::new(),
            hexproof_from: Vec::new(),
            hexproof_from_qualities: Vec::new(),
            declaration_rules: Vec::new(),
            band_qualities: Vec::new(),
            toxic_value: 0,
        };
        let source_facts = facts(source);
        let other_facts = facts(other);
        let receipt_ok = PaidEntryCopyReceipt {
            instance_id: "front:n1".into(),
            count: 2,
        };
        let receipt_wrong = PaidEntryCopyReceipt {
            instance_id: "front:n2".into(),
            count: 1,
        };
        let receipt_zero = PaidEntryCopyReceipt {
            instance_id: "front:n1".into(),
            count: 0,
        };
        fn make_member<'a>(
            event: u64,
            origin: Zone,
            controller: SeatId,
            arrival: &'a CharacteristicFacts,
            paid_entry_copy: Option<&'a PaidEntryCopyReceipt>,
        ) -> ZoneMember<'a> {
            ZoneMember {
                event: EventId(event),
                origin,
                destination: Zone::Battlefield,
                before: None,
                arrival: Some(arrival),
                token: false,
                mana_value: Some(2),
                commander_owner: None,
                kicked_entry: false,
                paid_entry_copy,
                equipped: None,
                active_player: Some(controller),
                participants: None,
                sacrificed: false,
            }
        }
        let sub = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::PaidEntryCopyEntry {
                instance_id: "front:n1".into(),
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        };
        assert!(sub.requires_v6());
        assert!(sub.validate().is_ok());

        let observer = Observer {
            zone: Zone::Battlefield,
            owner: controller,
            controller,
            source,
        };
        let matched = match_zone_batch(
            &sub,
            observer,
            ObservationWindow::AfterCommit,
            &[make_member(1, Zone::Stack, controller, &source_facts, Some(&receipt_ok))],
        )
        .unwrap();
        assert_eq!(matched.len(), 1);

        for rejected in [
            make_member(2, Zone::Stack, controller, &source_facts, None),
            make_member(3, Zone::Stack, controller, &source_facts, Some(&receipt_wrong)),
            make_member(4, Zone::Stack, controller, &source_facts, Some(&receipt_zero)),
            make_member(5, Zone::Stack, controller, &other_facts, Some(&receipt_ok)),
            make_member(6, Zone::Battlefield, controller, &source_facts, Some(&receipt_ok)),
        ] {
            assert!(
                match_zone_batch(&sub, observer, ObservationWindow::AfterCommit, &[rejected])
                    .unwrap()
                    .is_empty()
            );
        }
    }

    #[test]
    fn w8_attack_subjects_and_source_renowned_validate_and_roundtrip() {
        let valid_cases = vec![
            (
                AttackSubject::QualifiedPlayerBatch {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        types_all: vec![CardType::Creature],
                        token: Some(false),
                        ..ObjectPredicate::default()
                    },
                },
                Cardinality::EachMember,
            ),
            (
                AttackSubject::ControlledFirstCombat { minimum: 1 },
                Cardinality::OneOrMore,
            ),
            (AttackSubject::AttachedFirstCombat, Cardinality::EachMember),
            (
                AttackSubject::SourceFirstDeclaredAttackThisTurn,
                Cardinality::EachMember,
            ),
            (
                AttackSubject::AttackingAttachedPlayer,
                Cardinality::EachMember,
            ),
            (
                AttackSubject::AttachedWithMinAttackers { minimum: 2 },
                Cardinality::EachMember,
            ),
            (
                AttackSubject::SelfWithLegendaryCoAttacker,
                Cardinality::EachMember,
            ),
            (
                AttackSubject::SourceOrControlledCommanderAlone,
                Cardinality::EachMember,
            ),
            (
                AttackSubject::SelfWithoutOtherControlledSubtype {
                    subtype: "dinosaur".to_string(),
                },
                Cardinality::EachMember,
            ),
        ];
        for (subject, cardinality) in valid_cases {
            let sub = Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Attack { subject },
                cardinality,
                limit: None,
                intervening: None,
            };
            sub.validate().unwrap();
            assert!(sub.requires_v6());
            let decoded: Subscription =
                serde_json::from_value(serde_json::to_value(&sub).unwrap()).unwrap();
            assert_eq!(decoded, sub);
        }

        // Invalid minimums, bad cardinality, empty/uppercase subtype, and graveyard roster fail closed.
        for bad in [
            Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Attack {
                    subject: AttackSubject::ControlledFirstCombat { minimum: 0 },
                },
                cardinality: Cardinality::OneOrMore,
                limit: None,
                intervening: None,
            },
            Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Attack {
                    subject: AttackSubject::PlayerAttacks {
                        attacker: PlayerAttackedAttacker::Any,
                        min_attackers: 0,
                    },
                },
                cardinality: Cardinality::OneOrMore,
                limit: None,
                intervening: None,
            },
            Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Attack {
                    subject: AttackSubject::PlayerAttacks {
                        attacker: PlayerAttackedAttacker::Controller,
                        min_attackers: 1,
                    },
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            },
            Subscription {
                source: SourceRoster::Graveyard,
                timing: Timing::Attack {
                    subject: AttackSubject::PlayerAttacks {
                        attacker: PlayerAttackedAttacker::Any,
                        min_attackers: 3,
                    },
                },
                cardinality: Cardinality::OneOrMore,
                limit: None,
                intervening: None,
            },
            Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Attack {
                    subject: AttackSubject::ControlledFirstCombat { minimum: 1 },
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            },
            Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Attack {
                    subject: AttackSubject::AttachedWithMinAttackers { minimum: 0 },
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            },
            Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Attack {
                    subject: AttackSubject::SelfWithoutOtherControlledSubtype {
                        subtype: "Dinosaur".to_string(),
                    },
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            },
            Subscription {
                source: SourceRoster::Graveyard,
                timing: Timing::Attack {
                    subject: AttackSubject::AttackingAttachedPlayer,
                },
                cardinality: Cardinality::EachMember,
                limit: None,
                intervening: None,
            },
        ] {
            assert!(bad.validate().is_err(), "expected validation failure: {bad:?}");
        }

        // InterveningCondition::SourceRenowned valid on Timing::Attack Source, rejected on Block.
        let renowned_attack = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Attack {
                subject: AttackSubject::Source,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: Some(InterveningCondition::SourceRenowned),
        };
        renowned_attack.validate().unwrap();
        assert!(renowned_attack.requires_v6());
        let decoded: Subscription =
            serde_json::from_value(serde_json::to_value(&renowned_attack).unwrap()).unwrap();
        assert_eq!(decoded, renowned_attack);

        let renowned_block = Subscription {
            timing: Timing::Block {
                subject: BlockSubject::Source,
            },
            ..renowned_attack
        };
        assert!(renowned_block.validate().is_err());

        // BattlefieldCountAtLeast is now admitted on Timing::Block (Vraska's Conquistador).
        let block_count = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Block {
                subject: BlockSubject::Source,
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: Some(InterveningCondition::BattlefieldCountAtLeast {
                quantity: QueryQuantity {
                    domain: QueryDomain::Battlefield,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        controller: ControllerRelation::ContextController,
                        types_all: vec![CardType::Planeswalker],
                        subtypes_all: vec!["vraska".to_string()],
                        ..ObjectPredicate::default()
                    },
                    reduction: QueryReduction::Count,
                },
                minimum: 1,
            }),
        };
        block_count.validate().unwrap();
        assert!(block_count.requires_v6());
    }

    #[test]
    fn spell_cast_w8_fields_and_source_renowned_validate() {
        let mut sub = Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::SpellCast {
                subject: SubjectRelation::Any,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Stack],
                    ..Default::default()
                },
                from_zone: None,
                exclude_from_zone: None,
                qualified_spell_cast_number: None,
                creature_target_controllers: false,
                kicked: false,
                matches_source_chosen_color: false,
                creature_target_controlled_by_source: false,
                increment_paid_mana_exceeds_source_size: false,
                zero_mana_spent: false,
                no_colored_mana_spent: false,
                paid_with_treasure_mana: false,
                own_turn: false,
                off_turn: false,
                phases: Vec::new(),
                matches_source_chosen_creature_type: false,
                has_adventure: false,
                min_mana_spent: None,
                qualified_spell_cast_number_ne: Some(1),
                cast_mana_value_matches_source_counter: Some("charge".to_string()),
                cast_mana_value_exceeds_source_controller_experience: true,
                opposing_noncreature_cast_below_source_power: true,
                cast_paid_mana_exceeds_source_power: true,
                source_attacking_at_controller_cast: true,
                controller_cast_creature_spell_power_min: Some(5),
                has_x_cost: true,
                caster_x_cost_spell_number: Some(1),
            },
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: Some(InterveningCondition::SourceRenowned),
        };
        assert!(sub.requires_v6());
        assert!(sub.validate().is_ok());

        if let Timing::SpellCast {
            qualified_spell_cast_number,
            ..
        } = &mut sub.timing
        {
            *qualified_spell_cast_number = Some(1);
        }
        assert!(sub.validate().is_err());

        if let Timing::SpellCast {
            qualified_spell_cast_number,
            qualified_spell_cast_number_ne,
            ..
        } = &mut sub.timing
        {
            *qualified_spell_cast_number = None;
            *qualified_spell_cast_number_ne = Some(0);
        }
        assert!(sub.validate().is_err());

        if let Timing::SpellCast {
            qualified_spell_cast_number_ne,
            has_x_cost,
            caster_x_cost_spell_number,
            ..
        } = &mut sub.timing
        {
            *qualified_spell_cast_number_ne = None;
            *has_x_cost = false;
            *caster_x_cost_spell_number = Some(1);
        }
        assert!(sub.validate().is_err());
    }
}
