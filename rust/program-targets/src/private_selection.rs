//! Closed private selections used by authored native effect instructions.

use super::action_targets::{is_false, validate_positive_u16, validate_predicate_in_zone};
use super::object_predicate::{MAX_ANY_OF_BRANCHES, ManaValueFilter};
use super::quantity::AmountExpr;
use super::recipient::RecipientRef;
use super::{CardType, ManaColor, ObjectPredicate};
use crate::recipient::is_player_recipient;
use crate::validation::invalid_artifact;
use np_game_types::error::{Error, ErrorCode};
use np_game_types::identity::ObjectRef;
use np_game_types::object::Zone;
use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum LibraryRestDestination {
    #[default]
    Bottom,
    Graveyard,
}

impl LibraryRestDestination {
    pub fn is_default(&self) -> bool {
        matches!(self, Self::Bottom)
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum LibrarySearchDestination {
    Hand,
    Battlefield,
    BattlefieldTapped,
    Graveyard,
    Exile,
    LibraryTop,
    LibraryThird,
    FirstTappedRestHand,
    FirstTwoTappedRestHand,
    FirstHandRestGraveyard,
}

impl LibrarySearchDestination {
    pub const fn is_split(self) -> bool {
        matches!(
            self,
            Self::FirstTappedRestHand | Self::FirstTwoTappedRestHand | Self::FirstHandRestGraveyard
        )
    }

    pub const fn for_ordinal(self, ordinal: usize) -> Self {
        match (self, ordinal) {
            (Self::FirstTappedRestHand, 0) | (Self::FirstTwoTappedRestHand, 0 | 1) => {
                Self::BattlefieldTapped
            }
            (Self::FirstTappedRestHand | Self::FirstTwoTappedRestHand, _)
            | (Self::FirstHandRestGraveyard, 0) => Self::Hand,
            (Self::FirstHandRestGraveyard, _) => Self::Graveyard,
            _ => self,
        }
    }

    fn valid_split(self, filter: &LibraryCardFilter, max: u16, reveal: bool) -> bool {
        let basic = LibraryCardFilter {
            types_all: vec![CardType::Land],
            supertypes_all: vec!["basic".into()],
            ..Default::default()
        };
        let forest = LibraryCardFilter {
            types_all: vec![CardType::Land],
            subtypes_any: vec!["forest".into()],
            ..Default::default()
        };
        let basic_forest = LibraryCardFilter {
            supertypes_all: vec!["basic".into()],
            ..forest.clone()
        };
        let basic_or_gate = LibraryCardFilter {
            any_of: vec![
                basic.clone(),
                LibraryCardFilter {
                    types_all: vec![CardType::Land],
                    subtypes_any: vec!["gate".into()],
                    ..Default::default()
                },
            ],
            ..Default::default()
        };
        let creature = LibraryCardFilter {
            types_all: vec![CardType::Creature],
            ..Default::default()
        };
        match self {
            Self::FirstTappedRestHand => {
                reveal
                    && match max {
                        2 => {
                            filter == &forest || filter == &basic_forest || filter == &basic_or_gate
                        }
                        3 => filter == &basic_forest,
                        _ => false,
                    }
            }
            Self::FirstTwoTappedRestHand => max == 3 && reveal && filter == &basic,
            Self::FirstHandRestGraveyard => {
                max == 2
                    && if reveal {
                        filter == &basic || filter == &creature
                    } else {
                        filter == &LibraryCardFilter::default()
                    }
            }
            _ => false,
        }
    }

    pub const fn zone(self) -> Zone {
        match self {
            Self::FirstTappedRestHand
            | Self::FirstTwoTappedRestHand
            | Self::FirstHandRestGraveyard => {
                panic!("split destination requires a selected ordinal")
            }
            Self::Hand => Zone::Hand,
            Self::Battlefield | Self::BattlefieldTapped => Zone::Battlefield,
            Self::Graveyard => Zone::Graveyard,
            Self::Exile => Zone::Exile,
            Self::LibraryTop | Self::LibraryThird => Zone::Library,
        }
    }

    pub const fn enters_tapped(self) -> bool {
        matches!(self, Self::BattlefieldTapped)
    }

    pub const fn shuffles_before_placement(self) -> bool {
        matches!(self, Self::LibraryTop | Self::LibraryThird)
    }
}

/// Search-specific restrictions, disallowed in targeted searches and nested filters.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum LibrarySearchRule {
    DistinctCreatures,
    DistinctAuras,
    DistinctDragonsExcept { name: String },
    DistinctBasicLandsOrTowns,
    CreaturePowerAtMostTwo,
    CreatureToughnessAtMostTwo,
    CreaturePowerOrToughnessAtLeastSix,
    ManaArtifactOrBasicLand,
    LandTappedOtherwiseCreatureToHand,
    BasicPlainsTappedIfBehind,
    RevealedCreatureToHandOrGraveyard,
    PlainsTappedOrHandIfBehind,
    PaidArtifactNextManaValue,
    PaidCreatureNextManaValue { shared_type: bool },
    PaidCreatureManaValueAtMostTwoMore,
    PaidCreatureNextManaValueWithCounter,
    PairedForestAndPlains,
    TwoBasicLandsWithSharedType,
    UnrestrictedFindBeforeRandomDiscard,
    ManaValueByControlledLands,
    ManaValueByBlackDevotion,
    ColorSharedWithLegendaryCreature,
    CreatureCohortManaValueAtMostSix,
    BasicLandTappedThenUntapIfFour,
    SmallArtifactToBattlefield,
    LegendaryPermanentBelowSourcePower,
    PermanentSubtypeToGraveyardThenSourceCopies { subtype: String },
}

impl LibrarySearchRule {
    /// Emit the single closed combination of filter, capacity and reveal policy.
    /// Admission reconstructs it so changing any sibling field fails closed.
    pub fn selection(&self) -> LibrarySelection {
        use LibrarySearchDestination::{BattlefieldTapped, Hand};
        let mut filter = LibraryCardFilter {
            search_rule: Some(self.clone()),
            ..Default::default()
        };
        let (max_count, destination) = match self {
            Self::DistinctCreatures => {
                filter.types_all.push(CardType::Creature);
                (2, Hand)
            }
            Self::DistinctAuras => {
                filter.types_all.push(CardType::Enchantment);
                filter.subtypes_any.push("aura".into());
                (3, Hand)
            }
            Self::DistinctDragonsExcept { .. } => {
                filter.subtypes_any.push("dragon".into());
                (5, Hand)
            }
            Self::DistinctBasicLandsOrTowns => {
                filter.any_of = vec![
                    LibraryCardFilter {
                        types_all: vec![CardType::Land],
                        supertypes_all: vec!["basic".into()],
                        ..Default::default()
                    },
                    LibraryCardFilter {
                        types_all: vec![CardType::Land],
                        subtypes_any: vec!["town".into()],
                        ..Default::default()
                    },
                ];
                (2, BattlefieldTapped)
            }
            Self::CreaturePowerAtMostTwo
            | Self::CreatureToughnessAtMostTwo
            | Self::CreaturePowerOrToughnessAtLeastSix => {
                filter.types_all.push(CardType::Creature);
                (1, Hand)
            }
            Self::ManaArtifactOrBasicLand => {
                filter.types_any = vec![CardType::Artifact, CardType::Land];
                (1, Hand)
            }
            Self::LandTappedOtherwiseCreatureToHand => {
                filter.types_any = vec![CardType::Creature, CardType::Land];
                (1, Hand)
            }
            Self::RevealedCreatureToHandOrGraveyard => {
                filter.types_all.push(CardType::Creature);
                (1, Hand)
            }
            Self::PlainsTappedOrHandIfBehind => {
                filter.types_all.push(CardType::Land);
                filter.subtypes_any.push("plains".into());
                (1, Hand)
            }
            Self::BasicPlainsTappedIfBehind => {
                filter.types_all.push(CardType::Land);
                filter.subtypes_any.push("plains".into());
                filter.supertypes_all.push("basic".into());
                (1, Hand)
            }
            Self::PaidArtifactNextManaValue => {
                filter.types_all.push(CardType::Artifact);
                (1, LibrarySearchDestination::Battlefield)
            }
            Self::PaidCreatureNextManaValue { .. }
            | Self::PaidCreatureManaValueAtMostTwoMore
            | Self::PaidCreatureNextManaValueWithCounter => {
                filter.types_all.push(CardType::Creature);
                (1, LibrarySearchDestination::Battlefield)
            }
            Self::PairedForestAndPlains => {
                filter.types_all.push(CardType::Land);
                filter.subtypes_any = vec!["forest".into(), "plains".into()];
                (2, BattlefieldTapped)
            }
            Self::TwoBasicLandsWithSharedType => {
                filter.types_all.push(CardType::Land);
                filter.supertypes_all.push("basic".into());
                (2, BattlefieldTapped)
            }
            Self::UnrestrictedFindBeforeRandomDiscard => (1, Hand),
            Self::ManaValueByControlledLands
            | Self::ManaValueByBlackDevotion
            | Self::ColorSharedWithLegendaryCreature => (1, Hand),
            Self::CreatureCohortManaValueAtMostSix => {
                filter.types_all.push(CardType::Creature);
                (u16::MAX, LibrarySearchDestination::Battlefield)
            }
            Self::BasicLandTappedThenUntapIfFour => {
                filter.types_all.push(CardType::Land);
                filter.supertypes_all.push("basic".into());
                (1, BattlefieldTapped)
            }
            Self::SmallArtifactToBattlefield => {
                filter.types_all.push(CardType::Artifact);
                (1, Hand)
            }
            Self::PermanentSubtypeToGraveyardThenSourceCopies { subtype } => {
                filter.subtypes_any.push(subtype.clone());
                filter.types_any = vec![
                    CardType::Artifact,
                    CardType::Battle,
                    CardType::Creature,
                    CardType::Enchantment,
                    CardType::Land,
                    CardType::Planeswalker,
                ];
                (1, LibrarySearchDestination::Graveyard)
            }
            Self::LegendaryPermanentBelowSourcePower => {
                filter.supertypes_all.push("legendary".into());
                filter.types_any = vec![
                    CardType::Artifact,
                    CardType::Battle,
                    CardType::Creature,
                    CardType::Enchantment,
                    CardType::Land,
                    CardType::Planeswalker,
                ];
                (1, LibrarySearchDestination::Battlefield)
            }
        };
        LibrarySelection::SearchLibrary {
            filter,
            max_count,
            destination,
            reveal: destination == Hand
                && !matches!(self, Self::UnrestrictedFindBeforeRandomDiscard),
            ordered: false,
            max_count_expr: None,
            exile_free_cast_this_turn: false,
        }
    }

    pub fn paid_sacrifice_type(&self) -> Option<CardType> {
        match self {
            Self::PaidArtifactNextManaValue => Some(CardType::Artifact),
            Self::PaidCreatureNextManaValue { .. }
            | Self::PaidCreatureManaValueAtMostTwoMore
            | Self::PaidCreatureNextManaValueWithCounter => Some(CardType::Creature),
            _ => None,
        }
    }

    pub fn distinct(&self) -> bool {
        matches!(
            self,
            Self::DistinctCreatures
                | Self::DistinctAuras
                | Self::DistinctDragonsExcept { .. }
                | Self::DistinctBasicLandsOrTowns
        )
    }
}

/// Filter over library cards for `LibrarySelection::SearchLibrary`.
#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(default, deny_unknown_fields)]
pub struct LibraryCardFilter {
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub search_rule: Option<LibrarySearchRule>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub types_all: Vec<CardType>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub types_any: Vec<CardType>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub subtypes_all: Vec<String>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub subtypes_any: Vec<String>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub supertypes_all: Vec<String>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub colors_any: Vec<ManaColor>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub colorless: Option<bool>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub minimum_color_count: Option<u8>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub names: Vec<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub mana_value: Option<ManaValueFilter>,
    #[serde(default, skip_serializing_if = "is_false")]
    pub mana_value_at_most_announced_x: bool,
    #[serde(default, skip_serializing_if = "is_false")]
    pub mana_value_equal_discarded_source: bool,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub any_of: Vec<LibraryCardFilter>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub excluded_types: Vec<CardType>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub excluded_supertypes: Vec<String>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub keywords_all: Vec<String>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub keywords_any: Vec<String>,
}

const MAX_LIBRARY_FILTER_DEPTH: usize = 4;

impl LibraryCardFilter {
    pub fn is_empty(&self) -> bool {
        self.search_rule.is_none()
            && self.types_all.is_empty()
            && self.types_any.is_empty()
            && self.subtypes_all.is_empty()
            && self.subtypes_any.is_empty()
            && self.supertypes_all.is_empty()
            && self.colors_any.is_empty()
            && self.colorless.is_none()
            && self.minimum_color_count.is_none()
            && self.names.is_empty()
            && self.mana_value.is_none()
            && !self.mana_value_at_most_announced_x
            && !self.mana_value_equal_discarded_source
            && self.any_of.is_empty()
            && self.excluded_types.is_empty()
            && self.excluded_supertypes.is_empty()
            && self.keywords_all.is_empty()
            && self.keywords_any.is_empty()
    }

    pub fn validate(&self) -> Result<(), Error> {
        self.validate_depth(0)
    }

