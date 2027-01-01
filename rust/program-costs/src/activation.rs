//! Closed battlefield activation costs and mana production.

use serde::{Deserialize, Serialize};

use super::activation_requirements::ActivationRequirements;
use super::cost::CostSpec;
use super::object_predicate::SeatRelation;
use super::quantity::QueryQuantity;
use super::selected_cost::SelectedCost;
use super::{CardType, CounterKind, ManaColor, ManaCost, ObjectPredicate};
use np_game_types::object::Zone;

pub type ManaBundle = [u32; 6];

fn is_zero(value: &u32) -> bool {
    *value == 0
}

fn default_one() -> u32 {
    1
}

fn default_true() -> bool {
    true
}

fn is_normalized_subtype(value: &str) -> bool {
    !value.is_empty()
        && value.is_ascii()
        && value.trim() == value
        && value.to_ascii_lowercase() == value
}

/// Checked total across all six mana slots in a `ManaBundle`.
pub fn checked_mana_bundle_sum(bundle: ManaBundle) -> Result<u64, &'static str> {
    bundle.into_iter().try_fold(0u64, |acc, amount| {
        acc.checked_add(u64::from(amount))
            .ok_or("mana bundle total overflow")
    })
}

/// Element-wise checked addition of two `ManaBundle` values.
pub fn checked_add_mana_bundles(
    lhs: ManaBundle,
    rhs: ManaBundle,
) -> Result<ManaBundle, &'static str> {
    let mut out = [0u32; 6];
    for (slot, (a, b)) in out.iter_mut().zip(lhs.into_iter().zip(rhs)) {
        *slot = a.checked_add(b).ok_or("mana bundle addition overflow")?;
    }
    Ok(out)
}

/// Checked multiplication producing a single-color (or colorless) `ManaBundle`.
pub fn checked_scaled_mana_bundle(
    color: ManaColor,
    count: u32,
    per_unit: u32,
) -> Result<ManaBundle, &'static str> {
    let total = count
        .checked_mul(per_unit)
        .ok_or("scaled mana bundle overflow")?;
    let mut bundle = [0u32; 6];
    bundle[color.index()] = total;
    Ok(bundle)
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationSpec {
    #[serde(default, skip_serializing_if = "ActivationAccess::is_battlefield")]
    pub access: ActivationAccess,
    pub timing: ActivationTiming,
    pub cost: ActivationCost,
    pub result: ActivationResult,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub spend_restriction: Option<ManaSpendRestriction>,
    #[serde(default, skip_serializing_if = "ActivationRequirements::is_empty")]
    pub requirements: ActivationRequirements,
}

#[derive(Clone, Copy, Debug, Default, Eq, PartialEq, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ActivationAccess {
    /// A priority stack action explicitly offered to every player.
    BattlefieldAnyPlayer,
    #[default]
    BattlefieldController,
    CyclingHand,
    OwnGraveyard,
    GraveyardOwner,
    ExileOwner,
    HandOwner,
    HandOrCommandOwner,
}

impl ActivationAccess {
    fn is_battlefield(&self) -> bool {
        *self == Self::BattlefieldController
    }

    pub const fn is_owner_zone_v6(self) -> bool {
        matches!(
            self,
            Self::GraveyardOwner | Self::ExileOwner | Self::HandOwner | Self::HandOrCommandOwner
        )
    }
}

#[derive(Clone, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ManaSpendRestriction {
    CreatureSpellOnly,
    NoncastPayment,
    NonartifactSpellProhibited,
    SpellTypesAny(Vec<CardType>),
    SpellTypesNone(Vec<CardType>),
    LegendarySpell,
    ColorlessSpell,
    MulticoloredSpell,
    DevoidSpell,
    SpellFromZone(Zone),
    SpellNotFromHand,
    SpellOwnedByAnother,
    ProhibitSpellFromHand,
    AbilityAny,
    AbilityTypesAny(Vec<CardType>),
    BattlefieldAbilityTypesAny(Vec<CardType>),
    KickedSpellOnly,
    SpellSubtypesAny(Vec<String>),
    PlaneswalkerSpellSubtypesAny(Vec<String>),
    CreatureSpellSubtype(String),
    AbilitySubtypesAny(Vec<String>),
    ChosenMonocoloredSpell,
    ChosenCreatureType(ChosenCreatureTypeSpend),
    BoundCreatureType {
        rule: ChosenCreatureTypeSpend,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        subtype: Option<String>,
    },
    LegendarySpellUncounterable,
    InstantOrSorceryUncounterable,
    /// An unrestricted lot with a consequence if used in an eligible original cast.
    CreatureCastRider(CreatureCastManaRider),
    FaceUpPermanent,
    FaceDownCastOrCreatureFaceUp,
    EquipmentSpellOrEquip,
    ColorlessEldraziSpellOrAbility,
    SpellManaValueAtLeastFiveOrPrintedX,
    CreatureSpellManaValueAtLeastFourOrPrintedX,
    OwnCommanderSpell,
    MonocoloredSpellOfColor(ManaColor),
    AnyOf(Vec<ManaSpendRestriction>),
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ChosenCreatureTypeSpend {
    CreatureSpell,
    CreatureSpellUncounterable,
    CreatureSpellOrAbility,
    SpellOrAbility,
    CreatureSpellOrLegendaryCreature,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CreatureCastManaRider {
    Haste,
    TemporaryHaste,
    DragonTemporaryHaste,
    EntryPlusOneCounter,
}

impl ManaSpendRestriction {
    pub fn requires_v6(&self) -> bool {
        matches!(
            self,
            Self::NoncastPayment
                | Self::NonartifactSpellProhibited
                | Self::SpellTypesAny(_)
                | Self::SpellTypesNone(_)
                | Self::LegendarySpell
                | Self::ColorlessSpell
                | Self::MulticoloredSpell
                | Self::DevoidSpell
                | Self::SpellFromZone(_)
                | Self::SpellNotFromHand
                | Self::SpellOwnedByAnother
                | Self::ProhibitSpellFromHand
                | Self::AbilityAny
                | Self::AbilityTypesAny(_)
                | Self::BattlefieldAbilityTypesAny(_)
                | Self::KickedSpellOnly
                | Self::PlaneswalkerSpellSubtypesAny(_)
                | Self::SpellSubtypesAny(_)
                | Self::CreatureSpellSubtype(_)
                | Self::AbilitySubtypesAny(_)
                | Self::ChosenMonocoloredSpell
                | Self::ChosenCreatureType(_)
                | Self::BoundCreatureType { .. }
                | Self::LegendarySpellUncounterable
                | Self::InstantOrSorceryUncounterable
                | Self::CreatureCastRider(_)
                | Self::FaceUpPermanent
                | Self::FaceDownCastOrCreatureFaceUp
                | Self::EquipmentSpellOrEquip
                | Self::ColorlessEldraziSpellOrAbility
                | Self::SpellManaValueAtLeastFiveOrPrintedX
                | Self::CreatureSpellManaValueAtLeastFourOrPrintedX
                | Self::OwnCommanderSpell
                | Self::MonocoloredSpellOfColor(_)
                | Self::AnyOf(_)
        )
    }

    pub fn validate(&self) -> Result<(), &'static str> {
        match self {
            Self::CreatureSpellOnly
            | Self::NoncastPayment
            | Self::NonartifactSpellProhibited
            | Self::AbilityAny
            | Self::KickedSpellOnly
            | Self::LegendarySpell
            | Self::ColorlessSpell
            | Self::MulticoloredSpell
            | Self::DevoidSpell
            | Self::SpellNotFromHand
            | Self::SpellOwnedByAnother
            | Self::ProhibitSpellFromHand
            | Self::SpellFromZone(Zone::Graveyard | Zone::Exile)
            | Self::ChosenMonocoloredSpell
            | Self::ChosenCreatureType(_)
            | Self::LegendarySpellUncounterable
            | Self::InstantOrSorceryUncounterable
            | Self::CreatureCastRider(_)
            | Self::FaceUpPermanent
            | Self::FaceDownCastOrCreatureFaceUp
            | Self::EquipmentSpellOrEquip
            | Self::ColorlessEldraziSpellOrAbility
            | Self::SpellManaValueAtLeastFiveOrPrintedX
            | Self::CreatureSpellManaValueAtLeastFourOrPrintedX
            | Self::OwnCommanderSpell => Ok(()),
            Self::BoundCreatureType { subtype, .. } => {
                if subtype.as_ref().is_some_and(|name| {
                    np_program_queries::subtypes::CREATURE_SUBTYPES
                        .binary_search(&name.as_str())
                        .is_err()
                }) {
                    return Err("bound mana restriction requires a known creature type");
                }
                Ok(())
            }
            Self::SpellFromZone(_) => Err("mana restriction has unsupported cast origin"),
            Self::MonocoloredSpellOfColor(color) => {
                if *color == ManaColor::Colorless {
                    return Err(
                        "MonocoloredSpellOfColor restriction requires a color, not colorless",
                    );
                }
                Ok(())
            }
            Self::SpellTypesAny(types) | Self::SpellTypesNone(types) => {
                if types.is_empty() {
                    return Err("SpellTypesAny mana restriction requires at least one card type");
                }
                for (index, card_type) in types.iter().enumerate() {
                    if types[..index].contains(card_type) {
                        return Err("SpellTypesAny mana restriction contains duplicate card types");
                    }
                }
                Ok(())
            }
            Self::AbilityTypesAny(types) | Self::BattlefieldAbilityTypesAny(types) => {
                if types.is_empty() {
                    return Err("AbilityTypesAny mana restriction requires at least one card type");
                }
                for (index, card_type) in types.iter().enumerate() {
                    if types[..index].contains(card_type) {
                        return Err(
                            "AbilityTypesAny mana restriction contains duplicate card types",
                        );
                    }
                }
                Ok(())
            }
            Self::CreatureSpellSubtype(subtype) => np_program_queries::subtypes::CREATURE_SUBTYPES
                .binary_search(&subtype.as_str())
                .map(|_| ())
                .map_err(|_| "creature spell mana restriction requires a known creature subtype"),
            Self::SpellSubtypesAny(subtypes)
            | Self::PlaneswalkerSpellSubtypesAny(subtypes)
            | Self::AbilitySubtypesAny(subtypes) => {
                if subtypes.is_empty() {
                    return Err("subtype mana restriction requires at least one subtype");
                }
                for (index, subtype) in subtypes.iter().enumerate() {
                    if !is_normalized_subtype(subtype) {
                        return Err("subtype mana restriction requires normalized subtypes");
                    }
                    if subtypes[..index].contains(subtype) {
                        return Err("subtype mana restriction contains duplicate subtypes");
                    }
                }
                Ok(())
            }
            Self::AnyOf(restrictions) => {
                if restrictions.len() < 2 {
                    return Err("AnyOf mana restriction requires at least two alternatives");
                }
                for (index, restriction) in restrictions.iter().enumerate() {
                    if matches!(restriction, Self::AnyOf(_)) {
                        return Err("AnyOf mana restriction cannot be nested");
                    }
                    restriction.validate()?;
                    if restrictions[..index].contains(restriction) {
                        return Err("AnyOf mana restriction contains duplicate alternatives");
                    }
                }
                Ok(())
            }
        }
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ActivationTiming {
    Priority,
    Sorcery,
    AnyUpkeep,
    EndCombat,
    ActivatorsDrawStep,
    OpponentsSorcery,
    SourceOpponentsSorcery,
}

impl ActivationTiming {
    pub const fn requires_v6(self) -> bool {
        matches!(
            self,
            Self::AnyUpkeep
                | Self::EndCombat
                | Self::ActivatorsDrawStep
                | Self::OpponentsSorcery
                | Self::SourceOpponentsSorcery
        )
    }
}

/// CR 722.1 Station activation cost (tap other creature(s) you control).
#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct StationCost {
    pub count: u8,
    #[serde(default = "default_true")]
    pub other_creature: bool,
}

impl StationCost {
    pub fn validate(self) -> Result<(), &'static str> {
        if self.count == 0 {
            return Err("station cost creature count must be positive");
        }
        Ok(())
    }
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCost {
    pub mana: ManaCost,
    pub tap_source: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub untap_source: bool,
    pub sacrifice_source: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub exile_source: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub discard_source: bool,
    #[serde(default, skip_serializing_if = "is_zero")]
    pub life_payment: u32,
    #[serde(default, skip_serializing_if = "is_zero")]
    pub energy_payment: u32,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub loyalty_delta: Option<i32>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub crew_power: Option<u32>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub selected_cost: Option<SelectedCost>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub station: Option<StationCost>,
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(
    rename_all = "snake_case",
    tag = "kind",
    content = "value",
    deny_unknown_fields
)]
pub enum ActivationResult {
    Mana(ManaOutput),
    Stack,
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(
    rename_all = "snake_case",
    tag = "kind",
    content = "value",
    deny_unknown_fields
)]
pub enum ManaOutput {
    FixedBundle(ManaBundle),
    OneFrom(ManaColorDomain),
    OneEachFromDomain {
        domain: ManaColorDomain,
    },
    MultipleOfOneColor {
        amount: u32,
        domain: ManaColorDomain,
    },
    Combination {
        amount: u32,
        domain: ManaColorDomain,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        distinct_colors: bool,
    },
    ChosenColor,
    ChosenColorOption {
        amount: u32,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        fixed_alternative: Option<ManaBundle>,
    },
    Quantity {
        quantity: QueryQuantity,
    },
    ControlledLandSubtypePair {
        subtypes: [String; 2],
        output: ManaBundle,
    },
    ControlledCreatureThreshold {
        minimum_count: u32,
        output: ManaBundle,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        predicate: Option<ObjectPredicate>,
    },
    PublicBoard {
        quantity: QueryQuantity,
        color: ManaColor,
        #[serde(default = "default_one")]
        per_unit: u32,
    },
    OpponentsAttackedThisTurn {
        color: ManaColor,
        #[serde(default = "default_one")]
        per_opponent: u32,
    },
    StorageSplit {
        domain: ManaColorDomain,
        counter: CounterKind,
        #[serde(default)]
        base_amount: u32,
    },
    LandPotential {
        scope: LandManaPotentialScope,
    },
    LandPlayThisTurn {
        normal: ManaColor,
        played: ManaColor,
    },
    Scalar {
        amount: ScalarManaAmount,
        domain: ManaColorDomain,
        #[serde(default = "default_one")]
        per_unit: u32,
    },
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum LandManaPotentialScope {
    OpponentColors,
    ControlledColors,
    ControlledBasicColors,
    ControlledTypes,
    ControlledTypesPayLife,
    ControlledTypesWithPlusOneCounter,
}

impl LandManaPotentialScope {
    pub const fn includes_colorless(self) -> bool {
        matches!(
            self,
            Self::ControlledTypes
                | Self::ControlledTypesPayLife
                | Self::ControlledTypesWithPlusOneCounter
        )
    }

    pub const fn requires_source_counter(self) -> bool {
        matches!(self, Self::ControlledTypesWithPlusOneCounter)
    }
}

/// Source of the dynamic integer quantity for `ManaOutput::Scalar`.
#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(
    rename_all = "snake_case",
    tag = "kind",
    content = "value",
    deny_unknown_fields
)]
pub enum ScalarManaAmount {
    Quantity { quantity: QueryQuantity },
    BasicLandTypeCombination,
    ControlledDefenderCombination,
    SourcePowerCombination,
    PaidSacrificeManaValue,
    PublicBoard(BoardManaAmount),
}

/// Visible board facts used when a mana ability resolves.
#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum BoardManaAmount {
    LargestCreatureTypeGroup,
    CompletedDungeon,
    HoldsInitiative,
    ControlsNamedCreatures([String; 2]),
}

impl BoardManaAmount {
    fn validate(&self, domain: &ManaColorDomain, per_unit: u32) -> Result<(), &'static str> {
        use ManaColorDomain::FixedColors;
        if per_unit != 1 {
            return Err("public board mana requires one unit per measured quantity");
        }
        let colors: &[ManaColor] = match self {
            Self::LargestCreatureTypeGroup => &ManaColor::ALL[..5],
            Self::CompletedDungeon => &[ManaColor::Green],
            Self::HoldsInitiative | Self::ControlsNamedCreatures(_) => &[ManaColor::Colorless],
        };
        if !matches!(domain, FixedColors(actual) if actual == colors) {
            return Err("public board mana has the wrong output colors");
        }
        if let Self::ControlsNamedCreatures([first, second]) = self
            && (!super::quantity::is_valid_card_name(first)
                || !super::quantity::is_valid_card_name(second)
                || first.to_lowercase() != *first
                || second.to_lowercase() != *second
                || first == second)
        {
            return Err("named creature mana requires two distinct normalized names");
        }
        Ok(())
    }
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(
    rename_all = "snake_case",
    tag = "kind",
    content = "value",
    deny_unknown_fields
)]
pub enum ManaColorDomain {
    FixedColors(Vec<ManaColor>),
    CommanderIdentity,
    QueryColors {
        relation: SeatRelation,
        predicate: ObjectPredicate,
    },
}

