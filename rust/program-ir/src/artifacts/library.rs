//! Closed ordinary library instructions. A catalog contains no inspected cards.

use super::action_targets::{is_false, validate_positive_u16, validate_predicate_in_zone};
use super::instruction::invalid_artifact;
use super::private_selection::{
    LandPlacement, LandSearch, LandSelector, LibraryRestDestination, LibrarySelection,
};
use super::quantity::AmountExpr;
use super::ObjectPredicate;
use np_game_types::error::Error;
use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ImpulseDuration {
    #[default]
    UntilEndOfNextTurn,
    ThisTurn,
    UntilNextEndStep,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CombatImpulse {
    CastHitPlayerTop { count: u16 },
    PlayHitPlayerTopWithoutBaseManaCost { count: u16 },
    CastOwnTopPerDamage,
}

/// Followups of the public reveal, performed before the APNAP draw.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum ParleyReward {
    NonlandTokens { token: super::CardId, tapped: bool },
    LandTokensAndNonlandPump { token: super::CardId },
    NonlandAttackingPump,
    NonlandSourceCounters,
}

impl ParleyReward {
    pub fn token(&self) -> Option<&super::CardId> {
        match self {
            Self::NonlandTokens { token, .. } | Self::LandTokensAndNonlandPump { token } => Some(token),
            _ => None,
        }
    }
}

/// The typed choice from a revealed search result.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum RevealedSearchPartition {
    ThreeChooseOneForHand,
    UpToFourDifferentNamesChooseTwoForGraveyard,
    OptionalTwoOtherNamesChooseOneForHand,
}

impl ImpulseDuration {
    pub(super) fn is_default(&self) -> bool {
        matches!(self, Self::UntilEndOfNextTurn)
    }
}

#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum MillPlayer {
    #[default]
    Controller,
    Target {
        slot: u8,
    },
    AllActive,
    Opponents,
    EventRecipient,
    EntrantController,
    TapSubjectController,
    TargetCurrentController {
        slot: u8,
    },
    DefendingPlayer,
    AttackingCreatureController,
    TargetGroup {
        group: u16,
    },
}

impl MillPlayer {
    pub const fn requires_v6(self) -> bool {
        matches!(
            self,
            Self::EventRecipient
                | Self::EntrantController
                | Self::TapSubjectController
                | Self::TargetCurrentController { .. }
                | Self::DefendingPlayer
                | Self::AttackingCreatureController
                | Self::TargetGroup { .. }
        )
    }