    fn validate_depth(&self, depth: usize) -> Result<(), Error> {
        if self
            .minimum_color_count
            .is_some_and(|count| !(1..=5).contains(&count))
            || self.minimum_color_count.is_some() && self.colorless == Some(true)
        {
            return Err(invalid_artifact(
                "private card filter has impossible color bounds",
            ));
        }
        if self.search_rule.is_some() {
            return Err(invalid_artifact("search rule outside untargeted search"));
        }
        if depth > MAX_LIBRARY_FILTER_DEPTH {
            return Err(invalid_artifact(
                "library card filter nesting exceeds maximum depth",
            ));
        }
        if self.any_of.len() > MAX_ANY_OF_BRANCHES {
            return Err(invalid_artifact(
                "library card filter any_of exceeds maximum branch count",
            ));
        }
        for (values, label) in [
            (
                &self.subtypes_all,
                "library card filter subtype must not be empty",
            ),
            (
                &self.subtypes_any,
                "library card filter subtype must not be empty",
            ),
            (
                &self.supertypes_all,
                "library card filter supertype must not be empty",
            ),
            (
                &self.excluded_supertypes,
                "library card filter excluded supertype must not be empty",
            ),
            (
                &self.keywords_all,
                "library card filter keyword must not be empty",
            ),
            (
                &self.keywords_any,
                "library card filter keyword must not be empty",
            ),
            (&self.names, "library card filter name must not be empty"),
        ] {
            if values.iter().any(|value| value.trim().is_empty()) {
                return Err(invalid_artifact(label));
            }
        }
        for branch in &self.any_of {
            branch.validate_depth(depth + 1)?;
        }
        Ok(())
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum LibrarySelection {
    /// Preserve an exact looked-at prefix in the chosen top-to-bottom order.
    OrderTopByPaidX,
    OrderTop {
        count: u16,
    },
    /// Choose one of the current top two into hand, then put the rest on bottom.
    TopToHand {
        look: u16,
    },
    /// Choose `take` cards from the top `look` into hand, then put the rest
    /// into the declared destination.
    TopToHandAndRest {
        look: u16,
        take: u16,
        #[serde(default, skip_serializing_if = "LibraryRestDestination::is_default")]
        rest: LibraryRestDestination,
    },
    /// Look at the top `look_count` cards, choose between `minimum` and
    /// `maximum` cards matching `predicate` into hand, then put the rest into
    /// `rest`.
    TopFilteredToHandAndRest {
        look_count: u16,
        minimum: u16,
        maximum: u16,
        predicate: ObjectPredicate,
        #[serde(default, skip_serializing_if = "LibraryRestDestination::is_default")]
        rest: LibraryRestDestination,
        #[serde(default, skip_serializing_if = "is_false")]
        random_remainder: bool,
        #[serde(default, skip_serializing_if = "is_false")]
        selected_reveal: bool,
        #[serde(default, skip_serializing_if = "is_false")]
        public_reveal: bool,
    },
    /// Look at the top `look_count` cards, put all cards matching `predicate`
    /// into hand, then put the rest into `rest`.
    TopAllMatchingToHandAndRest {
        look_count: u16,
        predicate: ObjectPredicate,
        #[serde(default, skip_serializing_if = "LibraryRestDestination::is_default")]
        rest: LibraryRestDestination,
        #[serde(default, skip_serializing_if = "is_false")]
        public_reveal: bool,
    },
    /// Look at the top `look_count` cards, optionally choose up to one card
    /// matching each predicate in `slot_predicates` into hand, then put the
    /// rest into `rest`.
    TopOptionalSlotsToHandAndRest {
        look_count: u16,
        slot_predicates: Vec<ObjectPredicate>,
        #[serde(default, skip_serializing_if = "LibraryRestDestination::is_default")]
        rest: LibraryRestDestination,
        #[serde(default, skip_serializing_if = "is_false")]
        random_remainder: bool,
        #[serde(default, skip_serializing_if = "is_false")]
        public_reveal: bool,
        #[serde(default, skip_serializing_if = "is_false")]
        selected_reveal: bool,
    },
    /// Look at the top `look` cards, put `take_hand` into hand, `take_top` on
    /// top of the library, and the rest into `rest`.
    TopToHandAndTop {
        look: u16,
        take_hand: u16,
        take_top: u16,
        #[serde(default, skip_serializing_if = "LibraryRestDestination::is_default")]
        rest: LibraryRestDestination,
    },
    TopLandTapped,
    /// Look privately at the top card. Put it onto the battlefield tapped if
    /// it is a land, put it on the bottom, or leave it on top.
    TopLandTappedOrBottom,
    TopLandTappedOtherwiseHand,
    RevealTopCreatureToHandOtherwiseMayGraveyard,
    TopLand,
    /// Look at the top `look_count` cards, optionally put a card matching
    /// `predicate` into the graveyard.
    TopOptionalGraveyard {
        look_count: u16,
        predicate: ObjectPredicate,
        #[serde(default, skip_serializing_if = "is_false")]
        selected_reveal: bool,
    },
    SearchLand {
        search: LandSearch,
    },
    SearchLibrary {
        filter: LibraryCardFilter,
        max_count: u16,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        max_count_expr: Option<AmountExpr>,
        destination: LibrarySearchDestination,
        #[serde(default, skip_serializing_if = "is_false")]
        reveal: bool,
        #[serde(default, skip_serializing_if = "is_false")]
        ordered: bool,
        #[serde(default, skip_serializing_if = "is_false")]
        exile_free_cast_this_turn: bool,
    },
    /// Search a library (own or targeted player's) with optional minimum count
    /// and/or target-object name matching (CR 701.19). For an unrestricted
    /// self-search to the top, shuffle the unchosen cards below the selection.
    SearchTargetedLibrary {
        filter: LibraryCardFilter,
        min_count: u16,
        max_count: u16,
        destination: LibrarySearchDestination,
        #[serde(default, skip_serializing_if = "is_false")]
        reveal: bool,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        library_player_slot: Option<u8>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        name_target_slot: Option<u8>,
        #[serde(default, skip_serializing_if = "is_false")]
        actor_is_library_player: bool,
    },
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct LandSearch {
    pub selector: LandSelector,
    pub placement: LandPlacement,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum LandSelector {
    Basic,
    HasBasicLandType,
    Forest,
    Plains,
    Island,
    Swamp,
    Mountain,
    AnyLand,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum LandPlacement {
    Battlefield,
    BattlefieldTapped,
    HandRevealed,
    /// The ordered first result enters tapped, the second goes to hand.
    /// Both chosen results are revealed. Either count may fail to find.
    FirstTappedSecondToHand,
}

impl LandPlacement {
    pub const fn reveals_selection(self) -> bool {
        matches!(self, Self::HandRevealed | Self::FirstTappedSecondToHand)
    }

    /// Map a chosen search result ordinal to `(destination_zone, enters_tapped, reveal)`.
    pub const fn destination_for_ordinal(self, ordinal: usize) -> (Zone, bool, bool) {
        match (self, ordinal) {
            (Self::Battlefield, _) => (Zone::Battlefield, false, false),
            (Self::BattlefieldTapped, _) => (Zone::Battlefield, true, false),
            (Self::HandRevealed, _) => (Zone::Hand, false, true),
            (Self::FirstTappedSecondToHand, 0) => (Zone::Battlefield, true, true),
            (Self::FirstTappedSecondToHand, _) => (Zone::Hand, false, true),
        }
    }
}

impl LandSearch {
    pub fn is_closed(self) -> bool {
        matches!(
            (self.selector, self.placement),
            (
                LandSelector::Basic,
                LandPlacement::BattlefieldTapped | LandPlacement::FirstTappedSecondToHand
            ) | (
                LandSelector::Forest | LandSelector::Plains,
                LandPlacement::Battlefield
            )
        )
    }

    pub fn requires_v6(self) -> bool {
        !self.is_closed()
    }

    pub fn validate(self) -> Result<(), Error> {
        if self.placement == LandPlacement::FirstTappedSecondToHand
            && self.selector != LandSelector::Basic
        {
            return Err(invalid_artifact(
                "split tapped-and-hand land search requires a basic selector",
            ));
        }
        Ok(())
    }

    pub fn maximum(self) -> usize {
        if self.placement == LandPlacement::FirstTappedSecondToHand {
            2
        } else {
            1
        }
    }
}

impl LibrarySelection {
    pub fn is_loyalty_x_artifact_search(&self) -> bool {
        matches!(self, Self::SearchLibrary {
            filter,
            max_count: 1,
            destination: LibrarySearchDestination::Battlefield,
            reveal: false,
            max_count_expr: None,
            ordered: false,
            exile_free_cast_this_turn: false,
        } if *filter == (LibraryCardFilter {
            types_all: vec![CardType::Artifact],
            mana_value_at_most_announced_x: true,
            ..LibraryCardFilter::default()
        }))
    }

    pub fn is_opponent_battlefield_search(&self) -> bool {
        matches!(self, Self::SearchTargetedLibrary {
            filter, min_count: 0, max_count: 1, destination: LibrarySearchDestination::Battlefield,
            reveal: false, library_player_slot: Some(0), name_target_slot: None,
            actor_is_library_player: false,
        } if [CardType::Artifact, CardType::Creature].into_iter().any(|kind| {
            *filter == LibraryCardFilter { types_all: vec![kind], ..Default::default() }
        }))
    }

    pub fn is_closed(&self) -> bool {
        match self {
            // Counts are the exact initial source cohort. A short library
            // reduces the domain, never the authored operand.
            Self::OrderTop { count } => *count == 3,
            Self::OrderTopByPaidX => false,
            Self::TopToHand { look } => matches!(*look, 2 | 3),
            Self::TopToHandAndRest { .. }
            | Self::TopFilteredToHandAndRest { .. }
            | Self::TopAllMatchingToHandAndRest { .. }
            | Self::TopOptionalSlotsToHandAndRest { .. }
            | Self::TopToHandAndTop { .. }
            | Self::TopLandTapped
            | Self::TopLandTappedOrBottom
            | Self::TopLandTappedOtherwiseHand
            | Self::TopLand
            | Self::RevealTopCreatureToHandOtherwiseMayGraveyard
            | Self::TopOptionalGraveyard { .. }
            | Self::SearchLibrary { .. }
            | Self::SearchTargetedLibrary { .. } => false,
            Self::SearchLand { search } => search.is_closed(),
        }
    }

    pub fn requires_v6(&self) -> bool {
        match self {
            Self::OrderTop { count } => *count != 3,
            Self::OrderTopByPaidX => true,
            Self::TopToHand { look } => *look != 2,
            Self::TopToHandAndRest { .. }
            | Self::TopFilteredToHandAndRest { .. }
            | Self::TopAllMatchingToHandAndRest { .. }
            | Self::TopOptionalSlotsToHandAndRest { .. }
            | Self::TopToHandAndTop { .. }
            | Self::TopLandTapped
            | Self::TopLandTappedOrBottom
            | Self::TopLandTappedOtherwiseHand
            | Self::TopLand
            | Self::RevealTopCreatureToHandOtherwiseMayGraveyard
            | Self::TopOptionalGraveyard { .. }
            | Self::SearchLibrary { .. }
            | Self::SearchTargetedLibrary { .. } => true,
            Self::SearchLand { search } => search.requires_v6(),
        }
    }

    pub fn selection_bounds(&self, eligible: usize) -> (usize, usize, bool) {
        match self {
            Self::OrderTop { .. } | Self::OrderTopByPaidX | Self::TopToHand { look: 3 } => {
                (eligible, eligible, true)
            }
            Self::TopToHand { .. } => {
                let exact = eligible.min(1);
                (exact, exact, false)
            }
            Self::TopToHandAndRest { take, .. } => {
                let exact = eligible.min(usize::from(*take));
                (exact, exact, false)
            }
            Self::TopFilteredToHandAndRest {
                minimum, maximum, ..
            } => (
                eligible.min(usize::from(*minimum)),
                eligible.min(usize::from(*maximum)),
                false,
            ),
            Self::TopAllMatchingToHandAndRest { .. } => (eligible, eligible, false),
            Self::TopOptionalSlotsToHandAndRest {
                slot_predicates, ..
            } => (0, eligible.min(slot_predicates.len()), false),
            Self::TopToHandAndTop {
                take_hand,
                take_top,
                ..
            } => {
                let total = usize::from(*take_hand).saturating_add(usize::from(*take_top));
                let exact = eligible.min(total);
                (exact, exact, *take_top > 0 && exact > 1)
            }
            Self::TopLandTapped
            | Self::TopLandTappedOrBottom
            | Self::TopLandTappedOtherwiseHand
            | Self::TopLand
            | Self::TopOptionalGraveyard { .. }
            | Self::RevealTopCreatureToHandOtherwiseMayGraveyard => (0, eligible.min(1), false),
            Self::SearchLand { search } => {
                (0, eligible.min(search.maximum()), search.maximum() > 1)
            }
            Self::SearchLibrary {
                filter,
                destination,
                max_count,
                ordered,
                ..
            } => {
                let maximum = eligible.min(usize::from(*max_count));
                let minimum = if destination.is_split() && filter.is_empty() {
                    maximum
                } else {
                    0
                };
                (minimum, maximum, *ordered)
            }
            Self::SearchTargetedLibrary {
                min_count,
                max_count,
                ..
            } => {
                let maximum = eligible.min(usize::from(*max_count));
                (usize::from(*min_count).min(maximum), maximum, false)
            }
        }
    }

    pub fn validate(&self) -> Result<(), Error> {
        match self {
            Self::TopLandTapped
            | Self::TopLandTappedOrBottom
            | Self::TopLandTappedOtherwiseHand
            | Self::TopLand
            | Self::RevealTopCreatureToHandOtherwiseMayGraveyard => Ok(()),
            Self::OrderTopByPaidX => Ok(()),
            Self::OrderTop { count } => {
                validate_positive_u16(*count, "library reorder count must be positive")
                    .map_err(invalid_artifact)
            }
            Self::TopToHand { look } => {
                validate_positive_u16(*look, "library look count must be positive")
                    .map_err(invalid_artifact)
            }
            Self::TopToHandAndRest { look, take, .. } => {
                validate_positive_u16(*look, "library look count must be positive")
                    .map_err(invalid_artifact)?;
                validate_positive_u16(*take, "library take count must be positive")
                    .map_err(invalid_artifact)?;
                if take > look {
                    return Err(invalid_artifact(
                        "library selection take count exceeds look count",
                    ));
                }
                Ok(())
            }
            Self::TopFilteredToHandAndRest {
                look_count,
                minimum,
                maximum,
                predicate,
                ..
            } => {
                validate_positive_u16(*look_count, "library look_count must be positive")
                    .map_err(invalid_artifact)?;
                validate_positive_u16(*maximum, "library selection maximum must be positive")
                    .map_err(invalid_artifact)?;
                if minimum > maximum {
                    return Err(invalid_artifact(
                        "library selection minimum exceeds maximum",
                    ));
                }
                if maximum > look_count {
                    return Err(invalid_artifact(
                        "library selection maximum exceeds look_count",
                    ));
                }
                validate_predicate_in_zone(predicate, None).map_err(invalid_artifact)
            }
            Self::TopAllMatchingToHandAndRest {
                look_count,
                predicate,
                ..
            }
            | Self::TopOptionalGraveyard {
                look_count,
                predicate,
                ..
            } => {
                validate_positive_u16(*look_count, "library look_count must be positive")
                    .map_err(invalid_artifact)?;
                validate_predicate_in_zone(predicate, None).map_err(invalid_artifact)
            }
            Self::TopOptionalSlotsToHandAndRest {
                look_count,
                slot_predicates,
                ..
            } => {
                validate_positive_u16(*look_count, "library look_count must be positive")
                    .map_err(invalid_artifact)?;
                if slot_predicates.is_empty() {
                    return Err(invalid_artifact(
                        "library slot_predicates must not be empty",
                    ));
                }
                if slot_predicates.len() > usize::from(*look_count) {
                    return Err(invalid_artifact(
                        "library slot_predicates count exceeds look_count",
                    ));
                }
                for predicate in slot_predicates {
                    validate_predicate_in_zone(predicate, None).map_err(invalid_artifact)?;
                }
                Ok(())
            }
            Self::TopToHandAndTop {
                look,
                take_hand,
                take_top,
                ..
            } => {
                validate_positive_u16(*look, "library look count must be positive")
                    .map_err(invalid_artifact)?;
                validate_positive_u16(*take_hand, "library take_hand count must be positive")
                    .map_err(invalid_artifact)?;
                validate_positive_u16(*take_top, "library take_top count must be positive")
                    .map_err(invalid_artifact)?;
                if take_hand
                    .checked_add(*take_top)
                    .is_none_or(|sum| sum > *look)
                {
                    return Err(invalid_artifact(
                        "library take_hand + take_top exceeds look count",
                    ));
                }
                Ok(())
            }
            Self::SearchLand { search } => search.validate(),
            Self::SearchLibrary {
                filter,
                max_count,
                max_count_expr,
                destination,
                ordered,
                exile_free_cast_this_turn,
                reveal,
            } => {
                if let Some(rule) = &filter.search_rule {
                    if matches!(rule, LibrarySearchRule::DistinctDragonsExcept { name }
                        if name.is_empty() || name.trim() != name)
                        || rule.selection() != *self
                    {
                        return Err(invalid_artifact(
                            "search rule conflicts with selection fields",
                        ));
                    }
                    return Ok(());
                }
                validate_positive_u16(*max_count, "library search max_count must be positive")
                    .map_err(invalid_artifact)?;
                if let Some(expr) = max_count_expr {
                    expr.validate()?;
                }
                if destination.is_split() {
                    if !*ordered
                        || max_count_expr.is_some()
                        || !destination.valid_split(filter, *max_count, *reveal)
                    {
                        return Err(invalid_artifact("invalid ordered split search"));
                    }
                } else if *ordered && *destination != LibrarySearchDestination::LibraryTop {
                    return Err(invalid_artifact(
                        "ordered library search requires library_top destination",
                    ));
                }
                if *exile_free_cast_this_turn && *destination != LibrarySearchDestination::Exile {
                    return Err(invalid_artifact(
                        "exile_free_cast_this_turn requires exile destination",
                    ));
                }
                filter.validate()
            }
            Self::SearchTargetedLibrary {
                filter,
                min_count,
                max_count,
                destination,
                reveal,
                library_player_slot,
                name_target_slot,
                actor_is_library_player,
            } => {
                validate_positive_u16(
                    *max_count,
                    "targeted library search max_count must be positive",
                )
                .map_err(invalid_artifact)?;
                if destination.is_split() {
                    return Err(invalid_artifact(
                        "targeted library search cannot split destinations",
                    ));
                }
                if *destination == LibrarySearchDestination::LibraryTop
                    && (!filter.is_empty()
                        || *min_count != 1
                        || *max_count != 1
                        || *library_player_slot != Some(0)
                        || name_target_slot.is_some()
                        || !actor_is_library_player
                        || *reveal)
                {
                    return Err(invalid_artifact(
                        "targeted top search requires one private unrestricted choice by the library owner",
                    ));
                }
                if min_count > max_count {
                    return Err(invalid_artifact(
                        "targeted library search min_count exceeds max_count",
                    ));
                }
                if library_player_slot.is_none() && name_target_slot.is_none() {
                    return Err(invalid_artifact(
                        "targeted library search requires library_player_slot or name_target_slot",
                    ));
                }
                if *actor_is_library_player && library_player_slot.is_none() {
                    return Err(invalid_artifact(
                        "targeted library search actor_is_library_player requires library_player_slot",
                    ));
                }
                if *destination == LibrarySearchDestination::Hand
                    && name_target_slot.is_some()
                    && !reveal
                {
                    return Err(invalid_artifact(
                        "target-name library search to hand requires reveal: true (CR 701.19b)",
                    ));
                }
                filter.validate()
            }
        }
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum HandAttackerFilter {
    Subtype { subtype: String },
    AttackingCreatureCount,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum HandSelection {
    PutAttacking {
        filter: HandAttackerFilter,
    },
    RecruitDiscard {
        token: super::CardId,
    },
    Discard {
        count: u16,
    },
    DiscardAll,
    PutLand,
    PutLandTapped,
    PutLandWithSubtypeLife {
        subtype: String,
        amount: u32,
    },
    PutLandCountBoundedPermanentTapped,
    PutCreatures {
        up_to_two: bool,
    },
    PutUpToTwoLandsTapped,
    PutCreatureAndLand,
    PutFilteredCards {
        predicate: ObjectPredicate,
        maximum: Option<u16>,
        tapped: bool,
    },
    PutCardBack {
        count: u16,
        shuffle: bool,
    },
    BottomThenDraw {
        all: bool,
        event_player: bool,
        draw_offset: u8,
    },
    ShuffleSelectedThenDraw,
    PutCreatureOrSpacecraftWithLandCounters,
    PutCardToLibraryTop {
        count: u16,
    },
    PutCard {
        filter: LibraryCardFilter,
        #[serde(default, skip_serializing_if = "is_false")]
        tapped: bool,
    },
}

impl HandSelection {
    pub fn is_collection(&self) -> bool {
        matches!(
            self,
            Self::PutCreatures { .. } | Self::PutUpToTwoLandsTapped | Self::PutCreatureAndLand
        )
    }

    /// Each pair records whether the card is a creature and whether it is a land.
    /// A dual-type card occupies one slot and can fill either role.
    pub fn accepts_collection(&self, types: &[(bool, bool)]) -> bool {
        match self {
            Self::PutCreatures { up_to_two } => {
                (!*up_to_two || types.len() <= 2) && types.iter().all(|(creature, _)| *creature)
            }
            Self::PutUpToTwoLandsTapped => types.len() <= 2 && types.iter().all(|(_, land)| *land),
            Self::PutCreatureAndLand => match types {
                [] => true,
                [(creature, land)] => *creature || *land,
                [(c1, l1), (c2, l2)] => (*c1 && *l2) || (*c2 && *l1),
                _ => false,
            },
            _ => false,
        }
    }

    pub fn is_closed(&self) -> bool {
        match self {
            Self::RecruitDiscard { token } => !token.is_empty(),
            Self::Discard { count } => matches!(count, 1 | 2),
            Self::PutCreatures { .. } | Self::PutUpToTwoLandsTapped | Self::PutCreatureAndLand => {
                true
            }
            Self::PutLand
            | Self::PutLandTapped
            | Self::PutCreatureOrSpacecraftWithLandCounters
            | Self::PutLandCountBoundedPermanentTapped
            | Self::PutCard { .. } => true,
            Self::PutFilteredCards { .. } | Self::PutLandWithSubtypeLife { .. } => {
                self.validate().is_ok()
            }
            Self::PutCardBack { .. } | Self::BottomThenDraw { .. } => self.validate().is_ok(),
            Self::ShuffleSelectedThenDraw => true,
            Self::PutAttacking { .. } => self.validate().is_ok(),
            Self::PutCardToLibraryTop { count } => *count > 0,
            Self::DiscardAll => false,
        }
    }

    pub fn requires_v6(&self) -> bool {
        matches!(
            self,
            Self::RecruitDiscard { .. }
                | Self::PutLandTapped
                | Self::PutLandWithSubtypeLife { .. }
                | Self::PutLandCountBoundedPermanentTapped
                | Self::PutCreatures { .. }
                | Self::PutUpToTwoLandsTapped
                | Self::PutCreatureAndLand
                | Self::PutFilteredCards { .. }
                | Self::PutCreatureOrSpacecraftWithLandCounters
                | Self::DiscardAll
                | Self::PutCardBack { .. }
                | Self::BottomThenDraw { .. }
                | Self::ShuffleSelectedThenDraw
                | Self::PutCardToLibraryTop { .. }
                | Self::PutCard { .. }
                | Self::PutAttacking { .. }
        )
    }

    pub fn selection_bounds(&self, eligible: usize) -> (usize, usize, bool) {
        match self {
            Self::RecruitDiscard { .. } => (eligible.min(1), eligible.min(1), false),
            Self::Discard { count } => {
                let exact = eligible.min(usize::from(*count));
                (exact, exact, false)
            }
            Self::DiscardAll => (eligible, eligible, false),
            Self::PutCreatures { up_to_two: false } => (0, eligible, false),
            Self::PutFilteredCards { maximum, .. } => (
                0,
                maximum.map_or(eligible, |count| eligible.min(usize::from(count))),
                false,
            ),
            Self::PutCreatures { up_to_two: true }
            | Self::PutUpToTwoLandsTapped
            | Self::PutCreatureAndLand => (0, eligible.min(2), false),
            Self::PutLand
            | Self::PutLandTapped
            | Self::PutCreatureOrSpacecraftWithLandCounters
            | Self::PutLandCountBoundedPermanentTapped
            | Self::PutLandWithSubtypeLife { .. }
            | Self::PutCard { .. }
            | Self::PutAttacking { .. } => (0, eligible.min(1), false),
            Self::ShuffleSelectedThenDraw => (0, eligible, false),
            Self::BottomThenDraw { all, .. } => {
                (if *all { eligible } else { 0 }, eligible, eligible > 1)
            }
            Self::PutCardBack { count, .. } | Self::PutCardToLibraryTop { count } => {
                let exact = eligible.min(usize::from(*count));
                (exact, exact, exact > 1)
            }
        }
    }

    pub fn validate(&self) -> Result<(), Error> {
        match self {
            Self::RecruitDiscard { token } => {
                if token.is_empty() {
                    Err(invalid_artifact("recruit lacks a token"))
                } else {
                    Ok(())
                }
            }
            Self::Discard { count } => {
                validate_positive_u16(*count, "hand discard count must be positive")
                    .map_err(invalid_artifact)
            }
            Self::ShuffleSelectedThenDraw
            | Self::PutAttacking {
                filter: HandAttackerFilter::AttackingCreatureCount,
            } => Ok(()),
            Self::PutAttacking {
                filter: HandAttackerFilter::Subtype { subtype },
            } if np_program_queries::subtypes::CREATURE_SUBTYPES
                .binary_search(&subtype.as_str())
                .is_ok() =>
            {
                Ok(())
            }
            Self::PutAttacking { .. } => Err(invalid_artifact(
                "attacking hand entry needs a known creature type",
            )),
            Self::BottomThenDraw {
                all,
                event_player,
                draw_offset,
            } => {
                if matches!(
                    (*all, *event_player, *draw_offset),
                    (true, _, 0) | (false, false, 1)
                ) {
                    Ok(())
                } else {
                    Err(invalid_artifact(
                        "invalid ordered hand redraw selection or draw offset",
                    ))
                }
            }
            Self::PutCardBack { count, shuffle } => {
                if *count == 1 || (*count == 2 && !*shuffle) {
                    Ok(())
                } else {
                    Err(invalid_artifact(
                        "private putback requires one card or two ordered bottom cards",
                    ))
                }
            }
            Self::PutCardToLibraryTop { count } => {
                validate_positive_u16(*count, "hand-to-library-top count must be positive")
                    .map_err(invalid_artifact)
            }
            Self::PutCard { filter, .. } => filter.validate(),
            Self::PutFilteredCards {
                predicate,
                maximum,
                tapped,
            } => {
                let lands = ObjectPredicate {
                    zones: vec![Zone::Hand],
                    types_all: vec![CardType::Land],
                    ..Default::default()
                };
                let permanents = ObjectPredicate {
                    zones: vec![Zone::Hand],
                    types_any: vec![
                        CardType::Artifact,
                        CardType::Battle,
                        CardType::Creature,
                        CardType::Enchantment,
                        CardType::Land,
                        CardType::Planeswalker,
                    ],
                    ..Default::default()
                };
                let non_sagas = ObjectPredicate {
                    subtypes_none: vec!["saga".into()],
                    ..permanents.clone()
                };
                if (*tapped && *maximum == Some(3) && *predicate == lands)
                    || (!*tapped && maximum.is_none() && *predicate == permanents)
                    || (!*tapped && *maximum == Some(2) && *predicate == non_sagas)
                {
                    Ok(())
                } else {
                    Err(invalid_artifact(
                        "private collection has an unsupported permanent cohort",
                    ))
                }
            }
            Self::PutLandWithSubtypeLife { subtype, amount } => {
                if subtype.is_empty()
                    || !subtype.bytes().all(|byte| byte.is_ascii_lowercase())
                    || *amount == 0
                {
                    return Err(invalid_artifact(
                        "hand land arrival requires a normalized subtype and positive life gain",
                    ));
                }
                Ok(())
            }
            Self::PutLandCountBoundedPermanentTapped => Ok(()),
            Self::PutCreatures { .. } | Self::PutUpToTwoLandsTapped | Self::PutCreatureAndLand => {
                Ok(())
            }
            Self::DiscardAll
            | Self::PutLand
            | Self::PutLandTapped
            | Self::PutCreatureOrSpacecraftWithLandCounters => Ok(()),
        }
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ApnapZone {
    Hand,
    Battlefield,
    Graveyard,
    Exile,
}

impl ApnapZone {
    pub const fn as_zone(self) -> Zone {
        match self {
            Self::Hand => Zone::Hand,
            Self::Battlefield => Zone::Battlefield,
            Self::Graveyard => Zone::Graveyard,
            Self::Exile => Zone::Exile,
        }
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum KeepPermanentTypes {
    FourNonlandTypes,
    FourTypesKeepLands,
    AllPermanentTypes,
    ArtifactCreatureEnchantmentLand,
    OneCreatureOrPlaneswalker,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum KeepPermanentRole {
    Artifact,
    Creature,
    Enchantment,
    Land,
    Planeswalker,
    Battle,
    CreatureOrPlaneswalker,
}

impl KeepPermanentRole {
    pub fn slot(self) -> &'static str {
        match self {
            Self::Artifact => "keep_artifact",
            Self::Creature => "keep_creature",
            Self::Enchantment => "keep_enchantment",
            Self::Land => "keep_land",
            Self::Planeswalker => "keep_planeswalker",
            Self::Battle => "keep_battle",
            Self::CreatureOrPlaneswalker => "keep_creature_or_planeswalker",
        }
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum KeepChoiceActor {
    AffectedPlayer,
    Controller,
    ControllerIfBlackAndRedSpent,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ApnapAction {
    FirstLandSacrificeTopSource,
    SacrificeUnlessPay {
        generic: u16,
    },
    LibraryTop,
    KeepCreaturesByPower {
        limit: i32,
    },
    SacrificeGreatestPower {
        lost_life_only: bool,
    },
    SacrificeGreatestPowerGainLife,
    SacrificeGreatestManaValue,
    SacrificeForLife {
        target_gains: bool,
        opponent_only: bool,
    },
    SacrificeOrLoseFour,
    DiscardOrLoseLife {
        loss: u16,
    },
    ExileGreatestManaValue,
    DiscardDrawCount,
    DiscardGreatestLifeLoss,
    KeepThreeSacrificeRest,
    KeepUpToThenSacrifice,
    SacrificeLandLeaders,
    SacrificeForSourceCounters,
    KeepByType {
        mode: KeepPermanentTypes,
        chooser: KeepChoiceActor,
    },
    CounterAttackChoice {
        goad: bool,
    },
    Discard,
    DiscardCompareTypes {
        loss: u32,
    },
    Sacrifice,
    Exile,
    ReturnToHand,
    ReturnSharedEntryType,
    PlaceCounters {
        kind: crate::CounterKind,
        amount: u32,
    },
}

/// Closed alternative-quality hand discard specification (`alternative_discard_count`).
/// The affected player may discard one card matching any predicate in
/// `qualifying_queries` OR `min(fallback_count, eligible.len())` cards from hand.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct AlternativeDiscardSpec {
    pub fallback_count: u16,
    pub qualifying_queries: Vec<ObjectPredicate>,
}

impl AlternativeDiscardSpec {
    pub fn validate(&self) -> Result<(), Error> {
        validate_positive_u16(
            self.fallback_count,
            "alternative discard fallback_count must be positive",
        )
        .map_err(invalid_artifact)?;
        if self.qualifying_queries.is_empty() {
            return Err(invalid_artifact(
                "alternative discard requires at least one qualifying query",
            ));
        }
        for query in &self.qualifying_queries {
            validate_predicate_in_zone(query, Some(Zone::Hand)).map_err(invalid_artifact)?;
        }
        Ok(())
    }
}

/// Simultaneous or APNAP per-player card selection (`choose_cards_apnap`).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ApnapSelection {
    pub players: RecipientRef,
    pub zone: ApnapZone,
    pub predicate: ObjectPredicate,
    pub count: u16,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub count_expr: Option<AmountExpr>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub alternative_discard: Option<AlternativeDiscardSpec>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub minimum: Option<u16>,
    #[serde(default, skip_serializing_if = "is_false")]
    pub hidden: bool,
    pub action: ApnapAction,
}

impl ApnapSelection {
    pub fn controller_blight_one() -> Self {
        use super::object_predicate::ControllerRelation;
        use crate::CounterKind;
        Self {
            players: RecipientRef::Controller,
            zone: ApnapZone::Battlefield,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
            count: 1,
            count_expr: None,
            alternative_discard: None,
            minimum: Some(1),
            hidden: false,
            action: ApnapAction::PlaceCounters {
                kind: CounterKind::MinusOneMinusOne,
                amount: 1,
            },
        }
    }

    pub fn announced_x_damage_target_discard() -> Self {
        use super::quantity::BoundAmountRef;
        Self {
            players: RecipientRef::TargetController { slot: 0 },
            zone: ApnapZone::Hand,
            predicate: ObjectPredicate {
                zones: vec![Zone::Hand],
                ..Default::default()
            },
            count: 1,
            count_expr: Some(AmountExpr::Captured(BoundAmountRef::AnnouncedX)),
            alternative_discard: None,
            minimum: None,
            hidden: true,
            action: ApnapAction::Discard,
        }
    }

    pub fn is_announced_x_damage_target_discard(&self) -> bool {
        self.players == (RecipientRef::TargetController { slot: 0 })
            && *self == Self::announced_x_damage_target_discard()
    }

    pub fn soot_counter_quantity() -> AmountExpr {
        use super::quantity::{ObjectRead, QueryDomain, QueryQuantity, QueryReduction};

        AmountExpr::PublicQuery {
            quantity: QueryQuantity {
                domain: QueryDomain::SourceCounter {
                    counter: crate::CounterKind::Soot,
                },
                predicate: ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            },
            read: ObjectRead::Current,
        }
    }

    pub fn requires_v6(&self) -> bool {
        self.players != RecipientRef::Controller
            || self.players.requires_v6()
            || self.zone != ApnapZone::Hand
            || self.action != ApnapAction::Discard
            || !self.hidden
            || self.count_expr.is_some()
            || self.alternative_discard.is_some()
            || self.minimum.is_some()
    }

    pub fn validate(&self) -> Result<(), Error> {
        self.players.validate()?;
        if !is_player_recipient(&self.players)
            && !matches!(self.players, RecipientRef::DeclaredAttack)
        {
            return Err(invalid_artifact(
                "APNAP selection requires a player recipient",
            ));
        }
        validate_positive_u16(self.count, "APNAP selection count must be positive")
            .map_err(invalid_artifact)?;
        if let Some(expr) = &self.count_expr {
            if self.count != 1 {
                return Err(invalid_artifact(
                    "APNAP dynamic count_expr requires sentinel count 1",
                ));
            }
            expr.validate()?;
        }
        if let Some(alt) = &self.alternative_discard {
            alt.validate()?;
            if self.zone != ApnapZone::Hand || self.action != ApnapAction::Discard {
                return Err(invalid_artifact(
                    "APNAP alternative discard requires hand discard",
                ));
            }
            if !self.hidden {
                return Err(invalid_artifact(
                    "APNAP alternative discard requires hidden selection",
                ));
            }
            if self.count != 1 {
                return Err(invalid_artifact(
                    "APNAP alternative discard requires sentinel count 1",
                ));
            }
            if self.count_expr.is_some() {
                return Err(invalid_artifact(
                    "APNAP alternative discard cannot combine with count_expr",
                ));
            }
            if self.minimum.is_some() {
                return Err(invalid_artifact(
                    "APNAP alternative discard cannot combine with minimum",
                ));
            }
        }
        if let Some(min) = self.minimum {
            if min > self.count {
                return Err(invalid_artifact("APNAP selection minimum exceeds count"));
            }
            if self.hidden {
                return Err(invalid_artifact(
                    "APNAP selection minimum cannot be combined with hidden selection",
                ));
            }
        }
        validate_predicate_in_zone(&self.predicate, Some(self.zone.as_zone()))
            .map_err(invalid_artifact)?;
        if self.hidden && self.zone != ApnapZone::Hand {
            return Err(invalid_artifact(
                "hidden APNAP selection is restricted to hand zones",
            ));
        }
        if let ApnapAction::PlaceCounters { kind, amount } = self.action {
            use super::object_predicate::ControllerRelation;
            use np_program_queries::{CounterKeyword, CounterKind};
            let creature = ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            };
            let valid = match (&self.players, kind, amount, self.minimum) {
                (RecipientRef::Controller, CounterKind::PlusOnePlusOne, 1, Some(1))
                | (RecipientRef::Controller, CounterKind::PlusOnePlusOne, 2, Some(0 | 1))
                | (
                    RecipientRef::Controller,
                    CounterKind::Shield | CounterKind::MinusOneMinusOne,
                    1,
                    Some(1),
                )
                | (
                    RecipientRef::Controller,
                    CounterKind::Keyword(CounterKeyword::Vigilance | CounterKeyword::Menace),
                    1,
                    Some(1),
                )
                | (
                    RecipientRef::AnnouncedTarget { slot: 0 },
                    CounterKind::Keyword(CounterKeyword::Deathtouch),
                    1,
                    Some(1),
                ) => true,
                _ => false,
            };
            if !valid
                || self.zone != ApnapZone::Battlefield
                || self.count != 1
                || self.count_expr.is_some()
                || self.predicate != creature
            {
                return Err(invalid_artifact(
                    "Invalid controlled creature counter choice",
                ));
            }
        }
        match (self.zone, self.action) {
            (_, ApnapAction::DiscardOrLoseLife { .. } | ApnapAction::SacrificeOrLoseFour) => {
                let mut expected = ObjectPredicate {
                    zones: vec![self.zone.as_zone()],
                    ..ObjectPredicate::default()
                };
                let valid = match (self.action, &self.players, self.count) {
                    (
                        ApnapAction::DiscardOrLoseLife { loss: 5 },
                        RecipientRef::ContextPlayer,
                        1,
                    )
                    | (ApnapAction::DiscardOrLoseLife { loss: 3 }, RecipientRef::Opponents, 1)
                    | (ApnapAction::DiscardOrLoseLife { loss: 6 }, RecipientRef::Opponents, 2) => {
                        self.zone == ApnapZone::Hand && self.hidden
                    }
                    (ApnapAction::SacrificeOrLoseFour, RecipientRef::AllPlayers, 1) => {
                        expected.types_all.push(CardType::Creature);
                        expected.token = Some(false);
                        self.zone == ApnapZone::Battlefield && !self.hidden
                    }
                    _ => false,
                };
                if !valid
                    || self.predicate != expected
                    || self.minimum.is_some()
                    || self.count_expr.is_some()
                    || self.alternative_discard.is_some()
                {
                    return Err(invalid_artifact(
                        "declined life payment requires the exact affected-player domain",
                    ));
                }
                Ok(())
            }
            (
                _,
                ApnapAction::SacrificeForLife {
                    target_gains,
                    opponent_only,
                },
            ) => {
                let chooser = self.players == (RecipientRef::AnnouncedTarget { slot: 0 })
                    || (self.players == RecipientRef::Controller
                        && !target_gains
                        && !opponent_only);
                if !chooser
                    || self.zone != ApnapZone::Battlefield
                    || self.count != 1
                    || self.count_expr.is_some()
                    || self.minimum.is_some()
                    || self.alternative_discard.is_some()
                    || self.hidden
                    || (target_gains && opponent_only)
                    || self.predicate
                        != (ObjectPredicate {
                            types_all: vec![CardType::Creature],
                            zones: vec![Zone::Battlefield],
                            ..ObjectPredicate::default()
                        })
                {
                    return Err(invalid_artifact("invalid sacrificial life gain selection"));
                }
                Ok(())
            }
            (_, ApnapAction::DiscardDrawCount | ApnapAction::DiscardGreatestLifeLoss) => {
                if self.players != RecipientRef::Opponents
                    || self.zone != ApnapZone::Hand
                    || !self.hidden
                    || self.minimum.is_some()
                    || self.count_expr.is_some()
                    || self.count != 1
                    || self.alternative_discard.is_some()
                    || self.predicate
                        != (ObjectPredicate {
                            zones: vec![Zone::Hand],
                            ..Default::default()
                        })
                {
                    return Err(invalid_artifact("invalid committed opponent discard"));
                }
                Ok(())
            }
            (_, ApnapAction::CounterAttackChoice { .. }) => {
                if self.zone != ApnapZone::Battlefield
                    || self.players != RecipientRef::AllPlayers
                    || self.minimum != Some(0)
                    || self.count != 1
                    || self.count_expr.is_some()
                    || self.hidden
                    || self.alternative_discard.is_some()
                    || self.predicate
                        != (ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            types_all: vec![CardType::Creature],
                            ..Default::default()
                        })
                {
                    return Err(invalid_artifact("invalid optional counter choice"));
                }
                Ok(())
            }
            (_, ApnapAction::ReturnSharedEntryType) => {
                let expected = ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: super::ControllerRelation::ContextController,
                    ..Default::default()
                };
                if self.players != RecipientRef::Controller
                    || self.zone != ApnapZone::Battlefield
                    || self.predicate != expected
                    || self.count != 1
                    || self.minimum != Some(0)
                    || self.count_expr.is_some()
                    || self.alternative_discard.is_some()
                    || self.hidden
                {
                    return Err(invalid_artifact(
                        "shared entry return requires one optional controlled permanent",
                    ));
                }
                Ok(())
            }
            (_, ApnapAction::KeepByType { mode, chooser }) => {
                let players = if mode == KeepPermanentTypes::AllPermanentTypes {
                    RecipientRef::Opponents
                } else {
                    RecipientRef::AllPlayers
                };
                if self.players != players
                    || self.zone != ApnapZone::Battlefield
                    || self.hidden
                    || match mode {
                        KeepPermanentTypes::FourNonlandTypes => {
                            chooser == KeepChoiceActor::Controller
                        }
                        KeepPermanentTypes::FourTypesKeepLands => {
                            chooser != KeepChoiceActor::Controller
                        }
                        _ => chooser != KeepChoiceActor::AffectedPlayer,
                    }
                    || self.count != 1
                    || self.minimum.is_some()
                    || self.count_expr.is_some()
                    || self.alternative_discard.is_some()
                    || self.predicate
                        != (ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            ..Default::default()
                        })
                {
                    return Err(invalid_artifact(
                        "permanent type choices require their exact battlefield scope",
                    ));
                }
                Ok(())
            }
            (_, ApnapAction::SacrificeForSourceCounters) => {
                if self.players != RecipientRef::ContextPlayer
                    || self.zone != ApnapZone::Battlefield
                    || self.hidden
                    || self.count != 1
                    || self.minimum.is_some()
                    || self.alternative_discard.is_some()
                    || self.predicate
                        != (ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            ..Default::default()
                        })
                    || self.count_expr != Some(Self::soot_counter_quantity())
                {
                    return Err(invalid_artifact(
                        "source counter sacrifice requires the affected player and soot counters",
                    ));
                }
                Ok(())
            }
            (_, ApnapAction::KeepUpToThenSacrifice | ApnapAction::SacrificeLandLeaders) => {
                let (players, card_type, minimum) = match self.action {
                    ApnapAction::KeepUpToThenSacrifice => {
                        (RecipientRef::ContextPlayer, CardType::Creature, Some(0))
                    }
                    _ => (RecipientRef::AllPlayers, CardType::Land, None),
                };
                if self.players != players
                    || self.zone != ApnapZone::Battlefield
                    || self.hidden
                    || self.count != 2
                    || self.minimum != minimum
                    || self.count_expr.is_some()
                    || self.alternative_discard.is_some()
                    || self.predicate
                        != (ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            types_all: vec![card_type],
                            ..Default::default()
                        })
                {
                    return Err(invalid_artifact(
                        "invalid keep or land-leader sacrifice domain",
                    ));
                }
                Ok(())
            }
            (_, ApnapAction::KeepThreeSacrificeRest | ApnapAction::ExileGreatestManaValue) => {
                let mut expected = ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    ..Default::default()
                };
                let valid = if self.action == ApnapAction::ExileGreatestManaValue {
                    expected.types_any = vec![CardType::Creature, CardType::Planeswalker];
                    self.players == (RecipientRef::AnnouncedTarget { slot: 0 }) && self.count == 1
                } else {
                    if self.predicate.types_all == [CardType::Land] {
                        expected.types_all.push(CardType::Land);
                    }
                    self.players == RecipientRef::AllPlayers && self.count == 3
                };
                if !valid
                    || self.zone != ApnapZone::Battlefield
                    || self.hidden
                    || self.predicate != expected
                    || self.count_expr.is_some()
                    || self.alternative_discard.is_some()
                    || self.minimum.is_some()
                {
                    return Err(invalid_artifact("invalid keep or ranked exile selection"));
                }
                Ok(())
            }
            (_, ApnapAction::SacrificeUnlessPay { generic }) => {
                if self.zone != ApnapZone::Battlefield
                    || self.players != RecipientRef::Opponents
                    || !matches!(generic, 1..=3)
                    || self.count != 1
                    || self.minimum.is_some()
                    || self.count_expr.is_some()
                    || self.alternative_discard.is_some()
                    || self.hidden
                    || self.predicate
                        != (ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            ..Default::default()
                        })
                {
                    return Err(invalid_artifact(
                        "opponent payment requires exactly one unrestricted sacrifice",
                    ));
                }
                Ok(())
            }
            (_, ApnapAction::FirstLandSacrificeTopSource) => {
                let land = ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![super::CardType::Land],
                    ..Default::default()
                };
                if self.players != RecipientRef::AllPlayers
                    || self.zone != ApnapZone::Battlefield
                    || self.predicate != land
                    || self.count != 1
                    || self.minimum != Some(0)
                    || self.hidden
                    || self.count_expr.is_some()
                    || self.alternative_discard.is_some()
                {
                    return Err(invalid_artifact(
                        "first sacrifice requires one optional land for every player",
                    ));
                }
                Ok(())
            }
            (_, ApnapAction::KeepCreaturesByPower { limit }) => {
                let expected = ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    ..Default::default()
                };
                if limit != 4
                    || self.players != RecipientRef::AllPlayers
                    || self.zone != ApnapZone::Battlefield
                    || self.hidden
                    || self.count != 1
                    || self.minimum != Some(0)
                    || self.count_expr.is_some()
                    || self.alternative_discard.is_some()
                    || self.predicate != expected
                {
                    return Err(invalid_artifact(
                        "keep-power sacrifice requires every player's creatures",
                    ));
                }
                Ok(())
            }
            (
                _,
                ApnapAction::SacrificeGreatestPower { .. }
                | ApnapAction::SacrificeGreatestPowerGainLife
                | ApnapAction::SacrificeGreatestManaValue,
            ) => {
                let mut expected = ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    ..ObjectPredicate::default()
                };
                if self.action == ApnapAction::SacrificeGreatestManaValue {
                    expected.types_any = vec![CardType::Creature, CardType::Planeswalker];
                } else {
                    expected.types_all = vec![CardType::Creature];
                }
                let recipient = match (self.action, &self.players) {
                    (ApnapAction::SacrificeGreatestPower { .. }, RecipientRef::Opponents)
                    | (
                        ApnapAction::SacrificeGreatestManaValue,
                        RecipientRef::Opponents | RecipientRef::AnnouncedTarget { slot: 0 },
                    )
                    | (
                        ApnapAction::SacrificeGreatestPowerGainLife,
                        RecipientRef::AnnouncedTarget { slot: 0 },
                    ) => true,
                    _ => false,
                };
                if !recipient
                    || self.zone != ApnapZone::Battlefield
                    || self.predicate != expected
                    || self.count != 1
                    || self.minimum.is_some()
                    || self.count_expr.is_some()
                    || self.alternative_discard.is_some()
                    || self.hidden
                {
                    return Err(invalid_artifact(
                        "ranked sacrifice requires the exact opponent selection",
                    ));
                }
                Ok(())
            }
            (_, ApnapAction::DiscardCompareTypes { loss }) => {
                if self.zone != ApnapZone::Hand
                    || self.players != RecipientRef::AllPlayers
                    || self.count != 1
                    || !self.hidden
                    || self.minimum.is_some()
                    || self.count_expr.is_some()
                    || self.alternative_discard.is_some()
                    || loss != 3
                    || self.predicate
                        != (ObjectPredicate {
                            zones: vec![Zone::Hand],
                            ..ObjectPredicate::default()
                        })
                {
                    return Err(invalid_artifact(
                        "shared-type discard needs one private hand card per player",
                    ));
                }
                Ok(())
            }
            (ApnapZone::Hand, ApnapAction::LibraryTop)
                if self.hidden
                    && self.predicate
                        == (ObjectPredicate {
                            zones: vec![Zone::Hand],
                            ..ObjectPredicate::default()
                        })
                    && self.count_expr.is_none()
                    && self.alternative_discard.is_none()
                    && self.minimum.is_none()
                    && matches!(
                        (&self.players, self.count),
                        (RecipientRef::AllPlayers, 1)
                            | (RecipientRef::AnnouncedTarget { slot: 0 }, 1 | 3)
                    ) =>
            {
                Ok(())
            }
            (_, ApnapAction::LibraryTop) => Err(invalid_artifact(
                "library-top placement requires an unfiltered private hand and a fixed player binding",
            )),
            (_, ApnapAction::PlaceCounters { .. })
            | (ApnapZone::Hand, ApnapAction::Discard)
            | (ApnapZone::Battlefield, ApnapAction::Sacrifice) => Ok(()),
            (_, ApnapAction::Discard) => {
                Err(invalid_artifact("APNAP discard requires the hand zone"))
            }
            (_, ApnapAction::Sacrifice) => Err(invalid_artifact(
                "APNAP sacrifice requires the battlefield zone",
            )),
            (ApnapZone::Hand, ApnapAction::ReturnToHand) => Err(invalid_artifact(
                "APNAP return to hand cannot select from hand",
            )),
            (_, ApnapAction::Exile | ApnapAction::ReturnToHand) => Ok(()),
        }
    }
}

/// Closed battlefield permanent domain for `Operation::CommittedSacrifice` (CR 701.17).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum SacrificeDomain {
    Permanents,
    OtherPermanents,
    OtherCreatures,
    ArtifactCreatureLand,
    ArtifactEnchantmentToken,
    Lands,
    Mountains,
    Creatures,
    CreatureOrPlaneswalker,
}

/// Closed follow-up bound to the committed sacrifice result of
/// `Operation::CommittedSacrifice` (CR 701.17 / CR 608.2c).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum SacrificeFollowup {
    PowerLifeDraw {
        optional: bool,
    },
    TokenPerSacrifice {
        token: super::CardId,
    },
    Draw {
        per_sacrifice: u16,
    },
    GainLife {
        per_sacrifice: u16,
    },
    AddMana {
        color: ManaColor,
        per_sacrifice: u16,
    },
    DealDamage {
        target: u8,
        per_sacrifice: u16,
    },
    SearchLandsToBattlefieldTapped,
    SearchCreatureByManaValue,
    ReturnCreaturesFromGraveyard {
        exact_count: bool,
    },
    ReturnOtherPermanentFromGraveyard {
        to_hand: bool,
    },
    DrawThenPutHandCards {
        maximum: u16,
    },
}

impl SacrificeFollowup {
    pub const fn damage_target_slot(&self) -> Option<usize> {
        match self {
            Self::DealDamage { target, .. } => Some(*target as usize),
            _ => None,
        }
    }