/// Color-domain and per-unit scaling binding for evaluating `ManaOutput::Quantity`.
///
/// Kept separate from `ManaOutput::Quantity` to preserve compatibility with existing
/// `ManaOutput::Quantity { quantity }` constructors and patterns across lowering,
/// validation, and tests until downstream callers adopt the binding together.
#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct QuantityManaBinding {
    pub domain: ManaColorDomain,
    #[serde(default = "default_one")]
    pub per_unit: u32,
}

impl ManaColorDomain {
    pub const fn requires_v6(&self) -> bool {
        matches!(self, Self::QueryColors { .. })
    }

    pub fn validate(&self) -> Result<(), &'static str> {
        match self {
            Self::FixedColors(colors)
                if !colors.is_empty() && colors.windows(2).all(|pair| pair[0] < pair[1]) =>
            {
                Ok(())
            }
            Self::CommanderIdentity => Ok(()),
            Self::QueryColors {
                relation: _,
                predicate,
            } => {
                predicate
                    .validate()
                    .map_err(|_| "invalid mana color domain predicate")?;
                if predicate.zones.is_empty() {
                    return Err("query mana color domain predicate requires at least one zone");
                }
                Ok(())
            }
            Self::FixedColors(_) => {
                Err("fixed mana color domain must be non-empty and strictly sorted")
            }
        }
    }

    pub fn resolve_colors(
        &self,
        commander_colors: &[ManaColor],
    ) -> Result<Vec<ManaColor>, &'static str> {
        self.validate()?;
        match self {
            Self::FixedColors(colors) => Ok(colors.clone()),
            Self::CommanderIdentity => Ok(ManaColor::ALL
                .into_iter()
                .filter(|color| commander_colors.contains(color))
                .collect()),
            Self::QueryColors { .. } => {
                Err("query mana color domain requires live board state to resolve")
            }
        }
    }
}

impl QuantityManaBinding {
    pub fn single_color(color: ManaColor, per_unit: u32) -> Self {
        Self {
            domain: ManaColorDomain::FixedColors(vec![color]),
            per_unit,
        }
    }

    pub fn fixed_colors(colors: Vec<ManaColor>, per_unit: u32) -> Self {
        Self {
            domain: ManaColorDomain::FixedColors(colors),
            per_unit,
        }
    }

    pub const fn commander_identity(per_unit: u32) -> Self {
        Self {
            domain: ManaColorDomain::CommanderIdentity,
            per_unit,
        }
    }

    pub fn validate(&self) -> Result<(), &'static str> {
        if self.per_unit == 0 {
            return Err("quantity mana multiplier must be positive");
        }
        self.domain.validate()
    }

    pub fn resolve_bundles(
        &self,
        count: u32,
        commander_colors: &[ManaColor],
    ) -> Result<Vec<(ManaColor, ManaBundle)>, &'static str> {
        self.validate()?;
        if count == 0 {
            return Ok(Vec::new());
        }
        let colors = self.domain.resolve_colors(commander_colors)?;
        let mut modes = Vec::with_capacity(colors.len());
        for color in colors {
            modes.push((
                color,
                checked_scaled_mana_bundle(color, count, self.per_unit)?,
            ));
        }
        Ok(modes)
    }
}

impl ActivationCost {
    pub fn reserves_source(&self) -> bool {
        self.tap_source
            || self.untap_source
            || self.sacrifice_source
            || self.exile_source
            || self.discard_source
    }

    pub fn costs_mana(&self) -> bool {
        self.mana.generic > 0 || self.mana.colored.iter().any(|&amount| amount != 0)
    }

    pub const fn has_non_mana_payment(&self) -> bool {
        self.life_payment > 0
            || self.energy_payment > 0
            || self.loyalty_delta.is_some()
            || self.crew_power.is_some()
            || self.selected_cost.is_some()
            || self.station.is_some()
    }

    pub const fn requires_v6(&self) -> bool {
        self.untap_source || self.exile_source || self.discard_source || self.has_non_mana_payment()
    }

    pub fn validate(&self) -> Result<(), &'static str> {
        if self.tap_source && self.untap_source {
            return Err("activation cost cannot both tap and untap its source");
        }
        if self.exile_source && self.sacrifice_source {
            return Err("activation cost cannot both sacrifice and exile its source");
        }
        if self.discard_source
            && (self.tap_source || self.untap_source || self.sacrifice_source || self.exile_source)
        {
            return Err(
                "activation cost cannot combine discard_source with tap, untap, sacrifice, or exile",
            );
        }
        if self.crew_power == Some(0) {
            return Err("crew power requirement must be positive");
        }
        if let Some(selected) = &self.selected_cost {
            selected
                .validate()
                .map_err(|_| "invalid selected activation cost")?;
        }
        if let Some(station) = self.station {
            station.validate()?;
        }
        let mut colored_sum = 0u32;
        for amount in self.mana.colored {
            colored_sum = colored_sum
                .checked_add(u32::from(amount))
                .ok_or("activation mana cost overflow")?;
        }
        let _total = colored_sum
            .checked_add(u32::from(self.mana.generic))
            .ok_or("activation mana cost overflow")?;
        Ok(())
    }
}

impl ActivationSpec {
    /// A tapped, color-distributed Storage payment that produces only Dragon
    /// spell or ability mana. Other restricted allocation shapes stay closed.
    pub fn is_dragon_storage(&self) -> bool {
        matches!(&self.result,
            ActivationResult::Mana(ManaOutput::StorageSplit {
                domain:ManaColorDomain::FixedColors(colors),counter:CounterKind::Storage,base_amount:0,
            }) if colors.as_slice()==&ManaColor::ALL[..5])
            && matches!(&self.spend_restriction,Some(ManaSpendRestriction::AnyOf(rules))
                if matches!(rules.as_slice(),
                    [ManaSpendRestriction::AbilitySubtypesAny(ability),ManaSpendRestriction::SpellSubtypesAny(spell)]
                        | [ManaSpendRestriction::SpellSubtypesAny(spell),ManaSpendRestriction::AbilitySubtypesAny(ability)]
                    if ability.as_slice()==["dragon"] && spell.as_slice()==["dragon"]))
            && self.access == ActivationAccess::BattlefieldController
            && self.timing == ActivationTiming::Priority
            && self.cost.tap_source
            && !self.cost.untap_source
            && !self.cost.sacrifice_source
            && !self.cost.exile_source
            && !self.cost.discard_source
            && !self.cost.costs_mana()
            && !self.cost.has_non_mana_payment()
            && self.requirements.is_empty()
    }

    pub fn live_allocation(&self) -> Option<(&ScalarManaAmount, &[ManaColor])> {
        match &self.result {
            ActivationResult::Mana(ManaOutput::Scalar {
                amount:
                    amount @ (ScalarManaAmount::ControlledDefenderCombination
                    | ScalarManaAmount::SourcePowerCombination),
                domain: ManaColorDomain::FixedColors(colors),
                ..
            }) => Some((amount, colors)),
            _ => None,
        }
    }

    pub fn allocated_storage_colors(&self) -> Option<&[ManaColor]> {
        let ActivationResult::Mana(output) = &self.result else {
            return None;
        };
        if !(output.storage_pair().is_some() || self.is_dragon_storage()) {
            return None;
        }
        match output {
            ManaOutput::StorageSplit {
                domain: ManaColorDomain::FixedColors(colors),
                ..
            } => Some(colors),
            _ => None,
        }
    }

    pub fn requires_v6(&self) -> bool {
        self.access == ActivationAccess::BattlefieldAnyPlayer
            || self.access.is_owner_zone_v6()
            || self.timing.requires_v6()
            || self.cost.requires_v6()
            || self.requirements.requires_v6()
            || self
                .spend_restriction
                .as_ref()
                .is_some_and(ManaSpendRestriction::requires_v6)
            || matches!(&self.result, ActivationResult::Mana(output) if output.requires_v6())
    }

    pub fn from_v1(output: ManaColor) -> Self {
        let mut bundle = [0; 6];
        bundle[output.index()] = 1;
        Self {
            access: ActivationAccess::BattlefieldController,
            timing: ActivationTiming::Priority,
            cost: ActivationCost {
                mana: ManaCost {
                    generic: 0,
                    colored: [0; 6],
                },
                tap_source: true,
                untap_source: false,
                sacrifice_source: false,
                exile_source: false,
                discard_source: false,
                life_payment: 0,
                energy_payment: 0,
                loyalty_delta: None,
                crew_power: None,
                selected_cost: None,
                station: None,
            },
            result: ActivationResult::Mana(ManaOutput::FixedBundle(bundle)),
            spend_restriction: None,
            requirements: ActivationRequirements::default(),
        }
    }