    pub fn target_slot(self) -> Option<usize> {
        match self {
            Self::Target { slot } | Self::TargetCurrentController { slot } => {
                Some(usize::from(slot))
            }
            Self::Controller
            | Self::AllActive
            | Self::Opponents
            | Self::EventRecipient
            | Self::EntrantController
            | Self::TapSubjectController
            | Self::DefendingPlayer
            | Self::AttackingCreatureController
            | Self::TargetGroup { .. } => None,
        }
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum MillFollowup {
    ReturnOneOrSourceCounter { card_type: super::CardType },
    /// Choose between `minimum` and `maximum` cards matching `predicate` from
    /// the cards committed to the graveyard by this mill and return them to hand.
    FilteredMilledToHand {
        minimum: u16,
        maximum: u16,
        predicate: ObjectPredicate,
    },
    /// Grant the controller permission to play each card committed to the
    /// graveyard by this mill for the rest of the turn (CR 601.1a / 305.1).
    PlayMilledThisTurn,
    /// Put every Adventure card committed to the graveyard by this mill into
    /// its controller's hand (CR 715.4).
    AllAdventureMilledToHand,
    /// Choose between `minimum` and `maximum` cards matching `predicate` from
    /// the cards committed to the graveyard by this mill and put them onto the
    /// battlefield (optionally tapped).
    FilteredMilledToBattlefield {
        minimum: u16,
        maximum: u16,
        #[serde(default, skip_serializing_if = "is_false")]
        tapped: bool,
        predicate: ObjectPredicate,
    },
    /// For each creature card committed to the graveyard by this mill, create
    /// one copy of `token` under the controller's control.
    TokenPerMilledCreature {
        token: super::CardId,
    },
    /// Choose between `minimum` and `maximum` cards matching `predicate` from
    /// the controller's graveyard (not restricted to the milled cards) and put
    /// them onto the battlefield (optionally tapped).
    OwnGraveyardToHand { maximum: u16, predicate: ObjectPredicate },
    ReturnFromOwnGraveyard {
        minimum: u16,
        maximum: u16,
        #[serde(default, skip_serializing_if = "is_false")]
        tapped: bool,
        predicate: ObjectPredicate,
    },
    /// When at least one card is committed to the graveyard by this mill,
    /// enqueue the wrapped `Operation::ReflexiveTrigger` (CR 603.12 / 701.13b).
    ReflexiveWhenMilled {
        trigger: Box<super::instruction::Operation>,
    },
    /// Optionally put up to one land card committed to the graveyard by this
    /// mill into hand; if a Town card enters hand this way, gain `life_gain` life.
    FilteredMilledToHandTownLife {
        life_gain: u32,
    },
}

impl MillFollowup {
    pub fn validate(&self) -> Result<(), Error> {
        self.validate_with(|_| Ok(()))
    }

    pub fn validate_with(
        &self,
        validate_op: impl FnOnce(&super::instruction::Operation) -> Result<(), Error>,
    ) -> Result<(), Error> {
        match self {
            Self::FilteredMilledToHand {
                minimum,
                maximum,
                predicate,
            }
            | Self::FilteredMilledToBattlefield {
                minimum,
                maximum,
                predicate,
                ..
            }
            | Self::ReturnFromOwnGraveyard {
                minimum,
                maximum,
                predicate,
                ..
            } => {
                validate_positive_u16(*maximum, "mill followup maximum must be positive")
                    .map_err(invalid_artifact)?;
                if minimum > maximum {
                    return Err(invalid_artifact("mill followup minimum exceeds maximum"));
                }
                validate_predicate_in_zone(predicate, None).map_err(invalid_artifact)
            }
            Self::OwnGraveyardToHand { maximum, predicate } => {
                if *maximum != 2 || *predicate != (ObjectPredicate {
                    zones: vec![np_game_types::object::Zone::Graveyard],
                    types_all: vec![super::CardType::Creature], ..Default::default()
                }) {
                    return Err(invalid_artifact("mill and retrieve needs an exact optional creature cohort"));
                }
                Ok(())
            }
            Self::ReturnOneOrSourceCounter { card_type } => {
                if !matches!(card_type, super::CardType::Creature | super::CardType::Land | super::CardType::Artifact) {
                    return Err(invalid_artifact("unsupported entry mill type"));
                }
                Ok(())
            }
            Self::PlayMilledThisTurn | Self::AllAdventureMilledToHand => Ok(()),
            Self::TokenPerMilledCreature { token } => {
                if token.is_empty() {
                    return Err(invalid_artifact("mill followup token id must be non-empty"));
                }
                Ok(())
            }
            Self::ReflexiveWhenMilled { trigger } => {
                if !matches!(
                    trigger.as_ref(),
                    super::instruction::Operation::ReflexiveTrigger { .. }
                ) {
                    return Err(invalid_artifact(
                        "mill reflexive followup must wrap a reflexive_trigger operation",
                    ));
                }
                validate_op(trigger.as_ref())
            }
            Self::FilteredMilledToHandTownLife { life_gain } => {
                if *life_gain == 0 {
                    return Err(invalid_artifact(
                        "mill town-life followup life_gain must be positive",
                    ));
                }
                Ok(())
            }
        }
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum LibrarySelectionMax {
    Fixed(u16),
    AllLooked,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum VariableSelectionPolicy {
    FixedAny,
    UpToAny,
    UpToMatching,
    UpToMatchingControlledLands,
    UpToSourceChosenCreatureType { keep_remainder_top: bool },
    RandomMatching,
    UpToMatchingOrDoubleFaced,
    UpToMatchingWithEntryCounters { mana_value_max: u16, count: u16 },
    AllMatching,
    OptionalSlots,
}

#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum VariableSelectedDestination {
    #[default]
    Hand,
    LibraryTop,
    Battlefield,
}

#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum RemainderOrder {
    #[default]
    Random,
    Chosen,
    /// Explicit bottom-to-top partition submitted with the selected cards.
    ControllerChosen,
}

#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum RevealUntilSelection {
    #[default]
    Matching,
    AllRevealed,
}

#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum RevealUntilSelectedDestination {
    #[default]
    Hand,
    Battlefield,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum LibraryInstruction {
    Scry {
        count: u16,
    },
    ScryAmount {
        amount: AmountExpr,
    },
    /// Search the resolving controller's own hidden library for up to one
    /// basic land, put the chosen card onto the battlefield tapped, then shuffle.
    SearchBasicLand {
        destination: BasicLandDestination,
    },
    Selection {
        selection: LibrarySelection,
    },
    Shuffle,
    PlayOpponentTopThisTurn,
    PlayOpponentTopThreeNextOwnTurn,
    /// The defending trigger controller may play the declaring opponent's
    /// top card while exiled, with any color of mana for the cast.
    PlayAttackerTopWhileExiled,
    /// Exile each opponent's top card openly and let the controller play the exact arrivals.
    PlayOpponentsTopWhileExiled,
    ShuffleTargetPlayer,
    SearchTargetControllerBasic {
        slot: u8,
        // Legacy searches explicitly enter tapped. Preserve their wire representation.
        #[serde(default, skip_serializing_if = "is_false")]
        normal_entry: bool,
    },
    SearchTargetControllerLandWithBasicType { slot: u8 },
    RevealLandOrHand,
    RevealTopDrawIfCreature,
    LookAtEachLibraryTop,
    EachPlayerRevealTopLoseManaValueToHand,
    MillEnchantedPlayerByTurnGraveyardArrivals,
    ExileTopGrantPlayAndModifySourcePower,
    LookCreatureToHandOrDraw,
    RevealLandTappedOtherwiseDraw,
    RevealCreatureOrGraveyard,
    RevealCreatureOtherwiseMayBottom,
    RevealedLegendaryWindowWithGraveyardTreasure {
        look_count: u16,
        treasure_token: super::CardId,
    },
    RevealDefendingTopLandToHand,
    RevealTopToHandLoseManaValue,
    RevealTopToHandLife { result: RevealedTopLife },
    ExileTopAndPermit {
        count: u16,
        #[serde(default, skip_serializing_if = "is_false")]
        graveyard_free: bool,
        #[serde(default, skip_serializing_if = "ImpulseDuration::is_default")]
        duration: ImpulseDuration,
    },
    /// Play one publicly exiled controller-library card this turn, with free spell casting.
    ExileTopForFreePlay,
    ExileTopForCombatImpulse { mode: CombatImpulse },
    /// Grant play through the end of the next turn using a bound effect amount.
    ExileAmountAndPermit {
        amount: AmountExpr,
    },
    /// Exile the top `count` cards of the selected player's library without
    /// granting a play permission. Reuses [`MillPlayer`] for target resolution.
    ExileTop {
        count: u16,
        #[serde(default)]
        player: MillPlayer,
        #[serde(default, skip_serializing_if = "is_false")]
        face_down: bool,
    },
    /// Look at the top `count` cards of your library, put any number into your
    /// graveyard, and put the rest back on top in any order (CR 701.42).
    SurveilControlledArtifacts,
    SurveilAmount { amount: AmountExpr },
    SurveilAttackedOpponents,
    Surveil {
        count: u16,
    },
    /// Put the top `count` cards of the selected player's library into their graveyard (CR 701.13).
    Mill {
        count: u16,
        #[serde(default)]
        player: MillPlayer,
    },
    /// Put the top `count` cards of the selected player's library into their graveyard (CR 701.13),
    /// then perform `followup` over the committed milled cards.
    MillAndFollowup {
        count: u16,
        #[serde(default)]
        player: MillPlayer,
        followup: MillFollowup,
    },
    /// Put a dynamically computed number of cards from the top of the selected
    /// player's library into their graveyard (CR 701.13).
    MillAmount {
        amount: AmountExpr,
        #[serde(default)]
        player: MillPlayer,
    },
    /// Put a dynamically computed number of cards from the top of the selected
    /// player's library into their graveyard (CR 701.13), then perform `followup`
    /// over the committed milled cards.
    MillAmountAndFollowup {
        amount: AmountExpr,
        #[serde(default)]
        player: MillPlayer,
        followup: MillFollowup,
    },
    /// Each live player in target `group` simultaneously mills cards equal to
    /// the number of cards currently in their own graveyard (CR 608.2g / 701.13).
    MillTargetGroupEachGraveyard {
        group: u16,
    },
    /// Reveal the top card of the exploring permanent's controller's library.
    /// Lands go to hand; otherwise put a +1/+1 counter on the permanent and
    /// optionally put the card into the graveyard (CR 701.44).
    /// `target: None` explores the source permanent; `Some(slot)` explores that target.
    Explore {
        #[serde(default, skip_serializing_if = "Option::is_none")]
        target: Option<u8>,
    },
    ExploreEntrant,
    SearchAndPartition { partition: RevealedSearchPartition },
    Parley { reward: ParleyReward },
    Clash { reward: ClashReward },
    /// Look at a dynamically computed number of cards from the top of the
    /// controller's library, select cards according to `selection_policy` and
    /// `predicate_groups`, place selected cards into `selected_destination`,
    /// and place the remainder into `remainder_destination` in `remainder_order`.
    VariableSelection {
        look_count: AmountExpr,
        minimum: u16,
        maximum: LibrarySelectionMax,
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        predicate_groups: Vec<Vec<ObjectPredicate>>,
        selection_policy: VariableSelectionPolicy,
        #[serde(default)]
        selected_destination: VariableSelectedDestination,
        #[serde(default, skip_serializing_if = "is_false")]
        entry_tapped: bool,
        #[serde(default, skip_serializing_if = "is_false")]
        public_reveal: bool,
        #[serde(default, skip_serializing_if = "is_false")]
        selected_reveal: bool,
        #[serde(default)]
        remainder_destination: LibraryRestDestination,
        #[serde(default)]
        remainder_order: RemainderOrder,
    },
    /// Reveal through one land for each opponent, or four for the damaged player.
    RevealThroughLand { damaged_player: bool },
    /// Reveal cards from the top of the controller's library until `stop_count`
    /// cards match `predicate_groups` (or the library runs out). Publicly reveal
    /// every card exposed, move selected cards (`Matching` or `AllRevealed`) to
    /// `selected_destination` (optionally tapped on battlefield), and route the
    /// remaining revealed cards to `remainder_destination` in `remainder_order`.
    RevealUntil {
        predicate_groups: Vec<Vec<ObjectPredicate>>,
        #[serde(default)]
        selection: RevealUntilSelection,
        stop_count: u16,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        stop_count_expr: Option<AmountExpr>,
        #[serde(default)]
        selected_destination: RevealUntilSelectedDestination,
        #[serde(default, skip_serializing_if = "is_false")]
        entry_tapped: bool,
        #[serde(default)]
        remainder_destination: LibraryRestDestination,
        #[serde(default)]
        remainder_order: RemainderOrder,
    },
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum BasicLandDestination {
    BattlefieldTapped,
    HandRevealed,
}

impl BasicLandDestination {
    pub const fn to_land_placement(self) -> LandPlacement {
        match self {
            Self::BattlefieldTapped => LandPlacement::BattlefieldTapped,
            Self::HandRevealed => LandPlacement::HandRevealed,
        }
    }

    pub const fn reveals_selection(self) -> bool {
        matches!(self, Self::HandRevealed)
    }
}

/// Life result applied after the public revealed card moves from the library.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum RevealedTopLife {
    ControllerGain,
    OpponentsLose,
    OpponentsLoseControllerGains,
    SaddledOpponentsOtherwiseControllerLoses,
}

/// One optional artifact from a live, resolution-time artifact mana-value window.
pub fn exact_artifact_scaled_selection(
    look: &AmountExpr,
    maximum: LibrarySelectionMax,
    predicates: &[Vec<ObjectPredicate>],
) -> bool {
    use super::{CardType, ControllerRelation};
    use super::quantity::{ObjectRead, QueryDomain, QueryQuantity, QueryReduction};
    use np_game_types::object::Zone;
    maximum == LibrarySelectionMax::Fixed(1)
        && predicates == [vec![ObjectPredicate {
            zones: vec![Zone::Library], types_all: vec![CardType::Artifact], ..ObjectPredicate::default()
        }]]
        && *look == (AmountExpr::PublicQuery { read: ObjectRead::Current, quantity: QueryQuantity {
            domain: QueryDomain::Battlefield, reduction: QueryReduction::MaximumManaValue,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController,
                types_all: vec![CardType::Artifact], ..ObjectPredicate::default()
            },
        }})
}

impl LibraryInstruction {
    pub fn is_closed(self) -> bool {
        match self {
            Self::Scry { count } | Self::Surveil { count } => count != 0,
            Self::Mill { count, player } => count != 0 && !player.requires_v6(),
            Self::MillAndFollowup { .. }
            | Self::ExileAmountAndPermit { .. }
            | Self::ExileTopForFreePlay
            | Self::ExileTopForCombatImpulse { .. }
            | Self::MillAmount { .. }
            | Self::MillAmountAndFollowup { .. }
            | Self::ExploreEntrant
            | Self::SearchAndPartition { .. }
            | Self::Parley { .. }
            | Self::Clash { .. }
            | Self::ScryAmount { .. }
            | Self::SurveilControlledArtifacts
            | Self::SurveilAmount { .. }
            | Self::SurveilAttackedOpponents
            | Self::MillTargetGroupEachGraveyard { .. }
            | Self::VariableSelection { .. }
            | Self::RevealedLegendaryWindowWithGraveyardTreasure { .. }
            | Self::RevealThroughLand { .. }
            | Self::RevealUntil { .. }
            | Self::ShuffleTargetPlayer
            | Self::PlayAttackerTopWhileExiled
            | Self::PlayOpponentsTopWhileExiled
            | Self::PlayOpponentTopThisTurn
            | Self::PlayOpponentTopThreeNextOwnTurn
            | Self::ExileTop { .. } => false,
            Self::SearchBasicLand { .. }
            | Self::Shuffle
            | Self::RevealLandOrHand
            | Self::RevealTopDrawIfCreature
            | Self::LookAtEachLibraryTop
            | Self::EachPlayerRevealTopLoseManaValueToHand
            | Self::MillEnchantedPlayerByTurnGraveyardArrivals
            | Self::ExileTopGrantPlayAndModifySourcePower
            | Self::LookCreatureToHandOrDraw
            | Self::RevealLandTappedOtherwiseDraw
            | Self::RevealCreatureOrGraveyard
            | Self::RevealCreatureOtherwiseMayBottom
            | Self::RevealDefendingTopLandToHand
            | Self::RevealTopToHandLoseManaValue
            | Self::RevealTopToHandLife { .. }
            | Self::Explore { .. } => true,
            Self::SearchTargetControllerBasic { slot, .. }
            | Self::SearchTargetControllerLandWithBasicType { slot } => slot == 0,
            Self::Selection { selection } => selection.is_closed(),
            Self::ExileTopAndPermit {
                count,
                graveyard_free,
                duration,
            } => matches!(
                (count, graveyard_free, duration),
                (2, false, ImpulseDuration::UntilEndOfNextTurn)
                    | (3, true, ImpulseDuration::UntilEndOfNextTurn)
            ),
        }
    }

