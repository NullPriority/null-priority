//! Immutable event subscription shapes, constructors and versioned validation.

use super::TapManaScope;
use crate::quantity::{
    ConditionSubject, PublicCondition, QueryDomain, QueryQuantity, QueryReduction,
};
use crate::trigger::{LifeDirection, PlayerRelation};
use crate::{CardType, ManaColor, ObjectPredicate, TriggerEvent};
use np_game_types::error::EventError;
use np_game_types::identity::{ObjectRef, SeatId};
use np_game_types::object::Zone;
use np_game_types::turn::Step;
use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum SourceRoster {
    Battlefield,
    Graveyard,
    Command,
    Exile,
}

impl SourceRoster {
    pub fn zone(self) -> Zone {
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
    pub fn matches(self, source: ObjectRef, subject: ObjectRef) -> bool {
        match self {
            Self::Any => true,
            Self::Source => source == subject,
            Self::Other => source != subject,
            Self::OwnedCommander | Self::SourceNotBlocking | Self::ControlledByEnchantedPlayer => {
                false
            }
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
            Self::Leave | Self::Dies | Self::PutIntoGraveyard => ObservationWindow::BeforeDeparture,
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
    ChosenTypeEntry {
        recipient: ChosenTypeEntryRecipient,
    },
    LandEnteredOutsideOwnHand,
    CastOutsideOwnHand,
    CastFromExile,
    OwnedAttackingSubtypeDeath {
        subtypes: Vec<String>,
    },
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
    Transformed {
        predicate: ObjectPredicate,
    },
    SourceTransformedInto {
        name: String,
    },
    Renowned {
        self_only: bool,
    },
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
    SelfEnlisted {
        reflexive: bool,
    },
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
    FaceDownEntry {
        predicate: ObjectPredicate,
    },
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
    SelfWithMinAttackers {
        minimum: u32,
    },
    SourceAttackingMostLife,
    SourceFirstAttackAtMostLife,
    SourceWithStrongerCoAttacker,
    ControlledWithMinAttackers {
        minimum: u8,
    },
    SourceWithMinTotalPower {
        minimum: u32,
    },
    SourceAttackingAlone,
    SourceAttackingOpponentWithMostLife,
    AttachedAttackingAlone,
    DefendingRecipient {
        opponent_only: bool,
    },
    DirectPlayerAttack {
        opponent_only: bool,
        minimum_power: Option<i32>,
        has_counter: bool,
    },
    SourceAttackingBattle,
    TwoLegendaryAttackers,
    TwoFlyingAttackers,
    DefendingPlayerOrPlaneswalker,
    QualifiedControlled {
        predicate: ObjectPredicate,
    },
    ControlledChosenType,
    QualifiedControlledAlone {
        predicate: ObjectPredicate,
    },
    /// One representative per attacked player among matching controlled attackers.
    QualifiedPlayerBatch {
        predicate: ObjectPredicate,
    },
    QualifiedBatch {
        predicate: ObjectPredicate,
        controller_only: bool,
    },
    /// First member of a controlled declaration matching a sealed creature filter.
    QualifiedDeclaration {
        predicate: ObjectPredicate,
        minimum: u32,
    },
    /// First qualifying attacker per distinct player or planeswalker actually attacked.
    QualifiedPlayerOrPlaneswalker {
        predicate: ObjectPredicate,
    },
    /// An entire declared cohort attacking one opponent or one of their planeswalkers.
    OpponentAttackRecipientGroup,
    SourceSaddled,
    ControlledFirstCombat {
        minimum: u8,
    },
    AttachedFirstCombat,
    SourceFirstDeclaredAttackThisTurn,
    AttackingAttachedPlayer,
    AttachedWithMinAttackers {
        minimum: u8,
    },
    SelfWithLegendaryCoAttacker,
    SourceOrControlledCommanderAlone,
    SourceOrControlledCommander,
    SelfWithoutOtherControlledSubtype {
        subtype: String,
    },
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
    ControlledWithKeyword { keyword: crate::Keyword },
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
    pub fn matches(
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

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum LifeGainScope {
    FirstForController,
    FirstOnControllerTurn,
    Opponent,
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
    pub fn matches(self, controller: SeatId, caster: SeatId) -> bool {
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
        use crate::ControllerRelation;
        let mut predicate = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            ..Default::default()
        };
        let mut subject = SubjectRelation::Any;
        let mut token = None;
        match self {
            Self::ControlledOneOne | Self::OtherGreaterPower | Self::OtherUncastNontoken => {
                predicate.types_all.push(CardType::Creature);
                predicate.controller = ControllerRelation::ContextController;
                if self != Self::ControlledOneOne {
                    subject = SubjectRelation::Other;
                }
                if self == Self::OtherUncastNontoken {
                    token = Some(false);
                }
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
                transition: ZoneTiming::Enter,
                subject,
                predicate,
                token,
                mana_value_at_most: None,
                equipped: None,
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
    OtherEnteredLandSubtypeCount {
        subtype: String,
        minimum: i32,
    },
    EvolveEntrantLarger,
    EntryComparison {
        comparison: EntryComparison,
    },
    ControllerOwnMainPhase,
    SourceNotRenowned,
    SourceRenowned,
    ToSolveEmptyHand,
    ToSolveGraveyardCount {
        minimum: u16,
    },
    ToSolveCase {
        condition: CaseSolveCondition,
    },
    CaseSolved,
    SourceInZone {
        zone: Zone,
    },
    SourceHasTypes {
        zone: Zone,
        types_all: Vec<CardType>,
    },
    SourceEntryCastPopulation {
        population: EntryCastPopulation,
    },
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

pub fn exact_source_attack_power(condition: &PublicCondition) -> Option<i32> {
    use crate::quantity::EffectiveStat;
    let PublicCondition::All { conditions } = condition else {
        return None;
    };
    let [
        PublicCondition::ObjectMatches {
            subject: ConditionSubject::Source,
            predicate,
        },
        PublicCondition::QuantityAtLeast {
            subject: ConditionSubject::Source,
            quantity,
            minimum,
        },
    ] = conditions.as_slice()
    else {
        return None;
    };
    (*minimum > 0
        && *predicate
            == (ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            })
        && *quantity
            == (QueryQuantity {
                domain: QueryDomain::SourceStat {
                    characteristic: EffectiveStat::Power,
                },
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            }))
    .then_some(*minimum)
}

pub fn exact_opponent_creature_power_exists(condition: &PublicCondition) -> Option<&QueryQuantity> {
    use crate::object_predicate::{ControllerRelation, PowerBound};
    let PublicCondition::QuantityAtLeast {
        subject: ConditionSubject::Source,
        quantity,
        minimum: 1,
    } = condition
    else {
        return None;
    };
    let power = quantity.predicate.power?;
    let expected = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        types_all: vec![CardType::Creature],
        controller: ControllerRelation::Opponent,
        power: Some(power),
        ..ObjectPredicate::default()
    };
    (matches!(power, PowerBound::AtLeast(_))
        && quantity.domain == QueryDomain::Battlefield
        && quantity.reduction == QueryReduction::Count
        && quantity.predicate == expected)
        .then_some(quantity)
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
            if !crate::quantity::is_valid_card_name(name) {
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
        | PublicCondition::OriginalTargetControllerEqualsResolver { .. } => Err(
            EventError::Unsupported("intervening trigger condition cannot read spell cast facts"),
        ),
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

impl InterveningCondition {
    pub fn soulbond_other_entry(&self) -> Option<bool> {
        match self {
            Self::SoulbondOwnEntry => Some(false),
            Self::SoulbondOtherEntry => Some(true),
            _ => None,
        }
    }

    pub fn needs_entry_member(&self) -> bool {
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
                | Self::TributeUnpaid
                | Self::SourceMadnessPaid
                | Self::SourceEvoked
                | Self::SourceSurgePaid
                | Self::SourceGiftPromised
        )
    }

    pub fn validate(&self) -> Result<(), EventError> {
        let (quantity, bound) = match self {
            Self::OtherEnteredLandSubtypeCount { subtype, minimum } => {
                if subtype.is_empty()
                    || !subtype.bytes().all(|b| b.is_ascii_lowercase() || b == b'-')
                    || *minimum <= 0
                {
                    return Err(EventError::Unsupported(
                        "invalid other-land entry condition",
                    ));
                }
                return Ok(());
            }
            Self::ToSolveCase { condition } => {
                return if condition.is_valid() {
                    Ok(())
                } else {
                    Err(EventError::Unsupported(
                        "Case solve condition has invalid bounds",
                    ))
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
            | Self::ToSolveEmptyHand
            | Self::ToSolveGraveyardCount { .. }
            | Self::CaseSolved
            | Self::ControllerHasMoreCardsThanEachOpponent
            | Self::AnyOpponentHasEmptyHand
            | Self::ControllerPutCounterOnCreatureThisTurn
            | Self::RavenousEntry
            | Self::TributeUnpaid
            | Self::SourceMadnessPaid
            | Self::SourceEvoked
            | Self::SourceSurgePaid
            | Self::SourceGiftPromised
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
                    EntryCastPopulation::ControllerGraveyardSubtypes { minimum, subtypes } => {
                        *minimum > 0
                            && (1..=4).contains(&subtypes.len())
                            && subtypes.windows(2).all(|pair| pair[0] < pair[1])
                            && subtypes.iter().all(|name| {
                                !name.is_empty()
                                    && name
                                        .bytes()
                                        .all(|byte| byte.is_ascii_lowercase() || byte == b'-')
                            })
                    }
                };
                return if valid {
                    Ok(())
                } else {
                    Err(EventError::Unsupported(
                        "entry cast population requires positive bounds and canonical subtypes",
                    ))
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
                if exact_source_attack_power(condition).is_some() {
                    return Ok(());
                }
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
}

impl Timing {
    pub fn opponent_casts_a_spell() -> Self {
        let mut timing = Self::case_controller_instant_or_sorcery_cast();
        if let Self::SpellCast { predicate, .. } = &mut timing {
            predicate.types_any.clear();
            predicate.controller = crate::ControllerRelation::Opponent;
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
        use crate::ControllerRelation;
        Self::SpellCast {
            subject: SubjectRelation::Any,
            predicate: ObjectPredicate {
                zones: vec![Zone::Stack],
                controller: ControllerRelation::ContextController,
                types_any: vec![CardType::Creature],
                legendary: Some(false),
                ..ObjectPredicate::default()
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
            phases: vec![],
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

    /// Intervening condition uses the committed payment and both live stats.
    pub fn increment_cast() -> Self {
        Self::controller_cast(SubjectRelation::Any, Vec::new(), true)
    }

    pub fn paid_noncreature_cast_by_controller(minimum: u32) -> Self {
        let mut timing = Self::controller_cast(SubjectRelation::Any, Vec::new(), false);
        if let Timing::SpellCast {
            predicate,
            min_mana_spent,
            ..
        } = &mut timing
        {
            predicate.types_none.push(CardType::Creature);
            *min_mana_spent = Some(minimum);
        }
        timing
    }

    pub fn any_spell_cast_by_controller() -> Self {
        Self::controller_cast(SubjectRelation::Any, Vec::new(), false)
    }

    pub fn colored_cast_by_controller(color: crate::ManaColor) -> Self {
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
        subject: SubjectRelation,
        subtypes_any: Vec<String>,
        increment_paid_mana_exceeds_source_size: bool,
    ) -> Self {
        Timing::SpellCast {
            subject,
            predicate: ObjectPredicate {
                subtypes_any,
                zones: vec![Zone::Stack],
                controller: crate::object_predicate::ControllerRelation::ContextController,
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
        use crate::object_predicate::{ControllerRelation, PowerBound};

        self.source == SourceRoster::Graveyard
            && self.cardinality == Cardinality::EachMember
            && self.limit.is_none()
            && matches!(
                &self.timing,
                Timing::Step {
                    step: Step::BeginningCombat,
                    player: StepPlayer::Owner,
                    only_first_postcombat_main: false,
                }
            )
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
            && matches!(
                self.timing,
                Timing::Step {
                    step: Step::End,
                    player: StepPlayer::Controller(PlayerRelation::Any),
                    only_first_postcombat_main: false,
                }
            )
            && matches!(
                self.intervening,
                Some(InterveningCondition::Public {
                    condition: PublicCondition::ControllerGraveyardReceivedPermanentTypeThisTurn { .. },
                })
            )
    }

    fn valid_graveyard_step(&self, step: Step) -> bool {
        use crate::quantity::{TurnMetric, ZoneScope};
        if step == Step::Upkeep
            || (step == Step::PrecombatMain && self.intervening.is_none())
            || (step == Step::BeginningCombat && self.is_graveyard_power_combat_step())
        {
            return true;
        }
        let Some(InterveningCondition::Public {
            condition:
                PublicCondition::QuantityAtLeast {
                    subject: ConditionSubject::Source,
                    quantity:
                        QueryQuantity {
                            domain: QueryDomain::TurnHistory(metric),
                            reduction: QueryReduction::Count,
                            ..
                        },
                    minimum,
                },
        }) = &self.intervening
        else {
            return false;
        };
        matches!(
            (step, metric, *minimum),
            (
                Step::End,
                TurnMetric::LifeGained {
                    scope: ZoneScope::Controller
                },
                3
            ) | (
                Step::BeginningCombat,
                TurnMetric::CreaturesDied {
                    scope: ZoneScope::AllPlayers
                },
                2
            )
        )
    }

    pub fn requires_v6(&self) -> bool {
        self.source == SourceRoster::Command
            || matches!(
                self.timing,
                Timing::DayNightChanged
                    | Timing::FirstInvestigation
                    | Timing::Expend { .. }
                    | Timing::OpponentDrawExceptFirstDrawStep
                    | Timing::OpponentOffTurnDraw
                    | Timing::ChosenTypeEntry { .. }
                    | Timing::OwnedAttackingSubtypeDeath { .. }
                    | Timing::Attack {
                        subject: AttackSubject::ControlledChosenType
                    }
            )
            || matches!(
                self.timing,
                Timing::Zone {
                    subject: SubjectRelation::SourceNotBlocking
                        | SubjectRelation::ControlledByEnchantedPlayer,
                    ..
                }
            )
            || matches!(
                self.timing,
                Timing::AttachedPlayerDraw
                    | Timing::AttachedOpponentDraw
                    | Timing::ActivePlayerSecondDraw
            )
            || (matches!(self.timing, Timing::Draw { .. })
                && (self.source == SourceRoster::Graveyard || self.intervening.is_some()))
            || (self.source == SourceRoster::Graveyard
                && matches!(
                    self.timing,
                    Timing::Step {
                        step: Step::End | Step::BeginningCombat | Step::PrecombatMain,
                        ..
                    }
                ))
            || matches!(
                self.timing,
                Timing::Library {
                    action: LibraryTiming::SurveilPlayer
                        | LibraryTiming::ScryOrSurveilPlayer
                        | LibraryTiming::ExploringCreatureController
                        | LibraryTiming::ExploringCreatureControllerLand
                        | LibraryTiming::ExploringCreatureControllerNonland
                        | LibraryTiming::OwnLibrarySearcher
                        | LibraryTiming::FirstSurveilPlayer
                        | LibraryTiming::ConnivingCreatureController,
                    ..
                } | Timing::Tap {
                    mana_scope: TapManaScope::ExceptAttackDeclaration,
                    ..
                } | Timing::EquippedBlockedByCreature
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
                    | Timing::GoadedCombatDamageToOpponent
                    | Timing::ControlledCombatDamageToPlayer { .. }
                    | Timing::SourceReceivesCombatDamage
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
                    | Timing::ControllerRolledDice
                    | Timing::ControllerActivatedLoyalty
                    | Timing::LandEnteredOutsideOwnHand
                    | Timing::CastOutsideOwnHand
                    | Timing::CastFromExile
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
                            | AttackSubject::TwoLegendaryAttackers
                            | AttackSubject::TwoFlyingAttackers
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
                        | InterveningCondition::TributeUnpaid
                        | InterveningCondition::SourceMadnessPaid
                        | InterveningCondition::SourceEvoked
                        | InterveningCondition::SourceSurgePaid
                        | InterveningCondition::SourceGiftPromised
                        | InterveningCondition::SourceCounterAtLeast { .. }
                        | InterveningCondition::SourceCounterAbsent { .. }
                        | InterveningCondition::ControllerOwnMainPhase
                        | InterveningCondition::SourceNotRenowned
                        | InterveningCondition::SourceRenowned
                        | InterveningCondition::ToSolveEmptyHand
                        | InterveningCondition::ToSolveGraveyardCount { .. }
                        | InterveningCondition::ToSolveCase { .. }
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
            || self
                .intervening
                .as_ref()
                .is_some_and(InterveningCondition::needs_entry_member)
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
            Timing::AttachedPlayerDraw
            | Timing::AttachedOpponentDraw
            | Timing::Tap { .. }
            | Timing::Library { .. } => true,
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
            Timing::Step { .. }
            | Timing::Draw { .. }
            | Timing::ActivePlayerSecondDraw
            | Timing::DayNightChanged
            | Timing::FirstInvestigation => false,
            Timing::Attack { .. }
            | Timing::Unblocked { .. }
            | Timing::Block { .. }
            | Timing::BlockPair { .. }
            | Timing::BlockCounterpartPair { .. }
            | Timing::BecomesBlocked { .. }
            | Timing::BecomesBlockedBy { .. }
            | Timing::EquippedCombatDamageToPlayer
            | Timing::EquippedBlockedByCreature
            | Timing::GoadedCombatDamageToOpponent
            | Timing::ControlledCombatDamageToPlayer { .. }
            | Timing::SourceReceivesCombatDamage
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
            | Timing::ControllerRolledDice
            | Timing::ControllerActivatedLoyalty
            | Timing::LandEnteredOutsideOwnHand
            | Timing::CastOutsideOwnHand
            | Timing::CastFromExile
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
                    | InterveningCondition::TributeUnpaid
                    | InterveningCondition::SourceMadnessPaid
                    | InterveningCondition::SourceEvoked
                    | InterveningCondition::SourceSurgePaid
                    | InterveningCondition::SourceGiftPromised
                    | InterveningCondition::SourceCounterAtLeast { .. }
                    | InterveningCondition::SourceCounterAbsent { .. }
                    | InterveningCondition::ControllerOwnMainPhase
                    | InterveningCondition::SourceNotRenowned
                    | InterveningCondition::SourceRenowned
                    | InterveningCondition::ToSolveEmptyHand
                    | InterveningCondition::ToSolveGraveyardCount { .. }
                    | InterveningCondition::ToSolveCase { .. }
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
            && !matches!(
                self.timing,
                Timing::CounterPlaced { .. }
                    | Timing::Life {
                        recipient: PlayerRelation::Controller,
                        direction: LifeDirection::Gain
                    }
            )
        {
            return Err(EventError::Unsupported(
                "optional result limit lacks its committed event kind",
            ));
        }
        if matches!(
            self.timing,
            Timing::SpellCast {
                increment_paid_mana_exceeds_source_size: true,
                ..
            }
        ) && (self.source != SourceRoster::Battlefield
            || self.timing != Timing::increment_cast()
            || self.limit.is_some()
            || self.intervening.is_some())
        {
            return Err(EventError::Unsupported(
                "invalid Increment cast subscription",
            ));
        }
        if let Some(condition) = &self.intervening {
            let valid_timing = match condition {
                InterveningCondition::EntrantNameAbsent => {
                    self.valid_distinct_named_creature_entry()
                }
                InterveningCondition::OtherEnteredLandSubtypeCount { subtype, .. } => {
                    self.source == SourceRoster::Battlefield
                        && self.cardinality == Cardinality::EachMember
                        && self.limit.is_none()
                        && matches!(&self.timing, Timing::Zone {
                            transition: ZoneTiming::Enter, subject: SubjectRelation::Any, predicate,
                            token: None, mana_value_at_most: None, equipped: None,
                        } if predicate == &ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            controller: crate::ControllerRelation::ContextController,
                            types_all: vec![CardType::Land], subtypes_all: vec![subtype.clone()],
                            ..ObjectPredicate::default()
                        })
                }
                InterveningCondition::EvolveEntrantLarger => self.valid_evolve_timing(),
                InterveningCondition::EntryComparison { comparison } => {
                    self == &comparison.subscription()
                }
                InterveningCondition::SoulbondOwnEntry
                | InterveningCondition::SoulbondOtherEntry => {
                    self.valid_soulbond_timing(condition.soulbond_other_entry() == Some(true))
                }
                InterveningCondition::EnteringOpponentHadOtherLand
                | InterveningCondition::EnteringOpponentHasMoreLands => {
                    let land = ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        controller: crate::ControllerRelation::Opponent,
                        types_all: vec![CardType::Land],
                        ..Default::default()
                    };
                    self.source == SourceRoster::Battlefield
                        && self.cardinality == Cardinality::EachMember
                        && self.limit.is_none()
                        && matches!(&self.timing, Timing::Zone {
                            transition: ZoneTiming::Enter, subject: SubjectRelation::Any,
                            predicate, token: None, mana_value_at_most: None, equipped: None,
                        } if predicate == &land)
                }
                InterveningCondition::ControllerPutCounterOnCreatureThisTurn => {
                    self.source == SourceRoster::Battlefield
                        && self.limit.is_none()
                        && matches!(
                            self.timing,
                            Timing::Step {
                                step: Step::End,
                                player: StepPlayer::Controller(PlayerRelation::Any),
                                ..
                            }
                        )
                }
                InterveningCondition::ControllerHasMoreCardsThanEachOpponent
                | InterveningCondition::AnyOpponentHasEmptyHand => {
                    self.source == SourceRoster::Graveyard
                        && matches!(
                            self.timing,
                            Timing::Step {
                                step: Step::Upkeep,
                                player: StepPlayer::Owner,
                                ..
                            }
                        )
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
                InterveningCondition::RavenousEntry
                | InterveningCondition::TributeUnpaid
                | InterveningCondition::SourceMadnessPaid
                | InterveningCondition::SourceEvoked
                | InterveningCondition::SourceSurgePaid
                | InterveningCondition::SourceGiftPromised => {
                    self.source == SourceRoster::Battlefield
                        && self.cardinality == Cardinality::EachMember
                        && self.limit.is_none()
                        && matches!(
                            self.timing,
                            Timing::Zone {
                                transition: ZoneTiming::Enter,
                                subject: SubjectRelation::Source,
                                ..
                            }
                        )
                }
                InterveningCondition::SourceEntryCastPopulation { .. } => {
                    self.source == SourceRoster::Battlefield
                        && self.cardinality == Cardinality::EachMember
                        && self.limit.is_none()
                        && matches!(&self.timing, Timing::Zone {
                        transition: ZoneTiming::Enter, subject: SubjectRelation::Source,
                        predicate, token: None, mana_value_at_most: None, equipped: None,
                    } if *predicate == ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() })
                }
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
                InterveningCondition::ControllerOwnMainPhase => {
                    self.source == SourceRoster::Battlefield
                        && self.cardinality == Cardinality::EachMember
                        && self.limit.is_none()
                        && matches!(&self.timing, Timing::Zone {
                        transition: ZoneTiming::Enter, subject: SubjectRelation::Source,
                        predicate, token: None, mana_value_at_most: None, equipped: None,
                    } if *predicate == ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() })
                }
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
                    self.source == SourceRoster::Battlefield
                        && self.cardinality == Cardinality::EachMember
                        && self.limit.is_none()
                        && !matches!(
                            condition,
                            InterveningCondition::ToSolveGraveyardCount { minimum: 0 }
                        )
                        && (matches!(&self.timing, Timing::Step {
                            step, player: StepPlayer::Controller(PlayerRelation::Controller),
                            only_first_postcombat_main: false,
                        } if *step == expected)
                            || (solved
                                && (self.timing
                                    == Timing::case_controller_nonlegendary_creature_cast()
                                    || self.timing
                                        == Timing::case_controller_instant_or_sorcery_cast()
                                    || matches!(
                                        self.timing,
                                        Timing::Step {
                                            step: Step::BeginningCombat,
                                            player: StepPlayer::Controller(
                                                PlayerRelation::Controller
                                            ),
                                            only_first_postcombat_main: false,
                                        }
                                    ))))
                }
                InterveningCondition::SourceRenowned => matches!(
                    self.timing,
                    Timing::Attack {
                        subject: AttackSubject::Source | AttackSubject::SelfWithMinAttackers { .. },
                    } | Timing::SpellCast { .. }
                ),
                InterveningCondition::SourceInZone { zone }
                    if matches!(
                        self.timing,
                        Timing::Attack {
                            subject: AttackSubject::QualifiedDeclaration { minimum: 1, .. },
                        }
                    ) =>
                {
                    matches!(zone, Zone::Battlefield | Zone::Command)
                        && *zone == self.source.zone()
                        && self.limit.is_none()
                        && self.cardinality == Cardinality::OneOrMore
                }
                InterveningCondition::SourceInZone {
                    zone: Zone::Command,
                } => {
                    self.source == SourceRoster::Command
                        && self.limit.is_none()
                        && (matches!(&self.timing, Timing::SpellCast {
                            subject: SubjectRelation::Other, predicate, ..
                        } if matches!(predicate.subtypes_any.as_slice(), [name] if !name.is_empty()
                            && self.timing == Timing::other_subtype_spell_by_controller(name)))
                            || matches!(
                                &self.timing,
                                Timing::Step {
                                    step: Step::Upkeep,
                                    player: StepPlayer::Controller(PlayerRelation::Controller),
                                    only_first_postcombat_main: false,
                                }
                            ))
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
                    ) || (matches!(condition, InterveningCondition::SourceCounterAtLeast { .. })
                        && matches!(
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
                    if matches!(
                        self.timing,
                        Timing::Draw {
                            player: PlayerRelation::Controller | PlayerRelation::Opponent,
                            ordinal: None,
                        }
                    ) =>
                {
                    self.source == SourceRoster::Battlefield && self.limit.is_none()
                }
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
                InterveningCondition::Public { condition }
                    if exact_source_attack_power(condition).is_some() =>
                {
                    self.source == SourceRoster::Battlefield
                        && self.cardinality == Cardinality::EachMember
                        && self.limit.is_none()
                        && matches!(
                            self.timing,
                            Timing::Attack {
                                subject: AttackSubject::Source
                            }
                        )
                }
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
                if self.source != SourceRoster::Battlefield
                    || self.cardinality != Cardinality::EachMember
                    || self.limit.is_some()
                    || self.intervening.is_some()
                    || subtypes.is_empty()
                    || subtypes.len() > 4
                    || subtypes.windows(2).any(|pair| pair[0] >= pair[1])
                    || subtypes.iter().any(|subtype| {
                        !np_program_queries::subtypes::is_known_creature_subtype(subtype)
                            || subtype != &subtype.to_ascii_lowercase()
                    })
                {
                    return Err(EventError::Unsupported(
                        "attacking death needs a closed owned subtype filter",
                    ));
                }
            }
            Timing::ChosenTypeEntry { .. } => {
                if self.source != SourceRoster::Battlefield
                    || self.cardinality != Cardinality::EachMember
                    || self.limit.is_some()
                    || self.intervening.is_some()
                {
                    return Err(EventError::Unsupported(
                        "chosen-type entry requires a battlefield per-member subscription",
                    ));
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
                    ZoneTiming::Dies
                    | ZoneTiming::PutIntoGraveyard
                    | ZoneTiming::EnterGraveyard => *dest != Zone::Graveyard,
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
                        types_all: vec![CardType::Enchantment], ..ObjectPredicate::default() }))
                    {
                        return Err(EventError::Unsupported(
                            "state power trigger requires an exact source enchantment guard",
                        ));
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
                let valid_limit =
                    if matches!(self.source, SourceRoster::Graveyard | SourceRoster::Command) {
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
                    || matches!(
                        subject,
                        SubjectRelation::OwnedCommander
                            | SubjectRelation::ControlledByEnchantedPlayer
                            | SubjectRelation::SourceNotBlocking
                    )
                {
                    return Err(EventError::Unsupported(
                        "unrepresented committed tap subscription",
                    ));
                }
                predicate.validate().map_err(EventError::Dependency)?;
            }
            Timing::Library { action, player } => {
                let source_ok = self.source == SourceRoster::Battlefield
                    || (self.source == SourceRoster::Graveyard
                        && *action == LibraryTiming::SurveilPlayer
                        && *player == PlayerRelation::Controller
                        && self.limit.is_none()
                        && self.intervening.is_none());
                if !source_ok
                    || !valid_live_limit(self.limit)
                    || self.cardinality != Cardinality::EachMember
                    || (matches!(
                        action,
                        LibraryTiming::FirstSurveilPlayer
                            | LibraryTiming::ConnivingCreatureController
                    ) && (*player != PlayerRelation::Controller
                        || self.limit.is_some()
                        || self.intervening.is_some()))
                    || (*action == LibraryTiming::OwnLibrarySearcher
                        && (*player != PlayerRelation::Opponent
                            || self.limit.is_some()
                            || self.intervening.is_some()))
                    || (matches!(
                        action,
                        LibraryTiming::ExploringCreatureControllerLand
                            | LibraryTiming::ExploringCreatureControllerNonland
                    ) && (*player != PlayerRelation::Controller
                        || self.limit.is_some()
                        || self.intervening.is_some()))
                {
                    return Err(EventError::Unsupported(
                        "unrepresented library action subscription",
                    ));
                }
            }
            Timing::FirstInvestigation => {
                if self.source != SourceRoster::Battlefield
                    || self.limit.is_some()
                    || self.intervening.is_some()
                    || self.cardinality != Cardinality::EachMember
                {
                    return Err(EventError::Unsupported(
                        "first investigation needs one battlefield observer",
                    ));
                }
            }
            Timing::DayNightChanged => {
                if self.source != SourceRoster::Battlefield
                    || self.limit.is_some()
                    || self.intervening.is_some()
                    || self.cardinality != Cardinality::EachMember
                {
                    return Err(EventError::Unsupported(
                        "day/night toggle requires one battlefield observer",
                    ));
                }
            }
            Timing::AttachedPlayerDraw
            | Timing::AttachedOpponentDraw
            | Timing::ActivePlayerSecondDraw => {
                if self.source != SourceRoster::Battlefield
                    || self.intervening.is_some()
                    || self.limit.is_some()
                    || self.cardinality != Cardinality::EachMember
                {
                    return Err(EventError::Unsupported(
                        "unrepresented attached-player draw",
                    ));
                }
            }
            Timing::Draw { player, ordinal } => {
                let graveyard_draw = self.source == SourceRoster::Graveyard
                    && matches!(
                        (player, ordinal),
                        (PlayerRelation::Controller, Some(3)) | (PlayerRelation::Opponent, Some(2))
                    )
                    && self.limit.is_none()
                    && self.intervening.is_none();
                if (self.source != SourceRoster::Battlefield && !graveyard_draw)
                    || !valid_live_limit(self.limit)
                    || self.cardinality != Cardinality::EachMember
                    || *ordinal == Some(0)
                {
                    return Err(EventError::Unsupported("unrepresented draw subscription"));
                }
            }
            Timing::SourceReceivesCombatDamage => {
                if self.source != SourceRoster::Battlefield
                    || self.cardinality != Cardinality::OneOrMore
                    || self.limit.is_some()
                    || self.intervening.is_some()
                {
                    return Err(EventError::Unsupported(
                        "combat damage received requires the exact battlefield cohort",
                    ));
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
                let valid_excluded = excluded_subtype
                    .as_deref()
                    .is_none_or(is_valid_subtype_name);
                let valid_required = required_subtype
                    .as_deref()
                    .is_none_or(is_valid_subtype_name);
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
                ) || !valid_live_limit(self.limit)
                    || self.cardinality != Cardinality::EachMember
                    || predicate.zones.as_slice() != [Zone::Stack]
                    || matches!(
                        subject,
                        SubjectRelation::OwnedCommander
                            | SubjectRelation::ControlledByEnchantedPlayer
                            | SubjectRelation::SourceNotBlocking
                    )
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
                    || matches!(
                        subject,
                        SubjectRelation::OwnedCommander
                            | SubjectRelation::ControlledByEnchantedPlayer
                            | SubjectRelation::SourceNotBlocking
                    )
                {
                    return Err(EventError::Unsupported(
                        "unrepresented spell-cast-or-copy subscription",
                    ));
                }
                predicate.validate().map_err(EventError::Dependency)?;
            }
            Timing::OpponentOffTurnDraw => {
                if self.source != SourceRoster::Battlefield
                    || self.cardinality != Cardinality::EachMember
                    || self.limit != Some(UsageLimit::OncePerTurnLiveIncarnation)
                    || self.intervening.is_some()
                {
                    return Err(EventError::Unsupported(
                        "opponent off-turn draw needs its exact once-per-turn observer",
                    ));
                }
            }
            Timing::Renowned { .. } | Timing::OpponentDrawExceptFirstDrawStep => {
                if self.source != SourceRoster::Battlefield
                    || self.cardinality != Cardinality::EachMember
                    || self.limit.is_some()
                    || self.intervening.is_some()
                {
                    return Err(EventError::Unsupported(
                        "invalid committed renown or opposing extra draw subscription",
                    ));
                }
            }
            Timing::TokensCreated {
                creatures_only,
                first_this_turn,
            } => {
                let supported = match self.cardinality {
                    Cardinality::EachMember => !*creatures_only && !*first_this_turn,
                    Cardinality::OneOrMore => *creatures_only != *first_this_turn,
                };
                if self.source != SourceRoster::Battlefield
                    || !supported
                    || self.limit.is_some()
                    || self.intervening.is_some()
                {
                    return Err(EventError::Unsupported(
                        "invalid token creation subscription",
                    ));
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
                    return Err(EventError::Unsupported(
                        "invalid source transformation subscription",
                    ));
                }
            }
            Timing::Transformed { predicate } => {
                let controlled = ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: crate::ControllerRelation::ContextController,
                    ..Default::default()
                };
                let supported = *predicate
                    == ObjectPredicate {
                        types_all: vec![CardType::Creature],
                        subtypes_none: vec!["human".into()],
                        ..controlled.clone()
                    }
                    || *predicate
                        == ObjectPredicate {
                            subtypes_any: vec!["phyrexian".into()],
                            ..controlled
                        };
                if self.source != SourceRoster::Battlefield
                    || self.cardinality != Cardinality::EachMember
                    || self.limit.is_some()
                    || self.intervening.is_some()
                    || !supported
                {
                    return Err(EventError::Unsupported(
                        "unrepresented transform subscription",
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
                    || matches!(
                        subject,
                        SubjectRelation::OwnedCommander
                            | SubjectRelation::ControlledByEnchantedPlayer
                            | SubjectRelation::SourceNotBlocking
                    )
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
                if (self.source != SourceRoster::Battlefield
                    && !self.is_graveyard_clue_sacrifice_return())
                    || self
                        .limit
                        .is_some_and(|limit| limit != UsageLimit::OncePerTurnEventIncarnation)
                    || self.cardinality != Cardinality::EachMember
                    || predicate.zones.as_slice() != [Zone::Battlefield]
                    || matches!(
                        subject,
                        SubjectRelation::OwnedCommander
                            | SubjectRelation::ControlledByEnchantedPlayer
                            | SubjectRelation::SourceNotBlocking
                    )
                {
                    return Err(EventError::Unsupported(
                        "unrepresented sacrificed subscription",
                    ));
                }
                predicate.validate().map_err(EventError::Dependency)?;
            }
            Timing::LeaveGraveyard {
                predicate,
                destination,
                ..
            } => {
                let battlefield_observer = self.source == SourceRoster::Battlefield
                    && valid_live_limit(self.limit)
                    && matches!(
                        self.cardinality,
                        Cardinality::EachMember | Cardinality::OneOrMore
                    )
                    && predicate.zones.as_slice() == [Zone::Graveyard]
                    && matches!(destination, None | Some(Zone::Exile));
                if !battlefield_observer && !self.is_graveyard_self_return() {
                    return Err(EventError::Unsupported(
                        "unrepresented leave-graveyard subscription",
                    ));
                }
                predicate.validate().map_err(EventError::Dependency)?;
            }
            Timing::Discard {
                player: PlayerRelation::Controller,
            } if self.cardinality == Cardinality::OneOrMore => {
                if self.source != SourceRoster::Battlefield
                    || self.limit.is_some()
                    || self.intervening.is_some()
                {
                    return Err(EventError::Unsupported("invalid controller discard batch"));
                }
            }
            Timing::ControllerRolledDice
            | Timing::ControllerActivatedLoyalty
            | Timing::LandEnteredOutsideOwnHand
            | Timing::CastOutsideOwnHand
            | Timing::CastFromExile => {
                if self.source != SourceRoster::Battlefield
                    || self.cardinality != Cardinality::EachMember
                    || self.limit.is_some()
                    || self.intervening.is_some()
                {
                    return Err(EventError::Unsupported(
                        "unrepresented committed action observer",
                    ));
                }
            }
            Timing::DungeonCompleted => {
                if !matches!(
                    self.source,
                    SourceRoster::Battlefield | SourceRoster::Graveyard
                ) || self.cardinality != Cardinality::EachMember
                    || self.limit.is_some()
                    || self.intervening.is_some()
                {
                    return Err(EventError::Unsupported(
                        "unrepresented dungeon completion subscription",
                    ));
                }
            }
            Timing::LifeGain { scope } => {
                let source_ok = match scope {
                    LifeGainScope::FirstForController => matches!(
                        self.source,
                        SourceRoster::Graveyard | SourceRoster::Battlefield
                    ),
                    LifeGainScope::Opponent => self.source == SourceRoster::Graveyard,
                    LifeGainScope::FirstOnControllerTurn => {
                        self.source == SourceRoster::Battlefield
                    }
                };
                if !source_ok
                    || self.cardinality != Cardinality::EachMember
                    || self.limit.is_some()
                    || self.intervening.is_some()
                {
                    return Err(EventError::Unsupported(
                        "unrepresented committed life gain subscription",
                    ));
                }
            }
            Timing::Life {
                recipient: PlayerRelation::Controller,
                direction: LifeDirection::Gain,
            } if self.limit == Some(UsageLimit::OncePerTurnOptionalResult) => {
                if self.source != SourceRoster::Battlefield
                    || self.cardinality != Cardinality::EachMember
                    || self.intervening.is_some()
                {
                    return Err(EventError::Unsupported(
                        "unrepresented optional committed life gain",
                    ));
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
                    return Err(EventError::Unsupported("unrepresented event subscription"));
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
                let recognized = matches!(
                    (*player, types_any.as_slice()),
                    (
                        PlayerRelation::Opponent,
                        [CardType::Artifact, CardType::Creature, CardType::Land]
                    ) | (
                        PlayerRelation::Opponent,
                        [CardType::Creature, CardType::Land]
                    ) | (
                        PlayerRelation::Controller,
                        [CardType::Artifact, CardType::Creature]
                    )
                );
                if !recognized
                    || self.source != SourceRoster::Battlefield
                    || self.cardinality != Cardinality::EachMember
                    || self.limit.is_some()
                    || self.intervening.is_some()
                {
                    return Err(EventError::Unsupported(
                        "unsupported permanent activation timing",
                    ));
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
                if self.source != SourceRoster::Battlefield
                    || self.limit.is_some()
                    || self.intervening.is_some()
                    || self.cardinality != Cardinality::EachMember
                {
                    return Err(EventError::Unsupported(
                        "Enlist requires a direct battlefield subscription",
                    ));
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
                    || from_zone
                        .zip(*exclude_from_zone)
                        .is_some_and(|(a, b)| a == b)
                {
                    return Err(EventError::Unsupported(
                        "unrepresented land-played subscription",
                    ));
                }
            }
            Timing::RoomFullyUnlocked { .. } => {
                if !matches!(
                    self.source,
                    SourceRoster::Battlefield | SourceRoster::Graveyard
                ) || !valid_live_limit(self.limit)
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
                if !matches!(
                    self.source,
                    SourceRoster::Battlefield | SourceRoster::Graveyard
                ) || !valid_live_limit(self.limit)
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
                    && *actor_controller
                    && !*per_counter
                    && threshold.is_none()
                    && counter.as_deref() == Some("+1/+1")
                    && self.intervening.is_none();
                if (*per_counter && threshold.is_some())
                    || self.source != SourceRoster::Battlefield
                    || (!optional_result && !valid_live_limit(self.limit))
                    || self.cardinality != Cardinality::EachMember
                    || predicate.zones.as_slice() != [Zone::Battlefield]
                    || matches!(
                        subject,
                        SubjectRelation::OwnedCommander
                            | SubjectRelation::ControlledByEnchantedPlayer
                            | SubjectRelation::SourceNotBlocking
                    )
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
                    || (*owner_only
                        && (!*exile_source
                            || *last_only
                            || counter.as_deref() != Some("time")
                            || self.limit.is_some()
                            || self.intervening.is_some()))
                    || !valid_live_limit(self.limit)
                    || self.cardinality != Cardinality::EachMember
                    || matches!(
                        subject,
                        SubjectRelation::OwnedCommander
                            | SubjectRelation::ControlledByEnchantedPlayer
                            | SubjectRelation::SourceNotBlocking
                    )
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
                    || matches!(
                        subject,
                        SubjectRelation::OwnedCommander
                            | SubjectRelation::ControlledByEnchantedPlayer
                            | SubjectRelation::SourceNotBlocking
                    )
                {
                    return Err(EventError::Unsupported(
                        "unrepresented attachment-changed subscription",
                    ));
                }
                predicate.validate().map_err(EventError::Dependency)?;
            }
            Timing::Attack { subject } => {
                if let AttackSubject::PlayerAttacked {
                    attacker,
                    defender: PlayerAttackedDefender::ControllerOrPlaneswalker,
                    min_attackers,
                    per_player,
                } = subject
                    && (!matches!(attacker, PlayerAttackedAttacker::Opponent)
                        || !matches!(*min_attackers, 1 | 2)
                        || *per_player
                        || self.limit.is_some()
                        || self.intervening.is_some())
                {
                    return Err(EventError::Unsupported(
                        "unsupported defended attack grouping",
                    ));
                }
                if let AttackSubject::PlayerAttacked {
                    attacker,
                    defender: PlayerAttackedDefender::OpponentWithMoreLife,
                    min_attackers,
                    per_player,
                } = subject
                    && (!matches!(attacker, PlayerAttackedAttacker::Any)
                        || *min_attackers != 1
                        || !*per_player
                        || self.limit.is_some()
                        || self.intervening.is_some())
                {
                    return Err(EventError::Unsupported(
                        "unsupported opponent life grouping",
                    ));
                }
                if let AttackSubject::PlayerAttacked {
                    attacker,
                    defender: PlayerAttackedDefender::InitiativeHolder,
                    min_attackers,
                    per_player,
                } = subject
                    && (!matches!(attacker, PlayerAttackedAttacker::Controller)
                        || *min_attackers != 1
                        || !*per_player
                        || self.limit.is_some()
                        || self.intervening.is_some()
                        || self.source != SourceRoster::Battlefield
                        || self.cardinality != Cardinality::EachMember)
                {
                    return Err(EventError::Unsupported(
                        "invalid initiative-holder attack observer",
                    ));
                }
                let valid_min = !matches!(
                    subject,
                    AttackSubject::SelfWithMinAttackers { minimum: 0 }
                        | AttackSubject::ControlledWithMinAttackers { minimum: 0 }
                        | AttackSubject::SourceWithMinTotalPower { minimum: 0 }
                        | AttackSubject::ControlledFirstCombat { minimum: 0 }
                        | AttackSubject::AttachedWithMinAttackers { minimum: 0 }
                        | AttackSubject::PlayerAttacked {
                            min_attackers: 0,
                            ..
                        }
                        | AttackSubject::PlayerAttacks {
                            min_attackers: 0,
                            ..
                        }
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
                        AttackSubject::PlayerAttacked {
                            per_player: false,
                            ..
                        } | AttackSubject::PlayerAttacks { .. }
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
                            | AttackSubject::PlayerAttacked {
                                per_player: false,
                                ..
                            }
                            | AttackSubject::PlayerAttacks { .. }
                    ),
                };
                let battlefield_only = matches!(
                    subject,
                    AttackSubject::SourceSaddled
                        | AttackSubject::DirectPlayerAttack { .. }
                        | AttackSubject::SourceAttackingBattle
                        | AttackSubject::TwoLegendaryAttackers
                        | AttackSubject::TwoFlyingAttackers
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
                    && self.intervening
                        == Some(InterveningCondition::SourceInZone {
                            zone: Zone::Command,
                        })
                    && matches!(
                        subject,
                        AttackSubject::QualifiedDeclaration { minimum: 1, .. }
                    );
                if (!matches!(
                    self.source,
                    SourceRoster::Battlefield | SourceRoster::Graveyard
                ) && !command_declaration)
                    || !valid_live_limit(self.limit)
                    || !valid_cardinality
                    || !valid_min
                    || !valid_subtype
                    || (battlefield_only && self.source != SourceRoster::Battlefield)
                {
                    return Err(EventError::Unsupported("unrepresented attack subscription"));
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
                        let presence_guard = self.intervening
                            == Some(InterveningCondition::SourceInZone {
                                zone: self.source.zone(),
                            });
                        if predicate != &sealed
                            || *minimum == 0
                            || (*minimum < 3 && !presence_guard)
                            || (presence_guard
                                && (predicate.subtypes_all.len() != 1
                                    || !predicate.keywords_all.is_empty()))
                            || self.source == SourceRoster::Graveyard
                            || self.limit.is_some()
                            || (self.intervening.is_some() && !presence_guard)
                        {
                            return Err(EventError::Unsupported(
                                "unsupported counted attack declaration",
                            ));
                        }
                        predicate.validate().map_err(EventError::Dependency)?;
                    }
                    AttackSubject::OpponentAttackRecipientGroup => {
                        if self.limit.is_some() || self.intervening.is_some() {
                            return Err(EventError::Unsupported(
                                "invalid opponent attack recipient group",
                            ));
                        }
                    }
                    AttackSubject::QualifiedPlayerOrPlaneswalker { predicate } => {
                        use crate::object_predicate::PowerBound;
                        let sealed = ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            types_all: vec![CardType::Creature],
                            power: predicate.power,
                            ..ObjectPredicate::default()
                        };
                        if predicate != &sealed
                            || !matches!(predicate.power, Some(PowerBound::AtMost(_)))
                            || self.limit.is_some()
                            || self.intervening.is_some()
                        {
                            return Err(EventError::Unsupported(
                                "unsupported player or planeswalker attack filter",
                            ));
                        }
                        predicate.validate().map_err(EventError::Dependency)?;
                    }
                    AttackSubject::ControlledChosenType => {
                        if self.source != SourceRoster::Battlefield
                            || self.cardinality != Cardinality::EachMember
                            || self.limit.is_some()
                            || self.intervening.is_some()
                        {
                            return Err(EventError::Unsupported(
                                "chosen-type attack requires a battlefield per-attacker subscription",
                            ));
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
                                || !matches!(
                                    predicate.power,
                                    None | Some(crate::object_predicate::PowerBound::AtLeast(_))
                                )
                                || self.limit.is_some()
                                || self.intervening.is_some()
                            {
                                return Err(EventError::Unsupported(
                                    "unsupported per-player attack filter",
                                ));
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
                    controller: crate::ControllerRelation::ContextController,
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
                    return Err(EventError::Unsupported(
                        "invalid face-down entry subscription",
                    ));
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
        if matches!(
            subject,
            SubjectRelation::SourceNotBlocking | SubjectRelation::ControlledByEnchantedPlayer
        ) {
            let exact = match subject {
                SubjectRelation::SourceNotBlocking => {
                    transition == ZoneTiming::Dies
                        && *predicate
                            == ObjectPredicate {
                                zones: vec![Zone::Battlefield],
                                ..Default::default()
                            }
                }
                SubjectRelation::ControlledByEnchantedPlayer => {
                    transition == ZoneTiming::Enter
                        && [CardType::Land, CardType::Creature]
                            .into_iter()
                            .any(|kind| {
                                *predicate
                                    == ObjectPredicate {
                                        zones: vec![Zone::Battlefield],
                                        types_all: vec![kind],
                                        ..Default::default()
                                    }
                            })
                }
                _ => false,
            };
            if !exact
                || self.cardinality != Cardinality::EachMember
                || self.source != SourceRoster::Battlefield
                || self.intervening.is_some()
                || self.limit.is_some()
                || !matches!(
                    self.timing,
                    Timing::Zone {
                        token: None,
                        mana_value_at_most: None,
                        equipped: None,
                        ..
                    }
                )
            {
                return Err(EventError::Unsupported(
                    "zone fact requires its exact battlefield subscription",
                ));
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
            ZoneTiming::Enter | ZoneTiming::EnterGraveyard => {
                UsageLimit::OncePerTurnLiveIncarnation
            }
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
        use crate::ControllerRelation;
        let exactly_controlled_creature = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::ContextController,
            types_all: vec![CardType::Creature],
            ..ObjectPredicate::default()
        };
        self.cardinality == Cardinality::EachMember
            && self.limit.is_none()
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
        use crate::ControllerRelation;
        let expected = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: if other {
                ControllerRelation::ContextController
            } else {
                ControllerRelation::Any
            },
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
            Timing::Sacrificed { .. }
            | Timing::LeaveGraveyard { .. }
            | Timing::OwnedAttackingSubtypeDeath { .. } => ObservationWindow::BeforeDeparture,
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
            | Timing::GoadedCombatDamageToOpponent
            | Timing::ControlledCombatDamageToPlayer { .. }
            | Timing::SourceReceivesCombatDamage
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
            | Timing::ControllerRolledDice
            | Timing::ControllerActivatedLoyalty
            | Timing::LandEnteredOutsideOwnHand
            | Timing::CastOutsideOwnHand
            | Timing::CastFromExile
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
                controller: crate::ControllerRelation::ContextController,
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

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ChosenTypeEntryRecipient {
    Creature,
    AnotherCreature,
    Permanent,
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn negated_intervening_preserves_the_inner_binding_requirements() {
        let negate = |condition| PublicCondition::Not {
            condition: Box::new(condition),
        };
        for condition in [
            PublicCondition::AnyHandCountAtMost { maximum: 0 },
            PublicCondition::OpponentGraveyardCountAtLeast { minimum: 1 },
        ] {
            assert!(validate_public_intervening(&condition).is_ok());
            assert!(validate_public_intervening(&negate(condition)).is_ok());
        }
        assert!(
            validate_public_intervening(&negate(PublicCondition::CastDuringOwnMainPhase,)).is_err()
        );
    }
}