    pub fn validate(&self) -> Result<(), Error> {
        match *self {
            Self::PowerLifeDraw { .. } => Ok(()),
            Self::TokenPerSacrifice { ref token } => {
                if token.trim().is_empty() {
                    return Err(invalid_artifact("sacrifice needs a token definition"));
                }
                Ok(())
            }
            Self::Draw { per_sacrifice }
            | Self::GainLife { per_sacrifice }
            | Self::AddMana { per_sacrifice, .. }
            | Self::DealDamage { per_sacrifice, .. } => validate_positive_u16(
                per_sacrifice,
                "committed sacrifice follow-up multiplier must be positive",
            )
            .map_err(invalid_artifact),
            Self::DrawThenPutHandCards { maximum } => {
                if maximum != 2 {
                    return Err(invalid_artifact(
                        "committed sacrifice hand entry requires maximum 2 (creature and/or land)",
                    ));
                }
                Ok(())
            }
            Self::SearchLandsToBattlefieldTapped
            | Self::SearchCreatureByManaValue
            | Self::ReturnCreaturesFromGraveyard { .. }
            | Self::ReturnOtherPermanentFromGraveyard { .. } => Ok(()),
        }
    }
}

/// Complete CR 701.17 sacrifice selection and count-bound follow-up specification
/// (`choose_cards_apnap` with `any_number_sacrifice_result`).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CommittedSacrificeSpec {
    pub players: RecipientRef,
    pub domain: SacrificeDomain,
    pub any_number: bool,
    pub followup: SacrificeFollowup,
}