    pub fn requires_v6(self) -> bool {
        match self {
            Self::SearchTargetControllerBasic { .. }
            | Self::SearchTargetControllerLandWithBasicType { .. }
            | Self::RevealLandOrHand
            | Self::RevealTopDrawIfCreature
            | Self::LookAtEachLibraryTop
            | Self::EachPlayerRevealTopLoseManaValueToHand
            | Self::MillEnchantedPlayerByTurnGraveyardArrivals
            | Self::ExileTopGrantPlayAndModifySourcePower
            | Self::LookCreatureToHandOrDraw
            | Self::RevealLandTappedOtherwiseDraw
            | Self::RevealCreatureOrGraveyard
            | Self::RevealCreatureOtherwiseMayBottom
            | Self::RevealDefendingTopLandToHand
            | Self::RevealTopToHandLoseManaValue
            | Self::RevealTopToHandLife { .. }
            | Self::MillAndFollowup { .. }
            | Self::ExileAmountAndPermit { .. }
            | Self::ExileTopForFreePlay
            | Self::ExileTopForCombatImpulse { .. }
            | Self::MillAmount { .. }
            | Self::MillAmountAndFollowup { .. }
            | Self::ExploreEntrant
            | Self::SearchAndPartition { .. }
            | Self::Parley { .. }
            | Self::Clash { .. }
            | Self::ScryAmount { .. }
            | Self::SurveilControlledArtifacts
            | Self::SurveilAmount { .. }
            | Self::SurveilAttackedOpponents
            | Self::MillTargetGroupEachGraveyard { .. }
            | Self::VariableSelection { .. }
            | Self::RevealedLegendaryWindowWithGraveyardTreasure { .. }
            | Self::RevealThroughLand { .. }
            | Self::RevealUntil { .. }
            | Self::ShuffleTargetPlayer
            | Self::PlayAttackerTopWhileExiled
            | Self::PlayOpponentsTopWhileExiled
            | Self::PlayOpponentTopThisTurn
            | Self::PlayOpponentTopThreeNextOwnTurn
            | Self::ExileTop { .. } => true,
            Self::Selection { selection } => {
                matches!(selection, LibrarySelection::TopToHand { look: 3 })
                    || selection.requires_v6()
            }
            Self::ExileTopAndPermit { .. } => !self.is_closed(),
            Self::Mill { player, .. } => player.requires_v6(),
            _ => false,
        }
    }

