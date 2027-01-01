//! Closed instructions applied to a permanent as it enters (or replaces a discard).

use super::quantity::{AmountExpr, BoundAmountRef, ObjectRead, QueryDomain, TurnMetric, ZoneScope};
use super::{CardDefinition, CardType, CounterKind, ManaColor, ManaCost, ObjectPredicate};
use crate::game::wire::{Error, ErrorCode};
use serde::{Deserialize, Serialize};

const MAX_ENTRY_AMOUNT: u32 = i32::MAX as u32;
const MAX_DYNAMIC_COEFFICIENT: u32 = 10;
const MAX_DYNAMIC_OFFSET: u32 = 10;

fn is_bounded_positive(amount: u32) -> bool {
    (1..=MAX_ENTRY_AMOUNT).contains(&amount)
}

fn default_one_u8() -> u8 {
    1
}

fn is_unique_slice<T: PartialEq>(items: &[T]) -> bool {
    !items
        .iter()
        .enumerate()
        .any(|(index, item)| items[..index].contains(item))
}

fn is_normalized_unique(items: &[String]) -> bool {
    items
        .iter()
        .all(|item| !item.is_empty() && item.trim() == item && item.to_lowercase() == *item)
        && is_unique_slice(items)
}

fn invalid_artifact(message: &'static str) -> Error {
    Error::new(ErrorCode::InvalidArtifact, message)
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum IntrinsicCounterType {
    Planeswalker,
    Battle,
    Saga,
}

impl IntrinsicCounterType {
    pub fn expected_counter(self) -> CounterKind {
        match self {
            Self::Planeswalker => CounterKind::Loyalty,
            Self::Battle => CounterKind::Defense,
            Self::Saga => CounterKind::Lore,
        }
    }

    pub fn matches_definition(self, definition: &CardDefinition) -> bool {
        match self {
            Self::Planeswalker => definition.card_types.contains(&CardType::Planeswalker),
            Self::Battle => definition.card_types.contains(&CardType::Battle),
            Self::Saga => definition
                .subtypes
                .iter()
                .any(|subtype| subtype.eq_ignore_ascii_case("saga")),
        }
    }

    /// CR 712.14a: Check intrinsic entry counter type against a specific DFC face.
    pub fn matches_face(self, face: &super::CardFaceDefinition) -> bool {
        match self {
            Self::Planeswalker => face.card_types.contains(&CardType::Planeswalker),
            Self::Battle => face.card_types.contains(&CardType::Battle),
            Self::Saga => face
                .subtypes
                .iter()
                .any(|subtype| subtype.eq_ignore_ascii_case("saga")),
        }
    }
}

/// Closed fixed metrics mirroring `quorune/entry_state_conditions.py::FixedEntryMetric`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum LandCountMetric {
    ControllerLands,
    ControllerBasicLands,
    ControllerPlains,
    ControllerIslands,
    ControllerSwamps,
    ControllerMountains,
    ControllerForests,
    ControllerLegendaryCreatures,
    ControllerLegendaryGreenCreatures,
    ControllerMountsOrVehicles,
    ControllerPlaneswalkers,
    ControllerEquipment,
    OpponentLands,
    MinimumPlayerLife,
    ControllerActiveTurnNumber,
    ControllerIsActive,
}

impl LandCountMetric {
    pub fn parse(name: &str) -> Option<Self> {
        match name {
            "controller_lands" => Some(Self::ControllerLands),
            "controller_basic_lands" => Some(Self::ControllerBasicLands),
            "controller_plains" => Some(Self::ControllerPlains),
            "controller_islands" => Some(Self::ControllerIslands),
            "controller_swamps" => Some(Self::ControllerSwamps),
            "controller_mountains" => Some(Self::ControllerMountains),
            "controller_forests" => Some(Self::ControllerForests),
            "controller_legendary_creatures" => Some(Self::ControllerLegendaryCreatures),
            "controller_legendary_green_creatures" => Some(Self::ControllerLegendaryGreenCreatures),
            "controller_mounts_or_vehicles" => Some(Self::ControllerMountsOrVehicles),
            "controller_planeswalkers" => Some(Self::ControllerPlaneswalkers),
            "controller_equipment" => Some(Self::ControllerEquipment),
            "opponent_lands" => Some(Self::OpponentLands),
            "minimum_player_life" => Some(Self::MinimumPlayerLife),
            "controller_active_turn_number" => Some(Self::ControllerActiveTurnNumber),
            "controller_is_active" => Some(Self::ControllerIsActive),
            _ => None,
        }
    }

    pub fn expected_subject_type(self) -> CardType {
        match self {
            Self::ControllerIsActive => CardType::Creature,
            _ => CardType::Land,
        }
    }

    fn is_optional_positive_one(self) -> bool {
        matches!(
            self,
            Self::ControllerIsActive | Self::ControllerPlaneswalkers | Self::ControllerEquipment
        )
    }
}

/// Effect scope filter for counter-placement quantity replacements.
#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum EntryCounterEffectScope {
    #[default]
    Any,
    EffectOnly,
}

/// Player relation filter for counter-placement quantity replacements.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum EntryCounterRelation {
    Any,
    SourceController,
    Opponent,
}

/// Recipient kind filter for counter-placement quantity replacements.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum EntryCounterTargetKind {
    Permanent,
    Player,
}

/// Closed match condition for `EntryRule::ModifiesEntryCounters` (Hardened Scales,
/// Doubling Season, Vorinclex, Ozolith-style counter placement replacements).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CounterReplacementCondition {
    #[serde(default)]
    pub effect_scope: EntryCounterEffectScope,
    pub placing_player_relation: EntryCounterRelation,
    pub target_controller_relation: EntryCounterRelation,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub target_kinds: Vec<EntryCounterTargetKind>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub counter_names: Vec<CounterKind>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub target_types_all: Vec<String>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub target_types_any: Vec<String>,
    #[serde(default)]
    pub exclude_source: bool,
    #[serde(default)]
    pub only_source: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub instruction_order_version: Option<u32>,
}

impl CounterReplacementCondition {
    pub fn validate(&self) -> Result<(), Error> {
        if self.target_kinds.is_empty() || !is_unique_slice(&self.target_kinds) {
            return Err(invalid_artifact(
                "counter replacement requires nonempty unique target kinds",
            ));
        }
        if !is_unique_slice(&self.counter_names) {
            return Err(invalid_artifact(
                "counter replacement counter kinds must be unique",
            ));
        }
        if !is_normalized_unique(&self.target_types_all)
            || !is_normalized_unique(&self.target_types_any)
        {
            return Err(invalid_artifact(
                "counter replacement target type predicates must be normalized and unique",
            ));
        }
        if self.exclude_source && self.only_source {
            return Err(invalid_artifact(
                "counter replacement cannot both exclude and include only its source",
            ));
        }
        if self.instruction_order_version.is_some_and(|version| {
            version != 1
                || self.effect_scope != EntryCounterEffectScope::Any
                || self.placing_player_relation != EntryCounterRelation::Any
                || self.target_controller_relation != EntryCounterRelation::SourceController
                || self.target_kinds.as_slice() != [EntryCounterTargetKind::Permanent]
                || !self.counter_names.is_empty()
                || !self.target_types_all.is_empty()
                || !self.target_types_any.is_empty()
        }) {
            return Err(invalid_artifact(
                "instruction-order counter replacement requires controlled-permanent v1 contract",
            ));
        }
        if (self.exclude_source || self.only_source)
            && (self.instruction_order_version.is_some()
                || self.effect_scope != EntryCounterEffectScope::Any
                || self.placing_player_relation != EntryCounterRelation::Any
                || self.target_controller_relation != EntryCounterRelation::SourceController
                || self.target_kinds.as_slice() != [EntryCounterTargetKind::Permanent]
                || self.counter_names.as_slice() != [CounterKind::PlusOnePlusOne]
                || self.target_types_all.as_slice() != ["creature"]
                || !self.target_types_any.is_empty())
        {
            return Err(invalid_artifact(
                "source-scoped counter replacement requires the fixed +1/+1 creature contract",
            ));
        }
        Ok(())
    }
}

/// Closed devour target quality mirroring `quorune/devour.py::DevourQuality`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum DevourQuality {
    Creature,
    Artifact,
    Food,
}

/// Closed devour counter multiplier mirroring `quorune/devour.py::DevourSpec.multiplier`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum DevourMultiplier {
    Fixed(u32),
    DevouredCount,
}

/// Closed measurements taken immediately before this permanent enters.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum EntryCounterMeasure {
    ControllerLife,
    ManaSpent,
    TwicePaidColors,
    PaidColors,
    GreatestControlledOrGraveyardPower,
    GreatestOpponentDrawCount,
    GreatestControlledPower,
    GreatestCreatureCount,
    RedAndGreenCreatures,
    ControlledPlusOneCounters,
    ControlledToughness,
}

impl EntryCounterMeasure {
    pub fn counter(self) -> CounterKind {
        match self {
            Self::ControllerLife => CounterKind::Charge,
            Self::PaidColors => CounterKind::Crystal,
            Self::GreatestCreatureCount => CounterKind::Suspect,
            _ => CounterKind::PlusOnePlusOne,
        }
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ThresholdEntrySource {
    ManaWasSpent,
    ManaColorsSpent,
    ManaOfColorSpent(ManaColor),
    ControllerAttacked,
    CreaturesDied,
    ControllerPermanentsLeft,
    CastFromHand,
    OpponentsLifeLost,
    ControllerSpellsCast,
    Escaped,
}

#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ThresholdEntryComparison {
    #[default]
    AtLeast,
    Below,
}

/// Controller relation filter for external permanent entry-tapped replacements.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ExternalEntryRelation {
    All,
    Controller,
    Opponents,
}

/// Qualified permanent type/supertype clause for `replacement.zone.external-entry-state.v2`.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ExternalEntrySubjectQuery {
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub types_all: Vec<String>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub excluded_supertypes: Vec<String>,
}

/// Counter amount source for external permanent entry-counter replacements.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ExternalEntryCounterAmount {
    FixedOne,
    FixedTwo,
    FixedOneLoyalty,
    SourcePower,
    SourceToughness,
    SourcePlusOneCounters,
    ControllerCreatureDeathsThisTurn,
    ControlledSubtypeAlreadyPresent,
    SourceChosenCreatureType,
    FixedOneCreature,
}

/// Scope filter for replacements that exile objects instead of putting them in a graveyard.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum GraveyardExileScope {
    CardOrToken,
    OpponentCard,
    Permanent,
    OpponentCreatureCard,
    InstantOrSorceryCard,
    OpponentControlledCreature,
    SourceDies,
    /// Applies to the object itself from any non-graveyard zone on its active face
    /// (e.g., Disturb back faces under CR 614.6 / CR 712.8 / CR 702.146a).
    SelfFromAnywhere,
    /// CR 614.6 / CR 400.7: creature dealt damage by this permanent this turn dies -> exile.
    DamagedBySelfThisTurn,
    /// CR 614.6 / CR 400.7: creature dealt damage by the enchanted creature this turn dies -> exile.
    DamagedByEnchantedCreatureThisTurn,
}