impl CommittedSacrificeSpec {
    pub fn validate(&self) -> Result<(), Error> {
        self.players.validate()?;
        if let SacrificeFollowup::TokenPerSacrifice { .. } = &self.followup {
            if self.players != RecipientRef::Opponents
                || self.any_number
                || self.domain != SacrificeDomain::Creatures
            {
                return Err(invalid_artifact(
                    "tokens require one creature from each opponent",
                ));
            }
            return self.followup.validate();
        }
        if !matches!(
            self.players,
            RecipientRef::Controller | RecipientRef::AllPlayers
        ) {
            return Err(invalid_artifact(
                "committed sacrifice requires `$controller` or `all` players",
            ));
        }
        if self.any_number && self.players != RecipientRef::Controller {
            return Err(invalid_artifact(
                "any-number committed sacrifice requires `$controller`",
            ));
        }
        self.followup.validate()?;
        match &self.followup {
            SacrificeFollowup::PowerLifeDraw { .. } => {
                if self.players != RecipientRef::Controller
                    || self.any_number
                    || self.domain != SacrificeDomain::OtherCreatures
                {
                    return Err(invalid_artifact(
                        "power result requires exactly one other controlled creature",
                    ));
                }
            }
            SacrificeFollowup::TokenPerSacrifice { .. } => unreachable!(),
            SacrificeFollowup::Draw { .. } => {
                if !self.any_number
                    || !matches!(
                        self.domain,
                        SacrificeDomain::Permanents
                            | SacrificeDomain::OtherPermanents
                            | SacrificeDomain::ArtifactCreatureLand
                            | SacrificeDomain::ArtifactEnchantmentToken
                    )
                {
                    return Err(invalid_artifact(
                        "committed sacrifice draw follow-up has invalid domain or count mode",
                    ));
                }
            }
            SacrificeFollowup::GainLife { .. } => {
                if !self.any_number || self.domain != SacrificeDomain::Permanents {
                    return Err(invalid_artifact(
                        "committed sacrifice life follow-up requires any-number permanents",
                    ));
                }
            }
            SacrificeFollowup::AddMana { color, .. } => {
                if !self.any_number
                    || self.domain != SacrificeDomain::Lands
                    || *color != ManaColor::Colorless
                {
                    return Err(invalid_artifact(
                        "committed sacrifice mana follow-up requires any-number lands producing colorless mana",
                    ));
                }
            }
            SacrificeFollowup::DealDamage { .. } => {
                if !self.any_number
                    || !matches!(
                        self.domain,
                        SacrificeDomain::Creatures | SacrificeDomain::Mountains
                    )
                {
                    return Err(invalid_artifact(
                        "committed sacrifice damage follow-up requires any-number creatures or mountains",
                    ));
                }
            }
            SacrificeFollowup::SearchLandsToBattlefieldTapped => {
                if !self.any_number || self.domain != SacrificeDomain::Lands {
                    return Err(invalid_artifact(
                        "committed sacrifice land search requires any-number lands",
                    ));
                }
            }
            SacrificeFollowup::SearchCreatureByManaValue => {
                if !self.any_number || self.domain != SacrificeDomain::Creatures {
                    return Err(invalid_artifact(
                        "committed sacrifice creature search requires any-number creatures",
                    ));
                }
            }
            SacrificeFollowup::ReturnCreaturesFromGraveyard { .. } => {
                if !self.any_number || self.domain != SacrificeDomain::ArtifactEnchantmentToken {
                    return Err(invalid_artifact(
                        "committed sacrifice graveyard creature return requires any-number artifacts, enchantments, or tokens",
                    ));
                }
            }
            SacrificeFollowup::ReturnOtherPermanentFromGraveyard { .. } => {
                if self.any_number
                    || self.players != RecipientRef::AllPlayers
                    || !matches!(
                        self.domain,
                        SacrificeDomain::Creatures | SacrificeDomain::CreatureOrPlaneswalker
                    )
                {
                    return Err(invalid_artifact(
                        "each-player sacrifice permanent return requires fixed all-players creature or creature/planeswalker domain",
                    ));
                }
            }
            SacrificeFollowup::DrawThenPutHandCards { .. } => {
                if self.any_number
                    || self.players != RecipientRef::Controller
                    || self.domain != SacrificeDomain::Creatures
                {
                    return Err(invalid_artifact(
                        "sacrifice-draw-put-hand follow-up requires fixed controller creature sacrifice",
                    ));
                }
            }
        }
        Ok(())
    }
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct TopToHandPlan {
    pub to_hand: Vec<ObjectRef>,
    pub rest: Vec<ObjectRef>,
    pub rest_destination: LibraryRestDestination,
}

fn validate_subset_selection(
    available: &[ObjectRef],
    selected: &[ObjectRef],
    expected: usize,
    detail: &'static str,
) -> Result<(), Error> {
    if selected.len() != expected {
        return Err(Error::new(ErrorCode::InvalidSelection, detail));
    }
    for (index, object) in selected.iter().enumerate() {
        if !available.contains(object) || selected[..index].contains(object) {
            return Err(Error::new(ErrorCode::InvalidSelection, detail));
        }
    }
    Ok(())
}

/// Partition an inspected top-of-library slice into cards kept for hand and the
/// remaining cards destined for `rest_destination` (preserving library order).
pub fn plan_top_to_hand_and_rest(
    subjects: &[ObjectRef],
    selected: &[ObjectRef],
    take: u16,
    rest_destination: LibraryRestDestination,
) -> Result<TopToHandPlan, Error> {
    let expected = subjects.len().min(usize::from(take));
    validate_subset_selection(
        subjects,
        selected,
        expected,
        "selected library cards do not match take count or inspected domain",
    )?;
    let rest = subjects
        .iter()
        .copied()
        .filter(|object| !selected.contains(object))
        .collect();
    Ok(TopToHandPlan {
        to_hand: selected.to_vec(),
        rest,
        rest_destination,
    })
}

/// Validate a `DiscardAll` selection against the controller's live hand.
pub fn plan_discard_all(
    hand: &[ObjectRef],
    selected: &[ObjectRef],
) -> Result<Vec<ObjectRef>, Error> {
    validate_subset_selection(
        hand,
        selected,
        hand.len(),
        "discard-all selection must contain every card in hand once",
    )?;
    Ok(selected.to_vec())
}

/// Validate a `PutCardToLibraryTop` selection while preserving chosen order.
pub fn plan_put_to_library_top(
    hand: &[ObjectRef],
    selected: &[ObjectRef],
    count: u16,
) -> Result<Vec<ObjectRef>, Error> {
    validate_positive_u16(count, "hand-to-library-top count must be positive")
        .map_err(invalid_artifact)?;
    let expected = hand.len().min(usize::from(count));
    validate_subset_selection(
        hand,
        selected,
        expected,
        "hand-to-library-top selection does not match required count or hand",
    )?;
    Ok(selected.to_vec())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn library_and_hand_selections_round_trip_and_validate() {
        let top_rest = LibrarySelection::TopToHandAndRest {
            look: 4,
            take: 2,
            rest: LibraryRestDestination::Graveyard,
        };
        assert!(!top_rest.is_closed());
        assert!(top_rest.requires_v6());
        assert!(top_rest.validate().is_ok());
        assert_eq!(
            serde_json::from_value::<LibrarySelection>(serde_json::to_value(&top_rest).unwrap())
                .unwrap(),
            top_rest
        );

        let default_rest: LibrarySelection = serde_json::from_value(serde_json::json!({
            "kind": "top_to_hand_and_rest",
            "look": 3,
            "take": 1
        }))
        .unwrap();
        assert_eq!(
            default_rest,
            LibrarySelection::TopToHandAndRest {
                look: 3,
                take: 1,
                rest: LibraryRestDestination::Bottom,
            }
        );

        assert!(
            LibrarySelection::TopToHandAndRest {
                look: 2,
                take: 3,
                rest: LibraryRestDestination::Bottom,
            }
            .validate()
            .is_err()
        );

        for selector in [
            LandSelector::Island,
            LandSelector::Swamp,
            LandSelector::Mountain,
            LandSelector::AnyLand,
        ] {
            let search = LandSearch {
                selector,
                placement: LandPlacement::HandRevealed,
            };
            assert!(!search.is_closed());
            assert!(search.requires_v6());
            assert!(search.validate().is_ok());
        }
        assert!(
            LandSearch {
                selector: LandSelector::AnyLand,
                placement: LandPlacement::FirstTappedSecondToHand,
            }
            .validate()
            .is_err()
        );

        let discard_all = HandSelection::DiscardAll;
        assert!(!discard_all.is_closed());
        assert!(discard_all.requires_v6());
        assert!(discard_all.validate().is_ok());
        assert!(
            HandSelection::PutCardToLibraryTop { count: 0 }
                .validate()
                .is_err()
        );
        assert!(!HandSelection::PutCardToLibraryTop { count: 0 }.is_closed());
        for count in [1u16, 2, 3] {
            let put_top = HandSelection::PutCardToLibraryTop { count };
            assert!(put_top.is_closed());
            assert!(put_top.requires_v6());
            assert!(put_top.validate().is_ok());
            let json = serde_json::to_value(&put_top).unwrap();
            assert_eq!(
                json,
                serde_json::json!({
                    "kind": "put_card_to_library_top",
                    "count": count
                })
            );
            assert_eq!(
                serde_json::from_value::<HandSelection>(json).unwrap(),
                put_top
            );
        }
    }

    #[test]
    fn shared_type_discard_requires_all_players_and_private_choices() {
        let mut selection = ApnapSelection {
            players: RecipientRef::AllPlayers,
            zone: ApnapZone::Hand,
            predicate: ObjectPredicate {
                zones: vec![Zone::Hand],
                ..Default::default()
            },
            count: 1,
            minimum: None,
            count_expr: None,
            alternative_discard: None,
            hidden: true,
            action: ApnapAction::DiscardCompareTypes { loss: 3 },
        };
        assert!(selection.validate().is_ok() && selection.requires_v6());
        selection.hidden = false;
        assert!(selection.validate().is_err());
        selection.hidden = true;
        selection.players = RecipientRef::Opponents;
        assert!(selection.validate().is_err());
    }

    #[test]
    fn apnap_selection_round_trip_and_validation() {
        let valid = ApnapSelection {
            players: RecipientRef::AllPlayers,
            zone: ApnapZone::Hand,
            predicate: ObjectPredicate {
                zones: vec![Zone::Hand],
                ..ObjectPredicate::default()
            },
            count: 2,
            count_expr: None,
            alternative_discard: None,
            minimum: None,
            hidden: true,
            action: ApnapAction::Discard,
        };
        assert!(valid.requires_v6());
        assert!(valid.validate().is_ok());
        let mut top = ApnapSelection {
            action: ApnapAction::LibraryTop,
            count: 1,
            ..valid.clone()
        };
        assert!(top.requires_v6());
        assert!(top.validate().is_ok());
        top.count = 3;
        assert!(top.validate().is_err());
        top.players = RecipientRef::AnnouncedTarget { slot: 0 };
        assert!(top.validate().is_ok());
        top.hidden = false;
        assert!(top.validate().is_err());
        let valid_json = serde_json::to_value(&valid).unwrap();
        assert!(valid_json.get("minimum").is_none());
        assert!(valid_json.get("alternative_discard").is_none());

        let alt = AlternativeDiscardSpec {
            fallback_count: 2,
            qualifying_queries: vec![ObjectPredicate {
                zones: vec![Zone::Hand],
                types_any: vec![CardType::Artifact],
                token: Some(false),
                ..ObjectPredicate::default()
            }],
        };
        let alt_sel = ApnapSelection {
            players: RecipientRef::Controller,
            zone: ApnapZone::Hand,
            predicate: ObjectPredicate {
                zones: vec![Zone::Hand],
                ..ObjectPredicate::default()
            },
            count: 1,
            count_expr: None,
            alternative_discard: Some(alt.clone()),
            minimum: None,
            hidden: true,
            action: ApnapAction::Discard,
        };
        assert!(alt_sel.requires_v6());
        assert!(alt_sel.validate().is_ok());
        let alt_json = serde_json::to_value(&alt_sel).unwrap();
        assert_eq!(
            serde_json::from_value::<ApnapSelection>(alt_json).unwrap(),
            alt_sel
        );
        let mut bad_alt = alt_sel.clone();
        bad_alt.count = 2;
        assert!(bad_alt.validate().is_err());
        let mut bad_alt_hidden = alt_sel.clone();
        bad_alt_hidden.hidden = false;
        assert!(bad_alt_hidden.validate().is_err());
        let mut bad_alt_empty = alt;
        bad_alt_empty.qualifying_queries.clear();
        assert!(bad_alt_empty.validate().is_err());
        assert_eq!(
            serde_json::from_value::<ApnapSelection>(valid_json).unwrap(),
            valid
        );

        let optional_return = ApnapSelection {
            players: RecipientRef::Controller,
            zone: ApnapZone::Battlefield,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..ObjectPredicate::default()
            },
            count: 2,
            count_expr: None,
            alternative_discard: None,
            minimum: Some(0),
            hidden: false,
            action: ApnapAction::ReturnToHand,
        };
        assert!(optional_return.requires_v6());
        assert!(optional_return.validate().is_ok());
        let optional_json = serde_json::to_value(&optional_return).unwrap();
        assert_eq!(optional_json.get("minimum"), Some(&serde_json::json!(0)));
        assert_eq!(
            serde_json::from_value::<ApnapSelection>(optional_json).unwrap(),
            optional_return
        );

        let mut bad_min = optional_return.clone();
        bad_min.minimum = Some(3);
        assert!(bad_min.validate().is_err());

        let mut bad_min_hidden = valid.clone();
        bad_min_hidden.minimum = Some(0);
        assert!(bad_min_hidden.validate().is_err());

        // DeclaredAttack is a valid recipient (e.g., annihilator).
        let mut declared_attack = valid.clone();
        declared_attack.players = RecipientRef::DeclaredAttack;
        assert!(declared_attack.validate().is_ok());

        // Hidden selection on battlefield.
        let mut bad_hidden = valid.clone();
        bad_hidden.zone = ApnapZone::Battlefield;
        bad_hidden.predicate.zones = vec![Zone::Battlefield];
        bad_hidden.action = ApnapAction::Sacrifice;
        assert!(bad_hidden.validate().is_err());

        // Discard from battlefield.
        let mut bad_action = bad_hidden;
        bad_action.hidden = false;
        bad_action.action = ApnapAction::Discard;
        assert!(bad_action.validate().is_err());

        // Return to hand from hand.
        let mut bad_return = valid.clone();
        bad_return.action = ApnapAction::ReturnToHand;
        assert!(bad_return.validate().is_err());

        // Zone mismatch in predicate.
        let mut bad_zone = valid.clone();
        bad_zone.predicate.zones = vec![Zone::Graveyard];
        assert!(bad_zone.validate().is_err());

        // TargetController and TargetOwner are valid player recipients.
        let mut tc = valid;
        tc.players = RecipientRef::TargetController { slot: 0 };
        assert!(tc.validate().is_ok());
        tc.players = RecipientRef::TargetOwner { slot: 0 };
        assert!(tc.validate().is_ok());

        // Non-basic selector rejected for FirstTappedSecondToHand.
        assert!(
            LandSearch {
                selector: LandSelector::Forest,
                placement: LandPlacement::FirstTappedSecondToHand,
            }
            .validate()
            .is_err()
        );
    }