    pub fn validate(self) -> Result<(), Error> {
        match self {
            Self::RevealThroughLand { .. } | Self::ExploreEntrant
            | Self::SearchAndPartition { .. } | Self::Clash { .. } => Ok(()),
            Self::Parley { reward } => {
                if reward.token().is_some_and(|token| token.is_empty()) {
                    return Err(invalid_artifact("reveal reward needs its fixed token definition"));
                }
                Ok(())
            }
            Self::Scry { count } => validate_positive_u16(count, "scry count must be positive")
                .map_err(invalid_artifact),
            Self::ScryAmount { amount } => {
                use super::quantity::{EffectiveStat, ObjectRead, QueryDomain, QueryReduction};
                let supported = match &amount {
                    AmountExpr::PublicQuery { quantity, read: ObjectRead::Current } => {
                        quantity.domain == QueryDomain::Battlefield
                            && matches!(quantity.reduction,
                                QueryReduction::Count | QueryReduction::MaximumManaValue)
                    }
                    AmountExpr::SourceStat {
                        characteristic: EffectiveStat::Power,
                        read: ObjectRead::CurrentOrDeparture,
                    } => true,
                    AmountExpr::Captured(super::quantity::BoundAmountRef::CastSnowManaCount) => true,
                    _ => false,
                };
                if !supported {
                    return Err(invalid_artifact("scry requires a public battlefield quantity or its source power"));
                }
                amount.validate()
            }
            Self::SurveilControlledArtifacts | Self::SurveilAttackedOpponents => Ok(()),
            Self::SurveilAmount { amount } => {
                use super::quantity::{ObjectRead, QueryDomain, QueryReduction};
                use super::object_predicate::ControllerRelation;
                if !matches!(&amount, AmountExpr::PublicQuery { quantity, read: ObjectRead::Current }
                    if quantity.domain == QueryDomain::Battlefield && quantity.reduction == QueryReduction::Count
                        && quantity.predicate.zones == [np_game_types::object::Zone::Battlefield]
                        && quantity.predicate.controller == ControllerRelation::ContextController
                        && quantity.predicate.tapped == Some(true)
                        && quantity.predicate.subtypes_all.len() == 1
                        && quantity.predicate == (ObjectPredicate {
                            zones: quantity.predicate.zones.clone(),
                            controller: quantity.predicate.controller,
                            tapped: Some(true), subtypes_all: quantity.predicate.subtypes_all.clone(),
                            ..Default::default()
                        }))
                {
                    return Err(invalid_artifact("surveil amount requires one tapped controlled subtype count"));
                }
                amount.validate()
            }
            Self::Surveil { count } => {
                validate_positive_u16(count, "surveil count must be positive")
                    .map_err(invalid_artifact)
            }
            Self::Mill { count, .. } => validate_positive_u16(count, "mill count must be positive")
                .map_err(invalid_artifact),
            Self::MillAndFollowup {
                count, player, followup,
            } => {
                if matches!(followup, MillFollowup::ReturnOneOrSourceCounter { .. })
                    && (count != 3 || player != MillPlayer::Controller)
                {
                    return Err(invalid_artifact("entry mill requires three from controller"));
                }
                validate_positive_u16(count, "mill count must be positive")
                    .map_err(invalid_artifact)?;
                match &followup {
                    MillFollowup::FilteredMilledToHand { maximum, .. }
                    | MillFollowup::FilteredMilledToBattlefield { maximum, .. }
                        if *maximum > count =>
                    {
                        return Err(invalid_artifact(
                            "mill followup maximum exceeds mill count",
                        ));
                    }
                    MillFollowup::FilteredMilledToHandTownLife { .. } if count < 1 => {
                        return Err(invalid_artifact(
                            "mill followup maximum exceeds mill count",
                        ));
                    }
                    _ => {}
                }
                followup.validate()
            }
            Self::ExileTopForCombatImpulse {
                mode: CombatImpulse::CastHitPlayerTop { count }
                    | CombatImpulse::PlayHitPlayerTopWithoutBaseManaCost { count },
            } => validate_positive_u16(count, "combat impulse window must be positive")
                .map_err(invalid_artifact),
            Self::ExileTopForFreePlay | Self::ExileTopForCombatImpulse {
                mode: CombatImpulse::CastOwnTopPerDamage,
            } => Ok(()),
            Self::ExileAmountAndPermit { amount } => {
                use super::quantity::{BoundAmountRef, ObjectRead, QueryDomain, QueryReduction, TurnMetric};
                let supported = match &amount {
                    AmountExpr::Captured(BoundAmountRef::AnnouncedX | BoundAmountRef::SourceEntryX) => true,
                    AmountExpr::PublicQuery { quantity, read: ObjectRead::Current } =>
                        quantity.domain == QueryDomain::TurnHistory(TurnMetric::OpponentsAttacked)
                            && quantity.reduction == QueryReduction::Count
                            && quantity.predicate == ObjectPredicate::default(),
                    _ => false,
                };
                if !supported {
                    return Err(invalid_artifact("impulse amount requires a bound X or current attack history"));
                }
                amount.validate()
            }
            Self::MillAmount { amount, .. } => amount.validate(),
            Self::MillAmountAndFollowup {
                amount, followup, ..
            } => {
                if matches!(followup, MillFollowup::ReturnOneOrSourceCounter { .. }) {
                    return Err(invalid_artifact("entry mill cannot use a dynamic count"));
                }
                amount.validate()?;
                followup.validate()
            }
            Self::MillTargetGroupEachGraveyard { group } => {
                if group != 0 {
                    return Err(invalid_artifact(
                        "mill target-group each-graveyard requires group 0",
                    ));
                }
                Ok(())
            }
            Self::ExileTopAndPermit { count, .. } => {
                validate_positive_u16(count, "impulse exile count must be positive")
                    .map_err(invalid_artifact)
            }
            Self::ExileTop { count, .. } => {
                validate_positive_u16(count, "exile-top count must be positive")
                    .map_err(invalid_artifact)
            }
            Self::Selection { selection } => selection.validate(),
            Self::RevealedLegendaryWindowWithGraveyardTreasure { look_count, treasure_token } => {
                validate_positive_u16(look_count, "revealed legendary window needs a nonzero prefix")
                    .map_err(invalid_artifact)?;
                if treasure_token.is_empty() {
                    return Err(invalid_artifact("revealed legendary window has no Treasure derivative"));
                }
                Ok(())
            }
            Self::VariableSelection {
                look_count,
                minimum,
                maximum,
                predicate_groups,
                selection_policy,
                selected_destination,
                entry_tapped,
                public_reveal,
                selected_reveal,
                remainder_destination,
                remainder_order,
            } => {
                look_count.validate()?;
                if remainder_order == RemainderOrder::ControllerChosen
                    && (remainder_destination != LibraryRestDestination::Bottom
                        || selected_destination != VariableSelectedDestination::Battlefield
                        || selection_policy != VariableSelectionPolicy::UpToMatching
                        || !(matches!((&look_count, maximum),
                            (AmountExpr::Fixed(look), LibrarySelectionMax::Fixed(max))
                                if (1..=i32::from(u16::MAX)).contains(look) && i32::from(max) <= *look)
                            || exact_artifact_scaled_selection(&look_count, maximum, &predicate_groups))
                        || minimum != 0 || public_reveal || selected_reveal || entry_tapped)
                {
                    return Err(invalid_artifact("invalid controller-ordered battlefield selection"));
                }
                if selection_policy == VariableSelectionPolicy::UpToMatchingControlledLands
                    && (minimum != 0 || maximum != LibrarySelectionMax::Fixed(1)
                        || !matches!(look_count, AmountExpr::Fixed(1..))
                        || predicate_groups != vec![vec![ObjectPredicate {
                            zones: vec![np_game_types::object::Zone::Library],
                            types_any: vec![super::CardType::Creature],
                            ..Default::default()
                        }]]
                        || selected_destination != VariableSelectedDestination::Battlefield
                        || entry_tapped || public_reveal || !selected_reveal
                        || remainder_destination != LibraryRestDestination::Bottom
                        || remainder_order != RemainderOrder::Random)
                {
                    return Err(invalid_artifact("invalid creature window with a controlled-land limit"));
                }
                if let VariableSelectionPolicy::UpToMatchingOrDoubleFaced
                    | VariableSelectionPolicy::UpToMatchingWithEntryCounters { .. } = selection_policy
                {
                    let double_faced = selection_policy == VariableSelectionPolicy::UpToMatchingOrDoubleFaced;
                    let wanted_type = if double_faced { super::CardType::Land } else { super::CardType::Creature };
                    if minimum != 0 || maximum != LibrarySelectionMax::Fixed(1)
                        || !matches!(&look_count, AmountExpr::Fixed(1..))
                        || predicate_groups != vec![vec![ObjectPredicate {
                            zones: vec![np_game_types::object::Zone::Library],
                            types_any: vec![wanted_type], ..Default::default()
                        }]]
                        || selected_destination != if double_faced {
                            VariableSelectedDestination::Hand
                        } else { VariableSelectedDestination::Battlefield }
                        || entry_tapped || public_reveal || selected_reveal != double_faced
                        || remainder_destination != LibraryRestDestination::Bottom
                        || remainder_order != RemainderOrder::Random
                        || matches!(selection_policy, VariableSelectionPolicy::UpToMatchingWithEntryCounters { count: 0, .. })
                    {
                        return Err(invalid_artifact("invalid fixed library window with exact entry or face qualification"));
                    }
                }
                if let VariableSelectionPolicy::UpToSourceChosenCreatureType { keep_remainder_top } = selection_policy
                    && (minimum != 0 || maximum != LibrarySelectionMax::Fixed(1)
                        || !matches!(look_count, AmountExpr::Fixed(1..))
                        || predicate_groups != vec![vec![ObjectPredicate {
                            zones: vec![np_game_types::object::Zone::Library],
                            types_all: vec![super::CardType::Creature], ..Default::default()
                        }]]
                        || selected_destination != VariableSelectedDestination::Hand
                        || entry_tapped || public_reveal || !selected_reveal
                        || remainder_destination != LibraryRestDestination::Bottom
                        || (keep_remainder_top && (look_count != AmountExpr::Fixed(1)
                            || remainder_order != RemainderOrder::Chosen))
                        || (!keep_remainder_top && remainder_order != RemainderOrder::Random))
                {
                    return Err(invalid_artifact("invalid private window for a source's chosen creature type"));
                }
                if selection_policy == VariableSelectionPolicy::RandomMatching
                    && (minimum != 1 || maximum != LibrarySelectionMax::Fixed(1)
                        || !matches!(look_count, AmountExpr::Fixed(1..))
                        || predicate_groups != vec![vec![ObjectPredicate {
                            zones: vec![np_game_types::object::Zone::Library],
                            types_any: vec![super::CardType::Creature], ..Default::default()
                        }]]
                        || selected_destination != VariableSelectedDestination::Battlefield
                        || entry_tapped || !public_reveal || selected_reveal
                        || remainder_destination != LibraryRestDestination::Bottom
                        || remainder_order != RemainderOrder::Random)
                {
                    return Err(invalid_artifact("invalid automatic random creature window"));
                }
                use super::quantity::BoundAmountRef;
                let mut operand = &look_count;
                while let AmountExpr::Adjusted { expr, .. } = operand {
                    operand = expr;
                }
                if matches!(operand, AmountExpr::Captured(BoundAmountRef::CastManaSpentTotal))
                    && (!matches!(look_count, AmountExpr::Captured(BoundAmountRef::CastManaSpentTotal))
                        || minimum != 2 || maximum != LibrarySelectionMax::Fixed(2)
                        || !predicate_groups.is_empty()
                        || selection_policy != VariableSelectionPolicy::FixedAny
                        || selected_destination != VariableSelectedDestination::Hand
                        || entry_tapped || public_reveal || selected_reveal
                        || remainder_destination != LibraryRestDestination::Bottom
                        || remainder_order != RemainderOrder::Random)
                {
                    return Err(invalid_artifact("invalid cast-mana-count private library selection"));
                }
                if let LibrarySelectionMax::Fixed(max) = maximum {
                    validate_positive_u16(
                        max,
                        "variable library selection maximum must be positive",
                    )
                    .map_err(invalid_artifact)?;
                    if minimum > max {
                        return Err(invalid_artifact(
                            "variable library selection minimum exceeds maximum",
                        ));
                    }
                }
                for group in &predicate_groups {
                    for predicate in group {
                        validate_predicate_in_zone(predicate, None).map_err(invalid_artifact)?;
                    }
                }
                Ok(())
            }
            Self::RevealUntil {
                predicate_groups,
                stop_count,
                stop_count_expr,
                selected_destination,
                entry_tapped,
                remainder_destination,
                remainder_order,
                ..
            } => {
                if let Some(expr) = stop_count_expr {
                    if stop_count != 1 {
                        return Err(invalid_artifact(
                            "reveal-until dynamic stop_count_expr requires sentinel stop_count 1",
                        ));
                    }
                    expr.validate()?;
                } else {
                    validate_positive_u16(
                        stop_count,
                        "reveal-until stop_count must be positive",
                    )
                    .map_err(invalid_artifact)?;
                }
                if predicate_groups.is_empty() {
                    return Err(invalid_artifact(
                        "reveal-until predicate_groups must be non-empty",
                    ));
                }
                for group in &predicate_groups {
                    if group.is_empty() {
                        return Err(invalid_artifact(
                            "reveal-until predicate group must be non-empty",
                        ));
                    }
                    for predicate in group {
                        validate_predicate_in_zone(predicate, None).map_err(invalid_artifact)?;
                    }
                }
                if entry_tapped && selected_destination == RevealUntilSelectedDestination::Hand {
                    return Err(invalid_artifact(
                        "reveal-until cannot set entry_tapped=true when selected_destination is hand",
                    ));
                }
                if remainder_order == RemainderOrder::ControllerChosen {
                    return Err(invalid_artifact("explicit private bottom ordering belongs to a fixed selection"));
                }
                if remainder_order == RemainderOrder::Random
                    && remainder_destination != LibraryRestDestination::Bottom
                {
                    return Err(invalid_artifact(
                        "reveal-until random remainder_order requires remainder_destination bottom",
                    ));
                }
                Ok(())
            }
            Self::SearchBasicLand { .. }
            | Self::Shuffle
            | Self::SearchTargetControllerBasic { .. }
            | Self::SearchTargetControllerLandWithBasicType { .. }
            | Self::RevealLandOrHand
            | Self::RevealTopDrawIfCreature
            | Self::LookAtEachLibraryTop
            | Self::EachPlayerRevealTopLoseManaValueToHand
            | Self::MillEnchantedPlayerByTurnGraveyardArrivals
            | Self::ExileTopGrantPlayAndModifySourcePower
            | Self::LookCreatureToHandOrDraw
            | Self::RevealLandTappedOtherwiseDraw
            | Self::RevealCreatureOrGraveyard
            | Self::RevealCreatureOtherwiseMayBottom
            | Self::RevealDefendingTopLandToHand
            | Self::RevealTopToHandLoseManaValue
            | Self::RevealTopToHandLife { .. }
            | Self::ShuffleTargetPlayer
            | Self::PlayAttackerTopWhileExiled
            | Self::PlayOpponentsTopWhileExiled
            | Self::PlayOpponentTopThisTurn
            | Self::PlayOpponentTopThreeNextOwnTurn
            | Self::Explore { .. } => Ok(()),
        }
    }