/// Draw replacement rule mirroring `events::DrawReplacementSpec` for schema-v6 artifacts
/// (Dredge, draw-multiplication, and empty-library win replacements).
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum DrawReplacementRule {
    /// CR 702.52a: Instead of drawing a card, mill `mill_count` cards and
    /// return the dredge source card from graveyard to hand.
    Dredge { mill_count: u32 },
    /// CR 614.6: Multiply each affected draw by `factor`. When
    /// `after_first_in_own_draw_step` is true (e.g. Teferi's Ageless Insight),
    /// the player's first draw in each of their own draw steps is not replaced.
    MultiplyDraws {
        factor: u32,
        #[serde(default)]
        after_first_in_own_draw_step: bool,
    },
    /// Instead of drawing from an empty library, the drawing player wins the
    /// game (e.g. Laboratory Maniac / Jace, Wielder of Mysteries).
    WinEmptyLibrary,
    ExileTopTwoForTurnPlay,
}

impl DrawReplacementRule {
    pub fn validate(self) -> Result<(), Error> {
        match self {
            Self::Dredge { mill_count } => {
                if !is_bounded_positive(mill_count) {
                    return Err(invalid_artifact(
                        "dredge mill count must be positive and bounded",
                    ));
                }
                Ok(())
            }
            Self::MultiplyDraws { factor, .. } => {
                if !is_bounded_positive(factor) {
                    return Err(invalid_artifact(
                        "draw multiplier factor must be positive and bounded",
                    ));
                }
                Ok(())
            }
            Self::WinEmptyLibrary | Self::ExileTopTwoForTurnPlay => Ok(()),
        }
    }

    pub const fn to_spec(self) -> crate::game::events::DrawReplacementSpec {
        match self {
            Self::Dredge { mill_count } => {
                crate::game::events::DrawReplacementSpec::Dredge { mill_count }
            }
            Self::MultiplyDraws {
                factor,
                after_first_in_own_draw_step,
            } => crate::game::events::DrawReplacementSpec::MultiplyDraws {
                factor,
                after_first_in_own_draw_step,
            },
            Self::WinEmptyLibrary => crate::game::events::DrawReplacementSpec::WinEmptyLibrary,
            Self::ExileTopTwoForTurnPlay => crate::game::events::DrawReplacementSpec::ExileTopTwoForTurnPlay,
        }
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum EntryRule {
    Tapped,
    PlusOneCounters {
        amount: u32,
    },
    Counters {
        counter: CounterKind,
        amount: u32,
    },
    IntrinsicCounter {
        counter: CounterKind,
        amount: u32,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        required_type: Option<IntrinsicCounterType>,
    },
    MeasuredCounters { measure: EntryCounterMeasure },
    DynamicCounters {
        counter: CounterKind,
        amount: AmountExpr,
        coefficient: u32,
        #[serde(default)]
        offset: u32,
    },
    ThresholdCounters {
        counter: CounterKind,
        amount: u32,
        source: ThresholdEntrySource,
        minimum: u32,
        #[serde(default)]
        comparison: ThresholdEntryComparison,
    },
    IfKickedCounters {
        spec: super::cost::KickerEntryCounterSpec,
    },
    Bloodthirst {
        amount: u32,
    },
    Sunburst {
        counter: CounterKind,
    },
    IfMultikickedCounters {
        counter: CounterKind,
    },
    KeywordCounterChoice {
        options: [super::instruction::CounterKeyword; 2],
    },
    OptionalCounters {
        counter: CounterKind,
        amount: u32,
    },
    Riot {
        amount: u32,
    },
    Tribute {
        amount: u32,
        link_id: String,
    },
    Devour {
        quality: DevourQuality,
        multiplier: DevourMultiplier,
    },
    Amplify {
        multiplier: u32,
    },
    OpponentDiscardToBattlefield {
        #[serde(default)]
        entry_counters: u32,
    },
    MadnessDiscard {
        mana: ManaCost,
    },
    TappedUnlessLifePaid {
        amount: u32,
    },
    TappedUnlessControlledBasicType {
        basic_land_types: [BasicLandType; 2],
    },
    TappedUnlessControlledBasicTypes {
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        basic_land_types: Vec<BasicLandType>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        minimum_opponents: Option<u32>,
    },
    TappedUnlessRevealFromHand {
        subtypes_any: Vec<String>,
        #[serde(default)]
        unless_controls_subtype: bool,
    },
    TappedUnlessControlledLandCount {
        metric: LandCountMetric,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        minimum: Option<u32>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        maximum: Option<u32>,
        #[serde(default)]
        tapped_when_met: bool,
    },
    EntersAsCopy {
        schema_version: u8,
        selection: ObjectPredicate,
        #[serde(default)]
        optional: bool,
        #[serde(default)]
        tapped: bool,
        #[serde(default)]
        remove_legendary: bool,
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        add_supertypes: Vec<String>,
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        add_subtypes: Vec<String>,
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        add_keywords: Vec<String>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        name_override: Option<String>,
        #[serde(default)]
        controlled_shield: bool,
        #[serde(default)]
        announced_x_counter: bool,
        #[serde(default)]
        type_directed_counters: bool,
    },
    InitialDay,
    ChooseColor,
    ChooseColorExcluding {
        excluded: ManaColor,
    },
    ChooseCreatureType {
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        options: Vec<String>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        counter_per_controlled: Option<CounterKind>,
    },
    ChoosePlayer {
        #[serde(default = "default_one_u8")]
        count: u8,
    },
    ChooseOpponent {
        #[serde(default)]
        changes_entry_controller: bool,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        counter_per_controlled_creature: Option<CounterKind>,
    },
    ChooseSiegeMode,
    ModifiesEntryCounters {
        condition: CounterReplacementCondition,
        multiplier: u32,
        #[serde(default)]
        additional: i32,
        #[serde(default)]
        halve_round_down: bool,
    },
    ExternalEntryTapped {
        source_relation: ExternalEntryRelation,
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        types_any: Vec<String>,
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        subject_queries: Vec<ExternalEntrySubjectQuery>,
    },
    OtherPermanentsEnterWithSourceTapState { source_tapped: bool },
    ControlledLandsEnterUntapped,
    EntersPrepared,
    ReadAhead {
        chapters: Vec<u8>,
    },
    ExternalEntryCounters {
        amount_source: ExternalEntryCounterAmount,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        required_subtype: Option<String>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        excluded_subtype: Option<String>,
        #[serde(default)]
        add_mutant: bool,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        nontoken_only: bool,
    },
    SelfGraveyardShuffle,
    GraveyardExileReplacement {
        scope: GraveyardExileScope,
    },
    SacrificeLandAsEntry { subtype: BasicLandType, untapped: bool },
    SelfDeathToLibrary { bottom: bool },
    NoncastCreatureEntryExile {
        nontoken_only: bool,
    },
    /// CR 101.2. A live battlefield restriction limits successful draws to one each turn.
    DrawLimit { opponents_only: bool },
    RevealFirstDraw,
    DrawReplacement {
        rule: DrawReplacementRule,
    },
}

#[derive(Clone, Copy, Debug, Eq, Ord, PartialEq, PartialOrd)]
pub enum EntryAxis {
    InitialDay,
    Tapped,
    Prepared,
    Counters,
    IntrinsicCounters,
    Color,
    CreatureType,
    PlayerChoice,
    SiegeMode,
    Copy,
    CounterModifier,
    ZoneDestination,
    ReadAhead,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum BasicLandType {
    Plains,
    Island,
    Swamp,
    Mountain,
    Forest,
}

impl BasicLandType {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Plains => "plains",
            Self::Island => "island",
            Self::Swamp => "swamp",
            Self::Mountain => "mountain",
            Self::Forest => "forest",
        }
    }

    pub fn parse(name: &str) -> Option<Self> {
        match name {
            "plains" => Some(Self::Plains),
            "island" => Some(Self::Island),
            "swamp" => Some(Self::Swamp),
            "mountain" => Some(Self::Mountain),
            "forest" => Some(Self::Forest),
            _ => None,
        }
    }
}

impl EntryRule {
    pub fn stacking_axis(&self) -> EntryAxis {
        match self {
            Self::Tapped
            | Self::TappedUnlessLifePaid { .. }
            | Self::TappedUnlessControlledBasicType { .. }
            | Self::TappedUnlessControlledBasicTypes { .. }
            | Self::TappedUnlessRevealFromHand { .. }
            | Self::TappedUnlessControlledLandCount { .. }
            | Self::ExternalEntryTapped { .. }
            | Self::OtherPermanentsEnterWithSourceTapState { .. }
            | Self::ControlledLandsEnterUntapped => EntryAxis::Tapped,
            Self::EntersPrepared => EntryAxis::Prepared,
            Self::PlusOneCounters { .. }
            | Self::Counters { .. }
            | Self::MeasuredCounters { .. }
            | Self::DynamicCounters { .. }
            | Self::ThresholdCounters { .. }
            | Self::IfKickedCounters { .. }
            | Self::Bloodthirst { .. }
            | Self::Sunburst { .. }
            | Self::IfMultikickedCounters { .. }
            | Self::KeywordCounterChoice { .. }
            | Self::OptionalCounters { .. }
            | Self::Riot { .. }
            | Self::Tribute { .. }
            | Self::Devour { .. }
            | Self::Amplify { .. } => EntryAxis::Counters,
            Self::IntrinsicCounter { .. } => EntryAxis::IntrinsicCounters,
            Self::ReadAhead { .. } => EntryAxis::ReadAhead,
            Self::SacrificeLandAsEntry { .. }
            | Self::OpponentDiscardToBattlefield { .. }
            | Self::MadnessDiscard { .. }
            | Self::SelfGraveyardShuffle
            | Self::SelfDeathToLibrary { .. }
            | Self::NoncastCreatureEntryExile { .. } => {
                EntryAxis::ZoneDestination
            }
            Self::EntersAsCopy { .. } => EntryAxis::Copy,
            Self::ChooseColor | Self::ChooseColorExcluding { .. } => EntryAxis::Color,
            Self::ChooseCreatureType { .. } => EntryAxis::CreatureType,
            Self::ChoosePlayer { .. } | Self::ChooseOpponent { .. } => EntryAxis::PlayerChoice,
            Self::ChooseSiegeMode => EntryAxis::SiegeMode,
            Self::InitialDay => EntryAxis::InitialDay,
            Self::ModifiesEntryCounters { .. }
            | Self::ExternalEntryCounters { .. }
            | Self::GraveyardExileReplacement { .. }
            | Self::DrawReplacement { .. } | Self::DrawLimit { .. } | Self::RevealFirstDraw => EntryAxis::CounterModifier,
        }
    }

    pub fn requires_entry_choice_carrier(&self) -> bool {
        !matches!(self, Self::Tapped | Self::PlusOneCounters { .. })
    }

