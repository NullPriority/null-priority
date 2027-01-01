//! Authored face-local cast timing and route prices, independent of issued choices.

use serde::{Deserialize, Serialize};

mod fixed_alternate;
pub use fixed_alternate::FixedAlternatePayment;
pub use fixed_alternate::bound_fixed_alternate;

use super::cost::{ExtendedManaCost, ObjectCost, SpecialManaSymbol};
use super::object_predicate::{ControllerRelation, ObjectPredicate};
use super::selected_cost::{PayerAccess, SelectedCost, SelectedOperation, SourceRelation};
use super::{AbilityKind, CardDefinition, CardLayout, CardType, Keyword, ManaColor, ManaCost};
use np_game_types::object::Zone;

pub fn printed_sneak_price(definition: &CardDefinition) -> Option<ManaCost> {
    if definition.layout != CardLayout::Single
        || definition.secondary_face.is_some()
        || definition
            .spell_ability()
            .is_none_or(|spell| spell.costs.is_some())
        || ![CardType::Creature, CardType::Instant, CardType::Sorcery]
            .into_iter()
            .any(|kind| definition.has_type(kind))
    {
        return None;
    }
    let mut terms = definition
        .abilities
        .iter()
        .filter_map(|ability| match &ability.kind {
            AbilityKind::CastPermission {
                permission: CastPermission::Sneak { mana },
            } => Some(*mana),
            _ => None,
        });
    let price = terms.next()?;
    terms.next().is_none().then_some(price)
}

/// Cast-time scope of a controller's active battlefield Cascade grant.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum CascadeGrant {
    Commander,
    Subtype { subtype: String },
    HandTypes { types: Vec<CardType> },
    ManaValue { minimum: u32 },
    ColorlessHand { minimum: u32, instances: u16 },
    FirstSpell,
    FirstFromExile,
    FirstTreasureFunded,
}

impl CascadeGrant {
    pub const fn instances(&self) -> u16 {
        match self {
            Self::ColorlessHand { instances, .. } => *instances,
            _ => 1,
        }
    }

    pub fn validate(&self) -> bool {
        match self {
            Self::Subtype { subtype } => crate::vocabulary::CREATURE_SUBTYPES.binary_search(&subtype.as_str()).is_ok(),
            Self::HandTypes { types } => matches!(types.as_slice(),
                [CardType::Instant, CardType::Sorcery] | [CardType::Enchantment]),
            Self::ManaValue { minimum } => *minimum > 0,
            Self::ColorlessHand { minimum, instances } => *minimum > 0 && *instances == 2,
            Self::Commander | Self::FirstSpell | Self::FirstFromExile | Self::FirstTreasureFunded => true,
        }
    }
}

/// Public eligibility predicate for fixed-mana alternative spell costs.
#[derive(Clone, Debug, Default, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum AlternativeCastCondition {
    #[default]
    Always,
    OpponentLostLife,
    ControllerCastAnotherSpell,
    NotYourTurn,
    YourTurn,
    ControlledCommander,
    ControlsBasicLandType {
        subtype: String,
    },
    LandPair {
        basic_land_type: String,
        opponent_basic_land_type: String,
    },
    Freerunning,
    MinimumBattlefieldCreatures {
        minimum_creature_count: u32,
    },
    AtLeastFourAttackingCreatures,
    AtLeastThreeAttackingCreatures,
    ExactlyOneAttackingCreature,
    OpponentGainedLife,
    OpponentDrewThree,
    OpponentCastThreeSpells,
    OpponentCastBlueSpell,
    OpponentCreatureArrivals,
    OpponentLandArrivals,
    DamagedByTwoCreatures,
    OpponentGraveyardArrivals,
    ProwlRogue,
}

impl AlternativeCastCondition {
    /// True when this condition requires pack schema v6 or newer.
    pub const fn requires_v6(&self) -> bool {
        matches!(
            self,
            Self::ControlledCommander
                | Self::ControlsBasicLandType { .. }
                | Self::LandPair { .. }
                | Self::Freerunning
                | Self::MinimumBattlefieldCreatures { .. }
                | Self::AtLeastFourAttackingCreatures
                | Self::AtLeastThreeAttackingCreatures
                | Self::ExactlyOneAttackingCreature
                | Self::OpponentGainedLife
                | Self::OpponentDrewThree
                | Self::OpponentCastThreeSpells
                | Self::OpponentCastBlueSpell
                | Self::OpponentCreatureArrivals
                | Self::DamagedByTwoCreatures
                | Self::OpponentGraveyardArrivals
                | Self::ProwlRogue
                | Self::OpponentLandArrivals
        )
    }

    /// Validate condition-local invariants.
    pub fn validate(&self) -> Result<(), &'static str> {
        match self {
            Self::ControlsBasicLandType { subtype } => {
                let trimmed = subtype.trim();
                if trimmed.is_empty() || trimmed != subtype {
                    return Err(
                        "ControlsBasicLandType subtype must be a non-empty trimmed string",
                    );
                }
                Ok(())
            }
            Self::LandPair {
                basic_land_type,
                opponent_basic_land_type,
            } => {
                let basic_trimmed = basic_land_type.trim();
                if basic_trimmed.is_empty() || basic_trimmed != basic_land_type {
                    return Err(
                        "LandPair basic_land_type must be a non-empty trimmed string",
                    );
                }
                let opponent_trimmed = opponent_basic_land_type.trim();
                if opponent_trimmed.is_empty() || opponent_trimmed != opponent_basic_land_type {
                    return Err(
                        "LandPair opponent_basic_land_type must be a non-empty trimmed string",
                    );
                }
                Ok(())
            }
            Self::MinimumBattlefieldCreatures {
                minimum_creature_count,
            } => {
                if *minimum_creature_count == 0 {
                    return Err(
                        "MinimumBattlefieldCreatures minimum_creature_count must be positive",
                    );
                }
                Ok(())
            }
            Self::Always
            | Self::OpponentLostLife
            | Self::ControllerCastAnotherSpell
            | Self::NotYourTurn
            | Self::YourTurn
            | Self::ControlledCommander
            | Self::Freerunning
            | Self::AtLeastFourAttackingCreatures
            | Self::AtLeastThreeAttackingCreatures
            | Self::ExactlyOneAttackingCreature
            | Self::OpponentGainedLife
            | Self::OpponentDrewThree
            | Self::OpponentCastThreeSpells
            | Self::OpponentCastBlueSpell
            | Self::OpponentCreatureArrivals
            | Self::DamagedByTwoCreatures
            | Self::OpponentGraveyardArrivals
            | Self::ProwlRogue
            | Self::OpponentLandArrivals => Ok(()),
        }
    }
}

/// Public condition authorizing instant-speed casting (conditional Flash).
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum FlashCondition {
    YourTurn,
    NotYourTurn,
    OpponentTurn,
    CastAnotherSpellThisTurn,
    LifeLostThisTurn,
    ControllerPowerFour,
    OpponentControlsCreature,
}

/// Closed face-down casting / turn-up method family.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum FaceDownMethod {
    Morph,
    Megamorph,
    Disguise,
    Cloak,
}

/// Filter describing which cards may be played/cast from the top of the library.
#[derive(Clone, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case", tag = "kind", deny_unknown_fields)]
pub enum TopOfLibraryFilter {
    Any,
    Lands,
    NoncreatureOrSpider,
    Nonland,
    Spell,
    CardType {
        card_type: CardType,
    },
    Filtered {
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        types_all: Vec<CardType>,
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        types_any: Vec<CardType>,
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        subtypes_all: Vec<String>,
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        subtypes_any: Vec<String>,
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        supertypes_all: Vec<String>,
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        keywords_all: Vec<Keyword>,
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        keywords_any: Vec<Keyword>,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        allow_lands: bool,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        exclude_lands: bool,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        historic: bool,
    },
}

pub fn is_noncreature_or_spider_spell(
    types: &[CardType], subtypes: &[String], keywords: &[Keyword],
) -> bool {
    !types.contains(&CardType::Land)
        && (!types.contains(&CardType::Creature) || keywords.contains(&Keyword::Changeling)
            || subtypes.iter().any(|s| s.eq_ignore_ascii_case("spider")))
}

impl TopOfLibraryFilter {
    /// True when this filter requires pack schema v6 or newer.
    pub const fn requires_v6(&self) -> bool {
        matches!(self, Self::Filtered { .. } | Self::NoncreatureOrSpider)
    }

    /// True when this filter can authorize playing a land card from the top of the library.
    pub const fn allows_lands(&self) -> bool {
        match self {
            Self::Any
            | Self::Lands
            | Self::CardType {
                card_type: CardType::Land,
            } => true,
            Self::NoncreatureOrSpider | Self::Nonland | Self::Spell | Self::CardType { .. } => false,
            Self::Filtered {
                allow_lands,
                exclude_lands,
                ..
            } => *allow_lands && !*exclude_lands,
        }
    }

    /// Validate filter-local invariants.
    pub fn validate(&self) -> Result<(), &'static str> {
        match self {
            Self::Any | Self::Lands | Self::NoncreatureOrSpider | Self::Nonland | Self::Spell | Self::CardType { .. } => Ok(()),
            Self::Filtered {
                types_all,
                types_any,
                subtypes_all,
                subtypes_any,
                supertypes_all,
                keywords_all,
                keywords_any,
                allow_lands,
                exclude_lands,
                historic,
            } => {
                if *allow_lands && *exclude_lands {
                    return Err(
                        "TopOfLibraryFilter::Filtered cannot set both allow_lands and exclude_lands",
                    );
                }
                if types_all.is_empty()
                    && types_any.is_empty()
                    && subtypes_all.is_empty()
                    && subtypes_any.is_empty()
                    && supertypes_all.is_empty()
                    && keywords_all.is_empty()
                    && keywords_any.is_empty()
                    && !*allow_lands
                    && !*exclude_lands
                    && !*historic
                {
                    return Err(
                        "TopOfLibraryFilter::Filtered must specify at least one filter criterion",
                    );
                }
                if !is_normalized_filter_tokens(subtypes_all)
                    || !is_normalized_filter_tokens(subtypes_any)
                    || !is_normalized_filter_tokens(supertypes_all)
                {
                    return Err(
                        "TopOfLibraryFilter::Filtered string tokens must be unique non-empty trimmed lowercase strings",
                    );
                }
                Ok(())
            }
        }
    }
}

fn is_zero(value: &u32) -> bool {
    *value == 0
}

fn is_normalized_filter_tokens(values: &[String]) -> bool {
    values.iter().enumerate().all(|(idx, value)| {
        !value.is_empty()
            && value.trim() == value.as_str()
            && value.to_ascii_lowercase() == *value
            && !values[..idx].contains(value)
    })
}

/// Timing window for a printed cast-from-exile permission.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ExileCastTiming {
    Normal,
    UntilEndOfTurn,
    NextTurn,
    WhileExiled,
    MayPlayLand,
}

/// Source zone origin for a once-per-own-turn cast grant.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum SourceCastOrigin {
    Hand,
    LibraryTop,
    Graveyard,
}

/// Source zone origin for a battlefield alternative-cost cast grant.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum BattlefieldGrantOrigin {
    Any,
    Hand,
    Exile,
}

/// Turn-limited scope for a battlefield alternative-cost cast grant.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum BattlefieldGrantTurnLimitedScope {
    OwnTurnHandLife,
    OwnTurnEnchantmentLife,
    ExiledCreature,
    ExiledSpell,
    NonownedManaValueThree,
    TimeCounterLimit,
    ColorlessFromHand,
}

fn is_valid_disturb_instance_id(value: &str) -> bool {
    !value.is_empty()
        && value
            .bytes()
            .all(|byte| byte.is_ascii_alphanumeric() || matches!(byte, b':' | b'_' | b'-'))
}

/// Nonmana additional cost carried by `CastPermission::Buyback` (CR 702.27).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", tag = "kind", deny_unknown_fields)]
pub enum BuybackAdditionalCost {
    /// Selected object cost (sacrifice permanents, discard cards, etc.).
    Selected { term: SelectedCost },
    /// Fixed positive amount of life.
    LifePayment { amount: u32 },
    /// Discard a fixed positive number of cards at random from the payer's hand.
    RandomDiscard { count: u16 },
}

impl BuybackAdditionalCost {
    pub fn validate(&self) -> Result<(), &'static str> {
        match self {
            Self::Selected { term } => term
                .validate()
                .map_err(|_| "Buyback selected additional cost is invalid"),
            Self::LifePayment { amount: 0 } => {
                Err("Buyback life payment must be at least 1")
            }
            Self::LifePayment { .. } => Ok(()),
            Self::RandomDiscard { count: 0 } => {
                Err("Buyback random discard count must be at least 1")
            }
            Self::RandomDiscard { .. } => Ok(()),
        }
    }

    /// Lower to the shared `ObjectCost` representation when one exists.
    /// `RandomDiscard` has no `ObjectCost` variant yet and is handled directly.
    pub fn to_object_cost(&self) -> Option<ObjectCost> {
        match self {
            Self::Selected { term } => Some(ObjectCost::Selected { term: term.clone() }),
            Self::LifePayment { amount } => Some(ObjectCost::LifePayment { amount: *amount }),
            Self::RandomDiscard { .. } => None,
        }
    }
}

/// Nonmana additional cost carried by `CastPermission::Morph` (CR 702.37).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", tag = "kind", deny_unknown_fields)]
pub enum MorphAdditionalCost {
    /// Selected object cost (discard cards from hand, return controlled permanents to owner's hand, etc.).
    Selected { term: SelectedCost },
    /// Fixed positive amount of life.
    LifePayment { amount: u32 },
    /// Reveal a fixed positive number of cards from the payer's hand matching an optional predicate.
    RevealFromHand {
        count: u16,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        predicate: Option<ObjectPredicate>,
    },
}

impl MorphAdditionalCost {
    pub fn validate(&self) -> Result<(), &'static str> {
        match self {
            Self::Selected { term } => term
                .validate()
                .map_err(|_| "Morph selected additional cost is invalid"),
            Self::LifePayment { amount: 0 } => {
                Err("Morph life payment must be at least 1")
            }
            Self::LifePayment { .. } => Ok(()),
            Self::RevealFromHand { count: 0, .. } => {
                Err("Morph reveal count must be at least 1")
            }
            Self::RevealFromHand {
                predicate: Some(predicate),
                ..
            } => {
                predicate
                    .validate()
                    .map_err(|_| "Morph reveal predicate is invalid")?;
                if predicate.zones != [Zone::Hand]
                    || predicate.controller != ControllerRelation::Any
                    || predicate.exclude_source
                {
                    return Err("Morph reveal predicate must scope to Zone::Hand without controller or source exclusion");
                }
                Ok(())
            }
            Self::RevealFromHand {
                predicate: None, ..
            } => Ok(()),
        }
    }

    /// Lower to the shared `ObjectCost` representation when one exists.
    /// `RevealFromHand` has no `ObjectCost` variant yet and is handled directly.
    pub fn to_object_cost(&self) -> Option<ObjectCost> {
        match self {
            Self::Selected { term } => Some(ObjectCost::Selected { term: term.clone() }),
            Self::LifePayment { amount } => Some(ObjectCost::LifePayment { amount: *amount }),
            Self::RevealFromHand { .. } => None,
        }
    }
}