    pub fn target_slot(self) -> Option<usize> {
        match self {
            Self::Mill { player, .. }
            | Self::MillAndFollowup { player, .. }
            | Self::MillAmount { player, .. }
            | Self::MillAmountAndFollowup { player, .. }
            | Self::ExileTop { player, .. } => player.target_slot(),
            Self::ShuffleTargetPlayer => Some(0),
            Self::SearchAndPartition { partition: RevealedSearchPartition::OptionalTwoOtherNamesChooseOneForHand } => None,
            Self::PlayOpponentTopThisTurn | Self::PlayOpponentTopThreeNextOwnTurn
            | Self::SearchAndPartition { .. } => Some(0),
            Self::SearchTargetControllerBasic { slot, .. }
            | Self::SearchTargetControllerLandWithBasicType { slot } => Some(usize::from(slot)),
            Self::Explore { target } => target.map(usize::from),
            Self::Selection {
                selection:
                    LibrarySelection::SearchTargetedLibrary {
                        library_player_slot,
                        name_target_slot,
                        ..
                    },
            } => library_player_slot
                .or(name_target_slot)
                .map(usize::from),
            _ => None,
        }
    }

    /// Map any land-search instruction (including `HandRevealed`) to its `LandSearch` spec.
    pub fn land_search(self) -> Option<LandSearch> {
        match self {
            Self::Selection {
                selection: LibrarySelection::SearchLand { search },
            } => Some(search),
            Self::SearchBasicLand { destination } => Some(LandSearch {
                selector: LandSelector::Basic,
                placement: destination.to_land_placement(),
            }),
            Self::SearchTargetControllerLandWithBasicType { .. } => Some(LandSearch {
                selector: LandSelector::HasBasicLandType,
                placement: LandPlacement::Battlefield,
            }),
            Self::SearchTargetControllerBasic { normal_entry, .. } => Some(LandSearch {
                selector: LandSelector::Basic,
                placement: if normal_entry {
                    LandPlacement::Battlefield
                } else {
                    LandPlacement::BattlefieldTapped
                },
            }),
            _ => None,
        }
    }