    #[test]
    fn selection_execution_helpers_and_hand_revealed_mapping() {
        use np_game_types::identity::ObjectId;
        let obj = |id: u64| ObjectRef {
            id: ObjectId(id),
            incarnation: 0,
        };
        let top = [obj(1), obj(2), obj(3), obj(4)];

        let plan = plan_top_to_hand_and_rest(
            &top,
            &[obj(4), obj(2)],
            2,
            LibraryRestDestination::Graveyard,
        )
        .unwrap();
        assert_eq!(plan.to_hand, vec![obj(4), obj(2)]);
        assert_eq!(plan.rest, vec![obj(1), obj(3)]);
        assert_eq!(plan.rest_destination, LibraryRestDestination::Graveyard);

        // Short library clamps expected take count.
        let short =
            plan_top_to_hand_and_rest(&[obj(1)], &[obj(1)], 3, LibraryRestDestination::Bottom)
                .unwrap();
        assert_eq!(short.to_hand, vec![obj(1)]);
        assert!(short.rest.is_empty());

        // Duplicate or foreign selection rejected.
        assert!(
            plan_top_to_hand_and_rest(&top, &[obj(2), obj(2)], 2, LibraryRestDestination::Bottom,)
                .is_err()
        );
        assert!(
            plan_top_to_hand_and_rest(&top, &[obj(99), obj(2)], 2, LibraryRestDestination::Bottom,)
                .is_err()
        );

        // DiscardAll plans empty and exact hands and rejects partial selections.
        assert_eq!(plan_discard_all(&[], &[]).unwrap(), Vec::<ObjectRef>::new());
        assert_eq!(
            plan_discard_all(&[obj(1), obj(2)], &[obj(2), obj(1)]).unwrap(),
            vec![obj(2), obj(1)]
        );
        assert!(plan_discard_all(&[obj(1), obj(2)], &[obj(1)]).is_err());

        // PutCardToLibraryTop preserves chosen order and clamps to hand size.
        assert_eq!(
            plan_put_to_library_top(&[obj(1), obj(2), obj(3)], &[obj(3), obj(1)], 2).unwrap(),
            vec![obj(3), obj(1)]
        );
        assert!(plan_put_to_library_top(&[obj(1)], &[obj(1)], 0).is_err());
        assert!(plan_put_to_library_top(&[obj(1), obj(2)], &[obj(1)], 2).is_err());

        // HandRevealed and split land placement mapping.
        assert!(LandPlacement::HandRevealed.reveals_selection());
        assert_eq!(
            LandPlacement::HandRevealed.destination_for_ordinal(0),
            (Zone::Hand, false, true)
        );
        assert_eq!(
            LandPlacement::FirstTappedSecondToHand.destination_for_ordinal(0),
            (Zone::Battlefield, true, true)
        );
        assert_eq!(
            LandPlacement::FirstTappedSecondToHand.destination_for_ordinal(1),
            (Zone::Hand, false, true)
        );
        assert!(!LandPlacement::BattlefieldTapped.reveals_selection());
        assert_eq!(
            LibrarySelection::TopToHandAndRest {
                look: 4,
                take: 2,
                rest: LibraryRestDestination::Bottom,
            }
            .selection_bounds(3),
            (2, 2, false)
        );
        assert_eq!(
            HandSelection::PutCardToLibraryTop { count: 2 }.selection_bounds(2),
            (2, 2, true)
        );
        assert_eq!(
            HandSelection::PutCardToLibraryTop { count: 2 }.selection_bounds(0),
            (0, 0, false)
        );
        assert_eq!(
            HandSelection::PutCardToLibraryTop { count: 2 }.selection_bounds(1),
            (1, 1, false)
        );
        assert_eq!(
            HandSelection::PutCardToLibraryTop { count: 2 }.selection_bounds(5),
            (2, 2, true)
        );
        assert_eq!(
            HandSelection::PutCardToLibraryTop { count: 1 }.selection_bounds(5),
            (1, 1, false)
        );
        // Short hand clamps per CR 101.3; wrong count, duplicates, and foreign cards fail closed.
        assert_eq!(
            plan_put_to_library_top(&[], &[], 2).unwrap(),
            Vec::<ObjectRef>::new()
        );
        assert_eq!(
            plan_put_to_library_top(&[obj(1)], &[obj(1)], 2).unwrap(),
            vec![obj(1)]
        );
        assert!(plan_put_to_library_top(&[obj(1)], &[], 2).is_err());
        assert!(plan_put_to_library_top(&[obj(1), obj(2), obj(3)], &[obj(1), obj(1)], 2).is_err());
        assert!(plan_put_to_library_top(&[obj(1), obj(2), obj(3)], &[obj(1), obj(99)], 2).is_err());
        assert!(
            plan_put_to_library_top(&[obj(1), obj(2), obj(3)], &[obj(1), obj(2), obj(3)], 2)
                .is_err()
        );
    }