/// Registered as a typed sibling of the normal authored spell body.
///
/// Note: `CastPermission` intentionally omits `Ord`/`PartialOrd` because
/// `ManaCost` does not implement `Ord`/`PartialOrd`.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", tag = "kind", deny_unknown_fields)]
pub enum CastPermission {
    PrintedFlash,
    FlashWithCondition {
        condition: FlashCondition,
    },
    ClassicFlashCleanup,
    ManaSurchargeFlash {
        mana: ManaCost,
    },
    TapPermanentsFlash {
        count: u16,
        permanent_types: Vec<CardType>,
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        keywords_all: Vec<Keyword>,
    },
    CommanderTargetFlash,
    CannotBeCountered,
    Flashback {
        mana: ManaCost,
        #[serde(default, skip_serializing_if = "is_zero")]
        life_payment: u32,
    },
    CommanderFlashback { mana: ManaCost },
    Escape {
        mana: ManaCost,
        exile_other_count: u16,
    },
    Evoke {
        mana: ManaCost,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        extended_mana: Option<ExtendedManaCost>,
    },
    Sneak {
        mana: ManaCost,
    },
    Bestow {
        mana: ManaCost,
    },
    Madness {
        mana: ManaCost,
    },
    Spectacle {
        mana: ManaCost,
    },
    Foretell {
        mana: ManaCost,
    },
    Plot {
        mana: ManaCost,
    },
    Warp {
        mana: ManaCost,
    },
    Miracle {
        mana: ManaCost,
        x_units: u8,
    },
    Suspend {
        mana: ManaCost,
        time_counters: u16,
    },
    Buyback {
        mana: ManaCost,
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        additional_costs: Vec<BuybackAdditionalCost>,
    },
    Dash {
        mana: ManaCost,
    },
    Blitz {
        mana: ManaCost,
    },
    Retrace,
    JumpStart,
    Rebound,
    Aftermath,
    Mayhem {
        #[serde(default, skip_serializing_if = "Option::is_none")]
        mana: Option<ManaCost>,
    },
    Convoke,
    Delve,
    Improvise,
    Assist,
    Affinity {
        quality: String,
        predicate: ObjectPredicate,
    },
    Emerge {
        mana: ManaCost,
        sacrifice_type: CardType,
    },
    Morph {
        mana: ManaCost,
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        additional_costs: Vec<MorphAdditionalCost>,
    },
    Megamorph {
        mana: ManaCost,
    },
    Disguise {
        mana: ManaCost,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        extended_mana: Option<ExtendedManaCost>,
    },
    Cloak {
        mana: ManaCost,
    },
    Prototype {
        mana: ManaCost,
        power: i32,
        toughness: i32,
        colors: Vec<ManaColor>,
    },
    Mutate {
        mana: ManaCost,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        extended_mana: Option<ExtendedManaCost>,
    },
    BeamMeUp {
        mana: ManaCost,
    },
    Harmonize {
        mana: ManaCost,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        announced_x: bool,
    },
    Offering {
        subtype: String,
    },
    Disturb {
        mana: ManaCost,
        front_face: String,
        back_face: String,
        instance_id: String,
    },
    Impending {
        mana: ManaCost,
        time_counters: u16,
    },
    EvokeHandExile {
        mana: ManaCost,
        exile_hand_color: ManaColor,
    },
    SourceOnceOwnTurn {
        origins: Vec<SourceCastOrigin>,
        predicates_any: Vec<ObjectPredicate>,
        without_mana_cost: bool,
    },
    BattlefieldAltCostGrant {
        mana: ManaCost,
        origin: BattlefieldGrantOrigin,
        predicate: ObjectPredicate,
        without_mana_cost: bool,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        turn_limited_scope: Option<BattlefieldGrantTurnLimitedScope>,
    },
    PlayFromTopOfLibrary {
        filter: TopOfLibraryFilter,
    },
    CastFromExile {
        timing: ExileCastTiming,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        mana: Option<ManaCost>,
    },
    AlternativeFixedMana {
        mana: ManaCost,
        #[serde(default)]
        condition: AlternativeCastCondition,
    },
    AlternativeFixedPayment {
        condition: AlternativeCastCondition,
        payment: FixedAlternatePayment,
    },
    AlternateCostWithObjectCost {
        mana: ManaCost,
        object_cost: SelectedCost,
        #[serde(default)]
        condition: AlternativeCastCondition,
    },
    /// Conditional timing never grants permission to cast from a new zone.
    FlashIf { condition: Box<super::quantity::PublicCondition> },
    /// Printed price and ordinary timing, from the owner's graveyard only.
    GraveyardIf { condition: Box<super::quantity::PublicCondition> },
    GraveyardAfterDifferentNameDeath,
    GraveyardDiscard { count: u16 },
    GraveyardPaid {
        mana: Option<ManaCost>,
        life: u32,
        selected: Option<SelectedCost>,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        creature_surcharge: bool,
    },
    PrintedPublicZones {
        zones: Vec<Zone>,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        requires_max_speed: bool,
    },
    RestrictedWindow {
        window: CastRestriction,
    },
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CombatWindowTurn {
    Any,
    Controller,
    Opponent,
}

/// A printed prohibition constrains, but does not grant, ordinary timing.
#[derive(Clone, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case", tag = "kind", deny_unknown_fields)]
pub enum CastRestriction {
    DeclareAttackers { require_attacked: bool },
    OpponentTurn,
    DuringOpponentUpkeep,
    AfterOpponentUpkeep,
    ControllerTurn,
    CombatWindow { turn: CombatWindowTurn },
    CombatBeforeBlockers,
    CombatAfterBlockers,
    DeclareBlockersStep,
    FirstCombatBeforeAttackers,
    AnyCreatureDiedThisTurn,
    ControllerSpellCastThisTurn {
        color: Option<ManaColor>,
        amount: u8,
    },
    OpponentLostLifeThisTurn { amount: u32 },
    ExcludeFirstOwnTurns { max_excluded: u8 },
    ControllerControlsBattlefieldSubtype { subtype: String, amount: u8 },
    ControllerControlsBattlefieldSnowLand { amount: u8 },
}

/// Only stable, controller-scoped, public counts have a cast-time owner.
/// Exact stable public predicates admitted for a spell that gains Flash itself.
pub fn conditional_flash_keyword_supported(condition: &super::quantity::PublicCondition) -> bool {
    use super::quantity::{ConditionSubject, PublicCondition, QueryDomain, QueryReduction, TurnMetric, ZoneScope};
    let PublicCondition::QuantityAtLeast { subject: ConditionSubject::Source, quantity, minimum } = condition
        else { return false };
    match (&quantity.domain, quantity.reduction, *minimum) {
        (QueryDomain::Battlefield, QueryReduction::Count, 1) => {
            let [subtype] = quantity.predicate.subtypes_all.as_slice() else { return false };
            let types_all = if super::land_type_override::is_land_subtype_token(subtype) {
                vec![CardType::Land]
            } else {
                Vec::new()
            };
            quantity.predicate == ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                types_all,
                subtypes_all: vec![subtype.clone()],
                ..ObjectPredicate::default()
            }
        }
        (QueryDomain::TurnHistory(TurnMetric::CommittedCrime { scope: ZoneScope::Controller }),
            QueryReduction::Count, 1) => quantity.predicate == ObjectPredicate::default(),
        (QueryDomain::Graveyard { scope: ZoneScope::Controller }, QueryReduction::DistinctManaValues, 5) =>
            quantity.predicate == ObjectPredicate {
                zones: vec![Zone::Graveyard], token: Some(false), ..ObjectPredicate::default()
            },
        _ => false,
    }
}

fn validate_cast_condition(
    condition: &super::quantity::PublicCondition,
    flash: bool,
) -> Result<(), &'static str> {
    use super::quantity::{
        ConditionSubject, PublicCondition, QueryDomain, QueryReduction, TurnMetric, ZoneScope,
    };
    condition.validate_stable().map_err(|_| "invalid public cast condition")?;
    if flash && conditional_flash_keyword_supported(condition) {
        return Ok(());
    }
    let PublicCondition::QuantityAtLeast {
        subject: ConditionSubject::Source, quantity, minimum,
    } = condition else {
        return Err("conditional casting requires a source quantity threshold");
    };
    if quantity.reduction != QueryReduction::Count || *minimum <= 0 {
        return Err("conditional casting requires a positive count");
    }
    let predicate = &quantity.predicate;
    let supported = match &quantity.domain {
        QueryDomain::Battlefield => {
            let base = ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                ..Default::default()
            };
            (*minimum == 1 && predicate.colors_any.len() == 2
                && *predicate == ObjectPredicate {
                    colors_any: predicate.colors_any.clone(), ..base.clone()
                })
                || (*minimum == 1 && predicate.subtypes_all.len() == 1
                    && *predicate == ObjectPredicate {
                        subtypes_all: predicate.subtypes_all.clone(), ..base.clone()
                    })
                || (!flash && *minimum == 3 && predicate.subtypes_any.len() == 2
                    && *predicate == ObjectPredicate {
                        subtypes_any: predicate.subtypes_any.clone(), tapped: Some(true), ..base
                    })
        }
        QueryDomain::Graveyard { scope: ZoneScope::Controller } if flash => {
            let base = ObjectPredicate {
                zones: vec![Zone::Graveyard], token: Some(false), ..Default::default()
            };
            (*minimum == 2
                && matches!(predicate.types_any.as_slice(),
                    [CardType::Instant, CardType::Sorcery] | [CardType::Sorcery, CardType::Instant])
                && *predicate == ObjectPredicate {
                    types_any: predicate.types_any.clone(), ..base.clone()
                })
                || (*minimum == 3 && predicate.subtypes_all.len() == 1
                    && *predicate == ObjectPredicate {
                        subtypes_all: predicate.subtypes_all.clone(), ..base
                    })
        }
        QueryDomain::TurnHistory(TurnMetric::LifeGained { scope: ZoneScope::Controller }) => {
            !flash && *minimum == 1 && *predicate == ObjectPredicate::default()
        }
        _ => false,
    };
    supported.then_some(()).ok_or("unsupported conditional casting predicate")
}

impl CastPermission {
    /// True when this permission unconditionally grants instant-speed cast timing (Flash).
    pub fn grants_flash_timing(&self) -> bool {
        matches!(self, Self::PrintedFlash)
    }

    /// Return the conditional Flash predicate, if any.
    pub fn flash_condition(&self) -> Option<FlashCondition> {
        match self {
            Self::FlashWithCondition { condition } => Some(*condition),
            _ => None,
        }
    }

    /// Return the face-down casting/turn-up method, if this is a face-down permission.
    pub fn face_down_method(&self) -> Option<FaceDownMethod> {
        match self {
            Self::Morph { .. } => Some(FaceDownMethod::Morph),
            Self::Megamorph { .. } => Some(FaceDownMethod::Megamorph),
            Self::Disguise { .. } => Some(FaceDownMethod::Disguise),
            Self::Cloak { .. } => Some(FaceDownMethod::Cloak),
            _ => None,
        }
    }

    /// Return the fixed alternate mana cost carried by this permission, if any.
    pub fn alternate_mana_cost(&self) -> Option<ManaCost> {
        match self {
            Self::Flashback { mana, .. }
            | Self::CommanderFlashback { mana }
            | Self::Escape { mana, .. }
            | Self::Evoke { mana, .. }
            | Self::Sneak { mana }
            | Self::Bestow { mana }
            | Self::Madness { mana }
            | Self::Spectacle { mana }
            | Self::Foretell { mana }
            | Self::Warp { mana }
            | Self::Suspend { mana, .. }
            | Self::Miracle { mana, .. }
            | Self::Dash { mana }
            | Self::Blitz { mana }
            | Self::Emerge { mana, .. }
            | Self::Morph { mana, .. }
            | Self::Megamorph { mana }
            | Self::Disguise { mana, .. }
            | Self::Cloak { mana }
            | Self::Prototype { mana, .. }
            | Self::Mutate { mana, .. }
            | Self::BeamMeUp { mana }
            | Self::Harmonize { mana, .. }
            | Self::Disturb { mana, .. }
            | Self::Impending { mana, .. }
            | Self::EvokeHandExile { mana, .. }
            | Self::AlternativeFixedMana { mana, .. }
            | Self::AlternateCostWithObjectCost { mana, .. } => Some(*mana),
            Self::AlternativeFixedPayment { .. } => Some(ManaCost { generic: 0, colored: [0; 6] }),
            // The printed Plot price is paid for the hand special action.
            Self::Plot { .. } => Some(ManaCost { generic: 0, colored: [0; 6] }),
            Self::BattlefieldAltCostGrant {
                mana,
                without_mana_cost: false,
                ..
            } => Some(*mana),
            Self::BattlefieldAltCostGrant {
                without_mana_cost: true,
                ..
            }
            | Self::SourceOnceOwnTurn { .. } => None,
            Self::Mayhem { mana } | Self::CastFromExile { mana, .. } | Self::GraveyardPaid { mana, .. } => *mana,
            Self::PrintedFlash
            | Self::FlashWithCondition { .. }
            | Self::ClassicFlashCleanup
            | Self::ManaSurchargeFlash { .. }
            | Self::TapPermanentsFlash { .. }
            | Self::CommanderTargetFlash
            | Self::CannotBeCountered
            | Self::Buyback { .. }
            | Self::Retrace
            | Self::JumpStart
            | Self::Rebound
            | Self::Aftermath
            | Self::Convoke
            | Self::Delve
            | Self::Improvise
            | Self::Assist
            | Self::Affinity { .. }
            | Self::PlayFromTopOfLibrary { .. }
            | Self::Offering { .. }
            | Self::GraveyardDiscard { .. }
            | Self::FlashIf { .. }
            | Self::GraveyardIf { .. }
            | Self::GraveyardAfterDifferentNameDeath
            | Self::PrintedPublicZones { .. }
            | Self::RestrictedWindow { .. } => None,
        }
    }

    /// Return the extended mana component carried by this permission, if any.
    pub fn extended_mana_cost(&self) -> Option<&ExtendedManaCost> {
        match self {
            Self::Evoke { extended_mana, .. }
            | Self::Disguise { extended_mana, .. }
            | Self::Mutate { extended_mana, .. } => extended_mana.as_ref(),
            _ => None,
        }
    }

    /// Return the optional additional mana cost carried by this permission (e.g. Buyback).
    pub fn additional_mana_cost(&self) -> Option<ManaCost> {
        match self {
            Self::Buyback { mana, .. } | Self::ManaSurchargeFlash { mana } => Some(*mana),
            _ => None,
        }
    }

    /// Return the optional nonmana additional costs carried by `Buyback`.
    pub fn buyback_additional_costs(&self) -> &[BuybackAdditionalCost] {
        match self {
            Self::Buyback {
                additional_costs, ..
            } => additional_costs.as_slice(),
            _ => &[],
        }
    }

    /// Prices wired to the ordinary cast declaration and its exact receipt.
    pub fn buyback_live_price(&self) -> Option<(ManaCost, &[BuybackAdditionalCost])> {
        use BuybackAdditionalCost::{LifePayment, RandomDiscard, Selected};
        use super::selected_cost::{PayerAccess, SelectedOperation};
        let Self::Buyback { mana, additional_costs } = self else { return None };
        match additional_costs.as_slice() {
            [] | [LifePayment { .. }] | [LifePayment { .. }, RandomDiscard { count: 1 }] => {}
            [Selected { term }] if matches!((term.operation, term.access),
                (SelectedOperation::Sacrifice, PayerAccess::ControlledBattlefield)
                    | (SelectedOperation::Discard, PayerAccess::OwnHand)) => {}
            _ => return None,
        }
        additional_costs.iter().all(|cost| cost.validate().is_ok()
            && !matches!(cost, LifePayment { amount } if *amount > i32::MAX as u32))
            .then_some((*mana, additional_costs.as_slice()))
    }

    /// True when this `Buyback` permission carries any nonmana additional cost.
    pub fn has_nonmana_buyback_cost(&self) -> bool {
        !self.buyback_additional_costs().is_empty()
    }

    /// Resolve a `Buyback` spell's stack-exit destination (CR 702.27a):
    /// returns `Zone::Hand` if buyback was paid, otherwise `Zone::Graveyard`.
    pub const fn buyback_stack_exit_destination(paid_buyback: bool) -> Zone {
        if paid_buyback {
            Zone::Hand
        } else {
            Zone::Graveyard
        }
    }

    /// Return the optional nonmana additional costs carried by `Morph`.
    pub fn morph_additional_costs(&self) -> &[MorphAdditionalCost] {
        match self {
            Self::Morph {
                additional_costs, ..
            } => additional_costs.as_slice(),
            _ => &[],
        }
    }

    /// True when this `Morph` permission carries any nonmana additional cost.
    pub fn has_nonmana_morph_cost(&self) -> bool {
        !self.morph_additional_costs().is_empty()
    }

