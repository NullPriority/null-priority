//! Pure data descriptors for permanent entry and draw-replacement rules.
//! Validation and query methods live in `np-card-program` (Wave 5: `np-program-validation`).

use np_game_types::card::{ManaColor, ManaCost};
use np_program_queries::counters::CounterKind;
use np_program_queries::object_predicate::ObjectPredicate;
use np_program_queries::quantity::AmountExpr;
use serde::{Deserialize, Serialize};

fn default_one_u8() -> u8 {
    1
}

pub use np_program_queries::land_types::BasicLandType;
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum IntrinsicCounterType {
    Planeswalker,
    Battle,
    Saga,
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
        spec: np_program_costs::cost::KickerEntryCounterSpec,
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
        options: [np_program_queries::counters::CounterKeyword; 2],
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