    #[test]
    fn search_library_round_trip_and_validation() {
        let search = LibrarySelection::SearchLibrary {
            filter: LibraryCardFilter {
                types_all: vec![CardType::Artifact],
                types_any: vec![CardType::Creature, CardType::Enchantment],
                subtypes_all: vec!["equipment".to_string()],
                subtypes_any: vec!["vehicle".to_string()],
                supertypes_all: vec!["legendary".to_string()],
                colors_any: vec![ManaColor::White, ManaColor::Blue],
                colorless: Some(false),
                minimum_color_count: None,
                names: vec!["sol ring".to_string()],
                mana_value: Some(ManaValueFilter::AtMost(3)),
                mana_value_at_most_announced_x: true,
                mana_value_equal_discarded_source: true,
                any_of: vec![LibraryCardFilter {
                    types_all: vec![CardType::Land],
                    ..LibraryCardFilter::default()
                }],
                excluded_types: vec![CardType::Instant],
                excluded_supertypes: vec!["legendary".to_string()],
                search_rule: None,
                keywords_all: vec!["flying".to_string()],
                keywords_any: vec!["flash".to_string()],
            },
            max_count: 2,
            destination: LibrarySearchDestination::BattlefieldTapped,
            reveal: true,
            max_count_expr: None,
            ordered: false,
            exile_free_cast_this_turn: false,
        };
        assert!(!search.is_closed());
        assert!(search.requires_v6());
        assert!(search.validate().is_ok());
        assert_eq!(search.selection_bounds(1), (0, 1, false));
        assert_eq!(search.selection_bounds(5), (0, 2, false));
        assert_eq!(
            serde_json::from_value::<LibrarySelection>(serde_json::to_value(&search).unwrap())
                .unwrap(),
            search
        );

        let minimal: LibrarySelection = serde_json::from_value(serde_json::json!({
            "kind": "search_library",
            "filter": {},
            "max_count": 1,
            "destination": "hand"
        }))
        .unwrap();
        assert_eq!(
            minimal,
            LibrarySelection::SearchLibrary {
                filter: LibraryCardFilter::default(),
                max_count: 1,
                destination: LibrarySearchDestination::Hand,
                reveal: false,
                max_count_expr: None,
                ordered: false,
                exile_free_cast_this_turn: false,
            }
        );
        assert!(minimal.validate().is_ok());

        for (dest, zone, tapped, shuffle_before) in [
            (LibrarySearchDestination::Hand, Zone::Hand, false, false),
            (
                LibrarySearchDestination::Battlefield,
                Zone::Battlefield,
                false,
                false,
            ),
            (
                LibrarySearchDestination::BattlefieldTapped,
                Zone::Battlefield,
                true,
                false,
            ),
            (
                LibrarySearchDestination::Graveyard,
                Zone::Graveyard,
                false,
                false,
            ),
            (
                LibrarySearchDestination::LibraryTop,
                Zone::Library,
                false,
                true,
            ),
            (
                LibrarySearchDestination::LibraryThird,
                Zone::Library,
                false,
                true,
            ),
        ] {
            assert_eq!(dest.zone(), zone);
            assert_eq!(dest.enters_tapped(), tapped);
            assert_eq!(dest.shuffles_before_placement(), shuffle_before);
        }

        assert_eq!(
            serde_json::to_value(LibrarySearchDestination::LibraryTop).unwrap(),
            serde_json::json!("library_top")
        );
        assert_eq!(
            serde_json::to_value(LibrarySearchDestination::LibraryThird).unwrap(),
            serde_json::json!("library_third")
        );
        assert!(LibraryCardFilter::default().is_empty());
        let discarded_mv_only = LibraryCardFilter {
            mana_value_equal_discarded_source: true,
            ..LibraryCardFilter::default()
        };
        assert!(!discarded_mv_only.is_empty());
        assert!(discarded_mv_only.validate().is_ok());
        assert_eq!(
            serde_json::from_value::<LibraryCardFilter>(
                serde_json::to_value(&discarded_mv_only).unwrap()
            )
            .unwrap(),
            discarded_mv_only
        );
        let excluded_only = LibraryCardFilter {
            excluded_types: vec![CardType::Land],
            ..LibraryCardFilter::default()
        };
        assert!(!excluded_only.is_empty());
        assert!(excluded_only.validate().is_ok());
        let excluded_json = serde_json::to_value(&excluded_only).unwrap();
        assert!(excluded_json.get("excluded_types").is_some());
        assert!(excluded_json.get("excluded_supertypes").is_none());
        let excluded_super_only = LibraryCardFilter {
            excluded_supertypes: vec!["legendary".to_string()],
            ..LibraryCardFilter::default()
        };
        assert!(!excluded_super_only.is_empty());
        assert!(excluded_super_only.validate().is_ok());
        assert!(
            LibraryCardFilter {
                excluded_supertypes: vec!["  ".to_string()],
                ..LibraryCardFilter::default()
            }
            .validate()
            .is_err()
        );
        let keywords_only = LibraryCardFilter {
            keywords_any: vec!["flash".to_string()],
            ..LibraryCardFilter::default()
        };
        assert!(!keywords_only.is_empty());
        assert!(keywords_only.validate().is_ok());
        let keywords_json = serde_json::to_value(&keywords_only).unwrap();
        assert!(keywords_json.get("keywords_any").is_some());
        assert!(keywords_json.get("keywords_all").is_none());
        assert!(
            LibraryCardFilter {
                keywords_all: vec!["  ".to_string()],
                ..LibraryCardFilter::default()
            }
            .validate()
            .is_err()
        );
        assert!(
            LibraryCardFilter {
                keywords_any: vec!["".to_string()],
                ..LibraryCardFilter::default()
            }
            .validate()
            .is_err()
        );

        assert!(
            LibrarySelection::SearchLibrary {
                filter: LibraryCardFilter::default(),
                max_count: 0,
                destination: LibrarySearchDestination::Hand,
                reveal: false,
                max_count_expr: None,
                ordered: false,
                exile_free_cast_this_turn: false,
            }
            .validate()
            .is_err()
        );

        assert!(
            LibraryCardFilter {
                names: vec!["   ".to_string()],
                ..LibraryCardFilter::default()
            }
            .validate()
            .is_err()
        );

        let too_many_branches = LibraryCardFilter {
            any_of: (0..=MAX_ANY_OF_BRANCHES)
                .map(|_| LibraryCardFilter::default())
                .collect(),
            ..LibraryCardFilter::default()
        };
        assert!(too_many_branches.validate().is_err());

        let mut deep = LibraryCardFilter::default();
        for _ in 0..=MAX_LIBRARY_FILTER_DEPTH {
            deep = LibraryCardFilter {
                any_of: vec![deep],
                ..LibraryCardFilter::default()
            };
        }
        assert!(deep.validate().is_err());
    }