    /// One controlled tapped creature returned to its owner's hand. Other
    /// alternate object payments need their own origin and receipt checks.
    pub fn web_slinging_term(&self) -> Option<&SelectedCost> {
        let Self::AlternateCostWithObjectCost {
            object_cost,
            condition: AlternativeCastCondition::Always,
            ..
        } = self else {
            return None;
        };
        (object_cost.operation == SelectedOperation::ReturnToOwnerHand
            && object_cost.access == PayerAccess::ControlledBattlefield
            && object_cost.source_relation == SourceRelation::Eligible
            && object_cost.count == 1
            && object_cost.predicate.as_ref() == Some(&ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::Any,
                types_all: vec![CardType::Creature],
                tapped: Some(true),
                ..ObjectPredicate::default()
            }))
        .then_some(object_cost)
    }

    /// Return the matching `CastMethod` for an alternate-cost permission.
    ///
    /// Newer v6 lifecycle/payment/face-down permissions return `None` until
    /// action commit paths wire their dedicated `CastMethod` variants.
    pub fn cast_method(&self) -> Option<CastMethod> {
        match self {
            Self::GraveyardDiscard { .. } => Some(CastMethod::GraveyardDiscard),
            Self::GraveyardPaid { .. } => Some(CastMethod::GraveyardPaid),
            Self::JumpStart => Some(CastMethod::JumpStart),
            Self::Aftermath => Some(CastMethod::Aftermath),
            Self::Harmonize { .. } => Some(CastMethod::Harmonize),
            Self::Offering { .. } => Some(CastMethod::Offering),
            Self::Sneak { .. } => Some(CastMethod::Sneak),
            Self::Flashback { .. } | Self::CommanderFlashback { .. } => Some(CastMethod::Flashback),
            Self::Escape { .. } => Some(CastMethod::Escape),
            Self::Evoke { .. } | Self::EvokeHandExile { .. } => Some(CastMethod::Evoke),
            Self::Bestow { .. } => Some(CastMethod::Bestow),
            Self::Madness { .. } => Some(CastMethod::Madness),
            Self::Spectacle { .. } => Some(CastMethod::Spectacle),
            Self::Foretell { .. } => Some(CastMethod::Foretell),
            Self::Plot { .. } => Some(CastMethod::Plot),
            Self::Warp { .. } => Some(CastMethod::Warp),
            Self::AlternateCostWithObjectCost { .. } if self.web_slinging_term().is_some() => {
                Some(CastMethod::WebSlinging)
            }
            Self::AlternativeFixedMana { .. } | Self::AlternativeFixedPayment { .. } =>
                Some(CastMethod::AlternativeFixedMana),
            Self::PrintedFlash
            | Self::FlashWithCondition { .. }
            | Self::ClassicFlashCleanup
            | Self::ManaSurchargeFlash { .. }
            | Self::TapPermanentsFlash { .. }
            | Self::CommanderTargetFlash
            | Self::CannotBeCountered
            | Self::Suspend { .. }
            | Self::Miracle { .. }
            | Self::Buyback { .. }
            | Self::Dash { .. }
            | Self::Blitz { .. }
            | Self::Retrace
            | Self::Rebound
            | Self::Mayhem { .. }
            | Self::Convoke
            | Self::Delve
            | Self::Improvise
            | Self::Assist
            | Self::Affinity { .. }
            | Self::Emerge { .. }
            | Self::Morph { .. }
            | Self::Megamorph { .. }
            | Self::Disguise { .. }
            | Self::Cloak { .. }
            | Self::Prototype { .. }
            | Self::Mutate { .. }
            | Self::BeamMeUp { .. }
            | Self::Disturb { .. }
            | Self::Impending { .. }
            | Self::SourceOnceOwnTurn { .. }
            | Self::BattlefieldAltCostGrant { .. }
            | Self::PlayFromTopOfLibrary { .. }
            | Self::CastFromExile { .. }
            | Self::AlternateCostWithObjectCost { .. }
            | Self::FlashIf { .. }
            | Self::GraveyardIf { .. }
            | Self::GraveyardAfterDifferentNameDeath
            | Self::PrintedPublicZones { .. }
            | Self::RestrictedWindow { .. } => None,
        }
    }

    /// True when this permission authorizes casting from the owner's graveyard.
    pub fn is_graveyard_permission(&self) -> bool {
        matches!(
            self,
            Self::GraveyardIf { .. }
                | Self::GraveyardAfterDifferentNameDeath
                | Self::GraveyardDiscard { .. }
                | Self::GraveyardPaid { .. }
                | Self::Flashback { .. }
                | Self::CommanderFlashback { .. }
                | Self::Escape { .. }
                | Self::Retrace
                | Self::JumpStart
                | Self::Aftermath
                | Self::Mayhem { .. }
                | Self::BeamMeUp { .. }
                | Self::Harmonize { .. }
                | Self::Disturb { .. }
        )
    }

    /// True when this permission belongs to an exile-origin cast lifecycle.
    pub fn is_exile_permission(&self) -> bool {
        matches!(
            self,
            Self::Madness { .. }
                | Self::Foretell { .. }
                | Self::Plot { .. }
                | Self::Suspend { .. }
                | Self::Miracle { .. }
                | Self::Rebound
                | Self::CastFromExile { .. }
                | Self::BattlefieldAltCostGrant {
                    origin: BattlefieldGrantOrigin::Exile,
                    ..
                }
        )
    }

    /// True when this permission is a casting-payment keyword or Affinity reduction.
    pub fn is_payment_keyword(&self) -> bool {
        matches!(
            self,
            Self::Convoke | Self::Delve | Self::Improvise | Self::Assist | Self::Affinity { .. }
        )
    }

    /// True when this permission defines a face-down cast/turn-up route.
    pub fn is_face_down_permission(&self) -> bool {
        self.face_down_method().is_some()
    }

    /// True when this permission strictly enforces a non-reducible colored-mana floor.
    pub fn requires_colored_floor(&self) -> bool {
        self.alternate_mana_cost().is_some()
    }

    /// True when the permission's alternate or additional mana cost carries any
    /// colored mana pip (W/U/B/R/G/C) that generic cost reductions cannot pay.
    pub fn has_colored_mana_floor(&self) -> bool {
        self.alternate_mana_cost()
            .into_iter()
            .chain(self.additional_mana_cost())
            .any(|mana| mana.colored != [0; 6])
            || self
                .extended_mana_cost()
                .is_some_and(|ext| !ext.symbols.is_empty())
    }

    /// True when this permission defines a hand-origin alternate route or
    /// alternate-cost modifier (Evoke, Bestow, Warp, Dash, Blitz, Spectacle,
    /// Emerge, fixed alternate mana).
    pub const fn is_hand_alternate_route(&self) -> bool {
        matches!(
            self,
            Self::Evoke { .. }
                | Self::EvokeHandExile { .. }
                | Self::Offering { .. }
                | Self::Impending { .. }
                | Self::Sneak { .. }
                | Self::Bestow { .. }
                | Self::Warp { .. }
                | Self::Dash { .. }
                | Self::Blitz { .. }
                | Self::Spectacle { .. }
                | Self::Emerge { .. }
                | Self::Prototype { .. }
                | Self::Mutate { .. }
                | Self::AlternativeFixedMana { .. }
                | Self::AlternativeFixedPayment { .. }
                | Self::AlternateCostWithObjectCost { .. }
        )
    }

    /// True when this permission adds an optional or required extra payment on
    /// top of casting the spell (`Buyback`, `Retrace`, `JumpStart`).
    pub const fn is_additional_cost_modifier(&self) -> bool {
        matches!(self, Self::Buyback { .. } | Self::Retrace | Self::JumpStart)
    }

    /// True when casting via this permission redirects the spell or permanent
    /// to exile as part of its printed keyword lifecycle.
    pub const fn is_exile_on_resolution_or_leave(&self) -> bool {
        matches!(
            self,
            Self::Flashback { .. } | Self::CommanderFlashback { .. }
                | Self::JumpStart
                | Self::Aftermath
                | Self::Harmonize { .. }
                | Self::Rebound
                | Self::Warp { .. }
        )
    }

    /// For payment/reduction keywords, return `Some(true)` if only generic mana
    /// may be reduced, `Some(false)` if colored mana may also be paid (`Convoke`),
    /// or `None` for non-payment permissions.
    pub const fn payment_keyword_reduces_generic_only(&self) -> Option<bool> {
        match self {
            Self::Convoke => Some(false),
            Self::Delve | Self::Improvise | Self::Assist | Self::Affinity { .. } => Some(true),
            _ => None,
        }
    }

    /// Return the public eligibility condition for conditional alternate-cost
    /// permissions (`Spectacle`, `AlternativeFixedMana`, `AlternateCostWithObjectCost`).
    pub fn alternative_cast_condition(&self) -> Option<AlternativeCastCondition> {
        match self {
            Self::Spectacle { .. } => Some(AlternativeCastCondition::OpponentLostLife),
            Self::AlternativeFixedMana { condition, .. }
            | Self::AlternativeFixedPayment { condition, .. }
            | Self::AlternateCostWithObjectCost { condition, .. } => Some(condition.clone()),
            _ => None,
        }
    }

    /// Return the printed public source zones for `PrintedPublicZones`.
    pub fn printed_public_zones(&self) -> Option<&[Zone]> {
        match self {
            Self::PrintedPublicZones { zones, .. } => Some(zones.as_slice()),
            _ => None,
        }
    }

    /// Return the normalized quality label and battlefield predicate for `Affinity`.
    pub fn affinity_predicate(&self) -> Option<(&str, &ObjectPredicate)> {
        match self {
            Self::Affinity { quality, predicate } => Some((quality.as_str(), predicate)),
            _ => None,
        }
    }

    /// Return the sacrifice permanent card type for `Emerge`.
    pub const fn emerge_sacrifice_type(&self) -> Option<CardType> {
        match self {
            Self::Emerge { sacrifice_type, .. } => Some(*sacrifice_type),
            _ => None,
        }
    }

    /// Return the additional life payment required by `Flashback`, or `0` otherwise.
    pub const fn flashback_life_payment(&self) -> u32 {
        match self {
            Self::Flashback { life_payment, .. } => *life_payment,
            _ => 0,
        }
    }

    /// Return the initial time counter count for `Suspend`.
    pub const fn suspend_time_counters(&self) -> Option<u16> {
        match self {
            Self::Suspend { time_counters, .. } => Some(*time_counters),
            _ => None,
        }
    }

    /// Return the canonical lowercase keyword label matching lowering, if any.
    pub const fn keyword_name(&self) -> Option<&'static str> {
        match self {
            Self::PrintedFlash => Some("flash"),
            Self::Flashback { .. } | Self::CommanderFlashback { .. } => Some("flashback"),
            Self::Escape { .. } => Some("escape"),
            Self::Evoke { .. } => Some("evoke"),
            Self::Sneak { .. } => Some("sneak"),
            Self::Bestow { .. } => Some("bestow"),
            Self::Madness { .. } => Some("madness"),
            Self::Spectacle { .. } => Some("spectacle"),
            Self::Foretell { .. } => Some("foretell"),
            Self::Plot { .. } => Some("plot"),
            Self::Warp { .. } => Some("warp"),
            Self::Suspend { .. } => Some("suspend"),
            Self::Miracle { .. } => Some("miracle"),
            Self::Buyback { .. } => Some("buyback"),
            Self::Dash { .. } => Some("dash"),
            Self::Blitz { .. } => Some("blitz"),
            Self::Retrace => Some("retrace"),
            Self::JumpStart => Some("jump-start"),
            Self::Rebound => Some("rebound"),
            Self::Aftermath => Some("aftermath"),
            Self::Mayhem { .. } => Some("mayhem"),
            Self::Convoke => Some("convoke"),
            Self::Delve => Some("delve"),
            Self::Improvise => Some("improvise"),
            Self::Assist => Some("assist"),
            Self::Affinity { .. } => Some("affinity"),
            Self::Emerge { .. } => Some("emerge"),
            Self::Morph { .. } => Some("morph"),
            Self::Megamorph { .. } => Some("megamorph"),
            Self::Disguise { .. } => Some("disguise"),
            Self::Cloak { .. } => Some("cloak"),
            Self::Prototype { .. } => Some("prototype"),
            Self::Mutate { .. } => Some("mutate"),
            Self::BeamMeUp { .. } => Some("beam me up"),
            Self::Harmonize { .. } => Some("harmonize"),
            Self::Offering { .. } => Some("offering"),
            Self::Disturb { .. } => Some("disturb"),
            Self::Impending { .. } => Some("impending"),
            Self::EvokeHandExile { .. } => Some("evoke"),
            Self::FlashWithCondition { .. }
            | Self::ClassicFlashCleanup
            | Self::ManaSurchargeFlash { .. }
            | Self::TapPermanentsFlash { .. }
            | Self::CommanderTargetFlash
            | Self::CannotBeCountered
            | Self::SourceOnceOwnTurn { .. }
            | Self::BattlefieldAltCostGrant { .. }
            | Self::PlayFromTopOfLibrary { .. }
            | Self::CastFromExile { .. }
            | Self::AlternativeFixedMana { .. }
            | Self::AlternativeFixedPayment { .. }
            | Self::AlternateCostWithObjectCost { .. }
            | Self::GraveyardDiscard { .. }
            | Self::GraveyardPaid { .. }
            | Self::FlashIf { .. }
            | Self::GraveyardIf { .. }
            | Self::GraveyardAfterDifferentNameDeath
            | Self::PrintedPublicZones { .. }
            | Self::RestrictedWindow { .. } => None,
        }
    }

    /// True when this permission can authorize or modify casting from `zone`.
    pub fn can_cast_from_zone(&self, zone: Zone) -> bool {
        match self {
            Self::GraveyardIf { .. } | Self::GraveyardAfterDifferentNameDeath => zone == Zone::Graveyard,
            Self::FlashIf { .. } => zone == Zone::Hand,
            Self::PrintedPublicZones { zones, .. } => zones.contains(&zone),
            Self::PlayFromTopOfLibrary { .. } => zone == Zone::Library,
            Self::GraveyardDiscard { .. }
            | Self::GraveyardPaid { .. }
            | Self::Flashback { .. }
            | Self::CommanderFlashback { .. }
            | Self::Escape { .. }
            | Self::Retrace
            | Self::JumpStart
            | Self::Aftermath
            | Self::Mayhem { .. }
            | Self::BeamMeUp { .. }
            | Self::Harmonize { .. }
            | Self::Disturb { .. } => zone == Zone::Graveyard,
            Self::SourceOnceOwnTurn { origins, .. } => origins.iter().any(|origin| {
                matches!(
                    (origin, zone),
                    (SourceCastOrigin::Hand, Zone::Hand)
                        | (SourceCastOrigin::LibraryTop, Zone::Library)
                        | (SourceCastOrigin::Graveyard, Zone::Graveyard)
                )
            }),
            Self::BattlefieldAltCostGrant { origin, .. } => match origin {
                BattlefieldGrantOrigin::Any => true,
                BattlefieldGrantOrigin::Hand => zone == Zone::Hand,
                BattlefieldGrantOrigin::Exile => zone == Zone::Exile,
            },
            Self::Madness { .. }
            | Self::Foretell { .. }
            | Self::Plot { .. }
            | Self::Suspend { .. }
            | Self::Miracle { .. }
            | Self::CastFromExile { .. } => zone == Zone::Exile,
            Self::Rebound => matches!(zone, Zone::Hand | Zone::Exile),
            Self::PrintedFlash
            | Self::FlashWithCondition { .. }
            | Self::ClassicFlashCleanup
            | Self::ManaSurchargeFlash { .. }
            | Self::TapPermanentsFlash { .. }
            | Self::CommanderTargetFlash
            | Self::CannotBeCountered
            | Self::Evoke { .. }
            | Self::EvokeHandExile { .. }
            | Self::Impending { .. }
            | Self::Sneak { .. }
            | Self::Bestow { .. }
            | Self::Spectacle { .. }
            | Self::Warp { .. }
            | Self::Buyback { .. }
            | Self::Dash { .. }
            | Self::Blitz { .. }
            | Self::Convoke
            | Self::Delve
            | Self::Improvise
            | Self::Assist
            | Self::Affinity { .. }
            | Self::Emerge { .. }
            | Self::Morph { .. }
            | Self::Megamorph { .. }
            | Self::Disguise { .. }
            | Self::Cloak { .. }
            | Self::Prototype { .. }
            | Self::Mutate { .. }
            | Self::Offering { .. }
            | Self::AlternativeFixedMana { .. }
            | Self::AlternativeFixedPayment { .. }
            | Self::AlternateCostWithObjectCost { .. }
            | Self::RestrictedWindow { .. } => zone == Zone::Hand,
        }
    }

    /// True when this permission requires pack schema v6 or newer.
    pub const fn requires_v6(&self) -> bool {
        match self {
            Self::PrintedPublicZones { requires_max_speed: true, .. } => true,
            Self::PrintedFlash
            | Self::Escape { .. }
            | Self::PrintedPublicZones { .. } => false,
            Self::FlashIf { .. } | Self::GraveyardIf { .. }
            | Self::GraveyardAfterDifferentNameDeath => true,
            Self::GraveyardDiscard { .. } | Self::GraveyardPaid { .. } => true,
            Self::Flashback { life_payment, .. } => *life_payment > 0,
            Self::CommanderFlashback { .. } => true,
            Self::FlashWithCondition { .. }
            | Self::ClassicFlashCleanup
            | Self::ManaSurchargeFlash { .. }
            | Self::TapPermanentsFlash { .. }
            | Self::CommanderTargetFlash
            | Self::CannotBeCountered
            | Self::Evoke { .. }
            | Self::Sneak { .. }
            | Self::Bestow { .. }
            | Self::Madness { .. }
            | Self::Spectacle { .. }
            | Self::Foretell { .. }
            | Self::Plot { .. }
            | Self::Warp { .. }
            | Self::Suspend { .. }
            | Self::Miracle { .. }
            | Self::Buyback { .. }
            | Self::Dash { .. }
            | Self::Blitz { .. }
            | Self::Retrace
            | Self::JumpStart
            | Self::Rebound
            | Self::Aftermath
            | Self::Mayhem { .. }
            | Self::Convoke
            | Self::Delve
            | Self::Improvise
            | Self::Assist
            | Self::Affinity { .. }
            | Self::Emerge { .. }
            | Self::Morph { .. }
            | Self::Megamorph { .. }
            | Self::Disguise { .. }
            | Self::Cloak { .. }
            | Self::Prototype { .. }
            | Self::Mutate { .. }
            | Self::BeamMeUp { .. }
            | Self::Harmonize { .. }
            | Self::Offering { .. }
            | Self::Disturb { .. }
            | Self::Impending { .. }
            | Self::EvokeHandExile { .. }
            | Self::SourceOnceOwnTurn { .. }
            | Self::BattlefieldAltCostGrant { .. }
            | Self::PlayFromTopOfLibrary { .. }
            | Self::CastFromExile { .. }
            | Self::AlternativeFixedMana { .. }
            | Self::AlternativeFixedPayment { .. }
            | Self::AlternateCostWithObjectCost { .. }
            | Self::RestrictedWindow { .. } => true,
        }
    }

    /// Construct and verify the exact Escape graveyard-exile operand (CR 702.138a)
    /// using `SelectedCost::is_escape_graveyard_exile`.
    pub fn escape_exile_term(&self) -> Option<SelectedCost> {
        match self {
            Self::Escape {
                exile_other_count, ..
            } => {
                let term = escape_selected_cost(*exile_other_count);
                term.is_escape_graveyard_exile().then_some(term)
            }
            _ => None,
        }
    }

    pub fn validate(&self) -> Result<(), &'static str> {
        match self {
            Self::Escape {
                exile_other_count, ..
            } => escape_selected_cost(*exile_other_count)
                .validate_escape_exile()
                .map_err(|_| {
                    "Escape requires a positive count of other own graveyard cards to exile"
                }),
            Self::Miracle { x_units: 2.., .. } => Err("unsupported Miracle X multiplicity"),
            Self::Suspend {
                time_counters: 0, ..
            } => Err("Suspend requires a positive time counter count"),
            Self::Affinity { quality, predicate } => {
                if quality.is_empty()
                    || quality.trim() != quality
                    || quality.to_ascii_lowercase() != *quality
                {
                    return Err("Affinity quality must be a nonempty normalized lowercase string");
                }
                predicate
                    .validate()
                    .map_err(|_| "Affinity predicate is invalid")?;
                if predicate.zones.as_slice() != [Zone::Battlefield]
                    || predicate.controller != ControllerRelation::ContextController
                    || predicate.exclude_source
                    || predicate.power.is_some()
                {
                    return Err(
                        "Affinity requires a controller-scoped battlefield characteristic predicate",
                    );
                }
                Ok(())
            }
            Self::Emerge { sacrifice_type, .. } => {
                if !matches!(sacrifice_type, CardType::Creature | CardType::Artifact) {
                    return Err("Emerge sacrifice type must be creature or artifact");
                }
                Ok(())
            }
            Self::AlternateCostWithObjectCost {
                object_cost,
                condition,
                ..
            } => {
                condition.validate()?;
                object_cost
                    .validate()
                    .map_err(|_| "Alternate cost object operand is invalid")
            }
            Self::FlashIf { condition } => validate_cast_condition(condition, true),
            Self::GraveyardIf { condition } => validate_cast_condition(condition, false),
            Self::GraveyardAfterDifferentNameDeath => Ok(()),
            Self::GraveyardPaid { mana, life, selected, creature_surcharge }
                if mana.is_some() || *life > 0 || selected.is_some() || *creature_surcharge => {
                if *life > i32::MAX as u32
                    || *creature_surcharge && (mana.is_some() || *life != 0 || selected.is_some())
                    || selected.as_ref().is_some_and(|term|
                        term.source_relation != SourceRelation::Another
                        || !matches!(term.operation, SelectedOperation::Sacrifice
                            | SelectedOperation::Discard | SelectedOperation::Exile)
                        || term.validate().is_err())
                {
                    return Err("Invalid selected graveyard payment");
                }
                Ok(())
            }
            Self::GraveyardPaid { .. } => Err("Missing graveyard payment"),
            Self::GraveyardDiscard { count: 1 | 2 } => Ok(()),
            Self::GraveyardDiscard { .. } => Err("Graveyard discard requires one or two cards"),
            Self::AlternativeFixedMana { condition, .. } => condition.validate(),
            Self::AlternativeFixedPayment { condition, payment } => payment.validate(condition),
            Self::CastFromExile { timing, mana }
                if *timing == ExileCastTiming::MayPlayLand && mana.is_some() =>
            {
                Err("MayPlayLand exile permission cannot carry a mana cost")
            }
            Self::PrintedPublicZones { zones, requires_max_speed: true }
                if zones != &[Zone::Graveyard] =>
            {
                Err("Max speed public casting requires its own graveyard")
            }
            Self::PrintedPublicZones { zones, .. }
                if !matches!(
                    zones.as_slice(),
                    [Zone::Exile] | [Zone::Graveyard] | [Zone::Exile, Zone::Graveyard]
                ) =>
            {
                Err("Printed public casting needs exact unique public source zones")
            }
            Self::Evoke { extended_mana, .. } => {
                if let Some(ext) = extended_mana {
                    ext.validate()
                        .map_err(|_| "Evoke extended mana cost is invalid")?;
                    if ext.is_empty() || ext.x_count != 0 {
                        return Err("Evoke extended mana cost must contain only hybrid symbols");
                    }
                    if !ext.symbols.iter().all(|sym| {
                        matches!(sym, SpecialManaSymbol::Hybrid { left, right } if left != right)
                    }) {
                        return Err(
                            "Evoke extended mana cost must contain only distinct-color hybrid symbols",
                        );
                    }
                }
                Ok(())
            }
            Self::Disguise { extended_mana, .. } => {
                if let Some(ext) = extended_mana {
                    ext.validate()
                        .map_err(|_| "Disguise extended mana cost is invalid")?;
                    if ext.is_empty() {
                        return Err("Disguise extended mana cost must be non-empty when present");
                    }
                    if !ext
                        .symbols
                        .iter()
                        .all(|sym| matches!(sym, SpecialManaSymbol::Hybrid { .. }))
                    {
                        return Err(
                            "Disguise extended mana cost must contain only hybrid or X symbols",
                        );
                    }
                }
                Ok(())
            }
            Self::Prototype { mana, colors, .. } => {
                if colors.is_empty() {
                    return Err("Prototype requires at least one color");
                }
                if colors.contains(&ManaColor::Colorless) {
                    return Err("Prototype colors cannot include colorless");
                }
                if colors
                    .iter()
                    .enumerate()
                    .any(|(idx, color)| colors[..idx].contains(color))
                {
                    return Err("Prototype colors must be unique");
                }
                if mana.generic == 0 && mana.colored == [0; 6] {
                    return Err("Prototype requires a non-zero mana cost");
                }
                Ok(())
            }
            Self::Mutate {
                mana,
                extended_mana,
            } => {
                if let Some(ext) = extended_mana {
                    ext.validate()
                        .map_err(|_| "Mutate extended mana cost is invalid")?;
                    if ext.is_empty() {
                        return Err("Mutate extended mana cost must be non-empty when present");
                    }
                    if !ext
                        .symbols
                        .iter()
                        .all(|sym| matches!(sym, SpecialManaSymbol::Hybrid { .. }))
                    {
                        return Err(
                            "Mutate extended mana cost must contain only hybrid or X symbols",
                        );
                    }
                } else if mana.generic == 0 && mana.colored == [0; 6] {
                    return Err("Mutate requires a non-zero mana cost");
                }
                Ok(())
            }
            Self::Offering { subtype } => {
                if crate::vocabulary::CREATURE_SUBTYPES.binary_search(&subtype.as_str()).is_err()
                {
                    return Err("Offering requires a canonical creature subtype");
                }
                Ok(())
            }
            Self::Disturb {
                front_face,
                back_face,
                instance_id,
                ..
            } => {
                if front_face.is_empty()
                    || front_face.trim() != front_face
                    || back_face.is_empty()
                    || back_face.trim() != back_face
                    || front_face == back_face
                {
                    return Err(
                        "Disturb requires distinct non-empty trimmed front_face and back_face names",
                    );
                }
                if !is_valid_disturb_instance_id(instance_id) {
                    return Err("Disturb instance_id is invalid");
                }
                Ok(())
            }
            Self::Impending {
                time_counters: 0, ..
            } => Err("Impending requires a positive time counter count"),
            Self::EvokeHandExile {
                exile_hand_color, ..
            } => {
                if *exile_hand_color == ManaColor::Colorless {
                    return Err("EvokeHandExile exile_hand_color must be one of W/U/B/R/G");
                }
                Ok(())
            }
            Self::SourceOnceOwnTurn {
                origins,
                predicates_any,
                ..
            } => {
                if origins.is_empty() {
                    return Err("SourceOnceOwnTurn origins must be non-empty");
                }
                if origins
                    .iter()
                    .enumerate()
                    .any(|(idx, origin)| origins[..idx].contains(origin))
                {
                    return Err("SourceOnceOwnTurn origins must be unique");
                }
                if predicates_any.is_empty() {
                    return Err("SourceOnceOwnTurn predicates_any must be non-empty");
                }
                for predicate in predicates_any {
                    predicate
                        .validate()
                        .map_err(|_| "SourceOnceOwnTurn predicate is invalid")?;
                }
                Ok(())
            }
            Self::BattlefieldAltCostGrant {
                mana,
                predicate,
                without_mana_cost,
                ..
            } => {
                if *without_mana_cost && (mana.generic != 0 || mana.colored != [0; 6]) {
                    return Err(
                        "BattlefieldAltCostGrant cannot combine without_mana_cost with nonzero mana",
                    );
                }
                predicate
                    .validate()
                    .map_err(|_| "BattlefieldAltCostGrant predicate is invalid")
            }
            Self::PlayFromTopOfLibrary { filter } => filter.validate(),
            Self::ManaSurchargeFlash { mana } => {
                if mana.generic == 0 && mana.colored == [0; 6] {
                    Err("ManaSurchargeFlash requires a nonzero mana surcharge")
                } else {
                    Ok(())
                }
            }
            Self::TapPermanentsFlash {
                count,
                permanent_types,
                ..
            } => {
                if *count == 0 || permanent_types.is_empty() {
                    Err("TapPermanentsFlash requires count >= 1 and non-empty permanent_types")
                } else {
                    Ok(())
                }
            }
            Self::Buyback {
                additional_costs, ..
            } => {
                for cost in additional_costs {
                    cost.validate()?;
                }
                Ok(())
            }
            Self::Morph {
                additional_costs, ..
            } => {
                for cost in additional_costs {
                    cost.validate()?;
                }
                Ok(())
            }
            Self::PrintedFlash
            | Self::FlashWithCondition { .. }
            | Self::ClassicFlashCleanup
            | Self::CommanderTargetFlash
            | Self::CannotBeCountered
            | Self::Flashback { .. }
            | Self::CommanderFlashback { .. }
            | Self::Sneak { .. }
            | Self::Bestow { .. }
            | Self::Madness { .. }
            | Self::Spectacle { .. }
            | Self::Foretell { .. }
            | Self::Plot { .. }
            | Self::Warp { .. }
            | Self::Suspend { .. }
            | Self::Miracle { .. }
            | Self::Impending { .. }
            | Self::Dash { .. }
            | Self::Blitz { .. }
            | Self::Retrace
            | Self::JumpStart
            | Self::Rebound
            | Self::Aftermath
            | Self::Mayhem { .. }
            | Self::BeamMeUp { .. }
            | Self::Harmonize { .. }
            | Self::Convoke
            | Self::Delve
            | Self::Improvise
            | Self::Assist
            | Self::Megamorph { .. }
            | Self::Cloak { .. }
            | Self::CastFromExile { .. }
            | Self::PrintedPublicZones { .. } => Ok(()),
            Self::RestrictedWindow { window } => match window {
                CastRestriction::ControllerSpellCastThisTurn { amount, .. }
                | CastRestriction::ControllerControlsBattlefieldSnowLand { amount }
                    if *amount == 0 =>
                {
                    Err("RestrictedWindow amount must be at least 1")
                }
                CastRestriction::ControllerControlsBattlefieldSubtype { subtype, amount }
                    if *amount == 0 || subtype.trim().is_empty() =>
                {
                    Err("RestrictedWindow subtype filter must be non-empty with amount >= 1")
                }
                CastRestriction::OpponentLostLifeThisTurn { amount } if *amount == 0 => {
                    Err("RestrictedWindow life-loss amount must be at least 1")
                }
                _ => Ok(()),
            },
        }
    }
}