    /// Old basic search wire and wider authored search use the same selector.
    pub fn selection(self) -> Option<LibrarySelection> {
        match self {
            Self::Selection { selection } => Some(selection),
            Self::SearchBasicLand {
                destination: BasicLandDestination::BattlefieldTapped,
            }
            | Self::SearchTargetControllerBasic { .. }
            | Self::SearchTargetControllerLandWithBasicType { .. } => self.land_search()
                .map(|search| LibrarySelection::SearchLand { search }),
            // HandRevealed uses its dedicated reveal-to-hand resume path.
            _ => None,
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn target_controller_basic_search_preserves_legacy_entry_and_normal_entry() {
        let legacy = serde_json::json!({"kind":"search_target_controller_basic","slot":0});
        let old: LibraryInstruction = serde_json::from_value(legacy.clone()).unwrap();
        assert_eq!(serde_json::to_value(&old).unwrap(), legacy);
        for (instruction, expected) in [
            (old, LandPlacement::BattlefieldTapped),
            (LibraryInstruction::SearchTargetControllerBasic {
                slot: 0, normal_entry: true,
            }, LandPlacement::Battlefield),
        ] {
            let search = instruction.clone().land_search().unwrap();
            assert_eq!(search.placement, expected);
            assert_eq!(instruction.selection(), Some(LibrarySelection::SearchLand { search }));
        }
    }

    #[test]
    fn exile_top_and_permit_defaults_and_this_turn_v6_gating() {
        let legacy: LibraryInstruction = serde_json::from_value(serde_json::json!({
            "kind": "exile_top_and_permit",
            "count": 2
        }))
        .unwrap();
        assert_eq!(
            legacy,
            LibraryInstruction::ExileTopAndPermit {
                count: 2,
                graveyard_free: false,
                duration: ImpulseDuration::UntilEndOfNextTurn,
            }
        );
        assert!(legacy.clone().is_closed());
        assert!(!legacy.clone().requires_v6());
        assert!(legacy.validate().is_ok());

        let junk = LibraryInstruction::ExileTopAndPermit {
            count: 1,
            graveyard_free: false,
            duration: ImpulseDuration::ThisTurn,
        };
        assert!(!junk.clone().is_closed());
        assert!(junk.clone().requires_v6());
        assert!(junk.clone().validate().is_ok());
        assert_eq!(
            serde_json::from_value::<LibraryInstruction>(serde_json::to_value(&junk).unwrap())
                .unwrap(),
            junk
        );

        assert!(LibraryInstruction::ExileTopAndPermit {
            count: 0,
            graveyard_free: false,
            duration: ImpulseDuration::ThisTurn,
        }
        .validate()
        .is_err());

        let next_end = LibraryInstruction::ExileTopAndPermit {
            count: 2,
            graveyard_free: false,
            duration: ImpulseDuration::UntilNextEndStep,
        };
        assert!(!next_end.clone().is_closed());
        assert!(next_end.clone().requires_v6());
        assert!(next_end.clone().validate().is_ok());
        assert_eq!(
            serde_json::to_value(&next_end).unwrap()["duration"],
            serde_json::json!("until_next_end_step")
        );
        assert_eq!(
            serde_json::from_value::<LibraryInstruction>(serde_json::to_value(&next_end).unwrap())
                .unwrap(),
            next_end
        );
        assert!(LibraryInstruction::ExileTopAndPermit {
            count: 0,
            graveyard_free: false,
            duration: ImpulseDuration::UntilNextEndStep,
        }
        .validate()
        .is_err());
        assert!(LibraryInstruction::Scry { count: 0 }.validate().is_err());
        assert!(LibraryInstruction::Surveil { count: 0 }.validate().is_err());
        assert!(LibraryInstruction::Mill {
            count: 0,
            player: MillPlayer::Controller,
        }
        .validate()
        .is_err());

        // Non-closed ExileTopAndPermit counts also require schema-v6.
        let wide_impulse = LibraryInstruction::ExileTopAndPermit {
            count: 4,
            graveyard_free: false,
            duration: ImpulseDuration::UntilEndOfNextTurn,
        };
        assert!(!wide_impulse.clone().is_closed());
        assert!(wide_impulse.clone().requires_v6());
        assert!(wide_impulse.validate().is_ok());

        // HandRevealed mapping helpers.
        assert_eq!(
            BasicLandDestination::HandRevealed.to_land_placement(),
            LandPlacement::HandRevealed
        );
        assert!(BasicLandDestination::HandRevealed.reveals_selection());
        assert!(!BasicLandDestination::BattlefieldTapped.reveals_selection());
        assert_eq!(
            LibraryInstruction::SearchBasicLand {
                destination: BasicLandDestination::HandRevealed,
            }
            .land_search(),
            Some(LandSearch {
                selector: LandSelector::Basic,
                placement: LandPlacement::HandRevealed,
            })
        );
        assert_eq!(
            LibraryInstruction::SearchBasicLand {
                destination: BasicLandDestination::HandRevealed,
            }
            .selection(),
            None
        );

        // deny_unknown_fields on LibraryInstruction.
        assert!(serde_json::from_value::<LibraryInstruction>(serde_json::json!({
            "kind": "scry",
            "count": 1,
            "extra": true
        }))
        .is_err());
    }

    #[test]
    fn mill_player_serde_default_and_roundtrip() {
        let legacy: LibraryInstruction = serde_json::from_value(serde_json::json!({
            "kind": "mill",
            "count": 2
        }))
        .unwrap();
        assert_eq!(
            legacy,
            LibraryInstruction::Mill {
                count: 2,
                player: MillPlayer::Controller,
            }
        );

        for player in [
            MillPlayer::Controller,
            MillPlayer::Target { slot: 0 },
            MillPlayer::AllActive,
            MillPlayer::Opponents,
            MillPlayer::EventRecipient,
            MillPlayer::TargetCurrentController { slot: 1 },
            MillPlayer::DefendingPlayer,
        ] {
            let instr = LibraryInstruction::Mill { count: 3, player };
            let encoded = serde_json::to_value(&instr).unwrap();
            assert_eq!(
                serde_json::from_value::<LibraryInstruction>(encoded).unwrap(),
                instr
            );
            assert!(instr.clone().validate().is_ok());
            assert_eq!(instr.clone().requires_v6(), player.requires_v6());
            assert_eq!(instr.clone().is_closed(), !player.requires_v6());
        }
        assert_eq!(MillPlayer::Controller.target_slot(), None);
        assert_eq!(MillPlayer::Target { slot: 0 }.target_slot(), Some(0));
        assert_eq!(MillPlayer::AllActive.target_slot(), None);
        assert_eq!(MillPlayer::Opponents.target_slot(), None);
        assert_eq!(MillPlayer::EventRecipient.target_slot(), None);
        assert_eq!(
            MillPlayer::TargetCurrentController { slot: 1 }.target_slot(),
            Some(1)
        );
        assert_eq!(MillPlayer::DefendingPlayer.target_slot(), None);
        assert!(LibraryInstruction::Mill {
            count: 0,
            player: MillPlayer::DefendingPlayer,
        }
        .validate()
        .is_err());
    }

    #[test]
    fn mill_and_followup_serde_gating_and_validation() {
        use crate::artifacts::CardType;
        use np_game_types::object::Zone;

        let minimal: LibraryInstruction = serde_json::from_value(serde_json::json!({
            "kind": "mill_and_followup",
            "count": 4,
            "followup": {
                "kind": "filtered_milled_to_hand",
                "minimum": 0,
                "maximum": 1,
                "predicate": {
                    "zones": ["graveyard"],
                    "types_any": ["creature", "land"]
                }
            }
        }))
        .unwrap();
        assert_eq!(
            minimal,
            LibraryInstruction::MillAndFollowup {
                count: 4,
                player: MillPlayer::Controller,
                followup: MillFollowup::FilteredMilledToHand {
                    minimum: 0,
                    maximum: 1,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Graveyard],
                        types_any: vec![CardType::Creature, CardType::Land],
                        ..ObjectPredicate::default()
                    },
                },
            }
        );
        assert!(!minimal.clone().is_closed());
        assert!(minimal.clone().requires_v6());
        assert_eq!(minimal.clone().target_slot(), None);
        assert!(minimal.clone().validate().is_ok());

        let targeted = LibraryInstruction::MillAndFollowup {
            count: 3,
            player: MillPlayer::Target { slot: 0 },
            followup: MillFollowup::FilteredMilledToHand {
                minimum: 0,
                maximum: 2,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                },
            },
        };
        assert!(!targeted.clone().is_closed());
        assert!(targeted.clone().requires_v6());
        assert_eq!(targeted.clone().target_slot(), Some(0));
        assert!(targeted.clone().validate().is_ok());
        assert_eq!(
            serde_json::from_value::<LibraryInstruction>(serde_json::to_value(&targeted).unwrap())
                .unwrap(),
            targeted
        );