    pub fn validate_zone_access(
        &self,
        supplemental: Option<&CostSpec>,
    ) -> Result<(), &'static str> {
        let hand_exile_fixed_mana = self.access == ActivationAccess::HandOwner
            && self.cost.exile_source
            && matches!(
                self.result,
                ActivationResult::Mana(ManaOutput::FixedBundle(_))
            );
        let allows_exile_source = matches!(
            self.access,
            ActivationAccess::GraveyardOwner | ActivationAccess::OwnGraveyard
        ) || hand_exile_fixed_mana;
        let allows_discard_source = self.access == ActivationAccess::HandOwner;
        let valid_exile = !self.cost.exile_source || allows_exile_source;
        let valid_discard = !self.cost.discard_source || allows_discard_source;
        let life_only_cycling = self.access == ActivationAccess::CyclingHand
            && self.timing == ActivationTiming::Priority
            && self.requirements.is_empty()
            && self.cost.life_payment > 0
            && !self.cost.costs_mana()
            && self.cost.energy_payment == 0
            && self.cost.selected_cost.is_none()
            && supplemental.is_none();
        let valid_price = if life_only_cycling {
            true
        } else if self.access.is_owner_zone_v6() {
            self.cost.costs_mana()
                || self.cost.life_payment > 0
                || self.cost.energy_payment > 0
                || self.cost.selected_cost.is_some()
                || (self.cost.exile_source && allows_exile_source)
                || (self.cost.discard_source && allows_discard_source)
                || !self.requirements.price_options.is_empty()
                || supplemental.is_some()
        } else {
            (self.timing == ActivationTiming::Priority || self.timing == ActivationTiming::Sorcery)
                && (self.cost.costs_mana()
                    || (self.cost.exile_source && allows_exile_source)
                    || (self.access == ActivationAccess::OwnGraveyard
                        && !self.requirements.price_options.is_empty())
                    || supplemental.is_some())
                && !self.cost.has_non_mana_payment()
        };
        let valid_result = (self.result == ActivationResult::Stack || hand_exile_fixed_mana)
            && (!self.cost.discard_source || self.result == ActivationResult::Stack);
        if valid_price
            && valid_exile
            && valid_discard
            && valid_result
            && !self.cost.tap_source
            && !self.cost.untap_source
            && !self.cost.sacrifice_source
            && self.cost.loyalty_delta.is_none()
            && self.cost.crew_power.is_none()
            && self.cost.station.is_none()
            && self.spend_restriction.is_none()
        {
            Ok(())
        } else {
            Err("Other-zone activation requires its exact fixed stack-ability price")
        }
    }

    pub fn validate_stack_result(
        &self,
        supplemental: Option<&CostSpec>,
    ) -> Result<(), &'static str> {
        self.validate_stack_result_for_version(supplemental, 0)
    }

    pub fn validate_stack_result_for_version(
        &self,
        supplemental: Option<&CostSpec>,
        version: u16,
    ) -> Result<(), &'static str> {
        if self.cost.costs_mana()
            || self.cost.reserves_source()
            || self.cost.has_non_mana_payment()
            || supplemental.is_some()
            || self.requirements.source_counter.is_some()
            || !self.requirements.price_options.is_empty()
        {
            Ok(())
        } else if self.timing == ActivationTiming::Sorcery {
            // Pre-v6 whole-card validation binds this to exact ordinary Equip.
            Ok(())
        } else if version >= 6
            && matches!(
                self.access,
                ActivationAccess::BattlefieldController | ActivationAccess::BattlefieldAnyPlayer
            )
        {
            // Schema-v6 admits verified battlefield {0}: stack activations
            // (e.g. en-Kor, Reconnaissance, Blinking Spirit, Ghost Town, Chronatog).
            Ok(())
        } else {
            Err("unsupported activation with no payable cost")
        }
    }

    pub fn validate_mana_result(&self, output: &ManaOutput) -> Result<(), &'static str> {
        self.validate_mana_result_with_supplemental(output, None)
    }

    fn mana_supplemental_ok(&self, cost: &CostSpec) -> bool {
        if cost.is_single_hand_discard() {
            return self.access == ActivationAccess::BattlefieldController
                && self.timing == ActivationTiming::Priority
                && self.requirements.is_empty()
                && self.spend_restriction.is_none()
                && !self.cost.has_non_mana_payment()
                && !self.cost.untap_source
                && !self.cost.exile_source
                && !self.cost.discard_source
                && !(self.cost.tap_source && self.cost.sacrifice_source)
                && (!self.cost.costs_mana() || self.cost.tap_source)
                && matches!(
                    self.result,
                    ActivationResult::Mana(ManaOutput::FixedBundle(_))
                );
        }
        self.timing == ActivationTiming::Priority
            && !self.cost.exile_source
            && cost.x_units == 0
            && cost.kicker.is_none()
            && !cost.objects.is_empty()
            && cost.objects.iter().all(|object| {
                object.is_tap_payment()
                    || matches!(
                        object,
                        super::cost::ObjectCost::Sacrifice { .. }
                            | super::cost::ObjectCost::Selected {
                                term: super::selected_cost::SelectedCost {
                                    operation: super::selected_cost::SelectedOperation::Sacrifice,
                                    ..
                                },
                            }
                    )
            })
    }

    pub fn validate_mana_result_with_supplemental(
        &self,
        output: &ManaOutput,
        supplemental: Option<&CostSpec>,
    ) -> Result<(), &'static str> {
        if self.requirements.mana_self_damage.is_some() && !self.is_mana_self_damage() {
            return Err(
                "Mana self-damage requires a priority battlefield tap-only mana ability with no other costs, restrictions or requirements",
            );
        }
        if self.requirements.skip_actor_untap && !self.is_skip_actor_untap() {
            return Err(
                "Skip-actor-untap mana requires a priority battlefield tap-only mana ability with no other costs, restrictions or requirements",
            );
        }
        let hand_exile_fixed_mana = self.access == ActivationAccess::HandOwner
            && self.timing == ActivationTiming::Priority
            && self.cost.exile_source
            && !self.cost.tap_source
            && !self.cost.untap_source
            && !self.cost.sacrifice_source
            && !self.cost.costs_mana()
            && !self.cost.has_non_mana_payment()
            && self.cost.loyalty_delta.is_none()
            && self.cost.crew_power.is_none()
            && self.spend_restriction.is_none()
            && supplemental.is_none()
            && matches!(output, ManaOutput::FixedBundle(_));
        if self.cost.exile_source && !hand_exile_fixed_mana {
            return Err("unsupported mana activation cost");
        }
        if self.cost.untap_source {
            return Err("unsupported mana activation cost");
        }
        if hand_exile_fixed_mana
            || self.is_tap_sacrifice_mana()
            || (supplemental.is_none() && self.is_tap_sacrifice_mana_life(output))
            || (self.timing == ActivationTiming::Priority
                && self.cost.tap_source
                && !self.cost.sacrifice_source
                && !self.cost.costs_mana())
            || (self.timing == ActivationTiming::Priority
                && (self.requirements.source_counter.is_some()
                    || !self.requirements.price_options.is_empty()
                    || self.cost.selected_cost.is_some()))
            || supplemental.is_some_and(|cost| self.mana_supplemental_ok(cost))
        {
            output.validate()
        } else if self.timing == ActivationTiming::Priority {
            super::cost::validate_priced_mana_input(self.cost.clone(), output)
                .map_err(|_| "unsupported mana activation cost")?;
            output.validate()
        } else {
            Err("unsupported mana activation cost")
        }
    }

    /// True when this activation matches the closed v6 tap-only mana self-damage shape.
    pub fn is_mana_self_damage(&self) -> bool {
        self.access == ActivationAccess::BattlefieldController
            && self.timing == ActivationTiming::Priority
            && self.cost.tap_source
            && !self.cost.sacrifice_source
            && !self.cost.exile_source
            && !self.cost.costs_mana()
            && !self.cost.has_non_mana_payment()
            && self.spend_restriction.is_none()
            && matches!(&self.result, ActivationResult::Mana(_))
            && self.requirements.has_only_mana_self_damage()
    }

    /// True when this activation matches the closed v6 tap-only mana skip-actor-untap shape.
    pub fn is_skip_actor_untap(&self) -> bool {
        self.access == ActivationAccess::BattlefieldController
            && self.timing == ActivationTiming::Priority
            && self.cost.tap_source
            && !self.cost.sacrifice_source
            && !self.cost.exile_source
            && !self.cost.costs_mana()
            && !self.cost.has_non_mana_payment()
            && self.spend_restriction.is_none()
            && matches!(&self.result, ActivationResult::Mana(_))
            && self.requirements.has_only_skip_actor_untap()
    }

    /// True when this activation is a priority battlefield tap-source mana ability
    /// whose sole requirement is a `PublicCondition` (no counter payment, usage limit,
    /// alternate price option, attachment rule, or self-damage).
    ///
    /// Note: `actions::activation::battlefield_available` evaluates
    /// `activation_requirements::holds` -> `layers::public_condition_holds` before
    /// offering, announcing, or funding; `activate_mana` pays `life_payment` via
    /// `events::pay_activation_life`; `basic_fixed_mana` requires
    /// `requirements.is_empty()` so conditional mana is never reversible/ignorable.
    /// Cross-step condition re-checking during multi-source funding plans must also
    /// be added in `events::mana_production::prepare_mana_production` before
    /// removing the lowering gate in `lowering/activations.rs:4616`.
    pub fn is_conditional_mana(&self) -> bool {
        self.access == ActivationAccess::BattlefieldController
            && self.timing == ActivationTiming::Priority
            && self.cost.tap_source
            && !self.cost.sacrifice_source
            && !self.cost.exile_source
            && !self.cost.costs_mana()
            && self.cost.loyalty_delta.is_none()
            && self.cost.crew_power.is_none()
            && self.cost.selected_cost.is_none()
            && self.cost.station.is_none()
            && matches!(&self.result, ActivationResult::Mana(_))
            && self.requirements.condition.is_some()
            && self.requirements.source_counter.is_none()
            && !self.requirements.has_limits()
            && self.requirements.price_options.is_empty()
            && self.requirements.attachment.is_none()
            && self.requirements.mana_self_damage.is_none()
            && !self.requirements.skip_actor_untap
    }

    /// True when this activation is a priority battlefield mana ability carrying
    /// one or more admitted requirement fields (`condition`, `source_counter`,
    /// activation limits, or alternate `price_options`) and no attachment or
    /// `mana_self_damage`.
    pub fn has_admitted_mana_requirements(&self) -> bool {
        self.access == ActivationAccess::BattlefieldController
            && self.timing == ActivationTiming::Priority
            && !self.cost.exile_source
            && self.cost.loyalty_delta.is_none()
            && self.cost.crew_power.is_none()
            && self.cost.selected_cost.is_none()
            && self.cost.station.is_none()
            && matches!(&self.result, ActivationResult::Mana(_))
            && self.requirements.attachment.is_none()
            && self.requirements.mana_self_damage.is_none()
            && !self.requirements.skip_actor_untap
            && (self.requirements.condition.is_some()
                || self.requirements.source_counter.is_some()
                || self.requirements.has_limits()
                || !self.requirements.price_options.is_empty())
    }

    pub fn validate(&self, supplemental: Option<&CostSpec>) -> Result<(), &'static str> {
        self.validate_for_version(supplemental, 0)
    }

    pub fn validate_for_version(
        &self,
        supplemental: Option<&CostSpec>,
        version: u16,
    ) -> Result<(), &'static str> {
        self.requirements
            .validate()
            .map_err(|_| "invalid activation requirements")?;
        if let Some((amount, _)) = self.live_allocation() {
            use super::activation_requirements::ActivationUseLimit;
            let shape_ok = match amount {
                ScalarManaAmount::ControlledDefenderCombination => {
                    self.cost.tap_source && self.requirements.is_empty()
                }
                ScalarManaAmount::SourcePowerCombination => {
                    !self.cost.tap_source
                        && self.requirements
                            == (ActivationRequirements {
                                limit: Some(ActivationUseLimit::YourTurnOnly),
                                extra_limits: vec![ActivationUseLimit::OncePerTurn],
                                ..ActivationRequirements::default()
                            })
                }
                _ => false,
            };
            if version != 6
                || supplemental.is_some()
                || self.access != ActivationAccess::BattlefieldController
                || self.timing != ActivationTiming::Priority
                || self.cost.untap_source
                || self.cost.sacrifice_source
                || self.cost.discard_source
                || self.cost.exile_source
                || self.cost.costs_mana()
                || self.cost.has_non_mana_payment()
                || self.spend_restriction.is_some()
                || !shape_ok
            {
                return Err(
                    "live mana distribution requires its exact battlefield payment and timing",
                );
            }
        }
        if let Some(rider) = self.requirements.mana_aftermath
            && (version < 6
                || supplemental.is_some()
                || self.access != ActivationAccess::BattlefieldController
                || self.timing != ActivationTiming::Priority
                || !self.cost.tap_source
                || self.cost.sacrifice_source
                || self.cost.untap_source
                || self.cost.discard_source
                || self.cost.exile_source
                || self.cost.has_non_mana_payment()
                || !matches!(&self.result, ActivationResult::Mana(output) if rider.matches_output(output))
                || match rider {
                    super::activation_requirements::ManaAftermath::ExertSource => {
                        self.cost.mana
                            != (ManaCost {
                                generic: 0,
                                colored: [0, 0, 0, 1, 0, 0],
                            })
                            || self.spend_restriction
                                != Some(ManaSpendRestriction::CreatureCastRider(
                                    CreatureCastManaRider::TemporaryHaste,
                                ))
                            || self.requirements
                                != (ActivationRequirements {
                                    mana_aftermath: Some(rider),
                                    ..ActivationRequirements::default()
                                })
                    }
                    _ => self.cost.costs_mana() || self.spend_restriction.is_some(),
                })
        {
            return Err("mana aftermath requires its exact schema-v6 tap output and price");
        }
        if self.requirements.boast
            && (version < 6
                || self.access != ActivationAccess::BattlefieldController
                || self.result != ActivationResult::Stack
                || self.timing != ActivationTiming::Priority
                || self.requirements.condition
                    != Some(super::quantity::PublicCondition::SourceAttackedThisTurn)
                || self.requirements.limit
                    != Some(super::activation_requirements::ActivationUseLimit::OncePerTurn)
                || !self.requirements.extra_limits.is_empty())
        {
            return Err("Boast requires its once-per-turn attacked-source priority window");
        }
        if let Some(rider) = self.requirements.mana_life_gain
            && (version < 6
                || supplemental.is_some()
                || self.access != ActivationAccess::BattlefieldController
                || self.timing != ActivationTiming::Priority
                || !self.cost.tap_source
                || self.cost.sacrifice_source
                    != (rider
                        == super::activation_requirements::ManaLifeGain::TwoAfterSourceSacrifice)
                || self.cost.untap_source
                || self.cost.discard_source
                || self.cost.exile_source
                || self.cost.costs_mana()
                || self.cost.has_non_mana_payment()
                || self.spend_restriction.is_some()
                || !matches!(&self.result, ActivationResult::Mana(output) if rider.matches_output(output)))
        {
            return Err("mana life gain requires its exact schema-v6 tap-only output");
        }
        if self.requirements.minimum_source_power.is_some()
            && (version < 6
                || self.access != ActivationAccess::BattlefieldController
                || self.timing != ActivationTiming::Priority
                || self.result != ActivationResult::Stack
                || !self.cost.tap_source
                || self.cost.sacrifice_source
                || self.cost.exile_source
                || self.cost.discard_source
                || self.cost.has_non_mana_payment()
                || supplemental.is_some())
        {
            return Err("power-gated activation requires a battlefield tap stack ability");
        }
        self.cost.validate()?;
        if self
            .requirements
            .condition
            .as_ref()
            .and_then(ActivationRequirements::activation_flyer_query)
            .is_some()
            && (version < 6
                || self.result != ActivationResult::Stack
                || self.access != ActivationAccess::BattlefieldController)
        {
            return Err(
                "completed activation condition requires a v6 battlefield stack activation",
            );
        }
        if self.cost.discard_source
            && (self.access != ActivationAccess::HandOwner
                || self.result != ActivationResult::Stack)
        {
            return Err("discard_source requires a HandOwner stack activation");
        }
        if let Some(generic) = self.requirements.waterbend {
            use super::activation_requirements::ActivationUseLimit;
            let limit = match self.requirements.limit {
                None | Some(ActivationUseLimit::YourTurnOnly) => (2..=6).contains(&generic),
                Some(ActivationUseLimit::ExhaustOnce) => generic == 20 && !self.cost.tap_source,
                _ => false,
            };
            if version < 6
                || !limit
                || self.cost.mana.generic != generic
                || self.cost.mana.colored != [0; 6]
                || self.timing != ActivationTiming::Priority
                || self.access != ActivationAccess::BattlefieldController
                || self.result != ActivationResult::Stack
                || self.cost.untap_source
                || self.cost.sacrifice_source
                || self.cost.discard_source
                || self.cost.exile_source
                || self.cost.has_non_mana_payment()
                || self.spend_restriction.is_some()
                || supplemental.is_some()
                || self.requirements
                    != (ActivationRequirements {
                        waterbend: Some(generic),
                        limit: self.requirements.limit,
                        ..ActivationRequirements::default()
                    })
            {
                return Err("unsupported fixed Waterbend activation price");
            }
        }
        if self.requirements.pay_mana_of_source_chosen_color
            && (version != 6
                || self.access != ActivationAccess::BattlefieldController
                || self.timing != ActivationTiming::Priority
                || self.result != ActivationResult::Stack
                || !self.cost.tap_source
                || self.cost.untap_source
                || self.cost.sacrifice_source
                || self.cost.exile_source
                || self.cost.discard_source
                || self.cost.has_non_mana_payment()
                || self.cost.mana
                    != (ManaCost {
                        generic: 3,
                        colored: [0; 6],
                    })
                || supplemental.is_some()
                || self.spend_restriction.is_some()
                || self.requirements
                    != (ActivationRequirements {
                        pay_mana_of_source_chosen_color: true,
                        ..Default::default()
                    }))
        {
            return Err("chosen-color draw requires its exact tap and mana payment");
        }
        if let Some(payment) = self.requirements.source_payment {
            use super::activation_requirements::ActivationSourcePayment;
            if version < 6
                || self.access != ActivationAccess::BattlefieldController
                || self.timing != ActivationTiming::Priority
                || self.result != ActivationResult::Stack
                || self.spend_restriction.is_some()
                || supplemental.is_some()
                || self.requirements
                    != (ActivationRequirements {
                        source_payment: Some(payment),
                        ..ActivationRequirements::default()
                    })
                || self.cost.untap_source
                || self.cost.sacrifice_source
                || self.cost.exile_source
                || self.cost.discard_source
                || self.cost.life_payment != 0
                || self.cost.energy_payment != 0
                || self.cost.loyalty_delta.is_some()
                || self.cost.crew_power.is_some()
                || self.cost.selected_cost.is_some()
                || self.cost.station.is_some()
                || (matches!(
                    payment,
                    ActivationSourcePayment::Exert
                        | ActivationSourcePayment::MillOne
                        | ActivationSourcePayment::DiscardHand
                ) && !self.cost.tap_source)
                || (payment == ActivationSourcePayment::MillOne && self.cost.costs_mana())
                || (payment == ActivationSourcePayment::HalfLifeUp && self.cost.tap_source)
                || (payment == ActivationSourcePayment::CommanderIdentityLife
                    && (!self.cost.tap_source
                        || self.cost.mana
                            != (ManaCost {
                                generic: 3,
                                colored: [0; 6],
                            })))
                || (payment == ActivationSourcePayment::PlaceMinusOneMinusOne
                    && (self.cost.tap_source || self.cost.costs_mana()))
            {
                return Err("invalid battlefield activation source payment");
            }
        }
        if let ActivationResult::Mana(output) = &self.result
            && output.storage_pair().is_some()
            && (version < 6
                || self.access != ActivationAccess::BattlefieldController
                || self.timing != ActivationTiming::Priority
                || self.cost.mana.generic != 1
                || self.cost.mana.colored != [0; 6]
                || self.cost.reserves_source()
                || self.cost.has_non_mana_payment()
                || supplemental.is_some()
                || self.spend_restriction.is_some()
                || !self.requirements.is_empty())
        {
            return Err("storage pair requires the dedicated generic-one counter removal price");
        }
        if self.requirements.forecast
            && (version < 6
                || self.access != ActivationAccess::HandOwner
                || self.result != ActivationResult::Stack
                || self.cost.discard_source
                || self.cost.exile_source)
        {
            return Err(
                "forecast requires a schema-v6 HandOwner stack activation without discard or exile",
            );
        }
        if version < 6
            && (self.timing.requires_v6()
                || self.access == ActivationAccess::HandOrCommandOwner
                || self.cost.selected_cost.is_some()
                || self.cost.station.is_some()
                || matches!(
                    &self.result,
                    ActivationResult::Mana(output)
                        if matches!(
                            output,
                            ManaOutput::OneEachFromDomain { .. }
                                | ManaOutput::Combination { .. }
                                | ManaOutput::ChosenColorOption { .. }
                        )
                            || output
                                .bound_color_domain()
                                .is_some_and(|domain| domain.requires_v6())
                ))
        {
            return Err(
                "wave 5A activation timing, access, cost or color-domain mana requires schema-v6",
            );
        }
        // A restricted allocation needs both authenticated X payment and
        // per-lot spending eligibility. A zero-output fallback proves neither.
        if self.spend_restriction.is_some()
            && matches!(
                self.result,
                ActivationResult::Mana(ManaOutput::StorageSplit { .. })
            )
            && !(version >= 6 && supplemental.is_none() && self.is_dragon_storage())
        {
            return Err("restricted storage split has no exact payment and spending authority");
        }
        if let Some(price) = supplemental.filter(|price| price.loyalty_x)
            && (version < 6
                || self.cost.loyalty_delta != Some(0)
                || self.cost.costs_mana()
                || self.cost.reserves_source()
                || self.cost.life_payment > 0
                || self.cost.energy_payment > 0
                || self.cost.selected_cost.is_some()
                || !self.requirements.is_empty()
                || self.spend_restriction.is_some()
                || price.validate_for_activation().is_err())
        {
            return Err("announced loyalty requires a dedicated battlefield loyalty activation");
        }
        if self.cost.loyalty_delta.is_some()
            && (self.access != ActivationAccess::BattlefieldController
                || self.timing != ActivationTiming::Sorcery
                || self.result != ActivationResult::Stack
                || self.cost.crew_power.is_some()
                || self.cost.station.is_some())
        {
            return Err("loyalty activation requires a battlefield sorcery stack ability");
        }
        if self.cost.crew_power.is_some()
            && (self.access != ActivationAccess::BattlefieldController
                || self.result != ActivationResult::Stack
                || self.cost.reserves_source()
                || self.cost.costs_mana()
                || self.cost.station.is_some())
        {
            return Err(
                "crew activation requires a battlefield stack ability without tap, sacrifice or mana cost",
            );
        }
        if self.cost.station.is_some()
            && (self.access != ActivationAccess::BattlefieldController
                || self.timing != ActivationTiming::Sorcery
                || self.result != ActivationResult::Stack
                || self.cost.reserves_source()
                || self.cost.costs_mana()
                || self.cost.loyalty_delta.is_some()
                || self.cost.crew_power.is_some())
        {
            return Err(
                "station activation requires a battlefield sorcery stack ability without tap, sacrifice, exile, mana, loyalty or crew cost",
            );
        }
        if self.requirements.saddle_threshold.is_some()
            && (version < 6
                || self.access != ActivationAccess::BattlefieldController
                || self.timing != ActivationTiming::Sorcery
                || self.result != ActivationResult::Stack
                || self.cost.reserves_source()
                || self.cost.costs_mana()
                || self.cost.has_non_mana_payment()
                || self.spend_restriction.is_some()
                || self.requirements.condition.is_some()
                || self.requirements.source_counter.is_some()
                || self.requirements.has_limits()
                || !self.requirements.price_options.is_empty()
                || self.requirements.attachment.is_some()
                || self.requirements.mana_self_damage.is_some()
                || self.requirements.skip_actor_untap
                || self.requirements.class_level_equals.is_some()
                || self.requirements.local_mana_adjustment.is_some()
                || self.requirements.forecast)
        {
            return Err(
                "saddle activation requires a schema-v6 battlefield sorcery stack ability with no auxiliary costs or requirements",
            );
        }
        if self.timing == ActivationTiming::EndCombat
            && (version < 6
                || self.access != ActivationAccess::BattlefieldController
                || self.result != ActivationResult::Stack)
        {
            return Err("end-of-combat timing requires a controlled battlefield stack ability");
        }
        if self.access == ActivationAccess::BattlefieldAnyPlayer {
            let valid_price = match self.timing {
                ActivationTiming::Priority => self.cost.mana.colored == [0; 6],
                ActivationTiming::AnyUpkeep
                | ActivationTiming::ActivatorsDrawStep
                | ActivationTiming::SourceOpponentsSorcery => {
                    self.cost.mana.generic > 0 && self.cost.mana.colored == [0; 6]
                }
                _ => false,
            };
            if version < 6
                || !valid_price
                || self.result != ActivationResult::Stack
                || supplemental.is_some()
                || self.cost.reserves_source()
                || self.cost.has_non_mana_payment()
                || self.spend_restriction.is_some()
                || !self.requirements.is_empty()
            {
                return Err("public battlefield action has an unsupported timing or payment");
            }
            return Ok(());
        }
        if self.timing == ActivationTiming::SourceOpponentsSorcery {
            return Err("source-opponent sorcery timing requires public battlefield access");
        }
        if self.access != ActivationAccess::BattlefieldController {
            self.validate_zone_access(supplemental)?;
            if !matches!(
                self.result,
                ActivationResult::Mana(ManaOutput::FixedBundle(_))
            ) {
                return Ok(());
            }
        }
        let mana_supplemental_ok = supplemental.is_some_and(|cost| {
            (version >= 6 || !cost.is_single_hand_discard()) && self.mana_supplemental_ok(cost)
        });
        if supplemental.is_some_and(|cost| {
            (cost.objects.is_empty()
                && cost.x_units == 0
                && !cost.loyalty_x
                && cost.random_discard == 0)
                || cost.kicker.is_some()
        }) || !matches!(self.result, ActivationResult::Stack)
            && ((supplemental.is_some() && !mana_supplemental_ok)
                || (!self.requirements.is_empty()
                    && self.requirements.mana_life_gain.is_none()
                    && self.requirements.mana_aftermath.is_none()
                    && !self.requirements.has_only_mana_self_damage()
                    && !self.requirements.has_only_skip_actor_untap()
                    && !self.is_conditional_mana()
                    && !self.has_admitted_mana_requirements()))
        {
            return Err(
                "Supplemental activation prices require an ordinary authored stack ability",
            );
        }
        if self.requirements.mana_self_damage.is_some() && !self.is_mana_self_damage() {
            return Err(
                "Mana self-damage requires a priority battlefield tap-only mana ability with no other costs, restrictions or requirements",
            );
        }
        if self.requirements.skip_actor_untap && !self.is_skip_actor_untap() {
            return Err(
                "Skip-actor-untap mana requires a priority battlefield tap-only mana ability with no other costs, restrictions or requirements",
            );
        }
        if let Some(restriction) = &self.spend_restriction {
            if matches!(restriction, ManaSpendRestriction::BoundCreatureType { .. })
                || matches!(restriction, ManaSpendRestriction::AnyOf(branches)
                    if branches.iter().any(|branch| matches!(branch,
                        ManaSpendRestriction::BoundCreatureType { .. } | ManaSpendRestriction::ChosenCreatureType(_))))
            {
                return Err("chosen creature type is bound only by live mana production");
            }
            restriction.validate()?;
            if !matches!(&self.result, ActivationResult::Mana(_)) {
                return Err("Mana spend restriction requires a mana activation result");
            }
        }
        match &self.result {
            ActivationResult::Stack => {
                self.validate_stack_result_for_version(supplemental, version)
            }
            // The live-allocation branch above already verifies the version,
            // timing, complete price and exact use limits. Ordinary priced
            // mana validation has no tap-free scalar result path.
            ActivationResult::Mana(output) if self.live_allocation().is_some() => output.validate(),
            ActivationResult::Mana(output) => {
                self.validate_mana_result_with_supplemental(output, supplemental)
            }
        }
    }

    pub fn is_tap_sacrifice_mana_life(&self, output: &ManaOutput) -> bool {
        use super::activation_requirements::ManaLifeGain::TwoAfterSourceSacrifice;

        self.access == ActivationAccess::BattlefieldController
            && self.timing == ActivationTiming::Priority
            && self.cost.tap_source
            && self.cost.sacrifice_source
            && !self.cost.costs_mana()
            && !self.cost.has_non_mana_payment()
            && !self.cost.untap_source
            && !self.cost.discard_source
            && !self.cost.exile_source
            && self.spend_restriction.is_none()
            && self.requirements
                == (ActivationRequirements {
                    mana_life_gain: Some(TwoAfterSourceSacrifice),
                    ..ActivationRequirements::default()
                })
            && matches!(&self.result, ActivationResult::Mana(authored) if authored == output)
            && TwoAfterSourceSacrifice.matches_output(output)
    }

    pub fn is_tap_sacrifice_mana(&self) -> bool {
        self.access == ActivationAccess::BattlefieldController
            && self.timing == ActivationTiming::Priority
            && self.cost.sacrifice_source
            && self.spend_restriction.is_none()
            && match &self.result {
                ActivationResult::Mana(ManaOutput::FixedBundle(_)) => true,
                ActivationResult::Mana(ManaOutput::OneFrom(ManaColorDomain::FixedColors(
                    colors,
                )))
                | ActivationResult::Mana(ManaOutput::MultipleOfOneColor {
                    domain: ManaColorDomain::FixedColors(colors),
                    ..
                })
                | ActivationResult::Mana(ManaOutput::Combination {
                    domain: ManaColorDomain::FixedColors(colors),
                    ..
                }) => colors.as_slice() == &ManaColor::ALL[..5],
                ActivationResult::Mana(output) => {
                    self.cost.tap_source
                        && !self.cost.costs_mana()
                        && !self.cost.has_non_mana_payment()
                        && !self.cost.untap_source
                        && !self.cost.discard_source
                        && !self.cost.exile_source
                        && self.cost.selected_cost.is_none()
                        && self.cost.station.is_none()
                        && self.requirements.is_empty()
                        && output.is_source_counter_sacrifice_output()
                }
                _ => false,
            }
    }
}