fn escape_selected_cost(exile_other_count: u16) -> SelectedCost {
    SelectedCost {
        operation: SelectedOperation::Exile,
        access: PayerAccess::OwnGraveyard,
        source_relation: SourceRelation::Another,
        count: exile_other_count,
        predicate: None,
    }
}

/// Sealed in the committed CostDeclaration by Actions. It is never read from a
/// client reply or a successor object's annotation.
#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CastMethod {
    #[default]
    Printed,
    Flashback,
    GrantedFlashback,
    Escape,
    Evoke,
    Bestow,
    Madness,
    Spectacle,
    Foretell,
    Plot,
    Disguise,
    Warp,
    AlternativeFixedMana,
    WebSlinging,
    GraveyardDiscard,
    GraveyardPaid,
    JumpStart,
    Aftermath,
    Harmonize,
    Offering,
    Sneak,
    WithoutManaCost,
    LibraryTopLife,
    Overload,
    Cleave,
    Awaken,
}

/// CR 702.74a. This is a normal, mandatory self-entry trigger.
pub fn evoke_entry_subscription() -> crate::event_spec::Subscription {
    use crate::event_spec::{
        Cardinality, InterveningCondition, SourceRoster, SubjectRelation, Subscription,
        Timing, ZoneTiming,
    };
    Subscription {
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
        intervening: Some(InterveningCondition::SourceEvoked),
    }
}

/// A legacy permission alone cannot safely authorize a cast without its
/// paired battlefield trigger. The cast method identifies one exact price.
pub fn bound_evoke_permission(
    definition: &super::CardDefinition,
) -> Option<&CastPermission> {
    if definition.secondary_face.is_some() || !definition.has_type(CardType::Creature) {
        return None;
    }
    let mut prices = definition.abilities.iter().filter_map(|ability| match &ability.kind {
        super::AbilityKind::CastPermission { permission }
            if permission.cast_method() == Some(CastMethod::Evoke) => Some((ability, permission)),
        _ => None,
    });
    let (carrier, permission) = prices.next()?;
    let price_supported = match permission {
        CastPermission::Evoke { extended_mana: None, .. } => true,
        CastPermission::EvokeHandExile { mana, exile_hand_color } => {
            mana.generic == 0 && mana.colored == [0; 6] && *exile_hand_color != ManaColor::Colorless
                && definition.spell_ability().is_some_and(|ability| ability.costs.is_none())
        }
        _ => false,
    };
    if !price_supported || prices.next().is_some() {
        return None;
    }
    let trigger_id = format!("{}:evoke-entry", carrier.id);
    let trigger = definition.abilities.iter().find(|ability| ability.id == trigger_id)?;
    let has_exact_trigger = matches!(
        &trigger.kind,
        super::AbilityKind::Triggered { event: super::TriggerEvent::Subscription(subscription) }
            if *subscription == evoke_entry_subscription()
    ) && trigger.targets.is_empty()
        && trigger.target_groups.is_empty()
        && trigger.costs.is_none()
        && !trigger.has_mode_shape()
        && trigger.instructions == [super::Operation::SacrificeSourceByCurrentController];
    has_exact_trigger.then_some(permission)
}

/// One Offering price on the normal front face. Its selected payment is
/// attached to the spell program only for this cast route.
pub fn offering_subtype(definition: &super::CardDefinition) -> Option<&str> {
    if definition.secondary_face.is_some() || !definition.has_type(CardType::Creature)
        || definition.spell_ability().is_none_or(|spell| spell.costs.is_some())
        || definition.mana_cost.is_none()
    {
        return None;
    }
    let mut terms = definition.abilities.iter().filter_map(|ability| match &ability.kind {
        super::AbilityKind::CastPermission {
            permission: CastPermission::Offering { subtype },
        } => Some(subtype.as_str()),
        _ => None,
    });
    let subtype = terms.next()?;
    (terms.next().is_none()
        && crate::vocabulary::CREATURE_SUBTYPES.binary_search(&subtype).is_ok()).then_some(subtype)
}