    pub fn requires_v6(&self) -> bool {
        match self {
            Self::Counters { counter, .. } => {
                !matches!(counter, CounterKind::PlusOnePlusOne | CounterKind::Page)
            }
            Self::IntrinsicCounter { .. }
            | Self::MeasuredCounters { .. }
            | Self::DynamicCounters { .. }
            | Self::ThresholdCounters { .. }
            | Self::IfKickedCounters { .. }
            | Self::Bloodthirst { .. }
            | Self::Sunburst { .. }
            | Self::IfMultikickedCounters { .. }
            | Self::KeywordCounterChoice { .. }
            | Self::OptionalCounters { .. }
            | Self::Riot { .. }
            | Self::Tribute { .. }
            | Self::Devour { .. }
            | Self::Amplify { .. }
            | Self::SacrificeLandAsEntry { .. }
            | Self::OpponentDiscardToBattlefield { .. }
            | Self::MadnessDiscard { .. }
            | Self::TappedUnlessControlledBasicTypes { .. }
            | Self::TappedUnlessRevealFromHand { .. }
            | Self::TappedUnlessControlledLandCount { .. }
            | Self::EntersAsCopy { .. }
            | Self::ChooseColorExcluding { .. }
            | Self::InitialDay
            | Self::ChooseCreatureType { .. }
            | Self::ChoosePlayer { .. }
            | Self::ChooseOpponent { .. }
            | Self::ChooseSiegeMode
            | Self::ModifiesEntryCounters { .. }
            | Self::ExternalEntryTapped { .. }
            | Self::OtherPermanentsEnterWithSourceTapState { .. }
            | Self::ControlledLandsEnterUntapped
            | Self::EntersPrepared
            | Self::ReadAhead { .. }
            | Self::ExternalEntryCounters { .. }
            | Self::SelfGraveyardShuffle
            | Self::GraveyardExileReplacement { .. }
            | Self::SelfDeathToLibrary { .. }
            | Self::NoncastCreatureEntryExile { .. }
            | Self::DrawReplacement { .. } | Self::DrawLimit { .. } | Self::RevealFirstDraw => true,
            Self::Tapped
            | Self::PlusOneCounters { .. }
            | Self::TappedUnlessLifePaid { .. }
            | Self::TappedUnlessControlledBasicType { .. }
            | Self::ChooseColor => false,
        }
    }

    pub fn fixed_counter(&self) -> Option<(CounterKind, u32)> {
        match self {
            Self::PlusOneCounters { amount } => Some((CounterKind::PlusOnePlusOne, *amount)),
            Self::Counters { counter, amount }
            | Self::IntrinsicCounter {
                counter, amount, ..
            } => Some((*counter, *amount)),
            _ => None,
        }
    }

    /// True for entry rules that intentionally fail closed until their runtime
    /// lifecycle wiring lands. Both `ChooseSiegeMode` and `MadnessDiscard` are
    /// now wired in `events/zone.rs` and `events/entry_precommit.rs`.
    pub const fn is_fail_closed_unimplemented(&self) -> bool {
        false
    }

    /// True for entry rules replacing a discard zone transition.
    pub const fn is_discard_replacement(&self) -> bool {
        matches!(
            self,
            Self::OpponentDiscardToBattlefield { .. }
            | Self::MadnessDiscard { .. }
        )
    }

    /// True for entry rules affecting whether the permanent enters tapped.
    pub const fn is_tap_replacement(&self) -> bool {
        matches!(
            self,
            Self::Tapped
                | Self::TappedUnlessLifePaid { .. }
                | Self::TappedUnlessControlledBasicType { .. }
                | Self::TappedUnlessControlledBasicTypes { .. }
                | Self::TappedUnlessRevealFromHand { .. }
                | Self::TappedUnlessControlledLandCount { .. }
        )
    }

    /// True for entry rules requiring an as-it-enters designation choice.
    pub const fn is_designation_choice(&self) -> bool {
        matches!(
            self,
            Self::ChooseColor
                | Self::ChooseColorExcluding { .. }
                | Self::ChooseCreatureType { .. }
                | Self::ChoosePlayer { .. }
                | Self::ChooseOpponent { .. }
                | Self::ChooseSiegeMode
        )
    }

    /// Return the Madness alternate mana cost carried by `MadnessDiscard`, if any.
    pub const fn madness_mana_cost(&self) -> Option<ManaCost> {
        match self {
            Self::MadnessDiscard { mana } => Some(*mana),
            _ => None,
        }
    }

    /// Verify that a `MadnessDiscard` entry replacement mana cost matches the
    /// sibling `CastPermission::Madness` cost (allowing zero-cost `{0}` per CR 702.35).
    pub fn validate_madness_mana_match(
        entry_mana: ManaCost,
        cast_mana: ManaCost,
    ) -> Result<(), Error> {
        if entry_mana != cast_mana {
            return Err(invalid_artifact(
                "madness discard replacement mana cost disagrees with its cast permission",
            ));
        }
        Ok(())
    }

    /// Validate both structural invariants and card-definition compatibility
    /// before runtime entry execution.
    pub fn validate_for_definition(&self, definition: &CardDefinition) -> Result<(), Error> {
        match self {
            Self::EntersPrepared if definition.prepared_inset().is_none() => {
                return Err(invalid_artifact("prepared entry requires its exact printed inset"));
            }
            Self::KeywordCounterChoice { .. } if !definition.has_type(CardType::Creature) => {
                return Err(invalid_artifact("keyword counter choice requires a creature"));
            }
            Self::MeasuredCounters { .. } if definition.has_type(CardType::Instant)
                || definition.has_type(CardType::Sorcery) => {
                return Err(invalid_artifact("entry counter measurement requires a permanent"));
            }
            Self::IntrinsicCounter {
                required_type: Some(req),
                ..
            } if !req.matches_definition(definition) => {
                return Err(invalid_artifact(
                    "intrinsic entry counter disagrees with the card's printed types or subtypes",
                ));
            }
            Self::SacrificeLandAsEntry { .. }
            | Self::TappedUnlessLifePaid { .. }
            | Self::TappedUnlessControlledBasicType { .. }
            | Self::TappedUnlessControlledBasicTypes { .. }
            | Self::TappedUnlessRevealFromHand { .. }
                if !definition.has_type(CardType::Land) =>
            {
                return Err(invalid_artifact(
                    "land entry tap rule requires a land card definition",
                ));
            }
            Self::TappedUnlessControlledLandCount { metric, .. }
                if !definition.has_type(metric.expected_subject_type()) =>
            {
                return Err(invalid_artifact(
                    "fixed entry-state condition disagrees with the card's printed type",
                ));
            }
            Self::ChooseSiegeMode
                if !definition.has_type(CardType::Battle)
                    || !definition
                        .subtypes
                        .iter()
                        .any(|subtype| subtype.eq_ignore_ascii_case("siege")) =>
            {
                return Err(invalid_artifact(
                    "siege entry mode choice requires a Battle Siege card definition",
                ));
            }
            Self::ReadAhead { .. }
                if !definition
                    .subtypes
                    .iter()
                    .any(|subtype| subtype.eq_ignore_ascii_case("saga")) =>
            {
                return Err(invalid_artifact(
                    "read ahead entry rule requires a Saga card definition",
                ));
            }
            Self::OpponentDiscardToBattlefield { .. }
            | Self::ThresholdCounters { .. }
            | Self::EntersAsCopy { .. }
            | Self::ModifiesEntryCounters { .. }
            | Self::ExternalEntryTapped { .. }
            | Self::OtherPermanentsEnterWithSourceTapState { .. }
            | Self::ControlledLandsEnterUntapped
            | Self::EntersPrepared
            | Self::ReadAhead { .. }
            | Self::ExternalEntryCounters { .. }
            | Self::GraveyardExileReplacement { .. }
            | Self::SelfDeathToLibrary { .. }
            | Self::NoncastCreatureEntryExile { .. }
            | Self::Bloodthirst { .. }
            | Self::Sunburst { .. }
            | Self::IfMultikickedCounters { .. }
            | Self::KeywordCounterChoice { .. }
            | Self::OptionalCounters { .. }
            | Self::Riot { .. }
            | Self::Tribute { .. }
            | Self::Devour { .. }
            | Self::Amplify { .. }
                if definition.has_type(CardType::Instant)
                    || definition.has_type(CardType::Sorcery) =>
            {
                return Err(invalid_artifact(
                    "permanent entry rule cannot belong to an instant or sorcery",
                ));
            }
            _ => {}
        }
        self.validate()
    }