impl ManaOutput {
    pub const fn requires_v6(&self) -> bool {
        match self {
            Self::FixedBundle(_) | Self::ChosenColor => false,
            Self::OneFrom(domain) => domain.requires_v6(),
            Self::OneEachFromDomain { .. }
            | Self::MultipleOfOneColor { .. }
            | Self::Combination { .. }
            | Self::ChosenColorOption { .. }
            | Self::Quantity { .. }
            | Self::ControlledLandSubtypePair { .. }
            | Self::ControlledCreatureThreshold { .. }
            | Self::PublicBoard { .. }
            | Self::OpponentsAttackedThisTurn { .. }
            | Self::StorageSplit { .. }
            | Self::LandPotential { .. }
            | Self::LandPlayThisTurn { .. }
            | Self::Scalar { .. } => true,
        }
    }

    pub const fn is_dynamic(&self) -> bool {
        self.requires_v6()
    }

    pub const fn requires_color_domain_binding(&self) -> bool {
        matches!(self, Self::Quantity { .. })
    }

    /// Read the source counter stock before committing the tap and sacrifice.
    pub fn is_source_counter_sacrifice_output(&self) -> bool {
        use super::quantity::{QueryDomain, QueryReduction};
        let Self::Scalar {
            amount: ScalarManaAmount::Quantity { quantity },
            domain: ManaColorDomain::FixedColors(colors),
            per_unit: 1,
        } = self
        else {
            return false;
        };
        if quantity.reduction != QueryReduction::Count
            || quantity.predicate != ObjectPredicate::default()
        {
            return false;
        }
        match quantity.domain {
            QueryDomain::SourceCounter {
                counter: CounterKind::Stash | CounterKind::Petal,
            } => colors.as_slice() == &ManaColor::ALL[..5],
            QueryDomain::SourceCounter {
                counter: CounterKind::Charge,
            } => colors.as_slice() == [ManaColor::Colorless],
            _ => false,
        }
    }

    /// The pair has variable X with no bonus and no prescribed color ratio.
    pub fn storage_pair(&self) -> Option<[ManaColor; 2]> {
        let Self::StorageSplit {
            domain: ManaColorDomain::FixedColors(colors),
            counter: CounterKind::Storage,
            base_amount: 0,
        } = self
        else {
            return None;
        };
        let [first, second] = colors.as_slice() else {
            return None;
        };
        (*first != *second && !colors.contains(&ManaColor::Colorless)).then_some([*first, *second])
    }

    pub fn quantity(&self) -> Option<&QueryQuantity> {
        match self {
            Self::Quantity { quantity }
            | Self::PublicBoard { quantity, .. }
            | Self::Scalar {
                amount: ScalarManaAmount::Quantity { quantity },
                ..
            } => Some(quantity),
            Self::FixedBundle(_)
            | Self::OneFrom(_)
            | Self::OneEachFromDomain { .. }
            | Self::MultipleOfOneColor { .. }
            | Self::Combination { .. }
            | Self::ChosenColor
            | Self::ChosenColorOption { .. }
            | Self::ControlledLandSubtypePair { .. }
            | Self::ControlledCreatureThreshold { .. }
            | Self::OpponentsAttackedThisTurn { .. }
            | Self::StorageSplit { .. }
            | Self::LandPotential { .. }
            | Self::LandPlayThisTurn { .. }
            | Self::Scalar {
                amount:
                    ScalarManaAmount::PaidSacrificeManaValue
                    | ScalarManaAmount::BasicLandTypeCombination
                    | ScalarManaAmount::ControlledDefenderCombination
                    | ScalarManaAmount::SourcePowerCombination
                    | ScalarManaAmount::PublicBoard(_),
                ..
            } => None,
        }
    }

    pub fn bound_color_domain(&self) -> Option<ManaColorDomain> {
        match self {
            Self::OneFrom(domain)
            | Self::OneEachFromDomain { domain }
            | Self::MultipleOfOneColor { domain, .. }
            | Self::Combination { domain, .. }
            | Self::StorageSplit { domain, .. }
            | Self::Scalar { domain, .. } => Some(domain.clone()),
            Self::PublicBoard { color, .. } | Self::OpponentsAttackedThisTurn { color, .. } => {
                Some(ManaColorDomain::FixedColors(vec![*color]))
            }
            Self::FixedBundle(_)
            | Self::ChosenColor
            | Self::ChosenColorOption { .. }
            | Self::Quantity { .. }
            | Self::ControlledLandSubtypePair { .. }
            | Self::ControlledCreatureThreshold { .. }
            | Self::LandPotential { .. }
            | Self::LandPlayThisTurn { .. } => None,
        }
    }

    pub const fn per_unit(&self) -> Option<u32> {
        match self {
            Self::PublicBoard { per_unit, .. } | Self::Scalar { per_unit, .. } => Some(*per_unit),
            Self::OpponentsAttackedThisTurn { per_opponent, .. } => Some(*per_opponent),
            Self::FixedBundle(_)
            | Self::OneFrom(_)
            | Self::OneEachFromDomain { .. }
            | Self::MultipleOfOneColor { .. }
            | Self::Combination { .. }
            | Self::ChosenColor
            | Self::ChosenColorOption { .. }
            | Self::Quantity { .. }
            | Self::ControlledLandSubtypePair { .. }
            | Self::ControlledCreatureThreshold { .. }
            | Self::StorageSplit { .. }
            | Self::LandPotential { .. }
            | Self::LandPlayThisTurn { .. } => None,
        }
    }