impl super::CardDefinition {
    pub fn harmonize_terms(&self) -> Option<(ManaCost, bool)> {
        if self.layout != super::CardLayout::Single || self.secondary_face.is_some()
            || !(self.has_type(CardType::Instant) || self.has_type(CardType::Sorcery))
        {
            return None;
        }
        let spell = self.spell_ability()?;
        let mut prices = self.abilities.iter().filter_map(|ability| match ability.kind {
            super::AbilityKind::CastPermission { permission: CastPermission::Harmonize { mana, announced_x } }
                => Some((mana, announced_x)),
            _ => None,
        });
        let (mana, announced_x) = prices.next()?;
        let expected = super::cost::CostSpec { x_units: u16::from(u8::from(announced_x)), ..Default::default() };
        let empty = super::cost::CostSpec::default();
        (prices.next().is_none() && spell.costs.as_ref().unwrap_or(&empty) == &expected)
            .then_some((mana, announced_x))
    }

    pub fn valid_jump_start_source(&self) -> bool {
        self.layout == super::CardLayout::Single
            && self.secondary_face.is_none()
            && self.mana_cost.is_some()
            && (self.has_type(super::CardType::Instant) || self.has_type(super::CardType::Sorcery))
            && self.spell_ability().is_some_and(|spell| spell.costs.is_none())
    }
}

/// Locate the unique printed graveyard permission for this spell.
pub fn graveyard_payment<'a>(
    definition: &'a super::CardDefinition,
    spell: &super::AbilityDefinition,
) -> Option<(Option<ManaCost>, u32, Option<&'a SelectedCost>, bool)> {
    if definition.token || definition.layout != super::CardLayout::Single
        || definition.secondary_face.is_some() || spell.costs.is_some()
        || definition.spell_ability().is_none_or(|printed| printed.id != spell.id)
    {
        return None;
    }
    let mut permissions = definition.abilities.iter().filter_map(|ability| match &ability.kind {
        super::AbilityKind::CastPermission {
            permission: CastPermission::GraveyardPaid { mana, life, selected, creature_surcharge },
        } => Some((*mana, *life, selected.as_ref(), *creature_surcharge)),
        _ => None,
    });
    let payment = permissions.next()?;
    permissions.next().is_none().then_some(payment)
}

/// Use the same method-specific spell costs for the offer, payment and restore.
pub fn priced_spell<'a>(
    definition: &super::CardDefinition,
    ability: &'a super::AbilityDefinition,
    method: CastMethod,
) -> Result<std::borrow::Cow<'a, super::AbilityDefinition>, np_game_types::error::Error> {
    use np_game_types::error::{Error, ErrorCode};
    if method == CastMethod::Bestow {
        let enchant = super::attachment::bestow_enchant(definition)
            .filter(|_| definition.spell_ability().is_some_and(|spell| spell.id == ability.id))
            .ok_or_else(|| Error::new(ErrorCode::InvalidArtifact, "Missing admitted Bestow spell"))?;
        let mut bestowed = ability.clone();
        bestowed.targets.push(enchant.target_requirement());
        return Ok(std::borrow::Cow::Owned(bestowed));
    }
    let invalid = || Error::new(ErrorCode::InvalidState, "Invalid cast payment program");
    if method == CastMethod::AlternativeFixedMana
        && definition.abilities.iter().any(|ability| matches!(ability.kind,
            super::AbilityKind::CastPermission { permission: CastPermission::AlternativeFixedPayment { .. } }))
    {
        let (_, payment) = bound_fixed_alternate(definition, ability).ok_or_else(invalid)?;
        let spec = payment.cost_spec();
        spec.validate()?;
        let mut priced = ability.clone();
        priced.costs = Some(spec);
        return Ok(std::borrow::Cow::Owned(priced));
    }
    let evoke_term = if method == CastMethod::Evoke {
        match bound_evoke_permission(definition).ok_or_else(invalid)? {
            CastPermission::Evoke { .. } => return Ok(std::borrow::Cow::Borrowed(ability)),
            CastPermission::EvokeHandExile { exile_hand_color, .. } => Some(SelectedCost {
                operation: SelectedOperation::Exile,
                access: PayerAccess::OwnHand,
                source_relation: SourceRelation::Another,
                count: 1,
                predicate: Some(ObjectPredicate {
                    zones: vec![Zone::Hand],
                    colors_all: vec![*exile_hand_color],
                    ..Default::default()
                }),
            }),
            _ => return Err(invalid()),
        }
    } else {
        None
    };
    if method == CastMethod::GraveyardPaid {
        let (_, life, selected, _) = graveyard_payment(definition, ability).ok_or_else(invalid)?;
        if life == 0 && selected.is_none() {
            return Ok(std::borrow::Cow::Borrowed(ability));
        }
        let mut spec = super::cost::CostSpec::default();
        if life > 0 {
            spec.objects.push(ObjectCost::LifePayment { amount: life });
        }
        if let Some(term) = selected {
            spec.objects.push(ObjectCost::Selected { term: term.clone() });
        }
        spec.validate()?;
        let mut priced = ability.clone();
        priced.costs = Some(spec);
        return Ok(std::borrow::Cow::Owned(priced));
    }
    if !matches!(
        method,
        CastMethod::WebSlinging | CastMethod::GraveyardDiscard | CastMethod::JumpStart | CastMethod::Evoke | CastMethod::Offering | CastMethod::Sneak
    ) {
        return Ok(std::borrow::Cow::Borrowed(ability));
    }
    let mut payments = definition.abilities.iter().filter_map(|ab| match &ab.kind {
        super::AbilityKind::CastPermission { permission }
            if method == CastMethod::WebSlinging => permission.web_slinging_term().cloned(),
        super::AbilityKind::CastPermission {
            permission: CastPermission::GraveyardDiscard { count },
        } if method == CastMethod::GraveyardDiscard => Some(SelectedCost {
            operation: SelectedOperation::Discard,
            access: PayerAccess::OwnHand,
            source_relation: SourceRelation::Another,
            count: *count,
            predicate: None,
        }),
        super::AbilityKind::CastPermission {
            permission: CastPermission::JumpStart,
        } if method == CastMethod::JumpStart => Some(SelectedCost {
            operation: SelectedOperation::Discard,
            access: PayerAccess::OwnHand,
            source_relation: SourceRelation::Another,
            count: 1,
            predicate: None,
        }),
        _ => None,
    });
    let term = if method == CastMethod::Sneak {
        printed_sneak_price(definition).ok_or_else(invalid)?;
        SelectedCost {
            operation: SelectedOperation::ReturnToOwnerHand,
            access: PayerAccess::ControlledBattlefield,
            source_relation: SourceRelation::Another,
            count: 1,
            predicate: Some(ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![super::CardType::Creature],
                combat_state: Some(super::object_predicate::CombatStateFilter::UnblockedAttacking),
                ..Default::default()
            }),
        }
    } else if method == CastMethod::Offering {
        let subtype = offering_subtype(definition).ok_or_else(invalid)?;
        SelectedCost::sacrifice(1, SourceRelation::Another, Some(ObjectPredicate {
            zones: vec![Zone::Battlefield],
            subtypes_all: vec![subtype.into()],
            ..Default::default()
        }))
    } else {
        evoke_term.or_else(|| payments.next()).ok_or_else(invalid)?
    };
    if payments.next().is_some()
        || definition.secondary_face.is_some()
        || (method == CastMethod::WebSlinging && !definition.has_type(CardType::Creature))
        || (method == CastMethod::JumpStart && !definition.valid_jump_start_source())
        || !matches!(ability.kind, super::AbilityKind::Spell)
        || definition.spell_ability().is_none_or(|spell| spell.id != ability.id)
        || ability.costs.is_some()
    {
        return Err(invalid());
    }
    let spec = super::cost::CostSpec {
        objects: vec![ObjectCost::Selected { term }],
        ..Default::default()
    };
    spec.validate()?;
    let mut priced = ability.clone();
    priced.costs = Some(spec);
    Ok(std::borrow::Cow::Owned(priced))
}

impl CastMethod {
    /// Printed uses the historical paid-cost wire.
    pub fn is_printed(&self) -> bool {
        *self == Self::Printed
    }

    /// A committed cast by these methods replaces every departure from the stack.
    pub const fn exiles_on_stack_departure(self) -> bool {
        matches!(self, Self::Flashback | Self::GrantedFlashback | Self::JumpStart | Self::Aftermath | Self::Harmonize)
    }

    /// These routes may have an authored variable mana price.
    pub fn permits_announced_mana_x(self) -> bool {
        matches!(self, Self::Printed | Self::GrantedFlashback | Self::Harmonize)
    }

    /// True for any printed fixed-mana alternate cost method.
    pub fn is_alternate_mana(&self) -> bool {
        (self.is_printed_permission_method() && !matches!(*self, Self::GraveyardDiscard | Self::GraveyardPaid | Self::JumpStart | Self::Aftermath | Self::Offering))
            || matches!(*self, Self::GrantedFlashback | Self::Overload | Self::Cleave | Self::Awaken)
    }

    /// True for alternate cast methods authorized strictly by a printed face
    /// permission (never by an external exile `PlayPermission`).
    pub fn is_printed_permission_method(&self) -> bool {
        matches!(
            self,
            Self::Flashback
                | Self::Escape
                | Self::Evoke
                | Self::Bestow
                | Self::Madness
                | Self::Spectacle
                | Self::Foretell
                | Self::Plot
                | Self::Disguise
                | Self::Warp
                | Self::AlternativeFixedMana
                | Self::WebSlinging
                | Self::GraveyardDiscard
                | Self::GraveyardPaid
                | Self::JumpStart
                | Self::Aftermath
                | Self::Harmonize
                | Self::Offering
                | Self::Sneak
        )
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn mana(generic: u16, colored: [u16; 6]) -> ManaCost {
        ManaCost { generic, colored }
    }

    #[test]
    fn v5_and_v6_version_gates_match_contract() {
        assert!(!CastPermission::PrintedFlash.requires_v6());
        assert!(
            !CastPermission::Flashback {
                mana: mana(1, [0; 6]),
                life_payment: 0,
            }
            .requires_v6()
        );
        assert!(
            !CastPermission::Escape {
                mana: mana(2, [0, 0, 1, 0, 0, 0]),
                exile_other_count: 3,
            }
            .requires_v6()
        );
        assert!(
            !CastPermission::PrintedPublicZones {
                requires_max_speed: false,
                zones: vec![Zone::Graveyard],
            }
            .requires_v6()
        );

        for perm in [
            CastPermission::Convoke,
            CastPermission::Delve,
            CastPermission::Improvise,
            CastPermission::Assist,
            CastPermission::Suspend {
                mana: mana(0, [1, 0, 0, 0, 0, 0]),
                time_counters: 4,
            },
            CastPermission::Morph {
                mana: mana(2, [0; 6]),
                additional_costs: Vec::new(),
            },
            CastPermission::Disguise {
                mana: mana(1, [0, 1, 0, 0, 0, 0]),
                extended_mana: None,
            },
            CastPermission::Cloak { mana: mana(3, [0; 6]) },
            CastPermission::FlashWithCondition {
                condition: FlashCondition::OpponentTurn,
            },
            CastPermission::PlayFromTopOfLibrary {
                filter: TopOfLibraryFilter::Lands,
            },
            CastPermission::CastFromExile {
                timing: ExileCastTiming::UntilEndOfTurn,
                mana: None,
            },
            CastPermission::Buyback {
                mana: mana(3, [0; 6]),
                additional_costs: Vec::new(),
            },
            CastPermission::Dash { mana: mana(1, [0, 0, 0, 1, 0, 0]) },
            CastPermission::Blitz { mana: mana(2, [0, 0, 0, 1, 0, 0]) },
            CastPermission::Retrace,
            CastPermission::JumpStart,
            CastPermission::Rebound,
            CastPermission::Aftermath,
            CastPermission::Mayhem { mana: None },
            CastPermission::Emerge {
                mana: mana(5, [0, 1, 0, 0, 0, 0]),
                sacrifice_type: CardType::Creature,
            },
        ] {
            assert!(perm.requires_v6(), "{perm:?} must require v6");
            assert!(perm.validate().is_ok(), "{perm:?} must validate");
        }
    }

    #[test]
    fn validation_and_classification_helpers_enforce_bounds() {
        assert!(
            CastPermission::Suspend {
                mana: mana(0, [0, 1, 0, 0, 0, 0]),
                time_counters: 0,
            }
            .validate()
            .is_err()
        );
        assert!(
            CastPermission::Emerge {
                mana: mana(4, [0; 6]),
                sacrifice_type: CardType::Enchantment,
            }
            .validate()
            .is_err()
        );
        let affinity_bad_zone = CastPermission::Affinity {
            quality: "artifacts".into(),
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                controller: ControllerRelation::ContextController,
                types_all: vec![CardType::Artifact],
                ..ObjectPredicate::default()
            },
        };
        assert!(affinity_bad_zone.validate().is_err());

        let affinity_ok = CastPermission::Affinity {
            quality: "artifacts".into(),
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                types_all: vec![CardType::Artifact],
                ..ObjectPredicate::default()
            },
        };
        assert!(affinity_ok.validate().is_ok());
        assert!(affinity_ok.is_payment_keyword());

        let buyback = CastPermission::Buyback {
            mana: mana(3, [0; 6]),
            additional_costs: Vec::new(),
        };
        assert_eq!(buyback.additional_mana_cost(), Some(mana(3, [0; 6])));
        assert_eq!(buyback.alternate_mana_cost(), None);

        let cond_flash = CastPermission::FlashWithCondition {
            condition: FlashCondition::YourTurn,
        };
        assert!(!cond_flash.grants_flash_timing());
        assert_eq!(cond_flash.flash_condition(), Some(FlashCondition::YourTurn));