        let valid_predicate = ObjectPredicate {
            zones: vec![Zone::Graveyard],
            ..ObjectPredicate::default()
        };
        for (count, minimum, maximum, predicate) in [
            (0, 0, 1, valid_predicate.clone()),
            (4, 0, 0, valid_predicate.clone()),
            (4, 2, 1, valid_predicate.clone()),
            (3, 0, 4, valid_predicate),
            (4, 0, 1, ObjectPredicate::default()),
        ] {
            assert!(LibraryInstruction::MillAndFollowup {
                count,
                player: MillPlayer::Controller,
                followup: MillFollowup::FilteredMilledToHand {
                    minimum,
                    maximum,
                    predicate,
                },
            }
            .validate()
            .is_err());
        }

        assert!(serde_json::from_value::<LibraryInstruction>(serde_json::json!({
            "kind": "mill_and_followup",
            "count": 4,
            "followup": {
                "kind": "filtered_milled_to_hand",
                "minimum": 0,
                "maximum": 1,
                "predicate": { "zones": ["graveyard"] },
                "extra": true
            }
        }))
        .is_err());
    }

    #[test]
    fn impulse_amount_requires_v6_announced_x() {
        use crate::artifacts::quantity::BoundAmountRef;
        let impulse = LibraryInstruction::ExileAmountAndPermit {
            amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
        };
        assert!(!impulse.clone().is_closed());
        assert!(impulse.clone().requires_v6());
        assert!(impulse.clone().validate().is_ok());
        assert_eq!(impulse.clone().target_slot(), None);
        let wire = serde_json::to_value(&impulse).unwrap();
        assert_eq!(serde_json::from_value::<LibraryInstruction>(wire).unwrap(), impulse);
        assert!(LibraryInstruction::ExileAmountAndPermit {
            amount: AmountExpr::Fixed(1),
        }.validate().is_err());
    }