    pub fn validate(&self) -> Result<(), Error> {
        match self {
            Self::MeasuredCounters { .. } => Ok(()),
            Self::KeywordCounterChoice { options } => {
                if options[0] == options[1] {
                    return Err(invalid_artifact("keyword counter entry choices must be distinct"));
                }
                Ok(())
            }
            Self::SacrificeLandAsEntry { .. } | Self::Tapped | Self::ChooseColor | Self::InitialDay => Ok(()),
            Self::ChooseColorExcluding { excluded } => {
                if *excluded == ManaColor::Colorless {
                    return Err(invalid_artifact(
                        "color-excluding entry choice must exclude a real color",
                    ));
                }
                Ok(())
            }
            Self::PlusOneCounters { amount } | Self::Counters { amount, .. } => {
                if !is_bounded_positive(*amount) {
                    return Err(invalid_artifact(
                        "entry counter amount must be positive and bounded",
                    ));
                }
                Ok(())
            }
            Self::IntrinsicCounter {
                counter,
                amount,
                required_type,
            } => {
                if *amount > MAX_ENTRY_AMOUNT {
                    return Err(invalid_artifact(
                        "intrinsic entry counter amount exceeds native bounds",
                    ));
                }
                match required_type {
                    Some(req) => {
                        if *counter != req.expected_counter() {
                            return Err(invalid_artifact(
                                "intrinsic entry counter kind disagrees with its card type",
                            ));
                        }
                        if *req == IntrinsicCounterType::Saga && *amount != 1 {
                            return Err(invalid_artifact(
                                "Saga intrinsic lore entry counter must equal 1 (CR 714.3a)",
                            ));
                        }
                    }
                    None if *amount == 0 => {
                        return Err(invalid_artifact(
                            "untyped intrinsic entry counter amount must be positive",
                        ));
                    }
                    None => {}
                }
                Ok(())
            }
            Self::DynamicCounters {
                amount,
                coefficient,
                offset,
                ..
            } => {
                if !(1..=MAX_DYNAMIC_COEFFICIENT).contains(coefficient)
                    || *offset > MAX_DYNAMIC_OFFSET
                {
                    return Err(invalid_artifact(
                        "dynamic entry counter coefficient or offset is out of bounds",
                    ));
                }
                amount.validate()?;
                match amount {
                    AmountExpr::Captured(
                        BoundAmountRef::AnnouncedX | BoundAmountRef::CommittedCastManaValue,
                    ) => Ok(()),
                    AmountExpr::PublicQuery {
                        quantity,
                        read: ObjectRead::Current,
                    } if matches!(
                        quantity.domain,
                        QueryDomain::Battlefield
                            | QueryDomain::ControllerDevotion(_)
                            | QueryDomain::ControllerHandCount
                            | QueryDomain::AttachedToSource
                            | QueryDomain::Graveyard { .. }
                            | QueryDomain::Hand {
                                scope: ZoneScope::AllPlayers,
                            }
                            | QueryDomain::TurnHistory(
                                TurnMetric::LifeGained { .. }
                                    | TurnMetric::LifeLost { .. }
                                    | TurnMetric::SpellsCast { .. }
                                    | TurnMetric::CreaturesDied { .. },
                            )
                    ) =>
                    {
                        quantity.validate_stable()
                    }
                    _ => Err(Error::new(
                        ErrorCode::UnsupportedCapability,
                        "dynamic entry counter requires announced X, cast mana value, or a stable public query",
                    )),
                }
            }
            Self::IfKickedCounters { spec } => spec.validate(),
            Self::ThresholdCounters {
                counter,
                amount,
                source,
                minimum,
                comparison,
            } => {
                if matches!(source, ThresholdEntrySource::ManaWasSpent | ThresholdEntrySource::ManaColorsSpent)
                    && (*counter != CounterKind::PlusOnePlusOne || *amount != 2
                        || *comparison != ThresholdEntryComparison::Below
                        || *minimum != if *source == ThresholdEntrySource::ManaWasSpent { 1 } else { 2 })
                {
                    return Err(invalid_artifact("unsupported paid mana entry threshold"));
                }
                if let ThresholdEntrySource::ManaOfColorSpent(color) = source
                    && (*color == ManaColor::Colorless || *counter != CounterKind::PlusOnePlusOne
                        || *amount != 1 || *minimum != 3 || *comparison != ThresholdEntryComparison::AtLeast)
                {
                    return Err(invalid_artifact("invalid paid-color entry threshold"));
                }
                if !is_bounded_positive(*amount) {
                    return Err(invalid_artifact(
                        "threshold entry counter amount must be positive and bounded",
                    ));
                }
                if !(1..=16).contains(minimum) {
                    return Err(invalid_artifact(
                        "threshold entry counter minimum must be in 1..=16",
                    ));
                }
                if matches!(
                    source,
                    ThresholdEntrySource::CastFromHand | ThresholdEntrySource::Escaped
                ) && (*minimum != 1 || *comparison != ThresholdEntryComparison::AtLeast)
                {
                    return Err(invalid_artifact(
                        "cast-origin threshold entry rule requires minimum 1 and at_least",
                    ));
                }
                Ok(())
            }
            Self::Bloodthirst { amount }
            | Self::OptionalCounters { amount, .. }
            | Self::Riot { amount } => {
                if !is_bounded_positive(*amount) {
                    return Err(invalid_artifact(
                        "entry counter amount must be positive and bounded",
                    ));
                }
                Ok(())
            }
            Self::Sunburst { counter } | Self::IfMultikickedCounters { counter } => {
                if !matches!(counter, CounterKind::PlusOnePlusOne | CounterKind::Charge) {
                    return Err(invalid_artifact(
                        "entry counter kind must be +1/+1 or charge",
                    ));
                }
                Ok(())
            }
            Self::Tribute { amount, link_id } => {
                if !is_bounded_positive(*amount) {
                    return Err(invalid_artifact(
                        "tribute counter amount must be positive and bounded",
                    ));
                }
                if link_id.is_empty() || link_id.trim() != link_id {
                    return Err(invalid_artifact(
                        "tribute link_id must be nonempty and trimmed",
                    ));
                }
                Ok(())
            }
            Self::Devour {
                quality,
                multiplier,
            } => match multiplier {
                DevourMultiplier::Fixed(amount) => {
                    if *amount > MAX_ENTRY_AMOUNT {
                        return Err(invalid_artifact(
                            "devour multiplier exceeds native bounds",
                        ));
                    }
                    Ok(())
                }
                DevourMultiplier::DevouredCount => {
                    if *quality != DevourQuality::Creature {
                        return Err(invalid_artifact(
                            "devoured-count devour multiplier requires creature quality",
                        ));
                    }
                    Ok(())
                }
            },
            Self::Amplify { multiplier } => {
                if *multiplier > MAX_ENTRY_AMOUNT {
                    return Err(invalid_artifact(
                        "amplify multiplier exceeds native bounds",
                    ));
                }
                Ok(())
            }
            Self::OpponentDiscardToBattlefield { entry_counters } => {
                if matches!(entry_counters, 0 | 2) {
                    Ok(())
                } else {
                    Err(invalid_artifact(
                        "opponent-discard entry accepts only 0 or 2 +1/+1 counters",
                    ))
                }
            }
            Self::MadnessDiscard { .. } => Ok(()),
            Self::TappedUnlessLifePaid { amount } if is_bounded_positive(*amount) => Ok(()),
            Self::TappedUnlessControlledBasicType { basic_land_types }
                if basic_land_types[0] != basic_land_types[1] =>
            {
                Ok(())
            }
            Self::TappedUnlessControlledBasicTypes {
                basic_land_types,
                minimum_opponents,
            } => {
                let has_types = !basic_land_types.is_empty();
                let has_opponents = minimum_opponents.is_some();
                if has_types == has_opponents {
                    return Err(invalid_artifact(
                        "multi-type or opponent-count entry rule requires exactly one condition",
                    ));
                }
                if has_types {
                    if basic_land_types.len() > 5 || !is_unique_slice(basic_land_types) {
                        return Err(invalid_artifact(
                            "controlled basic land types must be unique and at most 5",
                        ));
                    }
                } else if minimum_opponents.is_some_and(|count| !is_bounded_positive(count)) {
                    return Err(invalid_artifact(
                        "minimum opponent count must be positive and bounded",
                    ));
                }
                Ok(())
            }
            Self::TappedUnlessRevealFromHand {
                subtypes_any,
                unless_controls_subtype,
            } => {
                if !(1..=2).contains(&subtypes_any.len()) || !is_normalized_unique(subtypes_any) {
                    return Err(invalid_artifact(
                        "reveal-from-hand entry rule requires 1 or 2 unique normalized subtypes",
                    ));
                }
                if *unless_controls_subtype
                    && (subtypes_any.len() != 1
                        || BasicLandType::parse(&subtypes_any[0]).is_some())
                {
                    return Err(invalid_artifact(
                        "control-exempt reveal-from-hand entry requires one non-land subtype",
                    ));
                }
                Ok(())
            }
            Self::TappedUnlessControlledLandCount {
                metric,
                minimum,
                maximum,
                tapped_when_met,
            } => {
                if minimum.is_none() && maximum.is_none() {
                    return Err(invalid_artifact(
                        "fixed entry-state condition requires a minimum or maximum bound",
                    ));
                }
                if minimum.is_some_and(|value| value > MAX_ENTRY_AMOUNT)
                    || maximum.is_some_and(|value| value > MAX_ENTRY_AMOUNT)
                {
                    return Err(invalid_artifact(
                        "fixed entry-state condition bound exceeds native bounds",
                    ));
                }
                if let (Some(min), Some(max)) = (minimum, maximum)
                    && min > max
                {
                    return Err(invalid_artifact(
                        "fixed entry-state condition bounds are reversed",
                    ));
                }
                if *metric == LandCountMetric::ControllerActiveTurnNumber
                    && (*minimum, *maximum, *tapped_when_met) != (Some(1), Some(3), false)
                {
                    return Err(invalid_artifact(
                        "controller turn condition requires exactly the first three active turns",
                    ));
                }
                if metric.is_optional_positive_one()
                    && (*minimum, *maximum, *tapped_when_met) != (Some(1), None, false)
                {
                    return Err(invalid_artifact(
                        "optional entry metric requires a minimum of 1 to enter untapped",
                    ));
                }
                Ok(())
            }
            Self::EntersAsCopy {
                schema_version,
                selection,
                add_supertypes,
                add_subtypes,
                add_keywords,
                name_override,
                controlled_shield,
                announced_x_counter,
                type_directed_counters,
                ..
            } => {
                if !matches!(schema_version, 1..=17) {
                    return Err(invalid_artifact(
                        "entry-copy schema_version must be in 1..=17",
                    ));
                }
                selection.validate()?;
                if !is_normalized_unique(add_supertypes)
                    || !is_normalized_unique(add_subtypes)
                    || !is_unique_slice(add_keywords)
                    || add_keywords
                        .iter()
                        .any(|kw| kw.is_empty() || kw.trim() != kw)
                {
                    return Err(invalid_artifact(
                        "entry-copy exception lists must be normalized and unique",
                    ));
                }
                if name_override
                    .as_deref()
                    .is_some_and(|name| name.is_empty() || name.trim() != name)
                {
                    return Err(invalid_artifact(
                        "entry-copy name_override must be nonempty and trimmed",
                    ));
                }
                let flag_count = usize::from(*controlled_shield)
                    + usize::from(*announced_x_counter)
                    + usize::from(*type_directed_counters);
                if flag_count > 1 {
                    return Err(invalid_artifact(
                        "entry-copy cannot combine mutually exclusive counter flags",
                    ));
                }
                Ok(())
            }
            Self::ChooseCreatureType {
                options,
                counter_per_controlled,
            } => {
                if !is_normalized_unique(options) {
                    return Err(invalid_artifact(
                        "creature-type entry options must be normalized and unique",
                    ));
                }
                if !options.is_empty() && counter_per_controlled.is_some() {
                    return Err(invalid_artifact(
                        "creature-type entry cannot combine limited options with counter count",
                    ));
                }
                Ok(())
            }
            Self::ChoosePlayer { count } => {
                if matches!(count, 1 | 2) {
                    Ok(())
                } else {
                    Err(invalid_artifact(
                        "entry player choice supports only 1 or 2 players",
                    ))
                }
            }
            Self::ChooseOpponent {
                changes_entry_controller,
                counter_per_controlled_creature,
            } => {
                if *changes_entry_controller && counter_per_controlled_creature.is_some() {
                    return Err(invalid_artifact(
                        "opponent entry choice cannot both redirect controller and place counters",
                    ));
                }
                Ok(())
            }
            Self::ChooseSiegeMode => Ok(()),
            Self::ModifiesEntryCounters {
                condition,
                multiplier,
                additional,
                halve_round_down,
            } => {
                condition.validate()?;
                if *halve_round_down {
                    if *multiplier != 1 || *additional != 0 {
                        return Err(invalid_artifact(
                            "halving counter replacement cannot also scale or add counters",
                        ));
                    }
                    return Ok(());
                }
                if !(1..=MAX_DYNAMIC_COEFFICIENT).contains(multiplier)
                    || *additional < -1
                    || *additional > MAX_DYNAMIC_OFFSET as i32
                    || (*multiplier == 1 && *additional == 0)
                {
                    return Err(invalid_artifact(
                        "counter replacement modifier must stay bounded and change the amount",
                    ));
                }
                if *additional < 0
                    && (*multiplier != 1
                        || condition.effect_scope != EntryCounterEffectScope::Any
                        || condition.placing_player_relation != EntryCounterRelation::Any
                        || condition.target_controller_relation
                            != EntryCounterRelation::SourceController
                        || condition.target_kinds.as_slice() != [EntryCounterTargetKind::Permanent]
                        || condition.counter_names.as_slice() != [CounterKind::MinusOneMinusOne]
                        || condition.target_types_all.as_slice() != ["creature"]
                        || !condition.target_types_any.is_empty())
                {
                    return Err(invalid_artifact(
                        "counter decrement requires the controlled creature -1/-1 counter contract",
                    ));
                }
                Ok(())
            }
            Self::OtherPermanentsEnterWithSourceTapState { .. } => Ok(()),
            Self::ExternalEntryTapped {
                types_any,
                subject_queries,
                ..
            } => {
                if !is_normalized_unique(types_any) {
                    return Err(invalid_artifact(
                        "external entry tapped types_any must be normalized and unique",
                    ));
                }
                if !types_any.is_empty() && !subject_queries.is_empty() {
                    return Err(invalid_artifact(
                        "external entry tapped cannot combine types_any and subject_queries",
                    ));
                }
                const SUPERTYPES: &[&str] = &["basic", "legendary", "snow", "world"];
                for query in subject_queries {
                    if query.types_all.is_empty() || !is_normalized_unique(&query.types_all) {
                        return Err(invalid_artifact(
                            "external entry tapped query types_all must be nonempty, normalized, and unique",
                        ));
                    }
                    if !is_normalized_unique(&query.excluded_supertypes)
                        || query
                            .excluded_supertypes
                            .iter()
                            .any(|s| !SUPERTYPES.contains(&s.as_str()))
                    {
                        return Err(invalid_artifact(
                            "external entry tapped query excluded_supertypes must be normalized known supertypes",
                        ));
                    }
                }
                Ok(())
            }
            Self::ExternalEntryCounters {
                amount_source,
                required_subtype,
                excluded_subtype,
                add_mutant,
                nontoken_only,
            } => {
                if matches!(amount_source, ExternalEntryCounterAmount::SourceChosenCreatureType
                    | ExternalEntryCounterAmount::FixedOneCreature)
                    && (required_subtype.is_some() || excluded_subtype.is_some() || *add_mutant
                        || *nontoken_only != (*amount_source == ExternalEntryCounterAmount::FixedOneCreature))
                {
                    return Err(invalid_artifact("invalid scoped creature entry counter operand"));
                }
                let is_normalized_opt = |opt: &Option<String>| {
                    opt.as_deref()
                        .is_none_or(|s| !s.is_empty() && s.trim() == s && s.to_lowercase() == s)
                };
                if !is_normalized_opt(required_subtype) || !is_normalized_opt(excluded_subtype) {
                    return Err(invalid_artifact(
                        "external entry counters subtypes must be nonempty, trimmed, and lowercase",
                    ));
                }
                if let (Some(req), Some(excl)) = (required_subtype, excluded_subtype)
                    && req == excl
                {
                    return Err(invalid_artifact(
                        "external entry counters required and excluded subtypes cannot match",
                    ));
                }
                Ok(())
            }
            Self::SelfGraveyardShuffle
            | Self::GraveyardExileReplacement { .. }
            | Self::SelfDeathToLibrary { .. }
            | Self::NoncastCreatureEntryExile { .. }
            | Self::ControlledLandsEnterUntapped
            | Self::EntersPrepared => Ok(()),
            Self::DrawLimit { .. } | Self::RevealFirstDraw => Ok(()),
            Self::DrawReplacement { rule } => rule.validate(),
            Self::ReadAhead { chapters } => {
                if chapters.is_empty()
                    || chapters[0] == 0
                    || chapters.windows(2).any(|pair| pair[0] >= pair[1])
                {
                    return Err(invalid_artifact(
                        "read ahead chapters must be nonempty, positive, and strictly increasing",
                    ));
                }
                Ok(())
            }
            Self::TappedUnlessLifePaid { .. } | Self::TappedUnlessControlledBasicType { .. } => {
                Err(invalid_artifact("invalid entry life or land-type operand"))
            }
        }
    }
}

/// Evaluate ``offset + coefficient * raw`` for a verified nonnegative dynamic
/// entry counter fact, failing closed on overflow or negative inputs.
pub fn compute_dynamic_entry_amount(
    raw: i64,
    coefficient: u32,
    offset: u32,
) -> Result<u32, Error> {
    let raw = u32::try_from(raw).map_err(|_| {
        Error::new(
            ErrorCode::InvalidState,
            "dynamic entry counter fact must be nonnegative and bounded",
        )
    })?;
    let total = raw
        .checked_mul(coefficient)
        .and_then(|scaled| scaled.checked_add(offset))
        .ok_or_else(|| {
            Error::new(
                ErrorCode::InvalidState,
                "dynamic entry counter total overflowed",
            )
        })?;
    if total > MAX_ENTRY_AMOUNT {
        return Err(Error::new(
            ErrorCode::InvalidState,
            "dynamic entry counter total exceeds native bounds",
        ));
    }
    Ok(total)
}

/// Map a closed kicked-entry keyword grant to its native keyword counter kind.
pub fn kicker_entry_keyword_counter(
    keyword: super::cost::KickerEntryKeyword,
) -> CounterKind {
    use super::cost::KickerEntryKeyword;
    use super::instruction::CounterKeyword;
    let kw = match keyword {
        KickerEntryKeyword::Flying => CounterKeyword::Flying,
        KickerEntryKeyword::FirstStrike => CounterKeyword::FirstStrike,
        KickerEntryKeyword::Haste => CounterKeyword::Haste,
        KickerEntryKeyword::Trample => CounterKeyword::Trample,
    };
    CounterKind::Keyword(kw)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::quantity::{QueryQuantity, QueryReduction};
    use crate::game::state::Zone;

    fn battlefield_predicate() -> ObjectPredicate {
        ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Creature],
            ..ObjectPredicate::default()
        }
    }

    #[test]
    fn validates_and_roundtrips_land_entry_variants() {
        let reveal = EntryRule::TappedUnlessRevealFromHand {
            subtypes_any: vec!["forest".into(), "plains".into()],
            unless_controls_subtype: false,
        };
        assert!(reveal.validate().is_ok());
        assert_eq!(reveal.stacking_axis(), EntryAxis::Tapped);
        assert!(reveal.requires_v6());
        let wire = serde_json::to_string(&reveal).unwrap();
        assert_eq!(serde_json::from_str::<EntryRule>(&wire).unwrap(), reveal);

        let invalid_reveal = EntryRule::TappedUnlessRevealFromHand {
            subtypes_any: vec!["forest".into()],
            unless_controls_subtype: true,
        };
        assert!(invalid_reveal.validate().is_err());

        let tribal_reveal = EntryRule::TappedUnlessRevealFromHand {
            subtypes_any: vec!["dragon".into()],
            unless_controls_subtype: true,
        };
        assert!(tribal_reveal.validate().is_ok());

        let fastland = EntryRule::TappedUnlessControlledLandCount {
            metric: LandCountMetric::ControllerLands,
            minimum: None,
            maximum: Some(2),
            tapped_when_met: false,
        };
        assert!(fastland.validate().is_ok());
        let wire = serde_json::to_string(&fastland).unwrap();
        assert_eq!(serde_json::from_str::<EntryRule>(&wire).unwrap(), fastland);

        let bad_turn = EntryRule::TappedUnlessControlledLandCount {
            metric: LandCountMetric::ControllerActiveTurnNumber,
            minimum: Some(1),
            maximum: Some(2),
            tapped_when_met: false,
        };
        assert!(bad_turn.validate().is_err());

        let bondland = EntryRule::TappedUnlessControlledBasicTypes {
            basic_land_types: Vec::new(),
            minimum_opponents: Some(2),
        };
        assert!(bondland.validate().is_ok());

        let triple_check = EntryRule::TappedUnlessControlledBasicTypes {
            basic_land_types: vec![
                BasicLandType::Plains,
                BasicLandType::Island,
                BasicLandType::Swamp,
            ],
            minimum_opponents: None,
        };
        assert!(triple_check.validate().is_ok());

        let bad_combo = EntryRule::TappedUnlessControlledBasicTypes {
            basic_land_types: vec![BasicLandType::Forest],
            minimum_opponents: Some(2),
        };
        assert!(bad_combo.validate().is_err());

        let dup_types = EntryRule::TappedUnlessControlledBasicTypes {
            basic_land_types: vec![BasicLandType::Forest, BasicLandType::Forest],
            minimum_opponents: None,
        };
        assert!(dup_types.validate().is_err());
    }

    #[test]
    fn validates_copy_choice_and_dynamic_domains() {
        let copy = EntryRule::EntersAsCopy {
            schema_version: 1,
            selection: battlefield_predicate(),
            optional: true,
            tapped: false,
            remove_legendary: true,
            add_supertypes: Vec::new(),
            add_subtypes: Vec::new(),
            add_keywords: Vec::new(),
            name_override: None,
            controlled_shield: false,
            announced_x_counter: false,
            type_directed_counters: false,
        };
        assert!(copy.validate().is_ok());
        assert_eq!(copy.stacking_axis(), EntryAxis::Copy);
        assert!(copy.requires_v6());
        let wire = serde_json::to_string(&copy).unwrap();
        assert_eq!(serde_json::from_str::<EntryRule>(&wire).unwrap(), copy);

        let creature_type = EntryRule::ChooseCreatureType {
            options: vec!["angel".into(), "demon".into()],
            counter_per_controlled: None,
        };
        assert!(creature_type.validate().is_ok());
        assert_eq!(creature_type.stacking_axis(), EntryAxis::CreatureType);

        let conflict_type = EntryRule::ChooseCreatureType {
            options: vec!["elf".into()],
            counter_per_controlled: Some(CounterKind::PlusOnePlusOne),
        };
        assert!(conflict_type.validate().is_err());

        let players = EntryRule::ChoosePlayer { count: 2 };
        assert!(players.validate().is_ok());
        assert_eq!(players.stacking_axis(), EntryAxis::PlayerChoice);
        assert!(EntryRule::ChoosePlayer { count: 3 }.validate().is_err());

        let opponent = EntryRule::ChooseOpponent {
            changes_entry_controller: false,
            counter_per_controlled_creature: Some(CounterKind::MinusOneMinusOne),
        };
        assert!(opponent.validate().is_ok());
        assert!(
            EntryRule::ChooseOpponent {
                changes_entry_controller: true,
                counter_per_controlled_creature: Some(CounterKind::MinusOneMinusOne),
            }
            .validate()
            .is_err()
        );

        let devotion = EntryRule::DynamicCounters {
            counter: CounterKind::PlusOnePlusOne,
            amount: AmountExpr::PublicQuery {
                quantity: QueryQuantity {
                    domain: QueryDomain::ControllerDevotion(ManaColor::Green),
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        ..ObjectPredicate::default()
                    },
                    reduction: QueryReduction::Count,
                },
                read: ObjectRead::Current,
            },
            coefficient: 1,
            offset: 0,
        };
        assert!(devotion.validate().is_ok());

        let mana_value = EntryRule::DynamicCounters {
            counter: CounterKind::Charge,
            amount: AmountExpr::Captured(BoundAmountRef::CommittedCastManaValue),
            coefficient: 1,
            offset: 0,
        };
        assert!(mana_value.validate().is_ok());

        let graveyard = EntryRule::DynamicCounters {
            counter: CounterKind::PlusOnePlusOne,
            amount: AmountExpr::PublicQuery {
                quantity: QueryQuantity {
                    domain: QueryDomain::Graveyard {
                        scope: ZoneScope::AllPlayers,
                    },
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Graveyard],
                        ..ObjectPredicate::default()
                    },
                    reduction: QueryReduction::Count,
                },
                read: ObjectRead::Current,
            },
            coefficient: 1,
            offset: 0,
        };
        assert!(graveyard.validate().is_ok());

        let all_hands = EntryRule::DynamicCounters {
            counter: CounterKind::PlusOnePlusOne,
            amount: AmountExpr::PublicQuery {
                quantity: QueryQuantity {
                    domain: QueryDomain::Hand {
                        scope: ZoneScope::AllPlayers,
                    },
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Hand],
                        ..ObjectPredicate::default()
                    },
                    reduction: QueryReduction::Count,
                },
                read: ObjectRead::Current,
            },
            coefficient: 1,
            offset: 0,
        };
        assert!(all_hands.validate().is_ok());

        let opponent_hand = EntryRule::DynamicCounters {
            counter: CounterKind::PlusOnePlusOne,
            amount: AmountExpr::PublicQuery {
                quantity: QueryQuantity {
                    domain: QueryDomain::Hand {
                        scope: ZoneScope::Opponent,
                    },
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Hand],
                        ..ObjectPredicate::default()
                    },
                    reduction: QueryReduction::Count,
                },
                read: ObjectRead::Current,
            },
            coefficient: 1,
            offset: 0,
        };
        assert!(opponent_hand.validate().is_err());
    }

    #[test]
    fn validates_counter_replacement_modifiers() {
        let hardened_scales = EntryRule::ModifiesEntryCounters {
            condition: CounterReplacementCondition {
                effect_scope: EntryCounterEffectScope::Any,
                placing_player_relation: EntryCounterRelation::Any,
                target_controller_relation: EntryCounterRelation::SourceController,
                target_kinds: vec![EntryCounterTargetKind::Permanent],
                counter_names: vec![CounterKind::PlusOnePlusOne],
                target_types_all: vec!["creature".into()],
                target_types_any: Vec::new(),
                exclude_source: false,
                only_source: false,
                instruction_order_version: None,
            },
            multiplier: 1,
            additional: 1,
            halve_round_down: false,
        };
        assert!(hardened_scales.validate().is_ok());
        assert_eq!(hardened_scales.stacking_axis(), EntryAxis::CounterModifier);
        let wire = serde_json::to_string(&hardened_scales).unwrap();
        assert_eq!(
            serde_json::from_str::<EntryRule>(&wire).unwrap(),
            hardened_scales
        );

        let doubling = EntryRule::ModifiesEntryCounters {
            condition: CounterReplacementCondition {
                effect_scope: EntryCounterEffectScope::EffectOnly,
                placing_player_relation: EntryCounterRelation::Any,
                target_controller_relation: EntryCounterRelation::SourceController,
                target_kinds: vec![EntryCounterTargetKind::Permanent],
                counter_names: Vec::new(),
                target_types_all: Vec::new(),
                target_types_any: Vec::new(),
                exclude_source: false,
                only_source: false,
                instruction_order_version: None,
            },
            multiplier: 2,
            additional: 0,
            halve_round_down: false,
        };
        assert!(doubling.validate().is_ok());

        let halving_condition = CounterReplacementCondition {
            effect_scope: EntryCounterEffectScope::Any,
            placing_player_relation: EntryCounterRelation::Opponent,
            target_controller_relation: EntryCounterRelation::Any,
            target_kinds: vec![
                EntryCounterTargetKind::Permanent,
                EntryCounterTargetKind::Player,
            ],
            counter_names: Vec::new(),
            target_types_all: Vec::new(),
            target_types_any: Vec::new(),
            exclude_source: false,
            only_source: false,
            instruction_order_version: None,
        };
        let halving = EntryRule::ModifiesEntryCounters {
            condition: halving_condition.clone(),
            multiplier: 1,
            additional: 0,
            halve_round_down: true,
        };
        assert!(halving.validate().is_ok());

        let bad_halving = EntryRule::ModifiesEntryCounters {
            condition: halving_condition,
            multiplier: 2,
            additional: 0,
            halve_round_down: true,
        };
        assert!(bad_halving.validate().is_err());

        let bad_noop = EntryRule::ModifiesEntryCounters {
            condition: CounterReplacementCondition {
                effect_scope: EntryCounterEffectScope::Any,
                placing_player_relation: EntryCounterRelation::Any,
                target_controller_relation: EntryCounterRelation::SourceController,
                target_kinds: vec![EntryCounterTargetKind::Permanent],
                counter_names: vec![CounterKind::PlusOnePlusOne],
                target_types_all: vec!["creature".into()],
                target_types_any: Vec::new(),
                exclude_source: false,
                only_source: false,
                instruction_order_version: None,
            },
            multiplier: 1,
            additional: 0,
            halve_round_down: false,
        };
        assert!(bad_noop.validate().is_err());
    }

    #[test]
    fn validates_siege_madness_and_definition_helpers() {
        let siege = EntryRule::ChooseSiegeMode;
        assert!(siege.requires_v6());
        assert!(!siege.is_fail_closed_unimplemented());
        assert!(siege.is_designation_choice());
        assert_eq!(siege.stacking_axis(), EntryAxis::SiegeMode);
        assert!(siege.validate().is_ok());

        let nonzero = ManaCost {
            generic: 1,
            colored: [0, 0, 0, 1, 0, 0],
        };
        let zero = ManaCost {
            generic: 0,
            colored: [0; 6],
        };
        let madness = EntryRule::MadnessDiscard { mana: nonzero };
        assert!(madness.requires_v6());
        assert!(!madness.is_fail_closed_unimplemented());
        assert!(madness.is_discard_replacement());
        assert_eq!(madness.madness_mana_cost(), Some(nonzero));
        assert!(madness.validate().is_ok());
        // CR 702.35 allows zero-cost madness (e.g., Basking Rootwalla).
        assert!(EntryRule::MadnessDiscard { mana: zero }.validate().is_ok());
        assert!(EntryRule::validate_madness_mana_match(nonzero, nonzero).is_ok());
        assert!(EntryRule::validate_madness_mana_match(zero, zero).is_ok());
        assert!(EntryRule::validate_madness_mana_match(nonzero, zero).is_err());

        let bad_copy_name = EntryRule::EntersAsCopy {
            schema_version: 1,
            selection: battlefield_predicate(),
            optional: true,
            tapped: false,
            remove_legendary: false,
            add_supertypes: Vec::new(),
            add_subtypes: Vec::new(),
            add_keywords: Vec::new(),
            name_override: Some(" Clone ".into()),
            controlled_shield: false,
            announced_x_counter: false,
            type_directed_counters: false,
        };
        assert!(bad_copy_name.validate().is_err());

        let bad_copy_kw = EntryRule::EntersAsCopy {
            schema_version: 1,
            selection: battlefield_predicate(),
            optional: true,
            tapped: false,
            remove_legendary: false,
            add_supertypes: Vec::new(),
            add_subtypes: Vec::new(),
            add_keywords: vec!["Flying ".into()],
            name_override: None,
            controlled_shield: false,
            announced_x_counter: false,
            type_directed_counters: false,
        };
        assert!(bad_copy_kw.validate().is_err());
    }

    #[test]
    fn paid_color_threshold_validates_and_roundtrips() {
        let rule = |color, minimum| EntryRule::ThresholdCounters {
            counter: CounterKind::PlusOnePlusOne,
            amount: 1,
            source: ThresholdEntrySource::ManaOfColorSpent(color),
            minimum,
            comparison: ThresholdEntryComparison::AtLeast,
        };
        let blue = rule(ManaColor::Blue, 3);
        blue.validate().unwrap();
        assert_eq!(serde_json::from_value::<EntryRule>(serde_json::to_value(&blue).unwrap()).unwrap(), blue);
        assert!(rule(ManaColor::Colorless, 3).validate().is_err());
        assert!(rule(ManaColor::Red, 2).validate().is_err());
    }

    #[test]
    fn validates_and_roundtrips_v6_counter_entry_variants() {
        let bloodthirst = EntryRule::Bloodthirst { amount: 2 };
        let sunburst = EntryRule::Sunburst {
            counter: CounterKind::Charge,
        };
        let multikicked = EntryRule::IfMultikickedCounters {
            counter: CounterKind::PlusOnePlusOne,
        };
        let optional = EntryRule::OptionalCounters {
            counter: CounterKind::PlusOnePlusOne,
            amount: 3,
        };
        let riot = EntryRule::Riot { amount: 1 };
        let tribute = EntryRule::Tribute {
            amount: 4,
            link_id: "tribute_1".into(),
        };

        for rule in [
            &bloodthirst,
            &sunburst,
            &multikicked,
            &optional,
            &riot,
            &tribute,
        ] {
            assert_eq!(rule.stacking_axis(), EntryAxis::Counters);
            assert!(rule.requires_v6());
            assert!(rule.validate().is_ok());
            let wire = serde_json::to_string(rule).unwrap();
            assert_eq!(serde_json::from_str::<EntryRule>(&wire).unwrap(), *rule);
        }

        // Reject unknown fields via enum-level deny_unknown_fields.
        assert!(
            serde_json::from_str::<EntryRule>(
                r#"{"kind":"bloodthirst","amount":1,"extra":true}"#
            )
            .is_err()
        );

        // Validation failure cases.
        assert!(EntryRule::Bloodthirst { amount: 0 }.validate().is_err());
        assert!(EntryRule::Riot { amount: 0 }.validate().is_err());
        assert!(
            EntryRule::OptionalCounters {
                counter: CounterKind::PlusOnePlusOne,
                amount: 0,
            }
            .validate()
            .is_err()
        );
        assert!(
            EntryRule::Sunburst {
                counter: CounterKind::Loyalty,
            }
            .validate()
            .is_err()
        );
        assert!(
            EntryRule::IfMultikickedCounters {
                counter: CounterKind::Page,
            }
            .validate()
            .is_err()
        );
        assert!(
            EntryRule::Tribute {
                amount: 0,
                link_id: "tribute_1".into(),
            }
            .validate()
            .is_err()
        );
        assert!(
            EntryRule::Tribute {
                amount: 2,
                link_id: String::new(),
            }
            .validate()
            .is_err()
        );
        assert!(
            EntryRule::Tribute {
                amount: 2,
                link_id: " padded ".into(),
            }
            .validate()
            .is_err()
        );

        // Permanent-only enforcement in validate_for_definition.
        let make_def = |id: &str, name: &str, card_type: CardType| CardDefinition {
            id: id.into(),
            name: name.into(),
            card_types: vec![card_type],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: Vec::new(),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: Vec::new(),
            color_identity: Vec::new(),
            mana_cost: None,
            aura_enchant: None,
            abilities: Vec::new(),
            source: crate::game::artifacts::CardProvenance {
                oracle_source_hash: "0".into(),
                rulings_source_hash: "0".into(),
                card_program_fingerprint: "0".into(),
                commander_legal: true,
            },
                saga_final_chapter: None,
                layout: Default::default(),
                secondary_face: None,
        };
        let instant_def = make_def("inst", "Instant", CardType::Instant);
        let creature_def = make_def("cr", "Creature", CardType::Creature);
        for rule in [
            &bloodthirst,
            &sunburst,
            &multikicked,
            &optional,
            &riot,
            &tribute,
        ] {
            assert!(rule.validate_for_definition(&instant_def).is_err());
            assert!(rule.validate_for_definition(&creature_def).is_ok());
        }

        // Artifact Creature sunburst (e.g., Sawtooth Thresher).
        let mut artifact_creature = make_def("ac", "Artifact Creature", CardType::Artifact);
        artifact_creature.card_types.push(CardType::Creature);
        assert!(
            EntryRule::Sunburst {
                counter: CounterKind::PlusOnePlusOne,
            }
            .validate_for_definition(&artifact_creature)
            .is_ok()
        );
        assert!(
            EntryRule::Sunburst {
                counter: CounterKind::Time,
            }
            .validate_for_definition(&artifact_creature)
            .is_err()
        );
    }

    #[test]
    fn validates_dynamic_counters_turn_history_live_metrics_strictly() {
        let make_rule = |domain: QueryDomain, predicate: ObjectPredicate| {
            EntryRule::DynamicCounters {
                counter: CounterKind::PlusOnePlusOne,
                amount: AmountExpr::PublicQuery {
                    quantity: QueryQuantity {
                        domain,
                        predicate,
                        reduction: QueryReduction::Count,
                    },
                    read: ObjectRead::Current,
                },
                coefficient: 1,
                offset: 0,
            }
        };

        // Allowed live TurnHistory metrics (Voracious Wurm, Cryptborn Horror, Storm Entity).
        for metric in [
            TurnMetric::LifeGained {
                scope: ZoneScope::Controller,
            },
            TurnMetric::LifeLost {
                scope: ZoneScope::Opponent,
            },
            TurnMetric::SpellsCast {
                scope: ZoneScope::AllPlayers,
            },
        ] {
            let rule = make_rule(QueryDomain::TurnHistory(metric.clone()), ObjectPredicate::default());
            assert!(rule.validate().is_ok(), "expected ok for {metric:?}");
            let wire = serde_json::to_string(&rule).unwrap();
            assert_eq!(serde_json::from_str::<EntryRule>(&wire).unwrap(), rule);
        }

        // Non-empty predicate on allowed TurnHistory metric must still fail validate_stable().
        assert!(
            make_rule(
                QueryDomain::TurnHistory(TurnMetric::LifeGained {
                    scope: ZoneScope::Controller,
                }),
                battlefield_predicate(),
            )
            .validate()
            .is_err()
        );

        // Other TurnHistory metrics remain rejected by EntryRule::validate().
        for metric in [
            TurnMetric::OpponentsAttacked,
            TurnMetric::NoncreatureSpellsCast {
                scope: ZoneScope::Controller,
            },
            TurnMetric::InstantOrSorcerySpellsCast {
                scope: ZoneScope::Controller,
            },
            TurnMetric::CardsDrawn {
                scope: ZoneScope::Controller,
            },
        ] {
            let rule = make_rule(QueryDomain::TurnHistory(metric.clone()), ObjectPredicate::default());
            assert!(rule.validate().is_err(), "expected err for {metric:?}");
        }
    }

    #[test]
    fn validates_and_roundtrips_color_exclusion_devour_and_amplify() {
        // ChooseColor stays v5-compatible while ChooseColorExcluding is v6-gated.
        assert!(!EntryRule::ChooseColor.requires_v6());
        assert!(EntryRule::ChooseColor.is_designation_choice());

        for excluded in [
            ManaColor::White,
            ManaColor::Blue,
            ManaColor::Black,
            ManaColor::Red,
            ManaColor::Green,
        ] {
            let rule = EntryRule::ChooseColorExcluding { excluded };
            assert!(rule.validate().is_ok());
            assert!(rule.requires_v6());
            assert!(rule.requires_entry_choice_carrier());
            assert!(rule.is_designation_choice());
            assert_eq!(rule.stacking_axis(), EntryAxis::Color);
            assert_eq!(rule.fixed_counter(), None);
            let wire = serde_json::to_string(&rule).unwrap();
            assert_eq!(serde_json::from_str::<EntryRule>(&wire).unwrap(), rule);
        }
        assert!(
            EntryRule::ChooseColorExcluding {
                excluded: ManaColor::Colorless,
            }
            .validate()
            .is_err()
        );
        assert!(
            serde_json::from_str::<EntryRule>(
                r#"{"kind":"choose_color_excluding","excluded":"red","extra":true}"#
            )
            .is_err()
        );

        let make_def = |id: &str, name: &str, card_type: CardType| CardDefinition {
            id: id.into(),
            name: name.into(),
            card_types: vec![card_type],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: Vec::new(),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: Vec::new(),
            color_identity: Vec::new(),
            mana_cost: None,
            aura_enchant: None,
            abilities: Vec::new(),
            source: crate::game::artifacts::CardProvenance {
                oracle_source_hash: "0".into(),
                rulings_source_hash: "0".into(),
                card_program_fingerprint: "0".into(),
                commander_legal: true,
            },
            saga_final_chapter: None,
            layout: Default::default(),
            secondary_face: None,
        };
        let instant_def = make_def("inst", "Instant", CardType::Instant);
        let creature_def = make_def("cr", "Creature", CardType::Creature);

        for devour in [
            EntryRule::Devour {
                quality: DevourQuality::Creature,
                multiplier: DevourMultiplier::Fixed(0),
            },
            EntryRule::Devour {
                quality: DevourQuality::Creature,
                multiplier: DevourMultiplier::Fixed(1),
            },
            EntryRule::Devour {
                quality: DevourQuality::Creature,
                multiplier: DevourMultiplier::Fixed(2),
            },
            EntryRule::Devour {
                quality: DevourQuality::Creature,
                multiplier: DevourMultiplier::Fixed(3),
            },
            EntryRule::Devour {
                quality: DevourQuality::Artifact,
                multiplier: DevourMultiplier::Fixed(1),
            },
            EntryRule::Devour {
                quality: DevourQuality::Food,
                multiplier: DevourMultiplier::Fixed(3),
            },
            EntryRule::Devour {
                quality: DevourQuality::Creature,
                multiplier: DevourMultiplier::DevouredCount,
            },
        ] {
            assert!(devour.validate().is_ok());
            assert!(devour.validate_for_definition(&creature_def).is_ok());
            assert!(devour.validate_for_definition(&instant_def).is_err());
            assert!(devour.requires_v6());
            assert!(devour.requires_entry_choice_carrier());
            assert!(!devour.is_designation_choice());
            assert_eq!(devour.stacking_axis(), EntryAxis::Counters);
            assert_eq!(devour.fixed_counter(), None);
            let wire = serde_json::to_string(&devour).unwrap();
            assert_eq!(serde_json::from_str::<EntryRule>(&wire).unwrap(), devour);
        }
        assert!(
            EntryRule::Devour {
                quality: DevourQuality::Artifact,
                multiplier: DevourMultiplier::DevouredCount,
            }
            .validate()
            .is_err()
        );
        assert!(
            EntryRule::Devour {
                quality: DevourQuality::Food,
                multiplier: DevourMultiplier::DevouredCount,
            }
            .validate()
            .is_err()
        );
        assert!(
            EntryRule::Devour {
                quality: DevourQuality::Creature,
                multiplier: DevourMultiplier::Fixed(u32::MAX),
            }
            .validate()
            .is_err()
        );
        assert!(
            serde_json::from_str::<EntryRule>(
                r#"{"kind":"devour","quality":"creature","multiplier":"devoured_count","extra":1}"#
            )
            .is_err()
        );

        for multiplier in [0, 1, 2, 3] {
            let amplify = EntryRule::Amplify { multiplier };
            assert!(amplify.validate().is_ok());
            assert!(amplify.validate_for_definition(&creature_def).is_ok());
            assert!(amplify.validate_for_definition(&instant_def).is_err());
            assert!(amplify.requires_v6());
            assert!(amplify.requires_entry_choice_carrier());
            assert!(!amplify.is_designation_choice());
            assert_eq!(amplify.stacking_axis(), EntryAxis::Counters);
            assert_eq!(amplify.fixed_counter(), None);
            let wire = serde_json::to_string(&amplify).unwrap();
            assert_eq!(serde_json::from_str::<EntryRule>(&wire).unwrap(), amplify);
        }
        assert!(EntryRule::Amplify { multiplier: u32::MAX }.validate().is_err());
        assert!(
            serde_json::from_str::<EntryRule>(
                r#"{"kind":"amplify","multiplier":2,"extra":true}"#
            )
            .is_err()
        );
    }

    #[test]
    fn validates_and_roundtrips_external_entry_and_graveyard_exile_variants() {
        let make_def = |id: &str, name: &str, card_type: CardType| CardDefinition {
            id: id.into(),
            name: name.into(),
            card_types: vec![card_type],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: Vec::new(),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: Vec::new(),
            color_identity: Vec::new(),
            mana_cost: None,
            aura_enchant: None,
            abilities: Vec::new(),
            source: crate::game::artifacts::CardProvenance {
                oracle_source_hash: "0".into(),
                rulings_source_hash: "0".into(),
                card_program_fingerprint: "0".into(),
                commander_legal: true,
            },
            saga_final_chapter: None,
            layout: Default::default(),
            secondary_face: None,
        };
        let instant_def = make_def("inst", "Instant", CardType::Instant);
        let enchantment_def = make_def("ench", "Enchantment", CardType::Enchantment);

        // ExternalEntryTapped
        for rule in [
            EntryRule::ExternalEntryTapped {
                source_relation: ExternalEntryRelation::Opponents,
                types_any: vec!["creature".into()],
                subject_queries: Vec::new(),
            },
            EntryRule::ExternalEntryTapped {
                source_relation: ExternalEntryRelation::Opponents,
                types_any: vec!["artifact".into(), "creature".into()],
                subject_queries: Vec::new(),
            },
            EntryRule::ExternalEntryTapped {
                source_relation: ExternalEntryRelation::All,
                types_any: Vec::new(),
                subject_queries: Vec::new(),
            },
            EntryRule::ExternalEntryTapped {
                source_relation: ExternalEntryRelation::Controller,
                types_any: vec!["land".into()],
                subject_queries: Vec::new(),
            },
            EntryRule::ExternalEntryTapped {
                source_relation: ExternalEntryRelation::Opponents,
                types_any: Vec::new(),
                subject_queries: vec![
                    ExternalEntrySubjectQuery {
                        types_all: vec!["creature".into()],
                        excluded_supertypes: Vec::new(),
                    },
                    ExternalEntrySubjectQuery {
                        types_all: vec!["land".into()],
                        excluded_supertypes: vec!["basic".into()],
                    },
                ],
            },
        ] {
            assert!(rule.validate().is_ok());
            assert!(rule.validate_for_definition(&enchantment_def).is_ok());
            assert!(rule.validate_for_definition(&instant_def).is_err());
            assert_eq!(rule.stacking_axis(), EntryAxis::Tapped);
            assert!(rule.requires_v6());
            assert!(!rule.is_tap_replacement());
            assert!(rule.requires_entry_choice_carrier());
            let wire = serde_json::to_string(&rule).unwrap();
            assert_eq!(serde_json::from_str::<EntryRule>(&wire).unwrap(), rule);
        }
        assert!(
            EntryRule::ExternalEntryTapped {
                source_relation: ExternalEntryRelation::Opponents,
                types_any: vec!["Creature".into()],
                subject_queries: Vec::new(),
            }
            .validate()
            .is_err()
        );
        assert!(
            EntryRule::ExternalEntryTapped {
                source_relation: ExternalEntryRelation::Opponents,
                types_any: vec!["creature".into(), "creature".into()],
                subject_queries: Vec::new(),
            }
            .validate()
            .is_err()
        );
        assert!(
            EntryRule::ExternalEntryTapped {
                source_relation: ExternalEntryRelation::Opponents,
                types_any: vec!["creature".into()],
                subject_queries: vec![ExternalEntrySubjectQuery {
                    types_all: vec!["land".into()],
                    excluded_supertypes: vec!["basic".into()],
                }],
            }
            .validate()
            .is_err()
        );
        assert!(
            serde_json::from_str::<EntryRule>(
                r#"{"kind":"external_entry_tapped","source_relation":"all","extra":true}"#
            )
            .is_err()
        );

        // ExternalEntryCounters
        for amount_source in [
            ExternalEntryCounterAmount::FixedOne,
            ExternalEntryCounterAmount::FixedTwo,
            ExternalEntryCounterAmount::FixedOneLoyalty,
            ExternalEntryCounterAmount::SourcePower,
            ExternalEntryCounterAmount::SourceToughness,
            ExternalEntryCounterAmount::SourcePlusOneCounters,
            ExternalEntryCounterAmount::ControllerCreatureDeathsThisTurn,
            ExternalEntryCounterAmount::ControlledSubtypeAlreadyPresent,
        ] {
            let rule = EntryRule::ExternalEntryCounters {
                amount_source,
                required_subtype: None,
                excluded_subtype: None,
                add_mutant: false,
                nontoken_only: false,
            };
            assert!(rule.validate().is_ok());
            assert!(rule.validate_for_definition(&enchantment_def).is_ok());
            assert!(rule.validate_for_definition(&instant_def).is_err());
            assert_eq!(rule.stacking_axis(), EntryAxis::CounterModifier);
            assert!(rule.requires_v6());
            assert!(!rule.is_tap_replacement());
            let wire = serde_json::to_string(&rule).unwrap();
            assert_eq!(serde_json::from_str::<EntryRule>(&wire).unwrap(), rule);
        }
        let with_subtypes = EntryRule::ExternalEntryCounters {
            amount_source: ExternalEntryCounterAmount::FixedOne,
            required_subtype: Some("warrior".into()),
            excluded_subtype: Some("human".into()),
            add_mutant: true,
            nontoken_only: true,
        };
        assert!(with_subtypes.validate().is_ok());
        let wire = serde_json::to_string(&with_subtypes).unwrap();
        assert_eq!(serde_json::from_str::<EntryRule>(&wire).unwrap(), with_subtypes);

        assert!(
            EntryRule::ExternalEntryCounters {
                amount_source: ExternalEntryCounterAmount::FixedOne,
                required_subtype: Some("Warrior".into()),
                excluded_subtype: None,
                add_mutant: false,
                nontoken_only: false,
            }
            .validate()
            .is_err()
        );
        assert!(
            EntryRule::ExternalEntryCounters {
                amount_source: ExternalEntryCounterAmount::FixedOne,
                required_subtype: None,
                excluded_subtype: Some(" ".into()),
                add_mutant: false,
                nontoken_only: false,
            }
            .validate()
            .is_err()
        );
        assert!(
            EntryRule::ExternalEntryCounters {
                amount_source: ExternalEntryCounterAmount::FixedOne,
                required_subtype: Some("elf".into()),
                excluded_subtype: Some("elf".into()),
                add_mutant: false,
                nontoken_only: false,
            }
            .validate()
            .is_err()
        );
        assert!(
            serde_json::from_str::<EntryRule>(
                r#"{"kind":"external_entry_counters","amount_source":"fixed_one","extra":true}"#
            )
            .is_err()
        );

        // GraveyardExileReplacement
        for scope in [
            GraveyardExileScope::CardOrToken,
            GraveyardExileScope::OpponentCard,
            GraveyardExileScope::Permanent,
            GraveyardExileScope::OpponentCreatureCard,
            GraveyardExileScope::InstantOrSorceryCard,
            GraveyardExileScope::OpponentControlledCreature,
            GraveyardExileScope::SourceDies,
            GraveyardExileScope::SelfFromAnywhere,
            GraveyardExileScope::DamagedBySelfThisTurn,
            GraveyardExileScope::DamagedByEnchantedCreatureThisTurn,
        ] {
            let rule = EntryRule::GraveyardExileReplacement { scope };
            assert!(rule.validate().is_ok());
            assert!(rule.validate_for_definition(&enchantment_def).is_ok());
            assert!(rule.validate_for_definition(&instant_def).is_err());
            assert_eq!(rule.stacking_axis(), EntryAxis::CounterModifier);
            assert!(rule.requires_v6());
            assert!(!rule.is_tap_replacement());
            let wire = serde_json::to_string(&rule).unwrap();
            assert_eq!(serde_json::from_str::<EntryRule>(&wire).unwrap(), rule);
        }
        assert!(
            serde_json::from_str::<EntryRule>(
                r#"{"kind":"graveyard_exile_replacement","scope":"card_or_token","extra":true}"#
            )
            .is_err()
        );

        // NoncastCreatureEntryExile
        for nontoken_only in [true, false] {
            let rule = EntryRule::NoncastCreatureEntryExile { nontoken_only };
            assert!(rule.validate().is_ok());
            assert!(rule.validate_for_definition(&enchantment_def).is_ok());
            assert!(rule.validate_for_definition(&instant_def).is_err());
            assert_eq!(rule.stacking_axis(), EntryAxis::ZoneDestination);
            assert!(rule.requires_v6());
            assert!(!rule.is_tap_replacement());
            let wire = serde_json::to_string(&rule).unwrap();
            assert_eq!(serde_json::from_str::<EntryRule>(&wire).unwrap(), rule);
        }
    }

    #[test]
    fn validates_and_roundtrips_draw_replacement_variants() {
        let make_def = |id: &str, name: &str, card_type: CardType| CardDefinition {
            id: id.into(),
            name: name.into(),
            card_types: vec![card_type],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: Vec::new(),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: Vec::new(),
            color_identity: Vec::new(),
            mana_cost: None,
            aura_enchant: None,
            abilities: Vec::new(),
            source: crate::game::artifacts::CardProvenance {
                oracle_source_hash: "0".into(),
                rulings_source_hash: "0".into(),
                card_program_fingerprint: "0".into(),
                commander_legal: true,
            },
            saga_final_chapter: None,
            layout: Default::default(),
            secondary_face: None,
        };
        let instant_def = make_def("inst", "Instant", CardType::Instant);
        let creature_def = make_def("cr", "Creature", CardType::Creature);

        for rule in [
            DrawReplacementRule::Dredge { mill_count: 3 },
            DrawReplacementRule::MultiplyDraws {
                factor: 2,
                after_first_in_own_draw_step: false,
            },
            DrawReplacementRule::MultiplyDraws {
                factor: 2,
                after_first_in_own_draw_step: true,
            },
            DrawReplacementRule::WinEmptyLibrary,
        ] {
            let entry = EntryRule::DrawReplacement { rule };
            assert!(entry.validate().is_ok());
            // Dredge also appears on instants/sorceries (e.g. Darkblast, Life from the Loam).
            assert!(entry.validate_for_definition(&instant_def).is_ok());
            assert!(entry.validate_for_definition(&creature_def).is_ok());
            assert_eq!(entry.stacking_axis(), EntryAxis::CounterModifier);
            assert!(entry.requires_v6());
            assert!(entry.requires_entry_choice_carrier());
            assert!(!entry.is_tap_replacement());
            assert!(!entry.is_discard_replacement());
            assert!(!entry.is_designation_choice());
            assert!(!entry.is_fail_closed_unimplemented());
            assert_eq!(entry.fixed_counter(), None);
            assert!(rule.to_spec().validate().is_ok());
            let wire = serde_json::to_string(&entry).unwrap();
            assert_eq!(serde_json::from_str::<EntryRule>(&wire).unwrap(), entry);
        }

        // Preserve default false for after_first_in_own_draw_step.
        let defaulted: DrawReplacementRule =
            serde_json::from_str(r#"{"kind":"multiply_draws","factor":2}"#).unwrap();
        assert_eq!(
            defaulted,
            DrawReplacementRule::MultiplyDraws {
                factor: 2,
                after_first_in_own_draw_step: false,
            }
        );

        // Validation failure cases.
        assert!(DrawReplacementRule::Dredge { mill_count: 0 }.validate().is_err());
        assert!(
            DrawReplacementRule::Dredge {
                mill_count: u32::MAX,
            }
            .validate()
            .is_err()
        );
        assert!(
            DrawReplacementRule::MultiplyDraws {
                factor: 0,
                after_first_in_own_draw_step: false,
            }
            .validate()
            .is_err()
        );
        assert!(
            DrawReplacementRule::MultiplyDraws {
                factor: u32::MAX,
                after_first_in_own_draw_step: true,
            }
            .validate()
            .is_err()
        );

        // Reject unknown fields at both EntryRule and DrawReplacementRule levels.
        assert!(
            serde_json::from_str::<EntryRule>(
                r#"{"kind":"draw_replacement","rule":{"kind":"win_empty_library"},"extra":true}"#
            )
            .is_err()
        );
        assert!(
            serde_json::from_str::<DrawReplacementRule>(
                r#"{"kind":"dredge","mill_count":3,"extra":true}"#
            )
            .is_err()
        );
    }
}