        assert!(CastPermission::Retrace.is_graveyard_permission());
        assert!(CastPermission::JumpStart.is_graveyard_permission());
        assert!(CastPermission::Aftermath.is_graveyard_permission());
        assert!(CastPermission::Mayhem { mana: None }.is_graveyard_permission());
        assert!(CastPermission::Rebound.is_exile_permission());
        assert!(
            CastPermission::Suspend {
                mana: mana(1, [0; 6]),
                time_counters: 2,
            }
            .is_exile_permission()
        );
        assert!(
            CastPermission::Disguise {
                mana: mana(2, [0; 6]),
                extended_mana: None,
            }
            .is_face_down_permission()
        );
        assert_eq!(CastPermission::Convoke.payment_keyword_reduces_generic_only(), Some(false));
        assert_eq!(CastPermission::Delve.payment_keyword_reduces_generic_only(), Some(true));
        assert_eq!(CastPermission::Improvise.payment_keyword_reduces_generic_only(), Some(true));
        assert_eq!(affinity_ok.payment_keyword_reduces_generic_only(), Some(true));
        assert!(
            CastPermission::Evoke {
                mana: mana(1, [0; 6]),
                extended_mana: None,
            }
            .is_hand_alternate_route()
        );
        assert!(CastPermission::Bestow { mana: mana(3, [1, 0, 0, 0, 0, 0]) }.is_hand_alternate_route());
        assert!(CastPermission::Warp { mana: mana(1, [0, 1, 0, 0, 0, 0]) }.is_exile_on_resolution_or_leave());
        assert!(CastPermission::Rebound.can_cast_from_zone(Zone::Hand));
        assert!(CastPermission::Rebound.can_cast_from_zone(Zone::Exile));
        assert!(!CastPermission::Rebound.can_cast_from_zone(Zone::Graveyard));
        assert!(CastPermission::Foretell { mana: mana(1, [0; 6]) }.can_cast_from_zone(Zone::Exile));
        assert!(CastPermission::Plot { mana: mana(2, [0; 6]) }.can_cast_from_zone(Zone::Exile));
        assert!(CastPermission::Madness { mana: mana(0, [0, 0, 0, 1, 0, 0]) }.can_cast_from_zone(Zone::Exile));
        assert!(
            CastPermission::CastFromExile {
                timing: ExileCastTiming::MayPlayLand,
                mana: Some(mana(1, [0; 6])),
            }
            .validate()
            .is_err()
        );
        assert!(buyback.is_additional_cost_modifier());
        assert!(!buyback.has_colored_mana_floor());
        assert!(
            CastPermission::Buyback {
                mana: mana(1, [0, 1, 0, 0, 0, 0]),
                additional_costs: Vec::new(),
            }
            .has_colored_mana_floor()
        );
        assert_eq!(CastPermission::JumpStart.keyword_name(), Some("jump-start"));
        assert_eq!(CastPermission::Megamorph { mana: mana(3, [0; 6]) }.keyword_name(), Some("megamorph"));
    }

    #[test]
    fn serde_round_trips_new_variants() {
        let samples = [
            CastPermission::Convoke,
            CastPermission::Delve,
            CastPermission::Improvise,
            CastPermission::Assist,
            CastPermission::Suspend {
                mana: mana(0, [0, 0, 0, 1, 0, 0]),
                time_counters: 3,
            },
            CastPermission::Morph {
                mana: mana(1, [0, 0, 0, 0, 1, 0]),
                additional_costs: Vec::new(),
            },
            CastPermission::Disguise {
                mana: mana(2, [1, 0, 0, 0, 0, 0]),
                extended_mana: None,
            },
            CastPermission::Cloak { mana: mana(2, [0; 6]) },
            CastPermission::FlashWithCondition {
                condition: FlashCondition::CastAnotherSpellThisTurn,
            },
            CastPermission::PlayFromTopOfLibrary {
                filter: TopOfLibraryFilter::CardType {
                    card_type: CardType::Creature,
                },
            },
            CastPermission::CastFromExile {
                timing: ExileCastTiming::NextTurn,
                mana: Some(mana(2, [0; 6])),
            },
            CastPermission::AlternateCostWithObjectCost {
                mana: mana(0, [0; 6]),
                object_cost: SelectedCost {
                    operation: SelectedOperation::Sacrifice,
                    access: PayerAccess::ControlledBattlefield,
                    source_relation: SourceRelation::Eligible,
                    count: 3,
                    predicate: None,
                },
                condition: AlternativeCastCondition::Always,
            },
        ];
        for sample in samples {
            let encoded = serde_json::to_string(&sample).expect("serialize CastPermission");
            let decoded: CastPermission =
                serde_json::from_str(&encoded).expect("deserialize CastPermission");
            assert_eq!(decoded, sample);
        }
    }

    #[test]
    fn evoke_extended_mana_serde_default_and_validation() {
        use crate::artifacts::ManaColor;

        let legacy_json = r#"{"kind":"evoke","mana":{"generic":2,"colored":[0,1,0,0,0,0]}}"#;
        let decoded: CastPermission =
            serde_json::from_str(legacy_json).expect("deserialize legacy Evoke");
        assert_eq!(
            decoded,
            CastPermission::Evoke {
                mana: mana(2, [0, 1, 0, 0, 0, 0]),
                extended_mana: None,
            }
        );
        let reencoded = serde_json::to_string(&decoded).expect("serialize Evoke");
        assert!(!reencoded.contains("extended_mana"));
        assert!(decoded.validate().is_ok());
        assert!(decoded.requires_v6());

        let hybrid = ExtendedManaCost {
            symbols: vec![
                SpecialManaSymbol::Hybrid {
                    left: ManaColor::Red,
                    right: ManaColor::White,
                },
                SpecialManaSymbol::Hybrid {
                    left: ManaColor::Red,
                    right: ManaColor::White,
                },
            ],
            x_count: 0,
        };
        let hybrid_evoke = CastPermission::Evoke {
            mana: mana(0, [0; 6]),
            extended_mana: Some(hybrid),
        };
        assert!(hybrid_evoke.validate().is_ok());
        assert!(hybrid_evoke.requires_v6());
        assert!(hybrid_evoke.has_colored_mana_floor());
        let encoded = serde_json::to_string(&hybrid_evoke).expect("serialize hybrid Evoke");
        assert!(encoded.contains("extended_mana"));
        let round_tripped: CastPermission =
            serde_json::from_str(&encoded).expect("deserialize hybrid Evoke");
        assert_eq!(round_tripped, hybrid_evoke);

        for invalid in [
            ExtendedManaCost::default(),
            ExtendedManaCost {
                symbols: vec![],
                x_count: 1,
            },
            ExtendedManaCost {
                symbols: vec![SpecialManaSymbol::Snow { amount: 1 }],
                x_count: 0,
            },
            ExtendedManaCost {
                symbols: vec![SpecialManaSymbol::Hybrid {
                    left: ManaColor::Red,
                    right: ManaColor::Red,
                }],
                x_count: 0,
            },
        ] {
            let perm = CastPermission::Evoke {
                mana: mana(0, [0; 6]),
                extended_mana: Some(invalid),
            };
            assert!(perm.validate().is_err(), "{perm:?} must fail validation");
        }
    }

    #[test]
    fn disguise_extended_mana_serde_default_and_validation() {
        use crate::artifacts::ManaColor;

        let legacy_json = r#"{"kind":"disguise","mana":{"generic":2,"colored":[1,0,0,0,0,0]}}"#;
        let decoded: CastPermission =
            serde_json::from_str(legacy_json).expect("deserialize legacy Disguise");
        assert_eq!(
            decoded,
            CastPermission::Disguise {
                mana: mana(2, [1, 0, 0, 0, 0, 0]),
                extended_mana: None,
            }
        );
        let reencoded = serde_json::to_string(&decoded).expect("serialize Disguise");
        assert!(!reencoded.contains("extended_mana"));
        assert!(decoded.validate().is_ok());
        assert!(decoded.requires_v6());

        let hybrid = ExtendedManaCost {
            symbols: vec![SpecialManaSymbol::Hybrid {
                left: ManaColor::Green,
                right: ManaColor::White,
            }],
            x_count: 0,
        };
        let hybrid_disguise = CastPermission::Disguise {
            mana: mana(1, [0; 6]),
            extended_mana: Some(hybrid),
        };
        assert!(hybrid_disguise.validate().is_ok());
        assert!(hybrid_disguise.requires_v6());
        assert!(hybrid_disguise.has_colored_mana_floor());
        let encoded = serde_json::to_string(&hybrid_disguise).expect("serialize hybrid Disguise");
        assert!(encoded.contains("extended_mana"));
        let round_tripped: CastPermission =
            serde_json::from_str(&encoded).expect("deserialize hybrid Disguise");
        assert_eq!(round_tripped, hybrid_disguise);

        let x_only_disguise = CastPermission::Disguise {
            mana: mana(3, [1, 0, 0, 0, 0, 0]),
            extended_mana: Some(ExtendedManaCost {
                symbols: vec![],
                x_count: 1,
            }),
        };
        assert!(x_only_disguise.validate().is_ok());
        assert!(x_only_disguise.requires_v6());
        assert!(x_only_disguise.has_colored_mana_floor());
        let x_only_encoded = serde_json::to_string(&x_only_disguise).expect("serialize X Disguise");
        assert_eq!(
            serde_json::from_str::<CastPermission>(&x_only_encoded).expect("deserialize X Disguise"),
            x_only_disguise
        );

        let generic_x_disguise = CastPermission::Disguise {
            mana: mana(2, [0; 6]),
            extended_mana: Some(ExtendedManaCost {
                symbols: vec![],
                x_count: 1,
            }),
        };
        assert!(generic_x_disguise.validate().is_ok());
        assert!(!generic_x_disguise.has_colored_mana_floor());

        let hybrid_x_disguise = CastPermission::Disguise {
            mana: mana(0, [0; 6]),
            extended_mana: Some(ExtendedManaCost {
                symbols: vec![SpecialManaSymbol::Hybrid {
                    left: ManaColor::Green,
                    right: ManaColor::White,
                }],
                x_count: 1,
            }),
        };
        assert!(hybrid_x_disguise.validate().is_ok());
        assert!(hybrid_x_disguise.has_colored_mana_floor());

        for invalid in [
            ExtendedManaCost::default(),
            ExtendedManaCost {
                symbols: vec![SpecialManaSymbol::Snow { amount: 1 }],
                x_count: 0,
            },
        ] {
            let perm = CastPermission::Disguise {
                mana: mana(0, [0; 6]),
                extended_mana: Some(invalid),
            };
            assert!(perm.validate().is_err(), "{perm:?} must fail validation");
        }
    }

    #[test]
    fn sneak_permission_contract_and_serde() {
        let sneak = CastPermission::Sneak {
            mana: mana(0, [0, 1, 0, 0, 0, 0]),
        };
        assert!(sneak.requires_v6());
        assert!(sneak.validate().is_ok());
        assert_eq!(sneak.keyword_name(), Some("sneak"));
        assert_eq!(sneak.alternate_mana_cost(), Some(mana(0, [0, 1, 0, 0, 0, 0])));
        assert_eq!(sneak.cast_method(), Some(CastMethod::Sneak));
        assert!(sneak.is_hand_alternate_route());
        assert!(sneak.can_cast_from_zone(Zone::Hand));
        assert!(!sneak.can_cast_from_zone(Zone::Graveyard));
        let encoded = serde_json::to_string(&sneak).expect("serialize Sneak");
        let decoded: CastPermission = serde_json::from_str(&encoded).expect("deserialize Sneak");
        assert_eq!(decoded, sneak);
    }

    #[test]
    fn alternative_cast_condition_v6_validation_and_serde() {
        for legacy in [
            AlternativeCastCondition::Always,
            AlternativeCastCondition::OpponentLostLife,
            AlternativeCastCondition::ControllerCastAnotherSpell,
            AlternativeCastCondition::NotYourTurn,
            AlternativeCastCondition::YourTurn,
        ] {
            assert!(!legacy.requires_v6(), "{legacy:?} must not require v6");
            assert!(legacy.validate().is_ok(), "{legacy:?} must validate");
        }

        let commander = AlternativeCastCondition::ControlledCommander;
        assert!(commander.requires_v6());
        assert!(commander.validate().is_ok());
        let encoded_commander =
            serde_json::to_string(&commander).expect("serialize ControlledCommander");
        assert_eq!(encoded_commander, r#""controlled_commander""#);
        let decoded_commander: AlternativeCastCondition =
            serde_json::from_str(&encoded_commander).expect("deserialize ControlledCommander");
        assert_eq!(decoded_commander, commander);

        let commander_perm = CastPermission::AlternativeFixedMana {
            mana: mana(0, [0; 6]),
            condition: commander.clone(),
        };
        assert!(commander_perm.requires_v6());
        assert!(commander_perm.validate().is_ok());
        assert_eq!(commander_perm.alternative_cast_condition(), Some(commander));

        for subtype in ["Swamp", "Forest", "Island", "Mountain", "Plains"] {
            let cond = AlternativeCastCondition::ControlsBasicLandType {
                subtype: subtype.into(),
            };
            assert!(cond.requires_v6());
            assert!(cond.validate().is_ok());
            let encoded =
                serde_json::to_string(&cond).expect("serialize ControlsBasicLandType");
            if subtype == "Swamp" {
                assert_eq!(encoded, r#"{"controls_basic_land_type":{"subtype":"Swamp"}}"#);
            }
            let decoded: AlternativeCastCondition =
                serde_json::from_str(&encoded).expect("deserialize ControlsBasicLandType");
            assert_eq!(decoded, cond);

            let perm = CastPermission::AlternativeFixedMana {
                mana: mana(0, [0; 6]),
                condition: cond.clone(),
            };
            assert!(perm.requires_v6());
            assert!(perm.validate().is_ok());
            assert_eq!(perm.alternative_cast_condition(), Some(cond));
        }

        for bad_subtype in ["", "   ", " Swamp", "Swamp ", "\tIsland\n"] {
            let bad = AlternativeCastCondition::ControlsBasicLandType {
                subtype: bad_subtype.into(),
            };
            assert!(bad.requires_v6());
            assert!(bad.validate().is_err(), "{bad:?} must fail validation");
            let bad_perm = CastPermission::AlternativeFixedMana {
                mana: mana(0, [0; 6]),
                condition: bad.clone(),
            };
            assert!(bad_perm.validate().is_err(), "{bad_perm:?} must fail validation");
            let bad_obj_perm = CastPermission::AlternateCostWithObjectCost {
                mana: mana(0, [0; 6]),
                object_cost: SelectedCost {
                    operation: SelectedOperation::Sacrifice,
                    access: PayerAccess::ControlledBattlefield,
                    source_relation: SourceRelation::Eligible,
                    count: 1,
                    predicate: None,
                },
                condition: bad,
            };
            assert!(
                bad_obj_perm.validate().is_err(),
                "{bad_obj_perm:?} must fail validation"
            );
        }

        let land_pair = AlternativeCastCondition::LandPair {
            basic_land_type: "Mountain".into(),
            opponent_basic_land_type: "Island".into(),
        };
        assert!(land_pair.requires_v6());
        assert!(land_pair.validate().is_ok());
        let encoded_land_pair =
            serde_json::to_string(&land_pair).expect("serialize LandPair");
        assert_eq!(
            encoded_land_pair,
            r#"{"land_pair":{"basic_land_type":"Mountain","opponent_basic_land_type":"Island"}}"#
        );
        let decoded_land_pair: AlternativeCastCondition =
            serde_json::from_str(&encoded_land_pair).expect("deserialize LandPair");
        assert_eq!(decoded_land_pair, land_pair);

        let land_pair_perm = CastPermission::AlternativeFixedMana {
            mana: mana(0, [0; 6]),
            condition: land_pair.clone(),
        };
        assert!(land_pair_perm.requires_v6());
        assert!(land_pair_perm.validate().is_ok());
        assert_eq!(land_pair_perm.alternative_cast_condition(), Some(land_pair));

        for (basic, opponent) in [
            ("", "Island"),
            ("   ", "Island"),
            (" Mountain", "Island"),
            ("Mountain ", "Island"),
            ("\tMountain\n", "Island"),
            ("Mountain", ""),
            ("Mountain", "   "),
            ("Mountain", " Island"),
            ("Mountain", "Island "),
            ("Mountain", "\tIsland\n"),
        ] {
            let bad = AlternativeCastCondition::LandPair {
                basic_land_type: basic.into(),
                opponent_basic_land_type: opponent.into(),
            };
            assert!(bad.requires_v6());
            assert!(bad.validate().is_err(), "{bad:?} must fail validation");
            let bad_perm = CastPermission::AlternativeFixedMana {
                mana: mana(0, [0; 6]),
                condition: bad.clone(),
            };
            assert!(bad_perm.validate().is_err(), "{bad_perm:?} must fail validation");
            let bad_obj_perm = CastPermission::AlternateCostWithObjectCost {
                mana: mana(0, [0; 6]),
                object_cost: SelectedCost {
                    operation: SelectedOperation::Sacrifice,
                    access: PayerAccess::ControlledBattlefield,
                    source_relation: SourceRelation::Eligible,
                    count: 1,
                    predicate: None,
                },
                condition: bad,
            };
            assert!(
                bad_obj_perm.validate().is_err(),
                "{bad_obj_perm:?} must fail validation"
            );
        }

        let min_creatures = AlternativeCastCondition::MinimumBattlefieldCreatures {
            minimum_creature_count: 13,
        };
        assert!(min_creatures.requires_v6());
        assert!(min_creatures.validate().is_ok());
        let encoded_min =
            serde_json::to_string(&min_creatures).expect("serialize MinimumBattlefieldCreatures");
        assert_eq!(
            encoded_min,
            r#"{"minimum_battlefield_creatures":{"minimum_creature_count":13}}"#
        );
        let decoded_min: AlternativeCastCondition =
            serde_json::from_str(&encoded_min).expect("deserialize MinimumBattlefieldCreatures");
        assert_eq!(decoded_min, min_creatures);
        let zero_min = AlternativeCastCondition::MinimumBattlefieldCreatures {
            minimum_creature_count: 0,
        };
        assert!(zero_min.requires_v6());
        assert!(zero_min.validate().is_err());

        for (cond, expected_json) in [
            (AlternativeCastCondition::Freerunning, r#""freerunning""#),
            (
                AlternativeCastCondition::AtLeastFourAttackingCreatures,
                r#""at_least_four_attacking_creatures""#,
            ),
            (
                AlternativeCastCondition::AtLeastThreeAttackingCreatures,
                r#""at_least_three_attacking_creatures""#,
            ),
            (
                AlternativeCastCondition::ExactlyOneAttackingCreature,
                r#""exactly_one_attacking_creature""#,
            ),
            (
                AlternativeCastCondition::OpponentGainedLife,
                r#""opponent_gained_life""#,
            ),
            (
                AlternativeCastCondition::OpponentDrewThree,
                r#""opponent_drew_three""#,
            ),
            (
                AlternativeCastCondition::OpponentCastThreeSpells,
                r#""opponent_cast_three_spells""#,
            ),
            (
                AlternativeCastCondition::OpponentCreatureArrivals,
                r#""opponent_creature_arrivals""#,
            ),
            (
                AlternativeCastCondition::OpponentLandArrivals,
                r#""opponent_land_arrivals""#,
            ),
        ] {
            assert!(cond.requires_v6(), "{cond:?} must require v6");
            assert!(cond.validate().is_ok(), "{cond:?} must validate");
            let encoded = serde_json::to_string(&cond).expect("serialize unit alt condition");
            assert_eq!(encoded, expected_json);
            let decoded: AlternativeCastCondition =
                serde_json::from_str(&encoded).expect("deserialize unit alt condition");
            assert_eq!(decoded, cond);
        }
    }

    #[test]
    fn flashback_life_payment_serde_default_and_v6_gate() {
        let legacy_json = r#"{"kind":"flashback","mana":{"generic":1,"colored":[0,1,0,0,0,0]}}"#;
        let legacy: CastPermission =
            serde_json::from_str(legacy_json).expect("deserialize legacy Flashback");
        assert_eq!(
            legacy,
            CastPermission::Flashback {
                mana: mana(1, [0, 1, 0, 0, 0, 0]),
                life_payment: 0,
            }
        );
        assert!(!legacy.requires_v6());
        assert_eq!(legacy.flashback_life_payment(), 0);
        assert!(legacy.validate().is_ok());
        let reencoded = serde_json::to_string(&legacy).expect("serialize legacy Flashback");
        assert!(!reencoded.contains("life_payment"));

        let deep_analysis = CastPermission::Flashback {
            mana: mana(1, [0, 1, 0, 0, 0, 0]),
            life_payment: 3,
        };
        assert!(deep_analysis.requires_v6());
        assert_eq!(deep_analysis.flashback_life_payment(), 3);
        assert_eq!(
            deep_analysis.alternate_mana_cost(),
            Some(mana(1, [0, 1, 0, 0, 0, 0]))
        );
        assert!(deep_analysis.validate().is_ok());
        let encoded = serde_json::to_string(&deep_analysis).expect("serialize Flashback with life");
        assert!(encoded.contains(r#""life_payment":3"#));
        let decoded: CastPermission =
            serde_json::from_str(&encoded).expect("deserialize Flashback with life");
        assert_eq!(decoded, deep_analysis);
    }

    #[test]
    fn top_of_library_filter_extended_serde_and_validation() {
        let legacy_json = r#"{"kind":"card_type","card_type":"creature"}"#;
        let legacy: TopOfLibraryFilter =
            serde_json::from_str(legacy_json).expect("deserialize legacy TopOfLibraryFilter");
        assert_eq!(
            legacy,
            TopOfLibraryFilter::CardType {
                card_type: CardType::Creature,
            }
        );
        assert!(!legacy.requires_v6());
        assert!(!legacy.allows_lands());
        assert!(legacy.validate().is_ok());
        assert!(TopOfLibraryFilter::Lands.allows_lands());
        assert!(TopOfLibraryFilter::Any.allows_lands());
        assert!(!TopOfLibraryFilter::Nonland.allows_lands());

        let errant_and_giada: TopOfLibraryFilter =
            serde_json::from_str(r#"{"kind":"filtered","keywords_any":["flash","flying"]}"#)
                .expect("deserialize keyword TopOfLibraryFilter");
        assert!(errant_and_giada.requires_v6());
        assert!(!errant_and_giada.allows_lands());
        assert!(errant_and_giada.validate().is_ok());
        assert_eq!(
            errant_and_giada,
            TopOfLibraryFilter::Filtered {
                types_all: vec![],
                types_any: vec![],
                subtypes_all: vec![],
                subtypes_any: vec![],
                supertypes_all: vec![],
                keywords_all: vec![],
                keywords_any: vec![Keyword::Flash, Keyword::Flying],
                allow_lands: false,
                exclude_lands: false,
                historic: false,
            }
        );

        let nalia = TopOfLibraryFilter::Filtered {
            types_all: vec![CardType::Creature],
            types_any: vec![],
            subtypes_all: vec![],
            subtypes_any: vec![
                "cleric".into(),
                "rogue".into(),
                "warrior".into(),
                "wizard".into(),
            ],
            supertypes_all: vec![],
            keywords_all: vec![],
            keywords_any: vec![],
            allow_lands: false,
            exclude_lands: false,
            historic: false,
        };
        assert!(nalia.validate().is_ok());
        let encoded_nalia = serde_json::to_string(&nalia).expect("serialize subtype filter");
        assert!(!encoded_nalia.contains("keywords_all"));
        assert!(!encoded_nalia.contains("allow_lands"));
        assert_eq!(
            serde_json::from_str::<TopOfLibraryFilter>(&encoded_nalia)
                .expect("deserialize subtype filter"),
            nalia
        );

        let isu: TopOfLibraryFilter = serde_json::from_str(
            r#"{"kind":"filtered","supertypes_all":["snow"],"allow_lands":true}"#,
        )
        .expect("deserialize snow TopOfLibraryFilter");
        assert!(isu.allows_lands());
        assert!(isu.validate().is_ok());

        let crystal_skull: TopOfLibraryFilter =
            serde_json::from_str(r#"{"kind":"filtered","historic":true,"exclude_lands":true}"#)
                .expect("deserialize historic TopOfLibraryFilter");
        assert!(!crystal_skull.allows_lands());
        assert!(crystal_skull.validate().is_ok());
        assert!(
            CastPermission::PlayFromTopOfLibrary {
                filter: crystal_skull,
            }
            .validate()
            .is_ok()
        );

        // Empty Filtered must fail validation.
        let empty: TopOfLibraryFilter =
            serde_json::from_str(r#"{"kind":"filtered"}"#).expect("deserialize empty filtered");
        assert!(empty.validate().is_err());

        // Contradictory allow_lands + exclude_lands must fail validation.
        let contradictory: TopOfLibraryFilter = serde_json::from_str(
            r#"{"kind":"filtered","historic":true,"allow_lands":true,"exclude_lands":true}"#,
        )
        .expect("deserialize contradictory filtered");
        assert!(contradictory.validate().is_err());

        // Non-normalized or duplicate string tokens must fail validation.
        for bad_json in [
            r#"{"kind":"filtered","subtypes_all":["Goblin"]}"#,
            r#"{"kind":"filtered","subtypes_any":[" goblin"]}"#,
            r#"{"kind":"filtered","supertypes_all":[""]}"#,
            r#"{"kind":"filtered","subtypes_any":["angel","angel"]}"#,
        ] {
            let bad: TopOfLibraryFilter =
                serde_json::from_str(bad_json).expect("deserialize bad token filter");
            assert!(bad.validate().is_err(), "{bad:?} must fail validation");
        }
    }

    #[test]
    fn prototype_permission_contract_validation_and_serde() {
        let proto = CastPermission::Prototype {
            mana: mana(1, [0, 0, 0, 2, 0, 0]),
            power: 3,
            toughness: 3,
            colors: vec![ManaColor::Red],
        };
        assert!(proto.requires_v6());
        assert!(proto.validate().is_ok());
        assert_eq!(proto.keyword_name(), Some("prototype"));
        assert_eq!(proto.alternate_mana_cost(), Some(mana(1, [0, 0, 0, 2, 0, 0])));
        assert_eq!(proto.extended_mana_cost(), None);
        assert_eq!(proto.cast_method(), None);
        assert!(proto.is_hand_alternate_route());
        assert!(proto.has_colored_mana_floor());
        assert!(proto.can_cast_from_zone(Zone::Hand));
        assert!(!proto.can_cast_from_zone(Zone::Graveyard));

        let encoded = serde_json::to_string(&proto).expect("serialize Prototype");
        let decoded: CastPermission =
            serde_json::from_str(&encoded).expect("deserialize Prototype");
        assert_eq!(decoded, proto);

        // Empty colors, colorless, duplicate colors, and zero mana must fail validation.
        for invalid in [
            CastPermission::Prototype {
                mana: mana(1, [0, 0, 0, 1, 0, 0]),
                power: 2,
                toughness: 2,
                colors: vec![],
            },
            CastPermission::Prototype {
                mana: mana(1, [0, 0, 0, 0, 0, 1]),
                power: 2,
                toughness: 2,
                colors: vec![ManaColor::Colorless],
            },
            CastPermission::Prototype {
                mana: mana(1, [0, 0, 0, 2, 0, 0]),
                power: 2,
                toughness: 2,
                colors: vec![ManaColor::Red, ManaColor::Red],
            },
            CastPermission::Prototype {
                mana: mana(0, [0; 6]),
                power: 1,
                toughness: 1,
                colors: vec![ManaColor::White],
            },
        ] {
            assert!(invalid.validate().is_err(), "{invalid:?} must fail validation");
        }
    }

    #[test]
    fn mutate_permission_contract_validation_and_serde() {
        let plain_json = r#"{"kind":"mutate","mana":{"generic":1,"colored":[0,0,1,0,0,0]}}"#;
        let plain: CastPermission =
            serde_json::from_str(plain_json).expect("deserialize plain Mutate");
        assert_eq!(
            plain,
            CastPermission::Mutate {
                mana: mana(1, [0, 0, 1, 0, 0, 0]),
                extended_mana: None,
            }
        );
        assert!(plain.requires_v6());
        assert!(plain.validate().is_ok());
        assert_eq!(plain.keyword_name(), Some("mutate"));
        assert_eq!(plain.alternate_mana_cost(), Some(mana(1, [0, 0, 1, 0, 0, 0])));
        assert_eq!(plain.extended_mana_cost(), None);
        assert_eq!(plain.cast_method(), None);
        assert!(plain.is_hand_alternate_route());
        assert!(plain.has_colored_mana_floor());
        assert!(plain.can_cast_from_zone(Zone::Hand));
        assert!(!plain.can_cast_from_zone(Zone::Exile));
        let reencoded = serde_json::to_string(&plain).expect("serialize plain Mutate");
        assert!(!reencoded.contains("extended_mana"));

        let hybrid_mutate = CastPermission::Mutate {
            mana: mana(2, [0, 0, 2, 0, 0, 0]),
            extended_mana: Some(ExtendedManaCost {
                symbols: vec![SpecialManaSymbol::Hybrid {
                    left: ManaColor::Green,
                    right: ManaColor::Blue,
                }],
                x_count: 0,
            }),
        };
        assert!(hybrid_mutate.requires_v6());
        assert!(hybrid_mutate.validate().is_ok());
        assert!(hybrid_mutate.extended_mana_cost().is_some());
        assert!(hybrid_mutate.has_colored_mana_floor());
        let encoded = serde_json::to_string(&hybrid_mutate).expect("serialize hybrid Mutate");
        assert!(encoded.contains("extended_mana"));
        assert_eq!(
            serde_json::from_str::<CastPermission>(&encoded).expect("deserialize hybrid Mutate"),
            hybrid_mutate
        );

        let all_hybrid_mutate = CastPermission::Mutate {
            mana: mana(0, [0; 6]),
            extended_mana: Some(ExtendedManaCost {
                symbols: vec![SpecialManaSymbol::Hybrid {
                    left: ManaColor::Red,
                    right: ManaColor::White,
                }],
                x_count: 0,
            }),
        };
        assert!(all_hybrid_mutate.validate().is_ok());

        for invalid in [
            CastPermission::Mutate {
                mana: mana(0, [0; 6]),
                extended_mana: None,
            },
            CastPermission::Mutate {
                mana: mana(1, [0; 6]),
                extended_mana: Some(ExtendedManaCost::default()),
            },
            CastPermission::Mutate {
                mana: mana(0, [0; 6]),
                extended_mana: Some(ExtendedManaCost {
                    symbols: vec![SpecialManaSymbol::Snow { amount: 1 }],
                    x_count: 0,
                }),
            },
        ] {
            assert!(invalid.validate().is_err(), "{invalid:?} must fail validation");
        }
    }

    #[test]
    fn beam_me_up_harmonize_and_offering_contract_validation_and_serde() {
        let beam = CastPermission::BeamMeUp {
            mana: mana(2, [0, 1, 0, 0, 0, 0]),
        };
        assert!(beam.requires_v6());
        assert!(beam.validate().is_ok());
        assert_eq!(beam.keyword_name(), Some("beam me up"));
        assert_eq!(beam.alternate_mana_cost(), Some(mana(2, [0, 1, 0, 0, 0, 0])));
        assert_eq!(beam.cast_method(), None);
        assert!(beam.is_graveyard_permission());
        assert!(!beam.is_exile_on_resolution_or_leave());
        assert!(beam.can_cast_from_zone(Zone::Graveyard));
        assert!(!beam.can_cast_from_zone(Zone::Hand));
        let beam_json = serde_json::to_string(&beam).expect("serialize BeamMeUp");
        assert_eq!(
            serde_json::from_str::<CastPermission>(&beam_json).expect("deserialize BeamMeUp"),
            beam
        );

        let harmonize_json =
            r#"{"kind":"harmonize","mana":{"generic":3,"colored":[0,0,0,0,1,0]}}"#;
        let harmonize: CastPermission =
            serde_json::from_str(harmonize_json).expect("deserialize plain Harmonize");
        assert_eq!(
            harmonize,
            CastPermission::Harmonize {
                mana: mana(3, [0, 0, 0, 0, 1, 0]),
                announced_x: false,
            }
        );
        assert!(harmonize.requires_v6());
        assert!(harmonize.validate().is_ok());
        assert_eq!(harmonize.keyword_name(), Some("harmonize"));
        assert_eq!(
            harmonize.alternate_mana_cost(),
            Some(mana(3, [0, 0, 0, 0, 1, 0]))
        );
        assert_eq!(harmonize.cast_method(), Some(CastMethod::Harmonize));
        assert!(harmonize.is_graveyard_permission());
        assert!(harmonize.is_exile_on_resolution_or_leave());
        assert!(harmonize.can_cast_from_zone(Zone::Graveyard));
        assert!(!harmonize.can_cast_from_zone(Zone::Hand));
        let reencoded = serde_json::to_string(&harmonize).expect("serialize plain Harmonize");
        assert!(!reencoded.contains("announced_x"));

        let harmonize_x = CastPermission::Harmonize {
            mana: mana(0, [0, 0, 0, 0, 2, 0]),
            announced_x: true,
        };
        assert!(harmonize_x.requires_v6());
        assert!(harmonize_x.validate().is_ok());
        let x_json = serde_json::to_string(&harmonize_x).expect("serialize Harmonize with X");
        assert!(x_json.contains(r#""announced_x":true"#));
        assert_eq!(
            serde_json::from_str::<CastPermission>(&x_json).expect("deserialize Harmonize with X"),
            harmonize_x
        );

        let offering = CastPermission::Offering {
            subtype: "goblin".into(),
        };
        assert!(offering.requires_v6());
        assert!(offering.validate().is_ok());
        assert_eq!(offering.keyword_name(), Some("offering"));
        assert_eq!(offering.alternate_mana_cost(), None);
        assert_eq!(offering.cast_method(), Some(CastMethod::Offering));
        assert!(offering.is_hand_alternate_route());
        assert!(!offering.is_graveyard_permission());
        assert!(!offering.is_exile_on_resolution_or_leave());
        assert!(offering.can_cast_from_zone(Zone::Hand));
        assert!(!offering.can_cast_from_zone(Zone::Graveyard));
        let offering_json = serde_json::to_string(&offering).expect("serialize Offering");
        assert_eq!(
            serde_json::from_str::<CastPermission>(&offering_json).expect("deserialize Offering"),
            offering
        );

        for bad_subtype in ["", "   ", "Goblin", " goblin", "goblin ", "\tfox\n"] {
            let bad = CastPermission::Offering {
                subtype: bad_subtype.into(),
            };
            assert!(bad.validate().is_err(), "{bad:?} must fail validation");
        }
    }

    #[test]
    fn wave_5a_variants_contract_validation_and_serde() {
        let disturb = CastPermission::Disturb {
            mana: mana(3, [1, 0, 0, 0, 0, 0]),
            front_face: "Lunarch Veteran".into(),
            back_face: "Luminous Phantom".into(),
            instance_id: "card:lunarch_veteran-1".into(),
        };
        assert!(disturb.requires_v6());
        assert!(disturb.validate().is_ok());
        assert_eq!(disturb.keyword_name(), Some("disturb"));
        assert_eq!(disturb.alternate_mana_cost(), Some(mana(3, [1, 0, 0, 0, 0, 0])));
        assert_eq!(disturb.cast_method(), None);
        assert!(disturb.is_graveyard_permission());
        assert!(disturb.can_cast_from_zone(Zone::Graveyard));
        assert!(!disturb.can_cast_from_zone(Zone::Hand));
        let disturb_json = serde_json::to_string(&disturb).expect("serialize Disturb");
        assert_eq!(
            serde_json::from_str::<CastPermission>(&disturb_json).expect("deserialize Disturb"),
            disturb
        );
        for bad_disturb in [
            CastPermission::Disturb {
                mana: mana(1, [0; 6]),
                front_face: "".into(),
                back_face: "Back".into(),
                instance_id: "id_1".into(),
            },
            CastPermission::Disturb {
                mana: mana(1, [0; 6]),
                front_face: "Same".into(),
                back_face: "Same".into(),
                instance_id: "id_1".into(),
            },
            CastPermission::Disturb {
                mana: mana(1, [0; 6]),
                front_face: " Front".into(),
                back_face: "Back".into(),
                instance_id: "id_1".into(),
            },
            CastPermission::Disturb {
                mana: mana(1, [0; 6]),
                front_face: "Front".into(),
                back_face: "Back".into(),
                instance_id: "bad id!".into(),
            },
        ] {
            assert!(bad_disturb.validate().is_err(), "{bad_disturb:?} must fail validation");
        }

        let impending = CastPermission::Impending {
            mana: mana(1, [0, 0, 0, 0, 2, 0]),
            time_counters: 4,
        };
        assert!(impending.requires_v6());
        assert!(impending.validate().is_ok());
        assert_eq!(impending.keyword_name(), Some("impending"));
        assert_eq!(impending.alternate_mana_cost(), Some(mana(1, [0, 0, 0, 0, 2, 0])));
        assert_eq!(impending.cast_method(), None);
        assert!(impending.is_hand_alternate_route());
        assert!(impending.can_cast_from_zone(Zone::Hand));
        assert!(!impending.can_cast_from_zone(Zone::Graveyard));
        let impending_json = serde_json::to_string(&impending).expect("serialize Impending");
        assert_eq!(
            serde_json::from_str::<CastPermission>(&impending_json).expect("deserialize Impending"),
            impending
        );
        assert!(
            CastPermission::Impending {
                mana: mana(1, [0; 6]),
                time_counters: 0,
            }
            .validate()
            .is_err()
        );

        let evoke_exile = CastPermission::EvokeHandExile {
            mana: mana(0, [0; 6]),
            exile_hand_color: ManaColor::Blue,
        };
        assert!(evoke_exile.requires_v6());
        assert!(evoke_exile.validate().is_ok());
        assert_eq!(evoke_exile.keyword_name(), Some("evoke"));
        assert_eq!(evoke_exile.alternate_mana_cost(), Some(mana(0, [0; 6])));
        assert_eq!(evoke_exile.cast_method(), Some(CastMethod::Evoke));
        assert!(evoke_exile.is_hand_alternate_route());
        assert!(evoke_exile.can_cast_from_zone(Zone::Hand));
        assert!(!evoke_exile.can_cast_from_zone(Zone::Exile));
        let evoke_exile_json =
            serde_json::to_string(&evoke_exile).expect("serialize EvokeHandExile");
        assert_eq!(
            serde_json::from_str::<CastPermission>(&evoke_exile_json)
                .expect("deserialize EvokeHandExile"),
            evoke_exile
        );
        assert!(
            CastPermission::EvokeHandExile {
                mana: mana(0, [0; 6]),
                exile_hand_color: ManaColor::Colorless,
            }
            .validate()
            .is_err()
        );

        let once_own_turn = CastPermission::SourceOnceOwnTurn {
            origins: vec![SourceCastOrigin::Hand, SourceCastOrigin::Graveyard],
            predicates_any: vec![ObjectPredicate {
                zones: vec![Zone::Hand, Zone::Graveyard],
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            }],
            without_mana_cost: true,
        };
        assert!(once_own_turn.requires_v6());
        assert!(once_own_turn.validate().is_ok());
        assert_eq!(once_own_turn.keyword_name(), None);
        assert_eq!(once_own_turn.alternate_mana_cost(), None);
        assert_eq!(once_own_turn.cast_method(), None);
        assert!(once_own_turn.can_cast_from_zone(Zone::Hand));
        assert!(once_own_turn.can_cast_from_zone(Zone::Graveyard));
        assert!(!once_own_turn.can_cast_from_zone(Zone::Library));
        let once_json = serde_json::to_string(&once_own_turn).expect("serialize SourceOnceOwnTurn");
        assert_eq!(
            serde_json::from_str::<CastPermission>(&once_json)
                .expect("deserialize SourceOnceOwnTurn"),
            once_own_turn
        );
        for bad_once in [
            CastPermission::SourceOnceOwnTurn {
                origins: vec![],
                predicates_any: vec![ObjectPredicate::default()],
                without_mana_cost: false,
            },
            CastPermission::SourceOnceOwnTurn {
                origins: vec![SourceCastOrigin::Hand, SourceCastOrigin::Hand],
                predicates_any: vec![ObjectPredicate::default()],
                without_mana_cost: false,
            },
            CastPermission::SourceOnceOwnTurn {
                origins: vec![SourceCastOrigin::LibraryTop],
                predicates_any: vec![],
                without_mana_cost: false,
            },
        ] {
            assert!(bad_once.validate().is_err(), "{bad_once:?} must fail validation");
        }

        let grant = CastPermission::BattlefieldAltCostGrant {
            mana: mana(0, [0; 6]),
            origin: BattlefieldGrantOrigin::Exile,
            predicate: ObjectPredicate {
                zones: vec![Zone::Exile],
                types_all: vec![CardType::Instant],
                ..ObjectPredicate::default()
            },
            without_mana_cost: true,
            turn_limited_scope: Some(BattlefieldGrantTurnLimitedScope::ExiledSpell),
        };
        assert!(grant.requires_v6());
        assert!(grant.validate().is_ok());
        assert_eq!(grant.keyword_name(), None);
        assert_eq!(grant.alternate_mana_cost(), None);
        assert_eq!(grant.cast_method(), None);
        assert!(grant.is_exile_permission());
        assert!(grant.can_cast_from_zone(Zone::Exile));
        assert!(!grant.can_cast_from_zone(Zone::Hand));
        let grant_json =
            serde_json::to_string(&grant).expect("serialize BattlefieldAltCostGrant");
        assert!(grant_json.contains("turn_limited_scope"));
        assert_eq!(
            serde_json::from_str::<CastPermission>(&grant_json)
                .expect("deserialize BattlefieldAltCostGrant"),
            grant
        );

        let v1_grant_json = r#"{"kind":"battlefield_alt_cost_grant","mana":{"generic":1,"colored":[0,0,0,0,0,0]},"origin":"hand","predicate":{"zones":["hand"]},"without_mana_cost":false}"#;
        let v1_grant: CastPermission =
            serde_json::from_str(v1_grant_json).expect("deserialize v1 BattlefieldAltCostGrant");
        assert!(v1_grant.validate().is_ok());
        assert_eq!(v1_grant.alternate_mana_cost(), Some(mana(1, [0; 6])));
        assert!(v1_grant.can_cast_from_zone(Zone::Hand));
        assert!(!v1_grant.can_cast_from_zone(Zone::Exile));
        let v1_reencoded =
            serde_json::to_string(&v1_grant).expect("serialize v1 BattlefieldAltCostGrant");
        assert!(!v1_reencoded.contains("turn_limited_scope"));

        assert!(
            CastPermission::BattlefieldAltCostGrant {
                mana: mana(1, [0; 6]),
                origin: BattlefieldGrantOrigin::Any,
                predicate: ObjectPredicate::default(),
                without_mana_cost: true,
                turn_limited_scope: None,
            }
            .validate()
            .is_err()
        );
    }

    #[test]
    fn flash_envelope_variants_validate_and_roundtrip() {
        let variants = [
            CastPermission::ClassicFlashCleanup,
            CastPermission::ManaSurchargeFlash {
                mana: mana(2, [0; 6]),
            },
            CastPermission::TapPermanentsFlash {
                count: 3,
                permanent_types: vec![CardType::Creature],
                keywords_all: vec![Keyword::Flying],
            },
            CastPermission::CommanderTargetFlash,
        ];
        for variant in variants {
            assert!(variant.requires_v6());
            assert!(variant.validate().is_ok());
            assert_eq!(variant.keyword_name(), None);
            assert_eq!(variant.alternate_mana_cost(), None);
            assert_eq!(variant.cast_method(), None);
            assert!(variant.can_cast_from_zone(Zone::Hand));
            assert!(!variant.can_cast_from_zone(Zone::Graveyard));
            let encoded = serde_json::to_string(&variant).expect("serialize flash variant");
            assert_eq!(
                serde_json::from_str::<CastPermission>(&encoded)
                    .expect("deserialize flash variant"),
                variant
            );
        }
        assert_eq!(
            CastPermission::ManaSurchargeFlash {
                mana: mana(2, [0; 6]),
            }
            .additional_mana_cost(),
            Some(mana(2, [0; 6]))
        );
        assert!(
            CastPermission::ManaSurchargeFlash {
                mana: mana(0, [0; 6]),
            }
            .validate()
            .is_err()
        );
        assert!(
            CastPermission::TapPermanentsFlash {
                count: 0,
                permanent_types: vec![CardType::Creature],
                keywords_all: vec![Keyword::Flying],
            }
            .validate()
            .is_err()
        );
        assert!(
            CastPermission::TapPermanentsFlash {
                count: 3,
                permanent_types: vec![],
                keywords_all: vec![Keyword::Flying],
            }
            .validate()
            .is_err()
        );
    }

    #[test]
    fn buyback_additional_cost_serde_and_object_cost_conversion() {
        let sac_three_islands = BuybackAdditionalCost::Selected {
            term: SelectedCost {
                operation: SelectedOperation::Sacrifice,
                access: PayerAccess::ControlledBattlefield,
                source_relation: SourceRelation::Eligible,
                count: 3,
                predicate: Some(ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Land],
                    subtypes_all: vec!["island".into()],
                    ..ObjectPredicate::default()
                }),
            },
        };
        let discard_two = BuybackAdditionalCost::Selected {
            term: SelectedCost::discard_multiple(2, SourceRelation::Another, None),
        };
        let pay_three_life = BuybackAdditionalCost::LifePayment { amount: 3 };
        let random_discard_one = BuybackAdditionalCost::RandomDiscard { count: 1 };

        let walk = CastPermission::Buyback {
            mana: mana(0, [0; 6]),
            additional_costs: vec![sac_three_islands.clone()],
        };
        assert!(walk.validate().is_ok());
        assert!(walk.has_nonmana_buyback_cost());
        assert_eq!(walk.buyback_additional_costs().len(), 1);
        assert!(matches!(
            sac_three_islands.to_object_cost(),
            Some(ObjectCost::Selected { .. })
        ));

        let flood = CastPermission::Buyback {
            mana: mana(0, [0; 6]),
            additional_costs: vec![pay_three_life.clone(), random_discard_one.clone()],
        };
        assert!(flood.validate().is_ok());
        assert_eq!(
            pay_three_life.to_object_cost(),
            Some(ObjectCost::LifePayment { amount: 3 })
        );
        assert_eq!(random_discard_one.to_object_cost(), None);

        let encoded = serde_json::to_string(&flood).expect("serialize nonmana buyback");
        let decoded: CastPermission =
            serde_json::from_str(&encoded).expect("deserialize nonmana buyback");
        assert_eq!(decoded, flood);

        let forbid = CastPermission::Buyback {
            mana: mana(0, [0; 6]),
            additional_costs: vec![discard_two],
        };
        assert!(forbid.validate().is_ok());

        let mana_only = CastPermission::Buyback {
            mana: mana(3, [0; 6]),
            additional_costs: Vec::new(),
        };
        assert!(!mana_only.has_nonmana_buyback_cost());
        let mana_only_json = serde_json::to_string(&mana_only).expect("serialize mana buyback");
        assert!(!mana_only_json.contains("additional_costs"));
    }

    #[test]
    fn buyback_additional_cost_rejects_invalid_and_zero_terms() {
        for bad in [
            BuybackAdditionalCost::LifePayment { amount: 0 },
            BuybackAdditionalCost::RandomDiscard { count: 0 },
            BuybackAdditionalCost::Selected {
                term: SelectedCost::sacrifice(0, SourceRelation::Eligible, None),
            },
        ] {
            assert!(bad.validate().is_err());
            assert!(
                CastPermission::Buyback {
                    mana: mana(0, [0; 6]),
                    additional_costs: vec![bad],
                }
                .validate()
                .is_err()
            );
        }
    }

    #[test]
    fn buyback_stack_exit_destination_tracks_paid_flag() {
        assert_eq!(
            CastPermission::buyback_stack_exit_destination(true),
            Zone::Hand
        );
        assert_eq!(
            CastPermission::buyback_stack_exit_destination(false),
            Zone::Graveyard
        );
    }

    #[test]
    fn morph_additional_cost_serde_and_object_cost_conversion() {
        let discard_zombie = MorphAdditionalCost::Selected {
            term: SelectedCost {
                operation: SelectedOperation::Discard,
                access: PayerAccess::OwnHand,
                source_relation: SourceRelation::Eligible,
                count: 1,
                predicate: Some(ObjectPredicate {
                    zones: vec![Zone::Hand],
                    subtypes_all: vec!["zombie".into()],
                    ..ObjectPredicate::default()
                }),
            },
        };
        let return_two_islands = MorphAdditionalCost::Selected {
            term: SelectedCost {
                operation: SelectedOperation::ReturnToOwnerHand,
                access: PayerAccess::ControlledBattlefield,
                source_relation: SourceRelation::Eligible,
                count: 2,
                predicate: Some(ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    subtypes_all: vec!["island".into()],
                    ..ObjectPredicate::default()
                }),
            },
        };
        let reveal_white = MorphAdditionalCost::RevealFromHand {
            count: 1,
            predicate: Some(ObjectPredicate {
                zones: vec![Zone::Hand],
                colors_any: vec![ManaColor::White],
                ..ObjectPredicate::default()
            }),
        };
        let pay_five_life = MorphAdditionalCost::LifePayment { amount: 5 };

        let putrid_raptor = CastPermission::Morph {
            mana: mana(0, [0; 6]),
            additional_costs: vec![discard_zombie.clone()],
        };
        assert!(putrid_raptor.validate().is_ok());
        assert!(putrid_raptor.has_nonmana_morph_cost());
        assert_eq!(putrid_raptor.morph_additional_costs().len(), 1);
        assert!(matches!(
            discard_zombie.to_object_cost(),
            Some(ObjectCost::Selected { .. })
        ));

        let fathom_seer = CastPermission::Morph {
            mana: mana(0, [0; 6]),
            additional_costs: vec![return_two_islands.clone()],
        };
        assert!(fathom_seer.validate().is_ok());
        assert!(matches!(
            return_two_islands.to_object_cost(),
            Some(ObjectCost::Selected { .. })
        ));

        let watcher = CastPermission::Morph {
            mana: mana(0, [0; 6]),
            additional_costs: vec![reveal_white.clone()],
        };
        assert!(watcher.validate().is_ok());
        assert_eq!(reveal_white.to_object_cost(), None);
        let encoded = serde_json::to_string(&watcher).expect("serialize reveal morph");
        let decoded: CastPermission =
            serde_json::from_str(&encoded).expect("deserialize reveal morph");
        assert_eq!(decoded, watcher);

        let cutthroat = CastPermission::Morph {
            mana: mana(0, [0; 6]),
            additional_costs: vec![pay_five_life.clone()],
        };
        assert!(cutthroat.validate().is_ok());
        assert_eq!(
            pay_five_life.to_object_cost(),
            Some(ObjectCost::LifePayment { amount: 5 })
        );

        let mana_only = CastPermission::Morph {
            mana: mana(2, [0; 6]),
            additional_costs: Vec::new(),
        };
        assert!(!mana_only.has_nonmana_morph_cost());
        let mana_only_json = serde_json::to_string(&mana_only).expect("serialize mana morph");
        assert!(!mana_only_json.contains("additional_costs"));
    }

    #[test]
    fn morph_additional_cost_rejects_invalid_and_zero_terms() {
        for bad in [
            MorphAdditionalCost::LifePayment { amount: 0 },
            MorphAdditionalCost::RevealFromHand {
                count: 0,
                predicate: None,
            },
            MorphAdditionalCost::RevealFromHand {
                count: 1,
                predicate: Some(ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    ..ObjectPredicate::default()
                }),
            },
            MorphAdditionalCost::RevealFromHand {
                count: 1,
                predicate: Some(ObjectPredicate {
                    zones: vec![Zone::Hand],
                    controller: ControllerRelation::ContextController,
                    ..ObjectPredicate::default()
                }),
            },
            MorphAdditionalCost::RevealFromHand {
                count: 1,
                predicate: Some(ObjectPredicate {
                    zones: vec![Zone::Hand],
                    exclude_source: true,
                    ..ObjectPredicate::default()
                }),
            },
            MorphAdditionalCost::Selected {
                term: SelectedCost::discard_multiple(0, SourceRelation::Eligible, None),
            },
        ] {
            assert!(bad.validate().is_err());
            assert!(
                CastPermission::Morph {
                    mana: mana(0, [0; 6]),
                    additional_costs: vec![bad],
                }
                .validate()
                .is_err()
            );
        }
    }
}