    pub fn evaluate_land_subtype_pair_bundle(
        &self,
        has_both: bool,
    ) -> Result<Option<ManaBundle>, &'static str> {
        let Self::ControlledLandSubtypePair { output, .. } = self else {
            return Ok(None);
        };
        if checked_mana_bundle_sum(*output)? == 0 {
            return Err("land subtype pair mana output must be positive");
        }
        Ok(Some(if has_both { *output } else { [0; 6] }))
    }

    pub fn evaluate_threshold_bundle(
        &self,
        count: u32,
    ) -> Result<Option<ManaBundle>, &'static str> {
        let Self::ControlledCreatureThreshold {
            minimum_count,
            output,
            ..
        } = self
        else {
            return Ok(None);
        };
        if *minimum_count == 0 {
            return Err("creature threshold minimum must be positive");
        }
        if checked_mana_bundle_sum(*output)? == 0 {
            return Err("creature threshold mana output must be positive");
        }
        Ok(Some(if count >= *minimum_count {
            *output
        } else {
            [0; 6]
        }))
    }

    pub fn evaluate_scaled_bundle(&self, count: u32) -> Result<Option<ManaBundle>, &'static str> {
        let (color, multiplier) = match self {
            Self::PublicBoard {
                color, per_unit, ..
            } => (*color, *per_unit),
            Self::OpponentsAttackedThisTurn {
                color,
                per_opponent,
            } => (*color, *per_opponent),
            _ => return Ok(None),
        };
        if multiplier == 0 {
            return Err("dynamic mana multiplier must be positive");
        }
        Ok(Some(checked_scaled_mana_bundle(color, count, multiplier)?))
    }

    pub fn resolve_quantity_with_binding(
        &self,
        binding: &QuantityManaBinding,
        count: u32,
        commander_colors: &[ManaColor],
    ) -> Result<Vec<(ManaColor, ManaBundle)>, &'static str> {
        if !self.requires_color_domain_binding() {
            return Err("quantity mana binding applies only to ManaOutput::Quantity");
        }
        self.validate()?;
        binding.resolve_bundles(count, commander_colors)
    }

    pub fn validate(&self) -> Result<(), &'static str> {
        match self {
            Self::FixedBundle(bundle) if checked_mana_bundle_sum(*bundle)? > 0 => Ok(()),
            Self::OneFrom(domain) => {
                domain.validate()?;
                if matches!(domain, ManaColorDomain::FixedColors(colors) if colors.len() < 2) {
                    return Err("invalid fixed mana output or color domain");
                }
                Ok(())
            }
            Self::OneEachFromDomain { domain } => {
                domain.validate()?;
                Ok(())
            }
            Self::MultipleOfOneColor { amount, domain } => {
                if *amount < 2 {
                    return Err("multiple-of-one-color mana amount must be at least 2");
                }
                domain.validate()?;
                if matches!(domain, ManaColorDomain::FixedColors(colors) if colors.len() < 2) {
                    return Err("invalid fixed mana output or color domain");
                }
                Ok(())
            }
            Self::Combination {
                amount,
                domain,
                distinct_colors,
            } => super::mana_combination::validate_combination(*amount, domain, *distinct_colors),
            Self::ChosenColor => Ok(()),
            Self::ChosenColorOption {
                amount,
                fixed_alternative,
            } => {
                if *amount == 0 {
                    return Err("chosen color mana amount must be positive");
                }
                if let Some(bundle) = fixed_alternative {
                    if checked_mana_bundle_sum(*bundle)? == 0 {
                        return Err("chosen color fixed alternative bundle must be positive");
                    }
                }
                Ok(())
            }
            Self::Quantity { quantity } => quantity
                .validate()
                .map_err(|_| "invalid dynamic mana quantity"),
            Self::ControlledLandSubtypePair { subtypes, output } => {
                if !is_normalized_subtype(&subtypes[0])
                    || !is_normalized_subtype(&subtypes[1])
                    || subtypes[0] == subtypes[1]
                {
                    return Err("land subtype pair requires two distinct normalized subtypes");
                }
                if checked_mana_bundle_sum(*output)? == 0 {
                    return Err("land subtype pair mana output must be positive");
                }
                Ok(())
            }
            Self::ControlledCreatureThreshold {
                minimum_count,
                output,
                predicate,
            } => {
                if *minimum_count == 0 {
                    return Err("creature threshold minimum must be positive");
                }
                if checked_mana_bundle_sum(*output)? == 0 {
                    return Err("creature threshold mana output must be positive");
                }
                if let Some(pred) = predicate {
                    pred.validate()
                        .map_err(|_| "invalid creature threshold predicate")?;
                    if pred.zones.as_slice() != [Zone::Battlefield] {
                        return Err("creature threshold predicate must target the battlefield");
                    }
                }
                Ok(())
            }
            Self::PublicBoard {
                quantity,
                color: _,
                per_unit,
            } => {
                if *per_unit == 0 {
                    return Err("public board mana multiplier must be positive");
                }
                quantity
                    .validate()
                    .map_err(|_| "invalid public board mana quantity")?;
                if quantity.domain.expected_zone() != Some(Zone::Battlefield) {
                    return Err("public board mana output requires a battlefield query domain");
                }
                Ok(())
            }
            Self::OpponentsAttackedThisTurn {
                color: _,
                per_opponent,
            } => {
                if *per_opponent == 0 {
                    return Err("opponents-attacked mana multiplier must be positive");
                }
                Ok(())
            }
            Self::StorageSplit {
                domain,
                counter,
                base_amount,
            } => {
                if !matches!(counter, CounterKind::Storage | CounterKind::Charge) {
                    return Err("storage split mana requires storage or charge counters");
                }
                let ManaColorDomain::FixedColors(colors) = domain else {
                    return Err("storage split mana requires a fixed color domain");
                };
                domain.validate()?;
                if *base_amount == 0 && colors.len() < 2 {
                    return Err(
                        "storage split mana with base_amount 0 requires at least two colors",
                    );
                }
                Ok(())
            }
            Self::LandPotential { .. } => Ok(()),
            Self::LandPlayThisTurn { normal, played } => {
                if normal == played {
                    return Err("land-play-this-turn mana requires two distinct colors");
                }
                Ok(())
            }
            Self::Scalar {
                amount,
                domain,
                per_unit,
            } => {
                if *per_unit == 0 {
                    return Err("scalar mana multiplier must be positive");
                }
                domain.validate()?;
                if matches!(
                    amount,
                    ScalarManaAmount::BasicLandTypeCombination
                        | ScalarManaAmount::ControlledDefenderCombination
                ) && (*per_unit != 1
                    || !matches!(domain, ManaColorDomain::FixedColors(colors)
                        if colors.as_slice() == &ManaColor::ALL[..5]))
                {
                    return Err("domain combinations require one unit and all five colors");
                }
                if matches!(amount, ScalarManaAmount::SourcePowerCombination)
                    && (*per_unit != 1
                        || !matches!(domain, ManaColorDomain::FixedColors(colors)
                        if colors.as_slice() == [ManaColor::Blue, ManaColor::Red]))
                {
                    return Err(
                        "source-power mana distribution requires exactly the blue and red lanes",
                    );
                }
                if let ScalarManaAmount::PublicBoard(board) = amount {
                    board.validate(domain, *per_unit)?;
                }
                if let ScalarManaAmount::Quantity { quantity } = amount {
                    quantity
                        .validate()
                        .map_err(|_| "invalid scalar mana quantity")?;
                }
                Ok(())
            }
            _ => Err("invalid fixed mana output or color domain"),
        }
    }

    pub fn unit_alternatives(&self) -> bool {
        match self {
            Self::FixedBundle(bundle) => checked_mana_bundle_sum(*bundle) == Ok(1),
            Self::OneFrom(_) | Self::ChosenColor => true,
            Self::ChosenColorOption {
                amount,
                fixed_alternative,
            } => {
                *amount == 1
                    && fixed_alternative
                        .is_none_or(|bundle| checked_mana_bundle_sum(bundle) == Ok(1))
            }
            Self::MultipleOfOneColor { .. }
            | Self::Combination { .. }
            | Self::OneEachFromDomain { .. }
            | Self::Quantity { .. }
            | Self::ControlledLandSubtypePair { .. }
            | Self::ControlledCreatureThreshold { .. }
            | Self::PublicBoard { .. }
            | Self::OpponentsAttackedThisTurn { .. }
            | Self::StorageSplit { .. }
            | Self::LandPotential { .. }
            | Self::LandPlayThisTurn { .. }
            | Self::Scalar { .. } => false,
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::quantity::{QueryDomain, QueryReduction};

    fn zero_mana() -> ManaCost {
        ManaCost {
            generic: 0,
            colored: [0; 6],
        }
    }

    fn base_cost() -> ActivationCost {
        ActivationCost {
            mana: zero_mana(),
            tap_source: false,
            untap_source: false,
            sacrifice_source: false,
            exile_source: false,
            discard_source: false,
            life_payment: 0,
            energy_payment: 0,
            loyalty_delta: None,
            crew_power: None,
            selected_cost: None,
            station: None,
        }
    }

    #[test]
    fn restricted_storage_requires_exact_dragon_payment_and_color_domain() {
        let mut spec = ActivationSpec {
            access: ActivationAccess::BattlefieldController,
            timing: ActivationTiming::Priority,
            cost: ActivationCost {
                tap_source: true,
                ..base_cost()
            },
            result: ActivationResult::Mana(ManaOutput::StorageSplit {
                domain: ManaColorDomain::FixedColors(ManaColor::ALL[..5].to_vec()),
                counter: CounterKind::Storage,
                base_amount: 0,
            }),
            spend_restriction: Some(ManaSpendRestriction::AnyOf(vec![
                ManaSpendRestriction::AbilitySubtypesAny(vec!["dragon".into()]),
                ManaSpendRestriction::SpellSubtypesAny(vec!["dragon".into()]),
            ])),
            requirements: ActivationRequirements::default(),
        };
        spec.validate_for_version(None, 6).unwrap();
        assert!(spec.validate_for_version(None, 5).is_err());
        let mut invalid = spec.clone();
        invalid.cost.tap_source = false;
        assert!(invalid.validate_for_version(None, 6).is_err());
        invalid = spec.clone();
        invalid.spend_restriction = Some(ManaSpendRestriction::SpellSubtypesAny(vec![
            "dragon".into(),
        ]));
        assert!(invalid.validate_for_version(None, 6).is_err());
        spec.result = ActivationResult::Mana(ManaOutput::StorageSplit {
            domain: ManaColorDomain::FixedColors(vec![ManaColor::Blue]),
            counter: CounterKind::Charge,
            base_amount: 1,
        });
        assert!(spec.validate_for_version(None, 6).is_err());
        spec.spend_restriction = None;
        spec.validate_for_version(None, 6).unwrap();
    }

    #[test]
    fn extended_activation_costs_access_and_dynamic_mana_validate() {
        let life_mana = ActivationSpec {
            access: ActivationAccess::BattlefieldController,
            timing: ActivationTiming::Priority,
            cost: ActivationCost {
                tap_source: true,
                life_payment: 1,
                ..base_cost()
            },
            result: ActivationResult::Mana(ManaOutput::FixedBundle([0, 1, 0, 0, 0, 0])),
            spend_restriction: None,
            requirements: ActivationRequirements::default(),
        };
        assert!(life_mana.validate(None).is_ok());
        assert!(life_mana.cost.requires_v6());

        let loyalty = ActivationSpec {
            access: ActivationAccess::BattlefieldController,
            timing: ActivationTiming::Sorcery,
            cost: ActivationCost {
                loyalty_delta: Some(-2),
                ..base_cost()
            },
            result: ActivationResult::Stack,
            spend_restriction: None,
            requirements: ActivationRequirements::default(),
        };
        assert!(loyalty.validate(None).is_ok());
        let loyalty_zero = ActivationSpec {
            cost: ActivationCost {
                loyalty_delta: Some(0),
                ..base_cost()
            },
            ..loyalty.clone()
        };
        assert!(loyalty_zero.validate(None).is_ok());
        let loyalty_instant = ActivationSpec {
            timing: ActivationTiming::Priority,
            ..loyalty
        };
        assert!(loyalty_instant.validate(None).is_err());

        let crew = ActivationSpec {
            access: ActivationAccess::BattlefieldController,
            timing: ActivationTiming::Priority,
            cost: ActivationCost {
                crew_power: Some(3),
                ..base_cost()
            },
            result: ActivationResult::Stack,
            spend_restriction: None,
            requirements: ActivationRequirements::default(),
        };
        assert!(crew.validate(None).is_ok());
        let crew_zero = ActivationSpec {
            cost: ActivationCost {
                crew_power: Some(0),
                ..base_cost()
            },
            ..crew
        };
        assert!(crew_zero.validate(None).is_err());

        for access in [
            ActivationAccess::GraveyardOwner,
            ActivationAccess::ExileOwner,
            ActivationAccess::HandOwner,
        ] {
            assert!(access.is_owner_zone_v6());
            let spec = ActivationSpec {
                access,
                timing: ActivationTiming::Sorcery,
                cost: ActivationCost {
                    mana: ManaCost {
                        generic: 2,
                        colored: [0; 6],
                    },
                    ..base_cost()
                },
                result: ActivationResult::Stack,
                spend_restriction: None,
                requirements: ActivationRequirements::default(),
            };
            assert!(spec.validate(None).is_ok());
            let unpaid = ActivationSpec {
                cost: base_cost(),
                ..spec
            };
            assert!(unpaid.validate(None).is_err());
        }

        let dyn_mana = ManaOutput::Quantity {
            quantity: QueryQuantity {
                domain: QueryDomain::Battlefield,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    ..ObjectPredicate::default()
                },
                reduction: QueryReduction::Count,
            },
        };
        assert!(dyn_mana.requires_v6());
        assert!(dyn_mana.validate().is_ok());
        assert!(!dyn_mana.unit_alternatives());
    }

    #[test]
    fn dynamic_mana_variants_validate_and_round_trip() {
        let pair = ManaOutput::ControlledLandSubtypePair {
            subtypes: ["forest".into(), "mountain".into()],
            output: [0, 0, 0, 1, 1, 0],
        };
        assert!(pair.validate().is_ok());
        assert!(pair.requires_v6());
        assert!(pair.is_dynamic());
        assert!(!pair.unit_alternatives());

        let bad_pair = ManaOutput::ControlledLandSubtypePair {
            subtypes: ["forest".into(), "forest".into()],
            output: [0, 0, 0, 0, 1, 0],
        };
        assert!(bad_pair.validate().is_err());

        let threshold = ManaOutput::ControlledCreatureThreshold {
            minimum_count: 3,
            output: [0, 0, 0, 0, 2, 0],
            predicate: Some(ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..ObjectPredicate::default()
            }),
        };
        assert!(threshold.validate().is_ok());
        assert!(threshold.requires_v6());

        let bad_threshold = ManaOutput::ControlledCreatureThreshold {
            minimum_count: 0,
            output: [0, 0, 0, 0, 1, 0],
            predicate: None,
        };
        assert!(bad_threshold.validate().is_err());

        let board = ManaOutput::PublicBoard {
            quantity: QueryQuantity {
                domain: QueryDomain::Battlefield,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    ..ObjectPredicate::default()
                },
                reduction: QueryReduction::Count,
            },
            color: ManaColor::Green,
            per_unit: 1,
        };
        assert!(board.validate().is_ok());
        assert!(board.requires_v6());

        let attacked = ManaOutput::OpponentsAttackedThisTurn {
            color: ManaColor::Red,
            per_opponent: 2,
        };
        assert!(attacked.validate().is_ok());
        assert!(attacked.requires_v6());

        let bad_attacked = ManaOutput::OpponentsAttackedThisTurn {
            color: ManaColor::Colorless,
            per_opponent: 0,
        };
        assert!(bad_attacked.validate().is_err());

        for sample in [pair, threshold, board, attacked] {
            let encoded = serde_json::to_string(&sample).expect("serialize ManaOutput");
            let decoded: ManaOutput =
                serde_json::from_str(&encoded).expect("deserialize ManaOutput");
            assert_eq!(decoded, sample);
        }

        // Backwards-compatible default for `per_opponent` and `predicate`.
        let legacy_attacked: ManaOutput = serde_json::from_str(
            r#"{"kind":"opponents_attacked_this_turn","value":{"color":"colorless"}}"#,
        )
        .expect("deserialize legacy opponents_attacked_this_turn");
        assert_eq!(
            legacy_attacked,
            ManaOutput::OpponentsAttackedThisTurn {
                color: ManaColor::Colorless,
                per_opponent: 1,
            }
        );
    }

    #[test]
    fn mana_bundle_checked_arithmetic_prevents_overflow() {
        assert_eq!(
            checked_add_mana_bundles([1, 2, 0, 0, 0, 1], [0, 1, 0, 3, 0, 2]),
            Ok([1, 3, 0, 3, 0, 3])
        );
        assert!(checked_add_mana_bundles([u32::MAX, 0, 0, 0, 0, 0], [1, 0, 0, 0, 0, 0]).is_err());
        assert_eq!(
            checked_scaled_mana_bundle(ManaColor::Green, 3, 2),
            Ok([0, 0, 0, 0, 6, 0])
        );
        assert!(checked_scaled_mana_bundle(ManaColor::Green, u32::MAX, 2).is_err());
        assert_eq!(
            checked_mana_bundle_sum([u32::MAX; 6]),
            Ok(u64::from(u32::MAX) * 6)
        );
    }

    #[test]
    fn mana_self_damage_carve_out_admits_valid_and_rejects_invalid_shapes() {
        let valid = ActivationSpec {
            access: ActivationAccess::BattlefieldController,
            timing: ActivationTiming::Priority,
            cost: ActivationCost {
                tap_source: true,
                ..base_cost()
            },
            result: ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 0, 0, 1, 0])),
            spend_restriction: None,
            requirements: ActivationRequirements {
                mana_self_damage: Some(1),
                class_level_equals: None,
                ..ActivationRequirements::default()
            },
        };
        assert!(valid.requires_v6());
        assert!(valid.is_mana_self_damage());
        assert!(valid.validate(None).is_ok());

        let zero_damage = ActivationSpec {
            requirements: ActivationRequirements {
                mana_self_damage: Some(0),
                class_level_equals: None,
                ..ActivationRequirements::default()
            },
            ..valid.clone()
        };
        assert!(zero_damage.validate(None).is_err());

        let stack_damage = ActivationSpec {
            result: ActivationResult::Stack,
            ..valid.clone()
        };
        assert!(!stack_damage.is_mana_self_damage());
        assert!(stack_damage.validate(None).is_err());

        let skip_valid = ActivationSpec {
            requirements: ActivationRequirements {
                skip_actor_untap: true,
                ..ActivationRequirements::default()
            },
            ..valid.clone()
        };
        assert!(skip_valid.requires_v6());
        assert!(skip_valid.is_skip_actor_untap());
        assert!(skip_valid.validate(None).is_ok());

        let skip_stack = ActivationSpec {
            result: ActivationResult::Stack,
            ..skip_valid.clone()
        };
        assert!(!skip_stack.is_skip_actor_untap());
        assert!(skip_stack.validate(None).is_err());

        let skip_with_damage = ActivationSpec {
            requirements: ActivationRequirements {
                mana_self_damage: Some(1),
                skip_actor_untap: true,
                ..ActivationRequirements::default()
            },
            ..valid.clone()
        };
        assert!(!skip_with_damage.is_skip_actor_untap());
        assert!(skip_with_damage.validate(None).is_err());

        let sac_damage = ActivationSpec {
            cost: ActivationCost {
                tap_source: true,
                sacrifice_source: true,
                ..base_cost()
            },
            ..valid.clone()
        };
        assert!(sac_damage.validate(None).is_err());

        let priced_damage = ActivationSpec {
            cost: ActivationCost {
                mana: ManaCost {
                    generic: 1,
                    colored: [0; 6],
                },
                tap_source: true,
                ..base_cost()
            },
            ..valid.clone()
        };
        assert!(priced_damage.validate(None).is_err());

        let life_damage = ActivationSpec {
            cost: ActivationCost {
                tap_source: true,
                life_payment: 1,
                ..base_cost()
            },
            ..valid.clone()
        };
        assert!(life_damage.validate(None).is_err());

        let with_limit = ActivationSpec {
            requirements: ActivationRequirements {
                mana_self_damage: Some(1),
                limit: Some(crate::activation_requirements::ActivationUseLimit::OncePerTurn),
                class_level_equals: None,
                ..ActivationRequirements::default()
            },
            ..valid.clone()
        };
        assert!(with_limit.validate(None).is_err());

        let restricted = ActivationSpec {
            spend_restriction: Some(ManaSpendRestriction::CreatureSpellOnly),
            result: ActivationResult::Mana(ManaOutput::OneFrom(ManaColorDomain::FixedColors(
                ManaColor::ALL[..5].to_vec(),
            ))),
            ..valid
        };
        assert!(restricted.validate(None).is_err());
    }

    #[test]
    fn quantity_mana_binding_and_runtime_helpers_behave_strictly() {
        let dyn_mana = ManaOutput::Quantity {
            quantity: QueryQuantity {
                domain: QueryDomain::Battlefield,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    ..ObjectPredicate::default()
                },
                reduction: QueryReduction::Count,
            },
        };
        assert!(dyn_mana.requires_color_domain_binding());
        assert!(dyn_mana.bound_color_domain().is_none());
        assert!(dyn_mana.quantity().is_some());

        let single = QuantityManaBinding::single_color(ManaColor::Green, 2);
        assert!(single.validate().is_ok());
        assert_eq!(
            dyn_mana.resolve_quantity_with_binding(&single, 3, &[]),
            Ok(vec![(ManaColor::Green, [0, 0, 0, 0, 6, 0])])
        );
        assert_eq!(
            dyn_mana.resolve_quantity_with_binding(&single, 0, &[]),
            Ok(vec![])
        );
        assert!(
            dyn_mana
                .resolve_quantity_with_binding(&single, u32::MAX, &[])
                .is_err()
        );

        let commander = QuantityManaBinding::commander_identity(1);
        assert_eq!(
            dyn_mana.resolve_quantity_with_binding(
                &commander,
                2,
                &[ManaColor::Green, ManaColor::Blue, ManaColor::Blue]
            ),
            Ok(vec![
                (ManaColor::Blue, [0, 2, 0, 0, 0, 0]),
                (ManaColor::Green, [0, 0, 0, 0, 2, 0]),
            ])
        );

        assert!(
            QuantityManaBinding::fixed_colors(vec![], 1)
                .validate()
                .is_err()
        );
        assert!(
            QuantityManaBinding::fixed_colors(vec![ManaColor::Green, ManaColor::Blue], 1)
                .validate()
                .is_err()
        );
        assert!(
            QuantityManaBinding::single_color(ManaColor::Red, 0)
                .validate()
                .is_err()
        );

        let pair = ManaOutput::ControlledLandSubtypePair {
            subtypes: ["forest".into(), "mountain".into()],
            output: [0, 0, 0, 1, 1, 0],
        };
        assert_eq!(
            pair.evaluate_land_subtype_pair_bundle(true),
            Ok(Some([0, 0, 0, 1, 1, 0]))
        );
        assert_eq!(
            pair.evaluate_land_subtype_pair_bundle(false),
            Ok(Some([0; 6]))
        );

        let threshold = ManaOutput::ControlledCreatureThreshold {
            minimum_count: 3,
            output: [0, 0, 0, 0, 2, 0],
            predicate: None,
        };
        assert_eq!(threshold.evaluate_threshold_bundle(2), Ok(Some([0; 6])));
        assert_eq!(
            threshold.evaluate_threshold_bundle(3),
            Ok(Some([0, 0, 0, 0, 2, 0]))
        );

        let attacked = ManaOutput::OpponentsAttackedThisTurn {
            color: ManaColor::Red,
            per_opponent: 2,
        };
        assert_eq!(
            attacked.bound_color_domain(),
            Some(ManaColorDomain::FixedColors(vec![ManaColor::Red]))
        );
        assert_eq!(attacked.per_unit(), Some(2));
        assert_eq!(
            attacked.evaluate_scaled_bundle(3),
            Ok(Some([0, 0, 0, 6, 0, 0]))
        );
    }

    #[test]
    fn untap_source_validates_and_rejects_contradictions() {
        let untap_cost = ActivationCost {
            untap_source: true,
            ..base_cost()
        };
        assert!(untap_cost.reserves_source());
        assert!(untap_cost.requires_v6());
        assert!(untap_cost.validate().is_ok());

        let encoded = serde_json::to_string(&untap_cost).expect("serialize untap_cost");
        assert!(encoded.contains("\"untap_source\":true"));
        let decoded: ActivationCost =
            serde_json::from_str(&encoded).expect("deserialize untap_cost");
        assert!(decoded.untap_source);

        let tap_and_untap = ActivationCost {
            tap_source: true,
            ..untap_cost.clone()
        };
        assert!(tap_and_untap.validate().is_err());

        let discard_and_untap = ActivationCost {
            discard_source: true,
            ..untap_cost.clone()
        };
        assert!(discard_and_untap.validate().is_err());

        let stack_spec = ActivationSpec {
            access: ActivationAccess::BattlefieldController,
            timing: ActivationTiming::Priority,
            cost: untap_cost.clone(),
            result: ActivationResult::Stack,
            spend_restriction: None,
            requirements: ActivationRequirements::default(),
        };
        assert!(stack_spec.validate_for_version(None, 6).is_ok());

        let mana_spec = ActivationSpec {
            access: ActivationAccess::BattlefieldController,
            timing: ActivationTiming::Priority,
            cost: untap_cost.clone(),
            result: ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 0, 0, 0, 1])),
            spend_restriction: None,
            requirements: ActivationRequirements::default(),
        };
        assert!(mana_spec.validate_for_version(None, 6).is_err());

        let gy_spec = ActivationSpec {
            access: ActivationAccess::OwnGraveyard,
            timing: ActivationTiming::Priority,
            cost: untap_cost,
            result: ActivationResult::Stack,
            spend_restriction: None,
            requirements: ActivationRequirements::default(),
        };
        assert!(gy_spec.validate_for_version(None, 6).is_err());
    }

    #[test]
    fn exile_source_and_nonartifact_mana_restriction_validate() {
        let exile_cost = ActivationCost {
            exile_source: true,
            ..base_cost()
        };
        assert!(exile_cost.reserves_source());
        assert!(exile_cost.requires_v6());
        assert!(exile_cost.validate().is_ok());

        let both = ActivationCost {
            sacrifice_source: true,
            exile_source: true,
            ..base_cost()
        };
        assert!(both.validate().is_err());

        let default_json = serde_json::to_string(&base_cost()).expect("serialize base_cost");
        assert!(!default_json.contains("exile_source"));
        let decoded: ActivationCost =
            serde_json::from_str(&default_json).expect("deserialize base_cost");
        assert!(!decoded.exile_source);
        assert!(!default_json.contains("discard_source"));
        assert!(!decoded.discard_source);
        assert!(!default_json.contains("untap_source"));
        assert!(!decoded.untap_source);

        let discard_cost = ActivationCost {
            discard_source: true,
            ..base_cost()
        };
        assert!(discard_cost.reserves_source());
        assert!(discard_cost.requires_v6());
        assert!(discard_cost.validate().is_ok());
        assert!(
            ActivationCost {
                tap_source: true,
                ..discard_cost.clone()
            }
            .validate()
            .is_err()
        );
        assert!(
            ActivationCost {
                sacrifice_source: true,
                ..discard_cost.clone()
            }
            .validate()
            .is_err()
        );
        assert!(
            ActivationCost {
                exile_source: true,
                ..discard_cost.clone()
            }
            .validate()
            .is_err()
        );
        let discard_spec = ActivationSpec {
            access: ActivationAccess::HandOwner,
            timing: ActivationTiming::Priority,
            cost: discard_cost,
            result: ActivationResult::Stack,
            spend_restriction: None,
            requirements: ActivationRequirements::default(),
        };
        assert!(discard_spec.validate_for_version(None, 6).is_ok());
        let mut cycling_discard = discard_spec.clone();
        cycling_discard.access = ActivationAccess::CyclingHand;
        assert!(cycling_discard.validate_for_version(None, 6).is_err());
        let mut battlefield_discard = discard_spec;
        battlefield_discard.access = ActivationAccess::BattlefieldController;
        assert!(battlefield_discard.validate_for_version(None, 6).is_err());

        assert!(!ManaSpendRestriction::CreatureSpellOnly.requires_v6());
        assert!(ManaSpendRestriction::NonartifactSpellProhibited.requires_v6());
        let encoded = serde_json::to_string(&ManaSpendRestriction::NonartifactSpellProhibited)
            .expect("serialize NonartifactSpellProhibited");
        assert_eq!(encoded, "\"nonartifact_spell_prohibited\"");
        let decoded_restriction: ManaSpendRestriction =
            serde_json::from_str(&encoded).expect("deserialize NonartifactSpellProhibited");
        assert_eq!(
            decoded_restriction,
            ManaSpendRestriction::NonartifactSpellProhibited
        );

        let geosurge =
            ManaSpendRestriction::SpellTypesAny(vec![CardType::Artifact, CardType::Creature]);
        assert!(geosurge.requires_v6());
        let geosurge_json =
            serde_json::to_string(&geosurge).expect("serialize SpellTypesAny geosurge");
        assert_eq!(
            serde_json::from_str::<ManaSpendRestriction>(&geosurge_json)
                .expect("deserialize SpellTypesAny geosurge"),
            geosurge
        );

        let paintmage =
            ManaSpendRestriction::SpellTypesAny(vec![CardType::Instant, CardType::Sorcery]);
        assert!(paintmage.requires_v6());
        let paintmage_json =
            serde_json::to_string(&paintmage).expect("serialize SpellTypesAny paintmage");
        assert_eq!(
            serde_json::from_str::<ManaSpendRestriction>(&paintmage_json)
                .expect("deserialize SpellTypesAny paintmage"),
            paintmage
        );
    }

    #[test]
    fn restricted_mana_allows_powerstone_and_spell_types_any_and_rejects_invalid() {
        let tap_only = ActivationCost {
            tap_source: true,
            ..base_cost()
        };
        let powerstone = ActivationSpec {
            access: ActivationAccess::BattlefieldController,
            timing: ActivationTiming::Priority,
            cost: tap_only,
            result: ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 0, 0, 0, 1])),
            spend_restriction: Some(ManaSpendRestriction::NonartifactSpellProhibited),
            requirements: ActivationRequirements::default(),
        };
        assert!(powerstone.validate(None).is_ok());

        let artifact_only = ActivationSpec {
            spend_restriction: Some(ManaSpendRestriction::SpellTypesAny(vec![
                CardType::Artifact,
            ])),
            ..powerstone.clone()
        };
        assert!(artifact_only.validate(None).is_ok());

        let empty_types = ActivationSpec {
            spend_restriction: Some(ManaSpendRestriction::SpellTypesAny(vec![])),
            ..powerstone.clone()
        };
        assert!(empty_types.validate(None).is_err());

        let duplicate_types = ActivationSpec {
            spend_restriction: Some(ManaSpendRestriction::SpellTypesAny(vec![
                CardType::Artifact,
                CardType::Artifact,
            ])),
            ..powerstone.clone()
        };
        assert!(duplicate_types.validate(None).is_err());

        let ability_artifact = ActivationSpec {
            spend_restriction: Some(ManaSpendRestriction::AbilityTypesAny(vec![
                CardType::Artifact,
            ])),
            ..powerstone.clone()
        };
        assert!(ability_artifact.validate(None).is_ok());

        let empty_ability_types = ActivationSpec {
            spend_restriction: Some(ManaSpendRestriction::AbilityTypesAny(vec![])),
            ..powerstone.clone()
        };
        assert!(empty_ability_types.validate(None).is_err());

        let duplicate_ability_types = ActivationSpec {
            spend_restriction: Some(ManaSpendRestriction::AbilityTypesAny(vec![
                CardType::Artifact,
                CardType::Artifact,
            ])),
            ..powerstone.clone()
        };
        assert!(duplicate_ability_types.validate(None).is_err());

        let cargo_ship_union = ActivationSpec {
            spend_restriction: Some(ManaSpendRestriction::AnyOf(vec![
                ManaSpendRestriction::SpellTypesAny(vec![CardType::Artifact]),
                ManaSpendRestriction::AbilityTypesAny(vec![CardType::Artifact]),
            ])),
            ..powerstone.clone()
        };
        assert!(cargo_ship_union.validate(None).is_ok());

        let non_mana_restricted = ActivationSpec {
            result: ActivationResult::Stack,
            ..powerstone
        };
        assert!(non_mana_restricted.validate(None).is_err());
    }

    #[test]
    fn conditional_mana_admits_condition_only_and_rejects_unexecuted_shapes() {
        use crate::CounterKind;
        use crate::activation_requirements::{
            ActivationPriceOption, ActivationUseLimit, AttachmentActivation, PriceOptionId,
            SourceCounterCost,
        };
        use crate::cost::ObjectCost;
        use crate::quantity::{ConditionSubject, PublicCondition};

        let artifact_condition = PublicCondition::QuantityAtLeast {
            subject: ConditionSubject::Source,
            quantity: QueryQuantity {
                domain: QueryDomain::Battlefield,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Artifact],
                    ..ObjectPredicate::default()
                },
                reduction: QueryReduction::Count,
            },
            minimum: 3,
        };

        // Mox Opal shape: {T}: Add one mana of any color. Activate only if condition.
        let mox_opal = ActivationSpec {
            access: ActivationAccess::BattlefieldController,
            timing: ActivationTiming::Priority,
            cost: ActivationCost {
                tap_source: true,
                ..base_cost()
            },
            result: ActivationResult::Mana(ManaOutput::OneFrom(ManaColorDomain::FixedColors(
                ManaColor::ALL[..5].to_vec(),
            ))),
            spend_restriction: None,
            requirements: ActivationRequirements {
                condition: Some(artifact_condition.clone()),
                class_level_equals: None,
                ..ActivationRequirements::default()
            },
        };
        assert!(mox_opal.is_conditional_mana());
        assert!(mox_opal.validate(None).is_ok());

        // Spire of Industry shape: {T}, Pay 1 life: Add one mana of any color if condition.
        let spire = ActivationSpec {
            cost: ActivationCost {
                tap_source: true,
                life_payment: 1,
                ..base_cost()
            },
            ..mox_opal.clone()
        };
        assert!(spire.is_conditional_mana());
        assert!(spire.validate(None).is_ok());

        // FixedBundle conditional tap (e.g. Tainted Isle / Shrine of the Forsaken Gods shape).
        let fixed_cond = ActivationSpec {
            result: ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 0, 0, 0, 2])),
            ..mox_opal.clone()
        };
        assert!(fixed_cond.is_conditional_mana());
        assert!(fixed_cond.validate(None).is_ok());

        // Adjacent rejects: any additional requirement field that activate_mana does not pay/record.
        let with_counter = ActivationSpec {
            requirements: ActivationRequirements {
                condition: Some(artifact_condition.clone()),
                source_counter: Some(SourceCounterCost {
                    counter: CounterKind::Charge,
                    amount: 1,
                    any_kind: false,
                }),
                class_level_equals: None,
                ..ActivationRequirements::default()
            },
            ..mox_opal.clone()
        };
        assert!(!with_counter.is_conditional_mana());
        assert!(with_counter.has_admitted_mana_requirements());
        assert!(with_counter.validate(None).is_ok());

        let with_limit = ActivationSpec {
            requirements: ActivationRequirements {
                condition: Some(artifact_condition.clone()),
                limit: Some(ActivationUseLimit::OncePerTurn),
                class_level_equals: None,
                ..ActivationRequirements::default()
            },
            ..mox_opal.clone()
        };
        assert!(!with_limit.is_conditional_mana());
        assert!(with_limit.has_admitted_mana_requirements());
        assert!(with_limit.validate(None).is_ok());

        let with_price_option = ActivationSpec {
            requirements: ActivationRequirements {
                condition: Some(artifact_condition.clone()),
                price_options: vec![ActivationPriceOption {
                    id: PriceOptionId(0),
                    mana: ManaCost {
                        generic: 1,
                        colored: [0; 6],
                    },
                    life: 0,
                    snow: 0,
                }],
                class_level_equals: None,
                ..ActivationRequirements::default()
            },
            ..mox_opal.clone()
        };
        assert!(!with_price_option.is_conditional_mana());
        assert!(with_price_option.has_admitted_mana_requirements());
        assert!(with_price_option.validate(None).is_ok());

        let with_attachment = ActivationSpec {
            requirements: ActivationRequirements {
                condition: Some(artifact_condition.clone()),
                attachment: Some(AttachmentActivation::Equip),
                class_level_equals: None,
                ..ActivationRequirements::default()
            },
            ..mox_opal.clone()
        };
        assert!(!with_attachment.is_conditional_mana());
        assert!(with_attachment.validate(None).is_err());

        let with_self_damage = ActivationSpec {
            requirements: ActivationRequirements {
                condition: Some(artifact_condition),
                mana_self_damage: Some(1),
                class_level_equals: None,
                ..ActivationRequirements::default()
            },
            ..mox_opal.clone()
        };
        assert!(!with_self_damage.is_conditional_mana());
        assert!(with_self_damage.validate(None).is_err());

        // Adjacent rejects: non-tap, sacrifice, exile, mana cost, sorcery timing.
        let untap_cond = ActivationSpec {
            cost: base_cost(),
            ..mox_opal.clone()
        };
        assert!(!untap_cond.is_conditional_mana());
        assert!(untap_cond.validate(None).is_err());

        let sac_cond = ActivationSpec {
            cost: ActivationCost {
                tap_source: true,
                sacrifice_source: true,
                ..base_cost()
            },
            ..mox_opal.clone()
        };
        assert!(!sac_cond.is_conditional_mana());
        assert!(sac_cond.has_admitted_mana_requirements());
        assert!(sac_cond.validate(None).is_ok());

        let exile_cond = ActivationSpec {
            cost: ActivationCost {
                tap_source: true,
                exile_source: true,
                ..base_cost()
            },
            ..mox_opal.clone()
        };
        assert!(!exile_cond.is_conditional_mana());
        assert!(exile_cond.validate(None).is_err());

        let priced_cond = ActivationSpec {
            cost: ActivationCost {
                mana: ManaCost {
                    generic: 1,
                    colored: [0; 6],
                },
                tap_source: true,
                ..base_cost()
            },
            ..mox_opal.clone()
        };
        assert!(!priced_cond.is_conditional_mana());
        assert!(priced_cond.has_admitted_mana_requirements());
        assert!(priced_cond.validate(None).is_ok());

        let sorcery_cond = ActivationSpec {
            timing: ActivationTiming::Sorcery,
            ..mox_opal.clone()
        };
        assert!(!sorcery_cond.is_conditional_mana());
        assert!(sorcery_cond.validate(None).is_err());

        // Plain tap + exile_source mana must fail closed (events::mana_production never exiles).
        let exile_mana = ActivationSpec {
            access: ActivationAccess::BattlefieldController,
            timing: ActivationTiming::Priority,
            cost: ActivationCost {
                tap_source: true,
                exile_source: true,
                ..base_cost()
            },
            result: ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 0, 0, 0, 1])),
            spend_restriction: None,
            requirements: ActivationRequirements::default(),
        };
        assert!(exile_mana.validate(None).is_err());

        // Supplemental sacrifice object costs (Ashnod's Altar / Phyrexian Tower) are admitted on mana in V6.
        let supplemental_sac = CostSpec {
            objects: vec![ObjectCost::Sacrifice {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                },
            }],
            x_units: 0,
            kicker: None,
            addons: Vec::new(),
            payment_modifiers: Vec::new(),
            extended_mana: None,
            ..Default::default()
        };
        let ashnods_altar = ActivationSpec {
            access: ActivationAccess::BattlefieldController,
            timing: ActivationTiming::Priority,
            cost: base_cost(),
            result: ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 0, 0, 0, 2])),
            spend_restriction: None,
            requirements: ActivationRequirements::default(),
        };
        assert!(ashnods_altar.validate(Some(&supplemental_sac)).is_ok());
        let phyrexian_tower = ActivationSpec {
            cost: ActivationCost {
                tap_source: true,
                ..base_cost()
            },
            result: ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 2, 0, 0, 0])),
            ..ashnods_altar
        };
        assert!(phyrexian_tower.validate(Some(&supplemental_sac)).is_ok());
        assert!(mox_opal.validate(Some(&supplemental_sac)).is_ok());
    }

    #[test]
    fn graveyard_exile_source_validates_on_v6_and_rejects_adjacent_and_prev6_shapes() {
        use crate::activation_requirements::{
            ActivationPriceOption, ActivationUseLimit, PriceOptionId,
        };
        use crate::cost::ObjectCost;

        let mana_4g = ManaCost {
            generic: 4,
            colored: [0, 0, 0, 0, 1, 0],
        };

        // Positive: GraveyardOwner + mana + exile_source (e.g. Sagu Pummeler, Seasoned Pyromancer).
        let gy_owner_sorcery = ActivationSpec {
            access: ActivationAccess::GraveyardOwner,
            timing: ActivationTiming::Sorcery,
            cost: ActivationCost {
                mana: mana_4g,
                exile_source: true,
                ..base_cost()
            },
            result: ActivationResult::Stack,
            spend_restriction: None,
            requirements: ActivationRequirements::default(),
        };
        assert!(gy_owner_sorcery.validate(None).is_ok());
        assert!(gy_owner_sorcery.cost.requires_v6());
        assert!(gy_owner_sorcery.requires_v6());

        let gy_owner_priority = ActivationSpec {
            timing: ActivationTiming::Priority,
            ..gy_owner_sorcery.clone()
        };
        assert!(gy_owner_priority.validate(None).is_ok());
        assert!(gy_owner_priority.requires_v6());

        let gy_owner_life = ActivationSpec {
            cost: ActivationCost {
                life_payment: 2,
                exile_source: true,
                ..base_cost()
            },
            ..gy_owner_sorcery.clone()
        };
        assert!(gy_owner_life.validate(None).is_ok());
        assert!(gy_owner_life.requires_v6());

        // Positive: Exile-only payable cost (no mana, no life) on GraveyardOwner.
        let gy_owner_exile_only = ActivationSpec {
            cost: ActivationCost {
                exile_source: true,
                ..base_cost()
            },
            ..gy_owner_sorcery.clone()
        };
        assert!(gy_owner_exile_only.validate(None).is_ok());
        assert!(gy_owner_exile_only.requires_v6());

        // Positive + pre-v6 gate: OwnGraveyard without exile_source is pre-v6,
        // adding exile_source requires schema-v6 via cost.requires_v6().
        let own_gy_v5 = ActivationSpec {
            access: ActivationAccess::OwnGraveyard,
            timing: ActivationTiming::Priority,
            cost: ActivationCost {
                mana: mana_4g,
                ..base_cost()
            },
            result: ActivationResult::Stack,
            spend_restriction: None,
            requirements: ActivationRequirements::default(),
        };
        assert!(!own_gy_v5.cost.requires_v6());
        assert!(!own_gy_v5.requires_v6());
        assert!(own_gy_v5.validate(None).is_ok());

        let own_gy_exile = ActivationSpec {
            cost: ActivationCost {
                mana: mana_4g,
                exile_source: true,
                ..base_cost()
            },
            ..own_gy_v5.clone()
        };
        assert!(own_gy_exile.validate(None).is_ok());
        assert!(own_gy_exile.cost.requires_v6());
        assert!(own_gy_exile.requires_v6());

        let own_gy_exile_only = ActivationSpec {
            cost: ActivationCost {
                exile_source: true,
                ..base_cost()
            },
            ..own_gy_v5.clone()
        };
        assert!(own_gy_exile_only.validate(None).is_ok());
        assert!(own_gy_exile_only.requires_v6());

        // Adjacent rejects: ExileOwner, CyclingHand, and HandOwner cannot set exile_source on stack abilities.
        for disallowed in [
            ActivationAccess::ExileOwner,
            ActivationAccess::CyclingHand,
            ActivationAccess::HandOwner,
        ] {
            let bad_access = ActivationSpec {
                access: disallowed,
                timing: ActivationTiming::Priority,
                cost: ActivationCost {
                    mana: mana_4g,
                    exile_source: true,
                    ..base_cost()
                },
                result: ActivationResult::Stack,
                spend_restriction: None,
                requirements: ActivationRequirements::default(),
            };
            assert!(bad_access.validate(None).is_err());
        }

        // OwnGraveyard allows Sorcery timing in V6 while still rejecting life_payment.
        let own_gy_sorcery = ActivationSpec {
            timing: ActivationTiming::Sorcery,
            ..own_gy_exile.clone()
        };
        assert!(own_gy_sorcery.validate(None).is_ok());
        assert!(own_gy_sorcery.requires_v6());

        let own_gy_snow_opts = ActivationSpec {
            cost: base_cost(),
            requirements: ActivationRequirements {
                price_options: vec![ActivationPriceOption {
                    id: PriceOptionId(0),
                    mana: ManaCost {
                        generic: 0,
                        colored: [0; 6],
                    },
                    life: 0,
                    snow: 3,
                }],
                ..ActivationRequirements::default()
            },
            ..own_gy_v5.clone()
        };
        assert!(own_gy_snow_opts.validate(None).is_ok());
        assert!(own_gy_snow_opts.requires_v6());

        let own_gy_life = ActivationSpec {
            cost: ActivationCost {
                mana: mana_4g,
                exile_source: true,
                life_payment: 1,
                ..base_cost()
            },
            ..own_gy_v5
        };
        assert!(own_gy_life.validate(None).is_err());

        // Adjacent rejects: incompatible source reservations and mana result.
        let gy_sac_and_exile = ActivationSpec {
            cost: ActivationCost {
                mana: mana_4g,
                sacrifice_source: true,
                exile_source: true,
                ..base_cost()
            },
            ..gy_owner_sorcery.clone()
        };
        assert!(gy_sac_and_exile.validate(None).is_err());

        let gy_tap_and_exile = ActivationSpec {
            cost: ActivationCost {
                mana: mana_4g,
                tap_source: true,
                exile_source: true,
                ..base_cost()
            },
            ..gy_owner_sorcery.clone()
        };
        assert!(gy_tap_and_exile.validate(None).is_err());

        let gy_exile_mana = ActivationSpec {
            result: ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 0, 0, 1, 0])),
            ..gy_owner_sorcery.clone()
        };
        assert!(gy_exile_mana.validate(None).is_err());

        // Admitted v6 owner-zone shapes: turn/phase limits and supplemental costs are allowed.
        let gy_exile_limit = ActivationSpec {
            requirements: ActivationRequirements {
                limit: Some(ActivationUseLimit::OncePerTurn),
                class_level_equals: None,
                ..ActivationRequirements::default()
            },
            ..gy_owner_sorcery.clone()
        };
        assert!(gy_exile_limit.validate(None).is_ok());
        assert!(gy_exile_limit.requires_v6());

        let supplemental = CostSpec {
            objects: vec![ObjectCost::Discard],
            x_units: 0,
            kicker: None,
            addons: Vec::new(),
            payment_modifiers: Vec::new(),
            extended_mana: None,
            ..Default::default()
        };
        assert!(gy_owner_sorcery.validate(Some(&supplemental)).is_ok());

        // Unpaid non-exile graveyard cost remains rejected.
        let unpaid = ActivationSpec {
            cost: base_cost(),
            ..gy_owner_sorcery
        };
        assert!(unpaid.validate(None).is_err());
    }

    #[test]
    fn multiple_of_one_color_mana_validation_and_helpers() {
        let five_colors = ManaColorDomain::FixedColors(ManaColor::ALL[..5].to_vec());
        let two_colors = ManaColorDomain::FixedColors(vec![ManaColor::White, ManaColor::Blue]);
        let lotus = ManaOutput::MultipleOfOneColor {
            amount: 3,
            domain: five_colors.clone(),
        };
        assert!(lotus.validate().is_ok());
        assert!(lotus.requires_v6());
        assert_eq!(lotus.quantity(), None);
        assert_eq!(lotus.bound_color_domain(), Some(five_colors));
        assert_eq!(lotus.per_unit(), None);
        assert!(!lotus.unit_alternatives());

        let two_color_valid = ManaOutput::MultipleOfOneColor {
            amount: 2,
            domain: two_colors.clone(),
        };
        assert!(two_color_valid.validate().is_ok());

        let commander_valid = ManaOutput::MultipleOfOneColor {
            amount: 3,
            domain: ManaColorDomain::CommanderIdentity,
        };
        assert!(commander_valid.validate().is_ok());
        assert_eq!(
            commander_valid.bound_color_domain(),
            Some(ManaColorDomain::CommanderIdentity)
        );

        let lotus_spec = ActivationSpec {
            access: ActivationAccess::BattlefieldController,
            timing: ActivationTiming::Priority,
            cost: ActivationCost {
                tap_source: true,
                sacrifice_source: true,
                ..base_cost()
            },
            result: ActivationResult::Mana(lotus),
            spend_restriction: None,
            requirements: ActivationRequirements::default(),
        };
        assert!(lotus_spec.is_tap_sacrifice_mana());

        let non_five_sac = ActivationSpec {
            result: ActivationResult::Mana(two_color_valid),
            ..lotus_spec.clone()
        };
        assert!(!non_five_sac.is_tap_sacrifice_mana());

        let commander_sac = ActivationSpec {
            result: ActivationResult::Mana(commander_valid),
            ..lotus_spec
        };
        assert!(!commander_sac.is_tap_sacrifice_mana());

        for invalid in [
            ManaOutput::MultipleOfOneColor {
                amount: 0,
                domain: two_colors.clone(),
            },
            ManaOutput::MultipleOfOneColor {
                amount: 1,
                domain: two_colors,
            },
            ManaOutput::MultipleOfOneColor {
                amount: 3,
                domain: ManaColorDomain::FixedColors(Vec::new()),
            },
            ManaOutput::MultipleOfOneColor {
                amount: 3,
                domain: ManaColorDomain::FixedColors(vec![ManaColor::White]),
            },
            ManaOutput::MultipleOfOneColor {
                amount: 3,
                domain: ManaColorDomain::FixedColors(vec![ManaColor::Blue, ManaColor::White]),
            },
        ] {
            assert!(
                invalid.validate().is_err(),
                "{invalid:?} should be rejected"
            );
        }
    }

    #[test]
    fn energy_payment_validates_serializes_and_gates_owner_zone_v6() {
        let default_json = serde_json::to_string(&base_cost()).expect("serialize base_cost");
        assert!(!default_json.contains("energy_payment"));
        let decoded_default: ActivationCost =
            serde_json::from_str(&default_json).expect("deserialize base_cost");
        assert_eq!(decoded_default.energy_payment, 0);
        assert!(!decoded_default.has_non_mana_payment());
        assert!(!decoded_default.requires_v6());

        let energy_cost = ActivationCost {
            energy_payment: 2,
            ..base_cost()
        };
        assert!(energy_cost.has_non_mana_payment());
        assert!(energy_cost.requires_v6());
        assert!(energy_cost.validate().is_ok());
        let encoded = serde_json::to_string(&energy_cost).expect("serialize energy_cost");
        assert!(encoded.contains("\"energy_payment\":2"));
        let decoded: ActivationCost =
            serde_json::from_str(&encoded).expect("deserialize energy_cost");
        assert_eq!(decoded, energy_cost);

        // Salvation Colossus shape: GraveyardOwner Unearth paid with energy_payment: 8.
        let gy_owner_energy = ActivationSpec {
            access: ActivationAccess::GraveyardOwner,
            timing: ActivationTiming::Sorcery,
            cost: ActivationCost {
                energy_payment: 8,
                ..base_cost()
            },
            result: ActivationResult::Stack,
            spend_restriction: None,
            requirements: ActivationRequirements::default(),
        };
        assert!(gy_owner_energy.requires_v6());
        assert!(gy_owner_energy.validate(None).is_ok());

        let gy_owner_energy_exile = ActivationSpec {
            cost: ActivationCost {
                energy_payment: 8,
                exile_source: true,
                ..base_cost()
            },
            ..gy_owner_energy.clone()
        };
        assert!(gy_owner_energy_exile.validate(None).is_ok());

        // Non-owner zones reject energy_payment via !has_non_mana_payment().
        for access in [
            ActivationAccess::OwnGraveyard,
            ActivationAccess::CyclingHand,
        ] {
            let disallowed = ActivationSpec {
                access,
                timing: ActivationTiming::Priority,
                cost: ActivationCost {
                    mana: ManaCost {
                        generic: 2,
                        colored: [0; 6],
                    },
                    energy_payment: 2,
                    ..base_cost()
                },
                result: ActivationResult::Stack,
                spend_restriction: None,
                requirements: ActivationRequirements::default(),
            };
            assert!(disallowed.validate(None).is_err());
        }

        // Mana self-damage rejects energy_payment.
        let energy_self_damage = ActivationSpec {
            access: ActivationAccess::BattlefieldController,
            timing: ActivationTiming::Priority,
            cost: ActivationCost {
                tap_source: true,
                energy_payment: 1,
                ..base_cost()
            },
            result: ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 0, 0, 1, 0])),
            spend_restriction: None,
            requirements: ActivationRequirements {
                mana_self_damage: Some(1),
                class_level_equals: None,
                ..ActivationRequirements::default()
            },
        };
        assert!(!energy_self_damage.is_mana_self_damage());
        assert!(energy_self_damage.validate(None).is_err());
    }

    #[test]
    fn zero_mana_stack_and_max_speed_condition_validate_by_version() {
        use crate::quantity::PublicCondition;

        let zero_stack = ActivationSpec {
            access: ActivationAccess::BattlefieldController,
            timing: ActivationTiming::Priority,
            cost: base_cost(),
            result: ActivationResult::Stack,
            spend_restriction: None,
            requirements: ActivationRequirements::default(),
        };
        assert!(zero_stack.validate(None).is_err());
        assert!(zero_stack.validate_stack_result(None).is_err());
        assert!(zero_stack.validate_for_version(None, 0).is_err());
        assert!(zero_stack.validate_for_version(None, 4).is_err());
        assert!(zero_stack.validate_for_version(None, 5).is_err());
        assert!(
            zero_stack
                .validate_stack_result_for_version(None, 5)
                .is_err()
        );
        assert!(zero_stack.validate_for_version(None, 6).is_ok());
        assert!(
            zero_stack
                .validate_stack_result_for_version(None, 6)
                .is_ok()
        );
        assert!(zero_stack.validate_for_version(None, 7).is_ok());

        for non_battlefield in [
            ActivationAccess::GraveyardOwner,
            ActivationAccess::OwnGraveyard,
            ActivationAccess::ExileOwner,
            ActivationAccess::HandOwner,
            ActivationAccess::CyclingHand,
        ] {
            let spec = ActivationSpec {
                access: non_battlefield,
                ..zero_stack.clone()
            };
            assert!(spec.validate_for_version(None, 6).is_err());
            assert!(spec.validate_stack_result_for_version(None, 6).is_err());
        }

        // Existing ActivationRequirements::condition carries CR 702.179 max speed cleanly.
        let max_speed_req = ActivationRequirements {
            condition: Some(PublicCondition::ControllerMaxSpeed),
            ..ActivationRequirements::default()
        };
        assert!(max_speed_req.requires_v6());
        assert!(max_speed_req.validate().is_ok());

        let max_speed_zero_stack = ActivationSpec {
            requirements: max_speed_req.clone(),
            ..zero_stack
        };
        assert!(max_speed_zero_stack.requires_v6());
        assert!(max_speed_zero_stack.validate_for_version(None, 5).is_err());
        assert!(max_speed_zero_stack.validate_for_version(None, 6).is_ok());

        let max_speed_mana = ActivationSpec {
            access: ActivationAccess::BattlefieldController,
            timing: ActivationTiming::Priority,
            cost: ActivationCost {
                tap_source: true,
                ..base_cost()
            },
            result: ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 0, 0, 0, 1])),
            spend_restriction: None,
            requirements: max_speed_req,
        };
        assert!(max_speed_mana.is_conditional_mana());
        assert!(max_speed_mana.requires_v6());
        assert!(max_speed_mana.validate(None).is_ok());
        assert!(max_speed_mana.validate_for_version(None, 6).is_ok());
    }

    #[test]
    fn wave5a_selected_cost_station_query_colors_timing_and_command_access_validate() {
        use crate::selected_cost::{PayerAccess, SelectedCost, SelectedOperation, SourceRelation};

        // 0. Legacy JSON without selected_cost or station still deserializes to None and omits them on serialize.
        let default_json = serde_json::to_string(&base_cost()).expect("serialize base_cost");
        assert!(!default_json.contains("selected_cost"));
        assert!(!default_json.contains("station"));
        let decoded_default: ActivationCost =
            serde_json::from_str(&default_json).expect("deserialize legacy ActivationCost");
        assert_eq!(decoded_default, base_cost());

        // 1. ActivationCost::selected_cost (selected-cost.v3 mana & stack).
        let sac_creature = SelectedCost::sacrifice(
            1,
            SourceRelation::Eligible,
            Some(ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            }),
        );
        let phyrexian_altar = ActivationSpec {
            access: ActivationAccess::BattlefieldController,
            timing: ActivationTiming::Priority,
            cost: ActivationCost {
                selected_cost: Some(sac_creature.clone()),
                ..base_cost()
            },
            result: ActivationResult::Mana(ManaOutput::OneFrom(ManaColorDomain::FixedColors(
                ManaColor::ALL[..5].to_vec(),
            ))),
            spend_restriction: None,
            requirements: ActivationRequirements::default(),
        };
        assert!(phyrexian_altar.cost.has_non_mana_payment());
        assert!(phyrexian_altar.cost.requires_v6());
        assert!(phyrexian_altar.requires_v6());
        assert!(!phyrexian_altar.is_mana_self_damage());
        assert!(!phyrexian_altar.is_conditional_mana());
        assert!(!phyrexian_altar.has_admitted_mana_requirements());
        assert!(phyrexian_altar.validate_for_version(None, 5).is_err());
        assert!(phyrexian_altar.validate_for_version(None, 6).is_ok());

        let encoded_altar =
            serde_json::to_string(&phyrexian_altar).expect("serialize phyrexian_altar");
        assert!(encoded_altar.contains("\"selected_cost\""));
        assert_eq!(
            serde_json::from_str::<ActivationSpec>(&encoded_altar)
                .expect("deserialize phyrexian_altar"),
            phyrexian_altar
        );

        let bad_selected = ActivationSpec {
            cost: ActivationCost {
                selected_cost: Some(SelectedCost {
                    count: 0,
                    ..sac_creature
                }),
                ..base_cost()
            },
            ..phyrexian_altar.clone()
        };
        assert!(bad_selected.validate_for_version(None, 6).is_err());

        let selected_exile_mana = ActivationSpec {
            cost: ActivationCost {
                exile_source: true,
                ..phyrexian_altar.cost.clone()
            },
            ..phyrexian_altar
        };
        assert!(selected_exile_mana.validate_for_version(None, 6).is_err());

        // 2. ActivationCost::station (CR 722.1).
        let station_spec = ActivationSpec {
            access: ActivationAccess::BattlefieldController,
            timing: ActivationTiming::Sorcery,
            cost: ActivationCost {
                station: Some(StationCost {
                    count: 1,
                    other_creature: true,
                }),
                ..base_cost()
            },
            result: ActivationResult::Stack,
            spend_restriction: None,
            requirements: ActivationRequirements::default(),
        };
        assert!(station_spec.cost.has_non_mana_payment());
        assert!(station_spec.cost.requires_v6());
        assert!(station_spec.requires_v6());
        assert!(station_spec.validate_for_version(None, 5).is_err());
        assert!(station_spec.validate_for_version(None, 6).is_ok());

        let decoded_station_cost: StationCost =
            serde_json::from_str(r#"{"count":1}"#).expect("default other_creature");
        assert!(decoded_station_cost.other_creature);
        let encoded_station = serde_json::to_string(&station_spec).expect("serialize station");
        assert_eq!(
            serde_json::from_str::<ActivationSpec>(&encoded_station).expect("deserialize station"),
            station_spec
        );

        for invalid_station in [
            ActivationSpec {
                cost: ActivationCost {
                    station: Some(StationCost {
                        count: 0,
                        other_creature: true,
                    }),
                    ..base_cost()
                },
                ..station_spec.clone()
            },
            ActivationSpec {
                timing: ActivationTiming::Priority,
                ..station_spec.clone()
            },
            ActivationSpec {
                result: ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 0, 0, 0, 1])),
                ..station_spec.clone()
            },
            ActivationSpec {
                cost: ActivationCost {
                    tap_source: true,
                    ..station_spec.cost.clone()
                },
                ..station_spec.clone()
            },
            ActivationSpec {
                cost: ActivationCost {
                    mana: ManaCost {
                        generic: 1,
                        colored: [0; 6],
                    },
                    ..station_spec.cost.clone()
                },
                ..station_spec.clone()
            },
            ActivationSpec {
                cost: ActivationCost {
                    crew_power: Some(2),
                    ..station_spec.cost.clone()
                },
                ..station_spec.clone()
            },
            ActivationSpec {
                cost: ActivationCost {
                    loyalty_delta: Some(1),
                    ..station_spec.cost.clone()
                },
                ..station_spec
            },
        ] {
            assert!(
                invalid_station.validate_for_version(None, 6).is_err(),
                "expected invalid station shape to fail: {invalid_station:?}"
            );
        }

        // 3. ManaColorDomain::QueryColors & ManaOutput::OneEachFromDomain.
        let query_domain = ManaColorDomain::QueryColors {
            relation: SeatRelation::ContextController,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..ObjectPredicate::default()
            },
        };
        assert!(query_domain.requires_v6());
        assert!(query_domain.validate().is_ok());
        assert!(query_domain.resolve_colors(&[]).is_err());

        let bad_query_domain = ManaColorDomain::QueryColors {
            relation: SeatRelation::Opponent,
            predicate: ObjectPredicate {
                zones: Vec::new(),
                ..ObjectPredicate::default()
            },
        };
        assert!(bad_query_domain.validate().is_err());

        let one_each = ManaOutput::OneEachFromDomain {
            domain: query_domain.clone(),
        };
        assert!(one_each.requires_v6());
        assert!(one_each.is_dynamic());
        assert!(!one_each.unit_alternatives());
        assert_eq!(one_each.quantity(), None);
        assert_eq!(one_each.per_unit(), None);
        assert_eq!(one_each.bound_color_domain(), Some(query_domain.clone()));
        assert!(one_each.validate().is_ok());

        let one_each_spec = ActivationSpec {
            access: ActivationAccess::BattlefieldController,
            timing: ActivationTiming::Priority,
            cost: ActivationCost {
                tap_source: true,
                ..base_cost()
            },
            result: ActivationResult::Mana(one_each),
            spend_restriction: None,
            requirements: ActivationRequirements::default(),
        };
        assert!(one_each_spec.requires_v6());
        assert!(one_each_spec.validate_for_version(None, 5).is_err());
        assert!(one_each_spec.validate_for_version(None, 6).is_ok());

        let one_from_query = ActivationSpec {
            result: ActivationResult::Mana(ManaOutput::OneFrom(query_domain)),
            ..one_each_spec.clone()
        };
        assert!(one_from_query.requires_v6());
        assert!(one_from_query.validate_for_version(None, 5).is_err());
        assert!(one_from_query.validate_for_version(None, 6).is_ok());

        let encoded_one_each =
            serde_json::to_string(&one_each_spec).expect("serialize one_each_spec");
        assert_eq!(
            serde_json::from_str::<ActivationSpec>(&encoded_one_each)
                .expect("deserialize one_each_spec"),
            one_each_spec
        );

        assert!(!ManaColorDomain::CommanderIdentity.requires_v6());
        assert!(!ManaOutput::OneFrom(ManaColorDomain::CommanderIdentity).requires_v6());
        assert!(!ManaOutput::OneFrom(ManaColorDomain::CommanderIdentity).is_dynamic());

        // 4. ActivationTiming::{AnyUpkeep, ActivatorsDrawStep, OpponentsSorcery}.
        assert!(!ActivationTiming::Priority.requires_v6());
        assert!(!ActivationTiming::Sorcery.requires_v6());
        for (timing, expected_json) in [
            (ActivationTiming::AnyUpkeep, "\"any_upkeep\""),
            (
                ActivationTiming::ActivatorsDrawStep,
                "\"activators_draw_step\"",
            ),
            (ActivationTiming::OpponentsSorcery, "\"opponents_sorcery\""),
        ] {
            assert!(timing.requires_v6());
            assert_eq!(
                serde_json::to_string(&timing).expect("serialize timing"),
                expected_json
            );
            assert_eq!(
                serde_json::from_str::<ActivationTiming>(expected_json)
                    .expect("deserialize timing"),
                timing
            );
            let spec = ActivationSpec {
                access: ActivationAccess::BattlefieldController,
                timing,
                cost: ActivationCost {
                    tap_source: true,
                    ..base_cost()
                },
                result: ActivationResult::Stack,
                spend_restriction: None,
                requirements: ActivationRequirements::default(),
            };
            assert!(spec.requires_v6());
            assert!(spec.validate_for_version(None, 5).is_err());
            assert!(spec.validate_for_version(None, 6).is_ok());
        }

        // 5. ActivationAccess::HandOrCommandOwner (Commander Ninjutsu / Yuriko).
        assert!(ActivationAccess::HandOrCommandOwner.is_owner_zone_v6());
        assert_eq!(
            serde_json::to_string(&ActivationAccess::HandOrCommandOwner)
                .expect("serialize HandOrCommandOwner"),
            "\"hand_or_command_owner\""
        );
        let yuriko = ActivationSpec {
            access: ActivationAccess::HandOrCommandOwner,
            timing: ActivationTiming::Priority,
            cost: ActivationCost {
                mana: ManaCost {
                    generic: 0,
                    colored: [0, 1, 1, 0, 0, 0],
                },
                selected_cost: Some(SelectedCost {
                    operation: SelectedOperation::ReturnToOwnerHand,
                    access: PayerAccess::ControlledBattlefield,
                    source_relation: SourceRelation::Another,
                    count: 1,
                    predicate: None,
                }),
                ..base_cost()
            },
            result: ActivationResult::Stack,
            spend_restriction: None,
            requirements: ActivationRequirements::default(),
        };
        assert!(yuriko.requires_v6());
        assert!(yuriko.validate_for_version(None, 5).is_err());
        assert!(yuriko.validate_for_version(None, 6).is_ok());

        for bad_ninjutsu in [
            ActivationSpec {
                cost: ActivationCost {
                    exile_source: true,
                    ..yuriko.cost.clone()
                },
                ..yuriko.clone()
            },
            ActivationSpec {
                cost: ActivationCost {
                    tap_source: true,
                    ..yuriko.cost.clone()
                },
                ..yuriko.clone()
            },
            ActivationSpec {
                result: ActivationResult::Mana(ManaOutput::FixedBundle([0, 1, 0, 0, 0, 0])),
                ..yuriko
            },
        ] {
            assert!(bad_ninjutsu.validate_for_version(None, 6).is_err());
        }
    }

    #[test]
    fn chosen_color_option_and_monocolored_restriction_validate_and_gate_v6() {
        let gate = ManaOutput::ChosenColorOption {
            amount: 1,
            fixed_alternative: Some([1, 0, 0, 0, 0, 0]),
        };
        assert!(gate.requires_v6());
        assert!(gate.validate().is_ok());
        assert!(gate.unit_alternatives());

        let citadel = ManaOutput::ChosenColorOption {
            amount: 2,
            fixed_alternative: None,
        };
        assert!(citadel.requires_v6());
        assert!(citadel.validate().is_ok());
        assert!(!citadel.unit_alternatives());

        assert!(
            ManaOutput::ChosenColorOption {
                amount: 0,
                fixed_alternative: None,
            }
            .validate()
            .is_err()
        );
        assert!(
            ManaOutput::ChosenColorOption {
                amount: 1,
                fixed_alternative: Some([0; 6]),
            }
            .validate()
            .is_err()
        );

        let unbound = ManaSpendRestriction::ChosenMonocoloredSpell;
        let bound_red = ManaSpendRestriction::MonocoloredSpellOfColor(ManaColor::Red);
        let bound_colorless = ManaSpendRestriction::MonocoloredSpellOfColor(ManaColor::Colorless);
        assert!(unbound.requires_v6());
        assert!(bound_red.requires_v6());
        assert!(unbound.validate().is_ok());
        assert!(bound_red.validate().is_ok());
        assert!(bound_colorless.validate().is_err());

        let throne = ActivationSpec {
            access: ActivationAccess::BattlefieldController,
            timing: ActivationTiming::Priority,
            cost: ActivationCost {
                tap_source: true,
                ..base_cost()
            },
            result: ActivationResult::Mana(ManaOutput::ChosenColorOption {
                amount: 4,
                fixed_alternative: None,
            }),
            spend_restriction: Some(unbound),
            requirements: ActivationRequirements::default(),
        };
        assert!(throne.requires_v6());
        assert!(throne.validate_for_version(None, 5).is_err());
        assert!(throne.validate_for_version(None, 6).is_ok());
    }
}