    #[test]
    fn top_filtered_to_hand_and_rest_round_trip_and_validation() {
        let full = LibrarySelection::TopFilteredToHandAndRest {
            look_count: 5,
            minimum: 0,
            maximum: 2,
            predicate: ObjectPredicate {
                zones: vec![Zone::Library],
                types_all: vec![CardType::Land],
                ..ObjectPredicate::default()
            },
            rest: LibraryRestDestination::Graveyard,
            random_remainder: true,
            selected_reveal: true,
            public_reveal: true,
        };
        assert!(!full.is_closed());
        assert!(full.requires_v6());
        assert!(full.validate().is_ok());
        assert_eq!(full.selection_bounds(1), (0, 1, false));
        assert_eq!(full.selection_bounds(4), (0, 2, false));
        assert_eq!(
            serde_json::from_value::<LibrarySelection>(serde_json::to_value(&full).unwrap())
                .unwrap(),
            full
        );

        let minimal: LibrarySelection = serde_json::from_value(serde_json::json!({
            "kind": "top_filtered_to_hand_and_rest",
            "look_count": 4,
            "minimum": 0,
            "maximum": 1,
            "predicate": { "zones": ["library"] }
        }))
        .unwrap();
        assert_eq!(
            minimal,
            LibrarySelection::TopFilteredToHandAndRest {
                look_count: 4,
                minimum: 0,
                maximum: 1,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Library],
                    ..ObjectPredicate::default()
                },
                rest: LibraryRestDestination::Bottom,
                random_remainder: false,
                selected_reveal: false,
                public_reveal: false,
            }
        );
        let minimal_json = serde_json::to_value(&minimal).unwrap();
        assert!(minimal_json.get("rest").is_none());
        assert!(minimal_json.get("random_remainder").is_none());
        assert!(minimal_json.get("selected_reveal").is_none());
        assert!(minimal_json.get("public_reveal").is_none());
        assert!(minimal.validate().is_ok());

        for (look_count, minimum, maximum) in [(0, 0, 1), (4, 0, 0), (4, 2, 1), (3, 0, 4)] {
            assert!(
                LibrarySelection::TopFilteredToHandAndRest {
                    look_count,
                    minimum,
                    maximum,
                    predicate: ObjectPredicate::default(),
                    rest: LibraryRestDestination::Bottom,
                    random_remainder: false,
                    selected_reveal: false,
                    public_reveal: false,
                }
                .validate()
                .is_err()
            );
        }
    }

    #[test]
    fn new_library_selection_variants_round_trip_and_validate() {
        let lib_pred = ObjectPredicate {
            zones: vec![Zone::Library],
            types_all: vec![CardType::Land],
            ..ObjectPredicate::default()
        };
        let creature_pred = ObjectPredicate {
            zones: vec![Zone::Library],
            types_all: vec![CardType::Creature],
            ..ObjectPredicate::default()
        };

        let all_matching = LibrarySelection::TopAllMatchingToHandAndRest {
            look_count: 4,
            predicate: lib_pred.clone(),
            rest: LibraryRestDestination::Graveyard,
            public_reveal: true,
        };
        assert!(!all_matching.is_closed());
        assert!(all_matching.requires_v6());
        assert!(all_matching.validate().is_ok());
        assert_eq!(all_matching.selection_bounds(3), (3, 3, false));
        assert_eq!(
            serde_json::from_value::<LibrarySelection>(
                serde_json::to_value(&all_matching).unwrap()
            )
            .unwrap(),
            all_matching
        );
        assert!(
            LibrarySelection::TopAllMatchingToHandAndRest {
                look_count: 0,
                predicate: lib_pred.clone(),
                rest: LibraryRestDestination::Bottom,
                public_reveal: false,
            }
            .validate()
            .is_err()
        );
        assert!(
            LibrarySelection::TopAllMatchingToHandAndRest {
                look_count: 4,
                predicate: ObjectPredicate::default(),
                rest: LibraryRestDestination::Bottom,
                public_reveal: false,
            }
            .validate()
            .is_err()
        );

        let optional_slots = LibrarySelection::TopOptionalSlotsToHandAndRest {
            look_count: 4,
            slot_predicates: vec![lib_pred.clone(), creature_pred.clone()],
            rest: LibraryRestDestination::Bottom,
            random_remainder: true,
            public_reveal: true,
            selected_reveal: false,
        };
        assert!(!optional_slots.is_closed());
        assert!(optional_slots.requires_v6());
        assert!(optional_slots.validate().is_ok());
        assert_eq!(optional_slots.selection_bounds(1), (0, 1, false));
        assert_eq!(optional_slots.selection_bounds(4), (0, 2, false));
        assert_eq!(
            serde_json::from_value::<LibrarySelection>(
                serde_json::to_value(&optional_slots).unwrap()
            )
            .unwrap(),
            optional_slots
        );
        assert!(
            LibrarySelection::TopOptionalSlotsToHandAndRest {
                look_count: 4,
                slot_predicates: vec![],
                rest: LibraryRestDestination::Bottom,
                random_remainder: false,
                public_reveal: false,
                selected_reveal: false,
            }
            .validate()
            .is_err()
        );
        assert!(
            LibrarySelection::TopOptionalSlotsToHandAndRest {
                look_count: 1,
                slot_predicates: vec![lib_pred.clone(), creature_pred],
                rest: LibraryRestDestination::Bottom,
                random_remainder: false,
                public_reveal: false,
                selected_reveal: false,
            }
            .validate()
            .is_err()
        );

        let to_hand_and_top = LibrarySelection::TopToHandAndTop {
            look: 3,
            take_hand: 1,
            take_top: 1,
            rest: LibraryRestDestination::Bottom,
        };
        assert!(!to_hand_and_top.is_closed());
        assert!(to_hand_and_top.requires_v6());
        assert!(to_hand_and_top.validate().is_ok());
        assert_eq!(to_hand_and_top.selection_bounds(3), (2, 2, true));
        assert_eq!(to_hand_and_top.selection_bounds(1), (1, 1, false));
        assert_eq!(
            serde_json::from_value::<LibrarySelection>(
                serde_json::to_value(&to_hand_and_top).unwrap()
            )
            .unwrap(),
            to_hand_and_top
        );
        for (look, take_hand, take_top) in [(0, 1, 1), (3, 0, 1), (3, 1, 0), (2, 1, 2)] {
            assert!(
                LibrarySelection::TopToHandAndTop {
                    look,
                    take_hand,
                    take_top,
                    rest: LibraryRestDestination::Bottom,
                }
                .validate()
                .is_err()
            );
        }

        let opt_graveyard = LibrarySelection::TopOptionalGraveyard {
            look_count: 2,
            predicate: lib_pred,
            selected_reveal: true,
        };
        assert!(!opt_graveyard.is_closed());
        assert!(opt_graveyard.requires_v6());
        assert!(opt_graveyard.validate().is_ok());
        assert_eq!(opt_graveyard.selection_bounds(0), (0, 0, false));
        assert_eq!(opt_graveyard.selection_bounds(2), (0, 1, false));
        assert_eq!(
            serde_json::from_value::<LibrarySelection>(
                serde_json::to_value(&opt_graveyard).unwrap()
            )
            .unwrap(),
            opt_graveyard
        );
        assert!(
            LibrarySelection::TopOptionalGraveyard {
                look_count: 0,
                predicate: ObjectPredicate::default(),
                selected_reveal: false,
            }
            .validate()
            .is_err()
        );
    }

    #[test]
    fn hand_collection_enforces_distinct_slots_and_version() {
        let c = (true, false);
        let l = (false, true);
        let both = (true, true);
        let slots = HandSelection::PutCreatureAndLand;
        for cards in [
            vec![],
            vec![c],
            vec![l],
            vec![c, l],
            vec![both, c],
            vec![l, both],
            vec![both, both],
        ] {
            assert!(slots.accepts_collection(&cards));
        }
        for cards in [
            vec![c, c],
            vec![l, l],
            vec![(false, false)],
            vec![c, l, both],
        ] {
            assert!(!slots.accepts_collection(&cards));
        }
        let any = HandSelection::PutCreatures { up_to_two: false };
        let two = HandSelection::PutCreatures { up_to_two: true };
        let lands = HandSelection::PutUpToTwoLandsTapped;
        assert!(any.accepts_collection(&[c, both, c]));
        assert!(!two.accepts_collection(&[c, both, c]));
        assert!(lands.accepts_collection(&[both, l]));
        assert!(!lands.accepts_collection(&[l, c]));
        assert_eq!(any.selection_bounds(5), (0, 5, false));
        for choice in [&slots, &two, &lands] {
            assert_eq!(choice.selection_bounds(5), (0, 2, false));
            assert_eq!(choice.selection_bounds(1), (0, 1, false));
            assert!(choice.is_closed() && choice.requires_v6());
            let wire = serde_json::to_value(choice).unwrap();
            assert_eq!(
                &serde_json::from_value::<HandSelection>(wire).unwrap(),
                choice
            );
        }
    }

    #[test]
    fn hand_put_card_round_trip_and_validation() {
        let tapped = HandSelection::PutCard {
            filter: LibraryCardFilter {
                types_all: vec![CardType::Creature],
                subtypes_any: vec!["goblin".to_string()],
                ..LibraryCardFilter::default()
            },
            tapped: true,
        };
        assert!(tapped.is_closed());
        assert!(tapped.requires_v6());
        assert!(tapped.validate().is_ok());
        assert_eq!(tapped.selection_bounds(0), (0, 0, false));
        assert_eq!(tapped.selection_bounds(1), (0, 1, false));
        assert_eq!(tapped.selection_bounds(3), (0, 1, false));
        let tapped_json = serde_json::to_value(&tapped).unwrap();
        assert_eq!(
            tapped_json.get("kind"),
            Some(&serde_json::json!("put_card"))
        );
        assert_eq!(tapped_json.get("tapped"), Some(&serde_json::json!(true)));
        assert_eq!(
            serde_json::from_value::<HandSelection>(tapped_json).unwrap(),
            tapped
        );

        let untapped: HandSelection = serde_json::from_value(serde_json::json!({
            "kind": "put_card",
            "filter": { "types_all": ["artifact"], "subtypes_all": ["equipment"] }
        }))
        .unwrap();
        assert_eq!(
            untapped,
            HandSelection::PutCard {
                filter: LibraryCardFilter {
                    types_all: vec![CardType::Artifact],
                    subtypes_all: vec!["equipment".to_string()],
                    ..LibraryCardFilter::default()
                },
                tapped: false,
            }
        );
        let untapped_json = serde_json::to_value(&untapped).unwrap();
        assert!(untapped_json.get("tapped").is_none());
        assert!(untapped.is_closed());
        assert!(untapped.requires_v6());
        assert!(untapped.validate().is_ok());

        assert!(
            HandSelection::PutCard {
                filter: LibraryCardFilter {
                    subtypes_any: vec!["  ".to_string()],
                    ..LibraryCardFilter::default()
                },
                tapped: false,
            }
            .validate()
            .is_err()
        );
    }

    #[test]
    fn committed_sacrifice_spec_round_trip_and_validation() {
        let bontu = CommittedSacrificeSpec {
            players: RecipientRef::Controller,
            domain: SacrificeDomain::OtherPermanents,
            any_number: true,
            followup: SacrificeFollowup::Draw { per_sacrifice: 1 },
        };
        assert!(bontu.validate().is_ok());
        assert_eq!(
            serde_json::from_value::<CommittedSacrificeSpec>(serde_json::to_value(&bontu).unwrap())
                .unwrap(),
            bontu
        );

        let deadly_brew = CommittedSacrificeSpec {
            players: RecipientRef::AllPlayers,
            domain: SacrificeDomain::CreatureOrPlaneswalker,
            any_number: false,
            followup: SacrificeFollowup::ReturnOtherPermanentFromGraveyard { to_hand: true },
        };
        assert!(deadly_brew.validate().is_ok());

        let landslide = CommittedSacrificeSpec {
            players: RecipientRef::Controller,
            domain: SacrificeDomain::Mountains,
            any_number: true,
            followup: SacrificeFollowup::DealDamage {
                target: 0,
                per_sacrifice: 1,
            },
        };
        assert!(landslide.validate().is_ok());
        assert_eq!(landslide.followup.damage_target_slot(), Some(0));

        // Reject any-number with all players.
        let mut bad_all = bontu.clone();
        bad_all.players = RecipientRef::AllPlayers;
        assert!(bad_all.validate().is_err());

        // Reject zero multiplier.
        let mut bad_zero = bontu;
        bad_zero.followup = SacrificeFollowup::Draw { per_sacrifice: 0 };
        assert!(bad_zero.validate().is_err());

        // Reject mana on non-land domain.
        assert!(
            CommittedSacrificeSpec {
                players: RecipientRef::Controller,
                domain: SacrificeDomain::Creatures,
                any_number: true,
                followup: SacrificeFollowup::AddMana {
                    color: ManaColor::Colorless,
                    per_sacrifice: 1,
                },
            }
            .validate()
            .is_err()
        );

        // Reject non-colorless mana.
        assert!(
            CommittedSacrificeSpec {
                players: RecipientRef::Controller,
                domain: SacrificeDomain::Lands,
                any_number: true,
                followup: SacrificeFollowup::AddMana {
                    color: ManaColor::Black,
                    per_sacrifice: 1,
                },
            }
            .validate()
            .is_err()
        );
    }
}