    #[test]
    fn mill_amount_variants_serde_gating_and_validation() {
        use crate::artifacts::quantity::AmountArithmetic;
        use crate::artifacts::CardType;
        use np_game_types::object::Zone;

        let minimal_amount: LibraryInstruction = serde_json::from_value(serde_json::json!({
            "kind": "mill_amount",
            "amount": { "fixed": 3 }
        }))
        .unwrap();
        assert_eq!(
            minimal_amount,
            LibraryInstruction::MillAmount {
                amount: AmountExpr::Fixed(3),
                player: MillPlayer::Controller,
            }
        );
        assert!(!minimal_amount.clone().is_closed());
        assert!(minimal_amount.clone().requires_v6());
        assert_eq!(minimal_amount.clone().target_slot(), None);
        assert!(minimal_amount.clone().validate().is_ok());
        assert_eq!(
            serde_json::from_value::<LibraryInstruction>(
                serde_json::to_value(&minimal_amount).unwrap()
            )
            .unwrap(),
            minimal_amount
        );

        let targeted_amount = LibraryInstruction::MillAmount {
            amount: AmountExpr::Adjusted {
                expr: Box::new(AmountExpr::Fixed(2)),
                arithmetic: AmountArithmetic {
                    multiplier: 2,
                    ..AmountArithmetic::default()
                },
            },
            player: MillPlayer::Target { slot: 0 },
        };
        assert!(!targeted_amount.clone().is_closed());
        assert!(targeted_amount.clone().requires_v6());
        assert_eq!(targeted_amount.clone().target_slot(), Some(0));
        assert!(targeted_amount.clone().validate().is_ok());
        assert_eq!(
            serde_json::from_value::<LibraryInstruction>(
                serde_json::to_value(&targeted_amount).unwrap()
            )
            .unwrap(),
            targeted_amount
        );

        let minimal_followup: LibraryInstruction = serde_json::from_value(serde_json::json!({
            "kind": "mill_amount_and_followup",
            "amount": { "fixed": 5 },
            "followup": {
                "kind": "filtered_milled_to_hand",
                "minimum": 0,
                "maximum": 1,
                "predicate": {
                    "zones": ["graveyard"],
                    "types_any": ["creature", "land"]
                }
            }
        }))
        .unwrap();
        assert_eq!(
            minimal_followup,
            LibraryInstruction::MillAmountAndFollowup {
                amount: AmountExpr::Fixed(5),
                player: MillPlayer::Controller,
                followup: MillFollowup::FilteredMilledToHand {
                    minimum: 0,
                    maximum: 1,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Graveyard],
                        types_any: vec![CardType::Creature, CardType::Land],
                        ..ObjectPredicate::default()
                    },
                },
            }
        );
        assert!(!minimal_followup.clone().is_closed());
        assert!(minimal_followup.clone().requires_v6());
        assert_eq!(minimal_followup.clone().target_slot(), None);
        assert!(minimal_followup.clone().validate().is_ok());
        assert_eq!(
            serde_json::from_value::<LibraryInstruction>(
                serde_json::to_value(&minimal_followup).unwrap()
            )
            .unwrap(),
            minimal_followup
        );

        let targeted_followup = LibraryInstruction::MillAmountAndFollowup {
            amount: AmountExpr::Fixed(4),
            player: MillPlayer::Target { slot: 1 },
            followup: MillFollowup::FilteredMilledToHand {
                minimum: 0,
                maximum: 2,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                },
            },
        };
        assert_eq!(targeted_followup.clone().target_slot(), Some(1));
        assert!(targeted_followup.clone().validate().is_ok());

        let invalid_amount = AmountExpr::Adjusted {
            expr: Box::new(AmountExpr::Fixed(2)),
            arithmetic: AmountArithmetic::default(),
        };
        let valid_predicate = ObjectPredicate {
            zones: vec![Zone::Graveyard],
            ..ObjectPredicate::default()
        };
        assert!(LibraryInstruction::MillAmount {
            amount: invalid_amount.clone(),
            player: MillPlayer::Controller,
        }
        .validate()
        .is_err());
        assert!(LibraryInstruction::MillAmountAndFollowup {
            amount: invalid_amount,
            player: MillPlayer::Controller,
            followup: MillFollowup::FilteredMilledToHand {
                minimum: 0,
                maximum: 1,
                predicate: valid_predicate.clone(),
            },
        }
        .validate()
        .is_err());
        for (minimum, maximum, predicate) in [
            (0, 0, valid_predicate.clone()),
            (2, 1, valid_predicate),
            (0, 1, ObjectPredicate::default()),
        ] {
            assert!(LibraryInstruction::MillAmountAndFollowup {
                amount: AmountExpr::Fixed(3),
                player: MillPlayer::Controller,
                followup: MillFollowup::FilteredMilledToHand {
                    minimum,
                    maximum,
                    predicate,
                },
            }
            .validate()
            .is_err());
        }

        assert!(serde_json::from_value::<LibraryInstruction>(serde_json::json!({
            "kind": "mill_amount",
            "amount": { "fixed": 3 },
            "extra": true
        }))
        .is_err());
    }

    #[test]
    fn variable_selection_serde_gating_and_validation() {
        use crate::artifacts::quantity::AmountArithmetic;
        use crate::artifacts::CardType;
        use np_game_types::object::Zone;

        let minimal: LibraryInstruction = serde_json::from_value(serde_json::json!({
            "kind": "variable_selection",
            "look_count": { "fixed": 4 },
            "minimum": 0,
            "maximum": { "fixed": 2 },
            "selection_policy": "up_to_any"
        }))
        .unwrap();
        assert_eq!(
            minimal,
            LibraryInstruction::VariableSelection {
                look_count: AmountExpr::Fixed(4),
                minimum: 0,
                maximum: LibrarySelectionMax::Fixed(2),
                predicate_groups: Vec::new(),
                selection_policy: VariableSelectionPolicy::UpToAny,
                selected_destination: VariableSelectedDestination::Hand,
                entry_tapped: false,
                public_reveal: false,
                selected_reveal: false,
                remainder_destination: LibraryRestDestination::Bottom,
                remainder_order: RemainderOrder::Random,
            }
        );
        assert!(!minimal.clone().is_closed());
        assert!(minimal.clone().requires_v6());
        assert_eq!(minimal.clone().target_slot(), None);
        assert!(minimal.clone().validate().is_ok());
        assert_eq!(
            serde_json::from_value::<LibraryInstruction>(serde_json::to_value(&minimal).unwrap())
                .unwrap(),
            minimal
        );

        let all_looked = LibraryInstruction::VariableSelection {
            look_count: AmountExpr::Fixed(5),
            minimum: 0,
            maximum: LibrarySelectionMax::AllLooked,
            predicate_groups: vec![vec![ObjectPredicate {
                zones: vec![Zone::Library],
                types_any: vec![CardType::Creature],
                ..ObjectPredicate::default()
            }]],
            selection_policy: VariableSelectionPolicy::UpToMatching,
            selected_destination: VariableSelectedDestination::Battlefield,
            entry_tapped: true,
            public_reveal: true,
            selected_reveal: true,
            remainder_destination: LibraryRestDestination::Graveyard,
            remainder_order: RemainderOrder::Chosen,
        };
        assert!(!all_looked.clone().is_closed());
        assert!(all_looked.clone().requires_v6());
        assert!(all_looked.clone().validate().is_ok());
        let encoded_all = serde_json::to_value(&all_looked).unwrap();
        assert_eq!(encoded_all["maximum"], serde_json::json!("all_looked"));
        assert_eq!(
            serde_json::from_value::<LibraryInstruction>(encoded_all).unwrap(),
            all_looked
        );

        let valid_predicate = ObjectPredicate {
            zones: vec![Zone::Library],
            types_any: vec![CardType::Land],
            ..ObjectPredicate::default()
        };
        let invalid_amount = AmountExpr::Adjusted {
            expr: Box::new(AmountExpr::Fixed(2)),
            arithmetic: AmountArithmetic::default(),
        };
        for (look_count, minimum, maximum, predicate_groups) in [
            (
                AmountExpr::Fixed(3),
                2,
                LibrarySelectionMax::Fixed(1),
                Vec::new(),
            ),
            (
                AmountExpr::Fixed(3),
                0,
                LibrarySelectionMax::Fixed(0),
                Vec::new(),
            ),
            (
                invalid_amount,
                0,
                LibrarySelectionMax::Fixed(1),
                Vec::new(),
            ),
            (
                AmountExpr::Fixed(3),
                0,
                LibrarySelectionMax::Fixed(1),
                vec![vec![ObjectPredicate::default()]],
            ),
            (
                AmountExpr::Fixed(3),
                0,
                LibrarySelectionMax::AllLooked,
                vec![vec![valid_predicate, ObjectPredicate::default()]],
            ),
        ] {
            assert!(LibraryInstruction::VariableSelection {
                look_count,
                minimum,
                maximum,
                predicate_groups,
                selection_policy: VariableSelectionPolicy::FixedAny,
                selected_destination: VariableSelectedDestination::LibraryTop,
                entry_tapped: false,
                public_reveal: false,
                selected_reveal: false,
                remainder_destination: LibraryRestDestination::Bottom,
                remainder_order: RemainderOrder::Random,
            }
            .validate()
            .is_err());
        }

        assert!(serde_json::from_value::<LibraryInstruction>(serde_json::json!({
            "kind": "variable_selection",
            "look_count": { "fixed": 2 },
            "minimum": 0,
            "maximum": "all_looked",
            "selection_policy": "optional_slots",
            "extra": true
        }))
        .is_err());
    }

    #[test]
    fn exile_top_requires_v6_validates_positive_count_and_preserves_target_slot() {
        let plain = LibraryInstruction::ExileTop {
            count: 1,
            player: MillPlayer::EventRecipient,
            face_down: false,
        };
        assert!(!plain.clone().is_closed());
        assert!(plain.clone().requires_v6());
        assert!(plain.clone().validate().is_ok());
        assert_eq!(plain.clone().target_slot(), None);

        let targeted = LibraryInstruction::ExileTop {
            count: 2,
            player: MillPlayer::Target { slot: 0 },
            face_down: true,
        };
        assert!(!targeted.clone().is_closed());
        assert!(targeted.clone().requires_v6());
        assert!(targeted.clone().validate().is_ok());
        assert_eq!(targeted.target_slot(), Some(0));

        assert!(LibraryInstruction::ExileTop {
            count: 0,
            player: MillPlayer::Controller,
            face_down: false,
        }
        .validate()
        .is_err());

        let round_trip: LibraryInstruction =
            serde_json::from_value(serde_json::to_value(plain.clone()).unwrap()).unwrap();
        assert_eq!(round_trip, plain);
    }
}

/// The win rider remains separate from the reveal and APNAP placement.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ClashReward {
    SourcePlusOneCounter,
}
