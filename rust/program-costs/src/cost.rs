//! Authored cost descriptors, price arithmetic, and shape validation.

use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;

use super::selected_cost::{PayerAccess, SelectedCost, SelectedOperation, SourceRelation};
use super::{
    ActivationCost, CardType, ControllerRelation, CounterKind, ManaColor, ManaColorDomain,
    ManaCost, ManaOutput, ObjectPredicate,
};
use np_game_types::error::{Error, ErrorCode};
use np_game_types::object::Zone;

pub use np_game_types::identity::{CostSlotId, ModeId};

/// Additional object operands only. The owning spell/activation still supplies
/// its base mana cost, timing, and source access.
#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CostSpec {
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub objects: Vec<ObjectCost>,
    #[serde(default, skip_serializing_if = "is_zero")]
    pub x_units: u16,
    /// The sole selected object price is repeated exactly announced X times.
    /// Its unit descriptor retains the normal access and predicate rules.
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub announced_x_objects: bool,
    /// X is removed from the source rather than spent as generic mana.
    #[serde(default, skip_serializing_if = "is_false")]
    pub loyalty_x: bool,
    /// Minimum value required for an announced X activation cost (e.g. "X can't be 0").
    #[serde(default, skip_serializing_if = "is_zero")]
    pub x_min: u16,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub kicker: Option<ManaCost>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub kicker_life: Option<u32>,
    /// One selected object payment required only when the spell's Kicker is paid.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub kicker_object: Option<Box<ObjectCost>>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub per_target_mana: Option<PerTargetManaCost>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub addons: Vec<RepeatableAddon>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub payment_modifiers: Vec<CostPaymentModifier>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub extended_mana: Option<ExtendedManaCost>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub repeatable_modes: Option<RepeatableModeSpec>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub gift: Option<GiftCostSpec>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub mode_mana_prices: Option<ModeManaPriceSpec>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub escalate: Option<EscalateCostSpec>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub entwine: Option<EntwineCostSpec>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub conspire: Vec<ConspireCostSpec>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub bargain: Option<BargainCostSpec>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub cast_mode_limit: Option<CastModeLimitSpec>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub replicate: Option<ReplicateCostSpec>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub paid_entry_copy: Option<PaidEntryCopyCostSpec>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub casualty: Vec<CasualtyCostSpec>,
    /// Fixed number of cards discarded at random from the payer's hand (CR 602.2b / 701.9c).
    #[serde(default, skip_serializing_if = "is_zero")]
    pub random_discard: u16,
    /// Optional upper bound on the announced value of `X` (CR 107.3a).
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub x_limit: Option<AnnouncedXLimit>,
}

/// One fixed additional mana price for each announced target after the first.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PerTargetManaCost {
    pub mana: ManaCost,
}

impl PerTargetManaCost {
    pub fn charged_targets(&self, count: usize) -> Result<u32, Error> {
        u32::try_from(count.saturating_sub(1)).map_err(|_| {
            Error::new(
                ErrorCode::InvalidSelection,
                "Per-target payment count overflows",
            )
        })
    }
}

/// Optional CR 107.3a upper bound on the announced value of `X`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum AnnouncedXLimit {
    /// `X` can't be greater than the number of players currently in the game
    /// (e.g. *Open the Way*).
    PlayersInGame,
}

impl AnnouncedXLimit {
    pub const fn requires_v6(self) -> bool {
        true
    }
}

/// Repeatable modal choice budget attached to a `CostSpec` (e.g., confluences / seasons).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct RepeatableModeSpec {
    pub count: u16,
    pub mode_ids: Vec<ModeId>,
}

impl RepeatableModeSpec {
    pub const fn requires_v6(&self) -> bool {
        true
    }

    pub fn validate(&self) -> Result<(), Error> {
        if self.count == 0 {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "RepeatableModeSpec requires a positive count",
            ));
        }
        if self.mode_ids.is_empty() {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "RepeatableModeSpec requires at least one mode_id",
            ));
        }
        let mut seen = BTreeSet::new();
        for &mode_id in &self.mode_ids {
            if !seen.insert(mode_id) {
                return Err(Error::new(
                    ErrorCode::InvalidArtifact,
                    "RepeatableModeSpec contains a duplicate mode_id",
                ));
            }
        }
        Ok(())
    }
}

/// Closed gift reward kinds for optional spell gift costs (CR 702.174a).
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum GiftKind {
    Card,
    ExtraTurn,
    Fish,
    Food,
    Treasure,
    Octopus,
}

impl GiftKind {
    pub const fn is_token_gift(self) -> bool {
        matches!(
            self,
            Self::Fish | Self::Food | Self::Treasure | Self::Octopus
        )
    }
}

/// Optional gift additional cost attached to a `CostSpec` (CR 702.174a).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct GiftCostSpec {
    pub kind: GiftKind,
}

impl GiftCostSpec {
    pub const fn requires_v6(&self) -> bool {
        true
    }

    pub fn validate(&self) -> Result<(), Error> {
        Ok(())
    }
}

/// Per-mode additional mana prices for modal spells (e.g., spree / tiered).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ModeManaPriceSpec {
    pub mode_costs: Vec<ManaCost>,
    pub max_modes: u16,
}

impl ModeManaPriceSpec {
    pub const fn requires_v6(&self) -> bool {
        true
    }

    pub fn validate(&self) -> Result<(), Error> {
        if self.mode_costs.is_empty() || self.mode_costs.len() > usize::from(u16::MAX) {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "ModeManaPriceSpec requires between 1 and u16::MAX mode_costs",
            ));
        }
        if self.max_modes == 0 || usize::from(self.max_modes) > self.mode_costs.len() {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "ModeManaPriceSpec max_modes must be in 1..=mode_costs.len()",
            ));
        }
        for &cost in &self.mode_costs {
            let _ = checked_mana_cost_value(cost)?;
        }
        Ok(())
    }
}

/// Per-extra-mode cost kind for escalate spells (CR 702.120a).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(
    tag = "kind",
    content = "value",
    rename_all = "snake_case",
    deny_unknown_fields
)]
pub enum EscalateKind {
    Mana(ManaCost),
    TapCreature,
    Discard,
}

impl EscalateKind {
    pub fn validate(self) -> Result<(), Error> {
        match self {
            Self::Mana(cost) => {
                if !mana_cost_is_nonzero(cost) {
                    return Err(Error::new(
                        ErrorCode::InvalidArtifact,
                        "Escalate mana cost must be nonzero",
                    ));
                }
                let _ = checked_mana_cost_value(cost)?;
                Ok(())
            }
            Self::TapCreature | Self::Discard => Ok(()),
        }
    }
}

/// Escalate modal additional cost attached to a `CostSpec` (CR 702.120a).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct EscalateCostSpec {
    pub kind: EscalateKind,
    pub mode_count: u8,
}

impl EscalateCostSpec {
    pub const fn requires_v6(&self) -> bool {
        true
    }

    pub fn validate(&self) -> Result<(), Error> {
        self.kind.validate()?;
        if self.mode_count < 2 {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "EscalateCostSpec requires mode_count >= 2",
            ));
        }
        Ok(())
    }
}

/// Entwine modal additional cost attached to a `CostSpec` (CR 702.42a).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct EntwineCostSpec {
    pub mode_ids: Vec<ModeId>,
    pub mana: ManaCost,
}

impl EntwineCostSpec {
    pub const fn requires_v6(&self) -> bool {
        true
    }

    pub fn validate(&self) -> Result<(), Error> {
        if self.mode_ids.len() < 2 {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "EntwineCostSpec requires at least two mode_ids",
            ));
        }
        let mut seen = BTreeSet::new();
        for &mode_id in &self.mode_ids {
            if !seen.insert(mode_id) {
                return Err(Error::new(
                    ErrorCode::InvalidArtifact,
                    "EntwineCostSpec contains a duplicate mode_id",
                ));
            }
        }
        if !mana_cost_is_nonzero(self.mana) {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "Entwine mana cost must be nonzero",
            ));
        }
        let _ = checked_mana_cost_value(self.mana)?;
        Ok(())
    }
}

/// Conditional cast-time mode limit condition for modal spells (CR 601.2b, 700.2).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CastModeLimitCondition {
    /// schema_version: 1 — up to 2 distinct modes if you control a commander as you cast.
    ControlsCommander,
    /// schema_version: 2 — up to 2 distinct modes if you control a Wizard as you cast.
    ControlsWizard,
}

/// Cast-time conditional mode limit attached to a `CostSpec` (no extra mana cost).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CastModeLimitSpec {
    pub condition: CastModeLimitCondition,
}

impl CastModeLimitSpec {
    pub const fn requires_v6(&self) -> bool {
        true
    }

    pub const fn max_modes(&self) -> u16 {
        2
    }

    pub fn validate(&self) -> Result<(), Error> {
        Ok(())
    }
}

/// Conspire additional cost attached to a `CostSpec` (CR 702.78).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ConspireCostSpec {
    pub instance_id: String,
}

impl ConspireCostSpec {
    pub const fn requires_v6(&self) -> bool {
        true
    }

    pub fn validate(&self) -> Result<(), Error> {
        if self.instance_id.trim().is_empty() {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "ConspireCostSpec requires a non-empty instance_id",
            ));
        }
        Ok(())
    }
}

/// Optional Casualty N additional sacrifice cost attached to a `CostSpec` (CR 702.153).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CasualtyCostSpec {
    pub instance_id: String,
    pub minimum_power: u16,
}

impl CasualtyCostSpec {
    pub const fn requires_v6(&self) -> bool {
        true
    }

    pub fn validate(&self) -> Result<(), Error> {
        if self.instance_id.trim().is_empty() {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "CasualtyCostSpec requires a non-empty instance_id",
            ));
        }
        if self.minimum_power == 0 {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "CasualtyCostSpec requires minimum_power >= 1",
            ));
        }
        Ok(())
    }
}

/// Optional Replicate repeatable additional mana cost attached to a `CostSpec` (CR 702.56).
/// Points to the matching `RepeatableAddon` slot in `CostSpec::addons` that prices and
/// records the declared repetition count K.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ReplicateCostSpec {
    pub instance_id: String,
    pub slot: CostSlotId,
}

impl ReplicateCostSpec {
    pub const fn requires_v6(&self) -> bool {
        true
    }

    pub fn validate(&self) -> Result<(), Error> {
        if self.instance_id.trim().is_empty() {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "ReplicateCostSpec requires a non-empty instance_id",
            ));
        }
        Ok(())
    }
}

/// Keyword discriminator for CR 702.175 Offspring / CR 702.157 Squad.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum PaidEntryCopyKeyword {
    Offspring,
    Squad,
    /// One generic mana and one distinct discarded hand card per payment.
    SquadWithDiscard,
}

impl PaidEntryCopyKeyword {
    /// Maximum number of additional payments allowed per cast.
    pub const fn max_repetitions(self) -> Option<u32> {
        match self {
            Self::Offspring => Some(1),
            Self::Squad => None,
            Self::SquadWithDiscard => Some(u16::MAX as u32),
        }
    }

    pub const fn label(self) -> &'static str {
        match self {
            Self::Offspring => "offspring",
            Self::Squad | Self::SquadWithDiscard => "squad",
        }
    }
}

/// Optional Offspring (CR 702.175) or repeatable Squad (CR 702.157) additional
/// mana cost attached to a `CostSpec`. Points to the matching `RepeatableAddon`
/// slot in `CostSpec::addons` that prices and records the declared count.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PaidEntryCopyCostSpec {
    pub instance_id: String,
    pub keyword: PaidEntryCopyKeyword,
    pub slot: CostSlotId,
}

impl PaidEntryCopyCostSpec {
    pub const fn requires_v6(&self) -> bool {
        true
    }

    pub fn validate(&self) -> Result<(), Error> {
        if self.instance_id.trim().is_empty() {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "PaidEntryCopyCostSpec requires a non-empty instance_id",
            ));
        }
        Ok(())
    }
}

/// Optional Bargain additional sacrifice cost attached to a `CostSpec` (CR 702.166).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct BargainCostSpec {
    pub instance_id: String,
    #[serde(default, skip_serializing_if = "no_bargain_reduction")]
    pub generic_reduction: u16,
}

fn no_bargain_reduction(amount: &u16) -> bool {
    *amount == 0
}

impl BargainCostSpec {
    pub const fn requires_v6(&self) -> bool {
        true
    }

    pub fn validate(&self) -> Result<(), Error> {
        if self.instance_id.trim().is_empty() {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "BargainCostSpec requires a non-empty instance_id",
            ));
        }
        Ok(())
    }
}

/// Required host spell quality for CR 702.47 Splice static abilities.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum SpliceQuality {
    Arcane,
    InstantOrSorcery,
}

impl SpliceQuality {
    /// Returns whether a host spell with the given types/subtypes admits this splice quality.
    pub fn matches_host_spell(self, card_types: &[CardType], subtypes: &[String]) -> bool {
        match self {
            Self::Arcane => subtypes.iter().any(|s| s.eq_ignore_ascii_case("arcane")),
            Self::InstantOrSorcery => card_types
                .iter()
                .any(|t| matches!(t, CardType::Instant | CardType::Sorcery)),
        }
    }
}

/// Nonmana zone-change operation attached to a Splice cost (CR 702.47).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum SpliceZoneChangeOp {
    ExileOneFromGraveyard,
    ReturnOneToOwnerHand,
    SacrificeOne,
}

/// Typed zone-change payment component of a Splice cost.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SpliceZoneChangeSpec {
    pub choice_field: String,
    pub count: u16,
    pub operation: SpliceZoneChangeOp,
    pub predicate: ObjectPredicate,
}

/// Typed fixed tap payment component of a Splice cost.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SpliceTapCostSpec {
    pub colors_all: Vec<String>,
    pub count: u16,
    pub permanent_types: Vec<String>,
}

/// Typed Splice static ability specification (CR 702.47).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SpliceCostSpec {
    pub quality: SpliceQuality,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub mana: Option<ManaCost>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub zone_change: Option<SpliceZoneChangeSpec>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub tap: Option<SpliceTapCostSpec>,
}

impl SpliceCostSpec {
    pub const fn requires_v6(&self) -> bool {
        true
    }

    pub fn validate(&self) -> Result<(), Error> {
        let present_count = usize::from(self.mana.is_some())
            + usize::from(self.zone_change.is_some())
            + usize::from(self.tap.is_some());
        if present_count == 0 {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "SpliceCostSpec requires at least one of mana, zone_change, or tap",
            ));
        }
        if let Some(mana) = self.mana {
            let _ = checked_mana_cost_value(mana)?;
        }
        if let Some(zc) = &self.zone_change {
            if zc.count == 0 {
                return Err(Error::new(
                    ErrorCode::InvalidArtifact,
                    "SpliceZoneChangeSpec count must be >= 1",
                ));
            }
            if zc.choice_field.trim().is_empty() {
                return Err(Error::new(
                    ErrorCode::InvalidArtifact,
                    "SpliceZoneChangeSpec choice_field must be non-empty",
                ));
            }
            zc.predicate.validate()?;
        }
        if let Some(tap) = &self.tap {
            if tap.count == 0 {
                return Err(Error::new(
                    ErrorCode::InvalidArtifact,
                    "SpliceTapCostSpec count must be >= 1",
                ));
            }
            if tap.permanent_types.is_empty() {
                return Err(Error::new(
                    ErrorCode::InvalidArtifact,
                    "SpliceTapCostSpec permanent_types must be non-empty",
                ));
            }
        }
        Ok(())
    }
}

/// Casting-payment keyword or cost-reduction mechanism attached to a `CostSpec`.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum CostPaymentModifier {
    Convoke,
    Delve,
    Improvise,
    Affinity {
        quality: String,
        predicate: ObjectPredicate,
    },
}

impl CostPaymentModifier {
    pub const fn requires_v6(&self) -> bool {
        true
    }

    pub const fn reduces_generic_only(&self) -> bool {
        matches!(self, Self::Delve | Self::Improvise | Self::Affinity { .. })
    }

    pub const fn can_pay_colored(&self) -> bool {
        matches!(self, Self::Convoke)
    }

    /// True only when this modifier can pay one pip of `color` (CR 702.51a:
    /// Convoke pays colored mana only for W/U/B/R/G, never colorless).
    pub const fn can_pay_color(&self, color: ManaColor) -> bool {
        matches!(self, Self::Convoke) && !matches!(color, ManaColor::Colorless)
    }

    pub const fn is_convoke(&self) -> bool {
        matches!(self, Self::Convoke)
    }

    pub const fn is_delve(&self) -> bool {
        matches!(self, Self::Delve)
    }

    pub const fn is_improvise(&self) -> bool {
        matches!(self, Self::Improvise)
    }

    pub fn affinity_predicate(&self) -> Option<(&str, &ObjectPredicate)> {
        match self {
            Self::Affinity { quality, predicate } => Some((quality.as_str(), predicate)),
            _ => None,
        }
    }

    /// Validate this modifier and apply `units` of generic mana reduction (CR 118.7a).
    pub fn apply_generic_reduction(&self, cost: ManaCost, units: u16) -> Result<ManaCost, Error> {
        self.validate()?;
        Ok(saturating_mana_cost_sub_generic(cost, units))
    }

    fn dedup_key(&self) -> (&'static str, &str) {
        match self {
            Self::Convoke => ("convoke", ""),
            Self::Delve => ("delve", ""),
            Self::Improvise => ("improvise", ""),
            Self::Affinity { quality, .. } => ("affinity", quality.as_str()),
        }
    }

    pub fn validate(&self) -> Result<(), Error> {
        match self {
            Self::Convoke | Self::Delve | Self::Improvise => Ok(()),
            Self::Affinity { quality, predicate } => {
                if quality.is_empty()
                    || quality.trim() != quality
                    || quality.to_ascii_lowercase() != *quality
                {
                    return Err(Error::new(
                        ErrorCode::InvalidArtifact,
                        "Affinity quality must be a nonempty normalized lowercase string",
                    ));
                }
                predicate.validate()?;
                if predicate.zones.as_slice() != [Zone::Battlefield]
                    || predicate.controller != ControllerRelation::ContextController
                    || predicate.exclude_source
                    || predicate.power.is_some()
                {
                    return Err(Error::new(
                        ErrorCode::InvalidArtifact,
                        "Affinity requires a controller-scoped battlefield characteristic predicate",
                    ));
                }
                Ok(())
            }
        }
    }
}

/// Non-ordinary CR 107.4 mana symbol kinds that `ManaCost { generic, colored }`
/// cannot represent directly without losing alternative payment semantics.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum SpecialManaSymbol {
    /// Two-color hybrid symbol such as `{W/U}` or colorless hybrid `{C/G}`.
    Hybrid { left: ManaColor, right: ManaColor },
    /// Monocolor/generic 2-brid symbol such as `{2/R}` (CR 107.4e).
    Twobrid { generic: u16, color: ManaColor },
    /// Phyrexian mana symbol such as `{U/P}` (CR 107.4f).
    Phyrexian { color: ManaColor, life_cost: u32 },
    /// Hybrid Phyrexian mana symbol such as `{W/U/P}` (CR 107.4f).
    HybridPhyrexian {
        left: ManaColor,
        right: ManaColor,
        life_cost: u32,
    },
    /// Snow mana symbol `{S}` (CR 107.4h).
    Snow { amount: u16 },
}

impl SpecialManaSymbol {
    pub const fn mana_value(self) -> u32 {
        match self {
            Self::Hybrid { .. } | Self::Phyrexian { .. } | Self::HybridPhyrexian { .. } => 1,
            Self::Twobrid { generic, .. } => generic as u32,
            Self::Snow { amount } => amount as u32,
        }
    }

    /// Return the generic mana alternative for a twobrid symbol (CR 107.4e).
    pub const fn twobrid_generic_alternative(self) -> Option<u16> {
        match self {
            Self::Twobrid { generic, .. } => Some(generic),
            _ => None,
        }
    }

    /// True when this symbol requires mana from a snow source (CR 107.4h).
    pub const fn requires_snow_source(self) -> bool {
        matches!(self, Self::Snow { .. })
    }

    /// Return the exact life payment alternative for a Phyrexian symbol (CR 107.4f).
    pub const fn phyrexian_life_cost(self) -> Option<u32> {
        match self {
            Self::Phyrexian { life_cost, .. } | Self::HybridPhyrexian { life_cost, .. } => {
                Some(life_cost)
            }
            _ => None,
        }
    }

    /// True when paying a single mana of `color` (with `snow_mana` flag for `{S}`)
    /// can satisfy this symbol (or one unit of `{S}`).
    pub fn can_satisfy_mana(self, color: ManaColor, snow_mana: bool) -> bool {
        match self {
            Self::Hybrid { left, right } | Self::HybridPhyrexian { left, right, .. } => {
                color == left || color == right
            }
            Self::Twobrid { color: target, .. } | Self::Phyrexian { color: target, .. } => {
                color == target
            }
            Self::Snow { .. } => snow_mana,
        }
    }

    /// True when paying `life_paid` life alone satisfies this symbol.
    pub fn can_satisfy_with_life(self, life_paid: u32) -> bool {
        self.phyrexian_life_cost() == Some(life_paid)
    }

    pub fn validate(self) -> Result<(), Error> {
        let valid = match self {
            Self::Hybrid { left, right } => left != right,
            Self::Twobrid { generic, color } => generic == 2 && color != ManaColor::Colorless,
            Self::Phyrexian { color, life_cost } => color != ManaColor::Colorless && life_cost == 2,
            Self::HybridPhyrexian {
                left,
                right,
                life_cost,
            } => {
                left != right
                    && left != ManaColor::Colorless
                    && right != ManaColor::Colorless
                    && life_cost == 2
            }
            Self::Snow { amount } => amount > 0,
        };
        if valid {
            Ok(())
        } else {
            Err(Error::new(
                ErrorCode::InvalidArtifact,
                "Invalid special mana symbol",
            ))
        }
    }
}

/// Additional CR 107.4 mana requirements paired with a base `ManaCost`.
#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(default, deny_unknown_fields)]
pub struct ExtendedManaCost {
    #[serde(skip_serializing_if = "Vec::is_empty")]
    pub symbols: Vec<SpecialManaSymbol>,
    #[serde(skip_serializing_if = "is_zero")]
    pub x_count: u16,
}

impl ExtendedManaCost {
    pub fn is_empty(&self) -> bool {
        self.symbols.is_empty() && self.x_count == 0
    }

    pub fn requires_v6(&self) -> bool {
        !self.is_empty()
    }

    pub fn checked_total_x_mana(&self, announced_x: u32) -> Result<u32, Error> {
        u32::from(self.x_count)
            .checked_mul(announced_x)
            .ok_or_else(|| {
                Error::new(
                    ErrorCode::InvalidArtifact,
                    "Extended mana cost X total overflow",
                )
            })
    }

    pub fn checked_mana_value_with_x(&self, announced_x: u32) -> Result<u32, Error> {
        self.checked_mana_value()?
            .checked_add(self.checked_total_x_mana(announced_x)?)
            .ok_or_else(|| {
                Error::new(
                    ErrorCode::InvalidArtifact,
                    "Extended mana cost total value with X overflow",
                )
            })
    }

    pub fn validate_announced_x(&self, announced_x: Option<u32>) -> Result<(), Error> {
        if (self.x_count > 0) != announced_x.is_some() {
            return Err(Error::new(
                ErrorCode::InvalidSelection,
                "Extended mana cost X declaration disagrees with authored x_count",
            ));
        }
        if let Some(x) = announced_x {
            let _ = self.checked_total_x_mana(x)?;
        }
        Ok(())
    }

    pub fn has_hybrid(&self) -> bool {
        self.symbols.iter().any(|sym| {
            matches!(
                sym,
                SpecialManaSymbol::Hybrid { .. } | SpecialManaSymbol::HybridPhyrexian { .. }
            )
        })
    }

    pub fn has_twobrid(&self) -> bool {
        self.symbols
            .iter()
            .any(|sym| matches!(sym, SpecialManaSymbol::Twobrid { .. }))
    }

    pub fn has_phyrexian(&self) -> bool {
        self.symbols.iter().any(|sym| {
            matches!(
                sym,
                SpecialManaSymbol::Phyrexian { .. } | SpecialManaSymbol::HybridPhyrexian { .. }
            )
        })
    }

    pub fn has_snow(&self) -> bool {
        self.symbols
            .iter()
            .any(|sym| matches!(sym, SpecialManaSymbol::Snow { .. }))
    }

    /// Both colored branches contribute to a card's identity, independent of payment.
    pub fn colors_within_identity(&self, identity: &[ManaColor]) -> bool {
        let contains = |color| color == ManaColor::Colorless || identity.contains(&color);
        self.symbols.iter().copied().all(|symbol| match symbol {
            SpecialManaSymbol::Hybrid { left, right }
            | SpecialManaSymbol::HybridPhyrexian { left, right, .. } => {
                contains(left) && contains(right)
            }
            SpecialManaSymbol::Twobrid { color, .. }
            | SpecialManaSymbol::Phyrexian { color, .. } => contains(color),
            SpecialManaSymbol::Snow { .. } => true,
        })
    }

    pub fn checked_mana_value(&self) -> Result<u32, Error> {
        self.symbols.iter().try_fold(0u32, |acc, &sym| {
            acc.checked_add(sym.mana_value()).ok_or_else(|| {
                Error::new(
                    ErrorCode::InvalidArtifact,
                    "Extended mana cost value overflow",
                )
            })
        })
    }

    pub fn checked_snow_total(&self) -> Result<u32, Error> {
        self.symbols.iter().try_fold(0u32, |acc, &sym| match sym {
            SpecialManaSymbol::Snow { amount } => {
                acc.checked_add(u32::from(amount)).ok_or_else(|| {
                    Error::new(
                        ErrorCode::InvalidArtifact,
                        "Extended mana cost snow total overflow",
                    )
                })
            }
            _ => Ok(acc),
        })
    }

    pub fn checked_max_phyrexian_life(&self) -> Result<u32, Error> {
        self.symbols.iter().try_fold(0u32, |acc, &sym| match sym {
            SpecialManaSymbol::Phyrexian { life_cost, .. }
            | SpecialManaSymbol::HybridPhyrexian { life_cost, .. } => {
                acc.checked_add(life_cost).ok_or_else(|| {
                    Error::new(
                        ErrorCode::InvalidArtifact,
                        "Extended mana cost Phyrexian life total overflow",
                    )
                })
            }
            _ => Ok(acc),
        })
    }

    pub fn validate(&self) -> Result<(), Error> {
        for &symbol in &self.symbols {
            symbol.validate()?;
        }
        let _ = self.checked_mana_value()?;
        let _ = self.checked_snow_total()?;
        let _ = self.checked_max_phyrexian_life()?;
        Ok(())
    }
}

fn parse_mana_color_token(token: &str) -> Option<ManaColor> {
    match token {
        "W" => Some(ManaColor::White),
        "U" => Some(ManaColor::Blue),
        "B" => Some(ManaColor::Black),
        "R" => Some(ManaColor::Red),
        "G" => Some(ManaColor::Green),
        "C" => Some(ManaColor::Colorless),
        _ => None,
    }
}

/// Parse one hybrid, 2-brid, Phyrexian, hybrid Phyrexian, or snow symbol token
/// (with or without matching outer braces `{...}`).
pub fn parse_special_mana_symbol(raw: &str) -> Result<SpecialManaSymbol, Error> {
    let invalid = || {
        Error::new(
            ErrorCode::InvalidArtifact,
            "Invalid special mana symbol token",
        )
    };
    if raw.is_empty() || !raw.is_ascii() {
        return Err(invalid());
    }
    let inner = if let Some(rest) = raw.strip_prefix('{') {
        rest.strip_suffix('}').ok_or_else(invalid)?
    } else if raw.contains('}') {
        return Err(invalid());
    } else {
        raw
    };
    if inner.is_empty() || inner.contains('{') || inner.contains('}') {
        return Err(invalid());
    }
    let upper = inner.to_ascii_uppercase();
    let symbol = if upper == "S" {
        SpecialManaSymbol::Snow { amount: 1 }
    } else {
        let parts: Vec<&str> = upper.split('/').collect();
        match parts.as_slice() {
            [color_tok, "P"] => SpecialManaSymbol::Phyrexian {
                color: parse_mana_color_token(color_tok).ok_or_else(invalid)?,
                life_cost: 2,
            },
            [left_tok, right_tok, "P"] => SpecialManaSymbol::HybridPhyrexian {
                left: parse_mana_color_token(left_tok).ok_or_else(invalid)?,
                right: parse_mana_color_token(right_tok).ok_or_else(invalid)?,
                life_cost: 2,
            },
            [left_tok, right_tok] => {
                if let Ok(generic) = left_tok.parse::<u16>() {
                    SpecialManaSymbol::Twobrid {
                        generic,
                        color: parse_mana_color_token(right_tok).ok_or_else(invalid)?,
                    }
                } else {
                    SpecialManaSymbol::Hybrid {
                        left: parse_mana_color_token(left_tok).ok_or_else(invalid)?,
                        right: parse_mana_color_token(right_tok).ok_or_else(invalid)?,
                    }
                }
            }
            _ => return Err(invalid()),
        }
    };
    symbol.validate()?;
    Ok(symbol)
}

/// Checked addition of two `ManaCost` values (never overflows `u16`).
pub fn checked_mana_cost_add(lhs: ManaCost, rhs: ManaCost) -> Result<ManaCost, Error> {
    let overflow = || Error::new(ErrorCode::InvalidState, "Mana cost addition overflow");
    let generic = lhs.generic.checked_add(rhs.generic).ok_or_else(overflow)?;
    let mut colored = [0u16; 6];
    for (slot, (a, b)) in colored
        .iter_mut()
        .zip(lhs.colored.into_iter().zip(rhs.colored))
    {
        *slot = a.checked_add(b).ok_or_else(overflow)?;
    }
    Ok(ManaCost { generic, colored })
}

/// Reduce only the generic portion of a `ManaCost`, saturating at 0 (CR 118.7a).
pub const fn saturating_mana_cost_sub_generic(cost: ManaCost, reduction: u16) -> ManaCost {
    ManaCost {
        generic: cost.generic.saturating_sub(reduction),
        colored: cost.colored,
    }
}

/// Checked multiplication of a `ManaCost` by a `u16` repetition count.
pub fn checked_mana_cost_mul(cost: ManaCost, factor: u16) -> Result<ManaCost, Error> {
    let overflow = || Error::new(ErrorCode::InvalidState, "Mana cost multiplication overflow");
    let generic = cost.generic.checked_mul(factor).ok_or_else(overflow)?;
    let mut colored = [0u16; 6];
    for (slot, amount) in colored.iter_mut().zip(cost.colored) {
        *slot = amount.checked_mul(factor).ok_or_else(overflow)?;
    }
    Ok(ManaCost { generic, colored })
}

/// Checked mana value of a base `ManaCost`.
pub fn checked_mana_cost_value(cost: ManaCost) -> Result<u32, Error> {
    let colored = cost.colored.into_iter().try_fold(0u32, |acc, amount| {
        acc.checked_add(u32::from(amount))
            .ok_or_else(|| Error::new(ErrorCode::InvalidState, "Mana value overflow"))
    })?;
    colored
        .checked_add(u32::from(cost.generic))
        .ok_or_else(|| Error::new(ErrorCode::InvalidState, "Mana value overflow"))
}

/// Checked total mana value combining a base `ManaCost` and optional `ExtendedManaCost`.
pub fn checked_mana_cost_total_value(
    base: ManaCost,
    extended: Option<&ExtendedManaCost>,
) -> Result<u32, Error> {
    let base_mv = checked_mana_cost_value(base)?;
    let extra_mv = match extended {
        Some(ext) => ext.checked_mana_value()?,
        None => 0,
    };
    base_mv
        .checked_add(extra_mv)
        .ok_or_else(|| Error::new(ErrorCode::InvalidState, "Total mana value overflow"))
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct RepeatableAddon {
    pub slot: CostSlotId,
    pub mana: ManaCost,
}

fn is_zero(value: &u16) -> bool {
    *value == 0
}
fn is_false(value: &bool) -> bool {
    !*value
}

/// One branch of a two-option alternative additional cost (`ObjectCost::Alternative`).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(
    tag = "kind",
    content = "value",
    rename_all = "snake_case",
    deny_unknown_fields
)]
pub enum AlternativeCostOption {
    Object(ObjectCost),
    Mana(ManaCost),
    RevealFromHand {
        subtype: String,
    },
    Behold {
        subtype: String,
    },
    CounterPlacement {
        amount: u16,
        counter: CounterKind,
        predicate: ObjectPredicate,
    },
}

impl AlternativeCostOption {
    pub fn count(&self) -> u16 {
        match self {
            Self::Object(cost) => cost.count(),
            Self::Mana(_) => 0,
            Self::RevealFromHand { .. } | Self::Behold { .. } | Self::CounterPlacement { .. } => 1,
        }
    }

    pub const fn requires_v6(&self) -> bool {
        true
    }

    pub fn validate(&self, activation: bool) -> Result<(), Error> {
        match self {
            Self::Object(cost) => {
                if matches!(cost, ObjectCost::Alternative { .. }) {
                    return Err(Error::new(
                        ErrorCode::InvalidArtifact,
                        "Nested Alternative additional costs are not supported",
                    ));
                }
                cost.validate(activation)
            }
            Self::Mana(mana) => {
                let _ = checked_mana_cost_value(*mana)?;
                Ok(())
            }
            Self::RevealFromHand { subtype } | Self::Behold { subtype } => {
                if subtype.is_empty()
                    || subtype.trim() != subtype
                    || subtype.to_ascii_lowercase() != *subtype
                {
                    return Err(Error::new(
                        ErrorCode::InvalidArtifact,
                        "Alternative cost subtype must be a nonempty normalized lowercase string",
                    ));
                }
                Ok(())
            }
            Self::CounterPlacement {
                amount,
                counter: _,
                predicate,
            } => {
                if *amount == 0 {
                    return Err(Error::new(
                        ErrorCode::InvalidArtifact,
                        "Alternative CounterPlacement cost requires a positive amount",
                    ));
                }
                predicate.validate()
            }
        }
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum ObjectCost {
    /// Sacrifice a live battlefield object in a closed role controlled by the payer.
    Sacrifice {
        predicate: ObjectPredicate,
    },
    /// Discard another card from the payer's hand.
    Discard,
    /// Reveal another creature card without moving it from the payer's hand.
    RevealCreature {
        colorless: bool,
    },
    Selected {
        term: SelectedCost,
    },
    /// Tap another live battlefield object controlled by the payer.
    TapOther {
        #[serde(default, skip_serializing_if = "Option::is_none")]
        predicate: Option<ObjectPredicate>,
    },
    /// Tap multiple live battlefield objects controlled by the payer.
    TapMultiple {
        count: u16,
        #[serde(default)]
        source_relation: SourceRelation,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        predicate: Option<ObjectPredicate>,
    },
    /// Exile one or more cards from the payer's own graveyard.
    ExileFromGraveyard {
        count: u16,
        #[serde(default)]
        source_relation: SourceRelation,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        predicate: Option<ObjectPredicate>,
    },
    /// Discard multiple cards from the payer's hand.
    DiscardMultiple {
        count: u16,
        #[serde(default)]
        source_relation: SourceRelation,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        predicate: Option<ObjectPredicate>,
    },
    /// Pay a fixed positive amount of life (non-object cost).
    LifePayment {
        amount: u32,
    },
    /// Pay X life where X is declared via `CostDeclaration::announced_x` (non-object cost).
    AnnouncedXLife,
    /// Remove counters from one controlled permanent (or distribute across
    /// one or two distinct permanents when `distributed` is true).
    RemoveCounter {
        #[serde(default, skip_serializing_if = "Option::is_none")]
        counter: Option<CounterKind>,
        amount: u32,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        distributed: bool,
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        allowed_counters: Vec<String>,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        include_suspended_exile: bool,
        #[serde(default)]
        source_relation: SourceRelation,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        predicate: Option<ObjectPredicate>,
    },
    /// Place a -1/-1 counter as a spell cost, without a Blight event.
    CounterPlacement {
        amount: u32,
        predicate: ObjectPredicate,
    },
    /// Put `amount` -1/-1 counters on one controlled creature matching
    /// `predicate` (CR 701.67 Blight N activation cost).
    Blight {
        amount: u32,
        predicate: ObjectPredicate,
    },
    /// Choose one of two alternative additional costs (selected via `CostDeclaration::alternative_option`).
    Alternative {
        options: Box<[AlternativeCostOption; 2]>,
    },
}

impl ObjectCost {
    pub fn count(&self) -> u16 {
        match self {
            Self::Selected { term } => term.count,
            Self::TapMultiple { count, .. }
            | Self::ExileFromGraveyard { count, .. }
            | Self::DiscardMultiple { count, .. } => *count,
            Self::Sacrifice { .. }
            | Self::Discard
            | Self::RevealCreature { .. }
            | Self::TapOther { .. }
            | Self::CounterPlacement { .. }
            | Self::Blight { .. } => 1,
            Self::LifePayment { .. }
            | Self::AnnouncedXLife
            | Self::RemoveCounter { .. }
            | Self::Alternative { .. } => 0,
        }
    }

    pub const fn requires_v6(&self) -> bool {
        !matches!(self, Self::Sacrifice { .. } | Self::Discard)
    }

    pub const fn has_choice(&self) -> bool {
        matches!(self, Self::Alternative { .. })
    }

    pub fn alternative_options(&self) -> Option<&[AlternativeCostOption; 2]> {
        match self {
            Self::Alternative { options } => Some(options.as_ref()),
            _ => None,
        }
    }

    pub const fn is_life_payment(&self) -> bool {
        matches!(self, Self::LifePayment { .. } | Self::AnnouncedXLife)
    }

    pub const fn is_announced_x_life(&self) -> bool {
        matches!(self, Self::AnnouncedXLife)
    }

    pub const fn life_payment_amount(&self) -> Option<u32> {
        match self {
            Self::LifePayment { amount } => Some(*amount),
            _ => None,
        }
    }

    pub const fn requires_object_departure(&self) -> bool {
        !matches!(
            self,
            Self::LifePayment { .. }
                | Self::AnnouncedXLife
                | Self::RevealCreature { .. }
                | Self::Alternative { .. }
                | Self::TapOther { .. }
                | Self::TapMultiple { .. }
                | Self::RemoveCounter { .. }
                | Self::CounterPlacement { .. }
                | Self::Blight { .. }
        )
    }

    pub const fn is_tap_payment(&self) -> bool {
        matches!(self, Self::TapOther { .. } | Self::TapMultiple { .. })
            || matches!(
                self,
                Self::Selected {
                    term: SelectedCost {
                        operation: SelectedOperation::Tap,
                        ..
                    }
                }
            )
    }

    pub fn to_selected_cost(&self) -> Option<SelectedCost> {
        match self {
            Self::Selected { term } => Some(term.clone()),
            Self::TapOther { predicate } => Some(SelectedCost::tap_other(predicate.clone())),
            Self::TapMultiple {
                count,
                source_relation,
                predicate,
            } => Some(SelectedCost::tap_multiple(
                *count,
                *source_relation,
                predicate.clone(),
            )),
            Self::ExileFromGraveyard {
                count,
                source_relation,
                predicate,
            } => Some(SelectedCost::exile_from_graveyard(
                *count,
                *source_relation,
                predicate.clone(),
            )),
            Self::DiscardMultiple {
                count,
                source_relation,
                predicate,
            } => Some(SelectedCost::discard_multiple(
                *count,
                *source_relation,
                predicate.clone(),
            )),
            Self::Sacrifice { .. }
            | Self::Discard
            | Self::RevealCreature { .. }
            | Self::LifePayment { .. }
            | Self::AnnouncedXLife
            | Self::RemoveCounter { .. }
            | Self::CounterPlacement { .. }
            | Self::Blight { .. }
            | Self::Alternative { .. } => None,
        }
    }

    pub fn validate(&self, activation: bool) -> Result<(), Error> {
        match self {
            Self::RevealCreature { .. } if !activation => Ok(()),
            Self::RevealCreature { .. } => Err(Error::new(
                ErrorCode::InvalidArtifact,
                "creature reveal must be an additional spell cost",
            )),
            Self::Sacrifice { predicate } => {
                predicate.validate()?;
                let expected = ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: ControllerRelation::ContextController,
                    types_any: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                };
                let goblin = ObjectPredicate {
                    types_any: Vec::new(),
                    subtypes_any: vec!["goblin".into()],
                    ..expected.clone()
                };
                if predicate != &expected && (!activation || predicate != &goblin) {
                    return Err(Error::new(
                        ErrorCode::UnsupportedCapability,
                        "Sacrifice price requires an admitted payer-controlled battlefield role",
                    ));
                }
                Ok(())
            }
            Self::Discard => Ok(()),
            Self::Selected { term } => term.validate(),
            Self::TapOther { predicate } => SelectedCost::tap_other(predicate.clone()).validate(),
            Self::TapMultiple {
                count,
                source_relation,
                predicate,
            } => {
                if *count < 2 {
                    return Err(Error::new(
                        ErrorCode::InvalidArtifact,
                        "TapMultiple cost requires a count of at least 2",
                    ));
                }
                SelectedCost::tap_multiple(*count, *source_relation, predicate.clone()).validate()
            }
            Self::ExileFromGraveyard {
                count,
                source_relation,
                predicate,
            } => SelectedCost::exile_from_graveyard(*count, *source_relation, predicate.clone())
                .validate(),
            Self::DiscardMultiple {
                count,
                source_relation,
                predicate,
            } => {
                if *count < 2 {
                    return Err(Error::new(
                        ErrorCode::InvalidArtifact,
                        "DiscardMultiple cost requires a count of at least 2",
                    ));
                }
                SelectedCost::discard_multiple(*count, *source_relation, predicate.clone())
                    .validate()
            }
            Self::LifePayment { amount } => {
                if *amount == 0 || *amount > i32::MAX as u32 {
                    return Err(Error::new(
                        ErrorCode::InvalidArtifact,
                        "LifePayment cost requires a positive bounded life amount",
                    ));
                }
                Ok(())
            }
            Self::AnnouncedXLife => Ok(()),
            Self::RemoveCounter {
                counter,
                amount,
                distributed,
                allowed_counters,
                include_suspended_exile,
                source_relation: _,
                predicate,
            } => {
                if !activation {
                    return Err(Error::new(
                        ErrorCode::UnsupportedCapability,
                        "RemoveCounter cost is only admitted on activated abilities",
                    ));
                }
                if *amount == 0 {
                    return Err(Error::new(
                        ErrorCode::InvalidArtifact,
                        "RemoveCounter cost requires a positive amount",
                    ));
                }
                if *distributed
                    && (*amount != 2
                        || *counter != Some(CounterKind::PlusOnePlusOne)
                        || !allowed_counters.is_empty()
                        || *include_suspended_exile)
                {
                    return Err(Error::new(
                        ErrorCode::InvalidArtifact,
                        "Distributed RemoveCounter cost requires two +1/+1 counters on battlefield permanents",
                    ));
                }
                if counter.is_some() && !allowed_counters.is_empty() {
                    return Err(Error::new(
                        ErrorCode::InvalidArtifact,
                        "RemoveCounter cost cannot mix fixed counter kind with allowed_counters",
                    ));
                }
                if allowed_counters.iter().any(|name| name.is_empty()) {
                    return Err(Error::new(
                        ErrorCode::InvalidArtifact,
                        "RemoveCounter allowed_counters entries must be non-empty",
                    ));
                }
                if *include_suspended_exile
                    && (*counter != Some(CounterKind::Time) || *amount != 1 || *distributed)
                {
                    return Err(Error::new(
                        ErrorCode::InvalidArtifact,
                        "Suspended exile RemoveCounter cost requires exactly one time counter",
                    ));
                }
                if let Some(pred) = predicate {
                    pred.validate()?;
                    if pred.zones != [Zone::Battlefield]
                        || pred.controller != ControllerRelation::Any
                        || pred.exclude_source
                    {
                        return Err(Error::new(
                            ErrorCode::InvalidArtifact,
                            "RemoveCounter predicate changes its scoped payer or source",
                        ));
                    }
                }
                Ok(())
            }
            Self::CounterPlacement { amount, predicate } => {
                if activation
                    || *amount != 1
                    || predicate
                        != &(ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            types_any: vec![CardType::Creature],
                            ..Default::default()
                        })
                {
                    return Err(Error::new(
                        ErrorCode::InvalidArtifact,
                        "spell counter placement requires one payer-controlled creature",
                    ));
                }
                Ok(())
            }
            Self::Blight { amount, predicate } => {
                if !activation {
                    return Err(Error::new(
                        ErrorCode::UnsupportedCapability,
                        "Blight cost is only admitted on activated abilities",
                    ));
                }
                if *amount == 0 || *amount > i32::MAX as u32 {
                    return Err(Error::new(
                        ErrorCode::InvalidArtifact,
                        "Blight cost requires a positive bounded counter amount",
                    ));
                }
                predicate.validate()?;
                let creature = ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: ControllerRelation::Any,
                    types_any: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                };
                if predicate != &creature {
                    return Err(Error::new(
                        ErrorCode::InvalidArtifact,
                        "Blight requires one creature controlled by the payer without extra filters",
                    ));
                }
                Ok(())
            }
            Self::Alternative { options } => {
                options[0].validate(activation)?;
                options[1].validate(activation)?;
                Ok(())
            }
        }
    }
}

fn mana_cost_is_nonzero(cost: ManaCost) -> bool {
    cost.generic != 0 || cost.colored != [0; 6]
}

fn selected_kicker_object_is_supported(term: &SelectedCost) -> bool {
    use crate::CardType::{Artifact, Creature, Land};
    if term.access != PayerAccess::ControlledBattlefield
        || term.source_relation != SourceRelation::Eligible
    {
        return false;
    }
    let Some(predicate) = &term.predicate else {
        return false;
    };
    let simple = |types_all, types_any| ObjectPredicate {
        zones: vec![Zone::Battlefield],
        types_all,
        types_any,
        ..ObjectPredicate::default()
    };
    match (term.operation, term.count) {
        (SelectedOperation::Sacrifice | SelectedOperation::ReturnToOwnerHand, 1)
            if predicate == &simple(vec![Creature], vec![]) =>
        {
            true
        }
        (SelectedOperation::Sacrifice, 1)
            if predicate == &simple(vec![], vec![Artifact, Creature]) =>
        {
            true
        }
        (SelectedOperation::Sacrifice, 1 | 2) => predicate == &simple(vec![Land], vec![]),
        _ => false,
    }
}

impl CostSpec {
    pub fn has_kicker(&self) -> bool {
        self.kicker.is_some() || self.kicker_life.is_some()
    }

    pub fn kicked_life_amount(&self, paid: bool) -> u32 {
        if paid {
            self.kicker_life.unwrap_or(0)
        } else {
            0
        }
    }

    pub fn validate_per_target_price(&self) -> Result<(), Error> {
        let Some(price) = &self.per_target_mana else {
            return Ok(());
        };
        if !mana_cost_is_nonzero(price.mana)
            || self
                != &(Self {
                    per_target_mana: Some(price.clone()),
                    ..Default::default()
                })
        {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "Per-target mana requires a positive standalone fixed price",
            ));
        }
        Ok(())
    }

    /// A single unfiltered, explicitly selected discard from the payer's hand.
    pub fn is_single_hand_discard(&self) -> bool {
        let [ObjectCost::Selected { term }] = self.objects.as_slice() else {
            return false;
        };
        term.is_discard()
            && term.count == 1
            && term.source_relation == SourceRelation::Eligible
            && term.predicate.as_ref()
                == Some(&ObjectPredicate {
                    zones: vec![Zone::Hand],
                    ..ObjectPredicate::default()
                })
            && self
                == &Self {
                    objects: self.objects.clone(),
                    ..Self::default()
                }
    }

    pub fn validate(&self) -> Result<(), Error> {
        self.validate_per_target_price()?;
        if let Some(amount) = self.kicker_life
            && (amount == 0
                || amount > i32::MAX as u32
                || self
                    != &(Self {
                        kicker_life: Some(amount),
                        ..Default::default()
                    }))
        {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "Life kicker requires one positive standalone payment",
            ));
        }
        if let Some(object) = &self.kicker_object {
            let closed = matches!(object.as_ref(), ObjectCost::Selected { term }
                if selected_kicker_object_is_supported(term));
            if !closed
                || self.kicker.is_none()
                || self
                    != &(Self {
                        kicker: self.kicker,
                        kicker_object: Some(object.clone()),
                        ..Default::default()
                    })
            {
                return Err(Error::new(
                    ErrorCode::InvalidArtifact,
                    "Selected kicker requires one standalone object price",
                ));
            }
            object.validate(false)?;
        }
        self.validate_shape(false)
    }

    pub fn validate_for_activation(&self) -> Result<(), Error> {
        if self.kicker_life.is_some() || self.kicker_object.is_some() {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "Nonmana kicker cannot price an activation",
            ));
        }
        if self.per_target_mana.is_some() {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "Per-target spell price cannot price an activation",
            ));
        }
        self.validate_shape(true)
    }

    pub fn checked_life_payment_total(&self) -> Result<u32, Error> {
        self.objects.iter().try_fold(0u32, |acc, term| match term {
            ObjectCost::LifePayment { amount } => acc.checked_add(*amount).ok_or_else(|| {
                Error::new(
                    ErrorCode::InvalidArtifact,
                    "Cost life payment total overflow",
                )
            }),
            ObjectCost::AnnouncedXLife => Ok(acc),
            _ => Ok(acc),
        })
    }

    pub fn has_life_payment(&self) -> bool {
        self.objects.iter().any(ObjectCost::is_life_payment)
    }

    /// Exactly one controlled creature is the sole additional cost.
    pub fn has_fixed_controlled_creature_sacrifice(&self) -> bool {
        let predicate = ObjectPredicate {
            zones: vec![np_game_types::object::Zone::Battlefield],
            controller: super::object_predicate::ControllerRelation::ContextController,
            types_any: vec![super::CardType::Creature],
            ..Default::default()
        };
        *self
            == Self {
                objects: vec![ObjectCost::Sacrifice { predicate }],
                ..Default::default()
            }
    }

    pub fn has_announced_x_discard(&self) -> bool {
        self.announced_x_objects
            && self.x_units <= 1
            && matches!(self.objects.as_slice(), [ObjectCost::Selected { term }]
                if term.operation == SelectedOperation::Discard
                    && term.access == PayerAccess::OwnHand
                    && term.source_relation == SourceRelation::Another
                    && term.count == 1)
    }

    pub fn has_announced_x_life(&self) -> bool {
        self.objects.iter().any(ObjectCost::is_announced_x_life)
    }

    pub fn has_alternative(&self) -> bool {
        self.objects.iter().any(ObjectCost::has_choice)
    }

    pub fn has_payment_modifier(&self) -> bool {
        !self.payment_modifiers.is_empty()
    }

    pub fn has_extended_mana(&self) -> bool {
        self.extended_mana
            .as_ref()
            .is_some_and(|extended| !extended.is_empty())
    }

    pub fn has_repeatable_modes(&self) -> bool {
        self.repeatable_modes.is_some()
    }

    pub fn has_gift(&self) -> bool {
        self.gift.is_some()
    }

    pub fn has_mode_mana_prices(&self) -> bool {
        self.mode_mana_prices.is_some()
    }

    pub fn has_escalate(&self) -> bool {
        self.escalate.is_some()
    }

    pub fn has_entwine(&self) -> bool {
        self.entwine.is_some()
    }

    pub fn has_conspire(&self) -> bool {
        !self.conspire.is_empty()
    }

    pub fn has_bargain(&self) -> bool {
        self.bargain.is_some()
    }

    pub fn has_cast_mode_limit(&self) -> bool {
        self.cast_mode_limit.is_some()
    }

    pub fn has_replicate(&self) -> bool {
        self.replicate.is_some()
    }

    pub fn squad_discard_slot(&self) -> Option<CostSlotId> {
        self.paid_entry_copy
            .as_ref()
            .filter(|copy| copy.keyword == PaidEntryCopyKeyword::SquadWithDiscard)
            .map(|copy| copy.slot)
    }

    pub fn has_paid_entry_copy(&self) -> bool {
        self.paid_entry_copy.is_some()
    }

    pub fn has_casualty(&self) -> bool {
        !self.casualty.is_empty()
    }

    pub fn has_convoke(&self) -> bool {
        self.payment_modifiers
            .iter()
            .any(CostPaymentModifier::is_convoke)
    }

    pub fn has_delve(&self) -> bool {
        self.payment_modifiers
            .iter()
            .any(CostPaymentModifier::is_delve)
    }

    pub fn has_improvise(&self) -> bool {
        self.payment_modifiers
            .iter()
            .any(CostPaymentModifier::is_improvise)
    }

    pub fn affinity_modifiers(&self) -> impl Iterator<Item = (&str, &ObjectPredicate)> {
        self.payment_modifiers
            .iter()
            .filter_map(CostPaymentModifier::affinity_predicate)
    }

    pub fn total_object_count(&self) -> Result<u32, Error> {
        self.objects.iter().try_fold(0u32, |acc, term| {
            acc.checked_add(u32::from(term.count())).ok_or_else(|| {
                Error::new(
                    ErrorCode::InvalidArtifact,
                    "CostSpec total object count overflow",
                )
            })
        })
    }

    pub fn object_slots(&self) -> impl Iterator<Item = (CostSlotId, &ObjectCost)> {
        self.objects.iter().enumerate().filter_map(|(index, term)| {
            u16::try_from(index)
                .ok()
                .map(|slot| (CostSlotId(slot), term))
        })
    }

    pub fn life_payment_slots(&self) -> impl Iterator<Item = (CostSlotId, u32)> + '_ {
        self.object_slots()
            .filter_map(|(slot, term)| term.life_payment_amount().map(|amount| (slot, amount)))
    }

    fn validate_shape(&self, activation: bool) -> Result<(), Error> {
        if self.loyalty_x {
            if activation
                && self
                    == &(Self {
                        loyalty_x: true,
                        ..Self::default()
                    })
            {
                return Ok(());
            }
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "loyalty X must be a standalone activation cost",
            ));
        }
        let has_extended_mana = self
            .extended_mana
            .as_ref()
            .is_some_and(|extended| !extended.is_empty());
        let has_spell_only_modal_or_gift = self.repeatable_modes.is_some()
            || self.gift.is_some()
            || self.mode_mana_prices.is_some()
            || self.escalate.is_some()
            || self.entwine.is_some()
            || !self.conspire.is_empty()
            || self.bargain.is_some()
            || self.cast_mode_limit.is_some()
            || self.replicate.is_some()
            || self.paid_entry_copy.is_some()
            || !self.casualty.is_empty();
        let modal_pricing_count = usize::from(self.repeatable_modes.is_some())
            + usize::from(self.mode_mana_prices.is_some())
            + usize::from(self.escalate.is_some())
            + usize::from(self.entwine.is_some())
            + usize::from(self.cast_mode_limit.is_some());
        let is_empty = self.objects.is_empty()
            && self.x_units == 0
            && self.random_discard == 0
            && !self.has_kicker()
            && self.per_target_mana.is_none()
            && self.addons.is_empty()
            && self.payment_modifiers.is_empty()
            && !has_extended_mana
            && !has_spell_only_modal_or_gift;
        if self.x_min > 0 && (!activation || self.x_units == 0) {
            return Err(Error::new(
                ErrorCode::UnsupportedCapability,
                "Announced X minimum requires an activation with x_units > 0",
            ));
        }
        if self.announced_x_objects {
            let unit = match self.objects.as_slice() {
                [ObjectCost::Selected { term }] if term.count == 1 => term,
                _ => {
                    return Err(Error::new(
                        ErrorCode::InvalidArtifact,
                        "announced object cost requires one selected unit",
                    ));
                }
            };
            let creature = ObjectPredicate {
                zones: vec![unit.access.zone()],
                types_all: vec![CardType::Creature],
                ..Default::default()
            };
            let legal = match (unit.operation, unit.access, unit.source_relation) {
                (SelectedOperation::Exile, PayerAccess::OwnGraveyard, SourceRelation::Another) => {
                    unit.predicate.as_ref().is_none_or(|p| p == &creature)
                }
                (
                    SelectedOperation::Sacrifice,
                    PayerAccess::ControlledBattlefield,
                    SourceRelation::Eligible,
                ) => unit.predicate.as_ref() == Some(&creature),
                (SelectedOperation::Discard, PayerAccess::OwnHand, SourceRelation::Another) => {
                    match unit.predicate.as_ref() {
                        None => self.x_units == 0,
                        Some(predicate) => {
                            predicate == &creature
                                || predicate
                                    == &ObjectPredicate {
                                        zones: vec![Zone::Hand],
                                        types_all: vec![CardType::Land],
                                        ..Default::default()
                                    }
                        }
                    }
                }
                _ => false,
            };
            if !legal
                || activation
                || self.x_units > 1
                || self.kicker.is_some()
                || self.x_limit.is_some()
                || !self.addons.is_empty()
                || self.random_discard != 0
                || has_extended_mana
                || has_spell_only_modal_or_gift
                || !self.payment_modifiers.is_empty()
            {
                return Err(Error::new(
                    ErrorCode::InvalidArtifact,
                    "unsupported announced object price",
                ));
            }
        }
        if self.random_discard > 0
            && ((!activation && self.random_discard != 1)
                || !self.objects.is_empty()
                || self.x_units > 0
                || self.kicker.is_some()
                || !self.addons.is_empty()
                || !self.payment_modifiers.is_empty()
                || has_extended_mana
                || has_spell_only_modal_or_gift)
        {
            return Err(Error::new(
                ErrorCode::UnsupportedCapability,
                "Random discard requires a standalone V6 activation or a one-card spell payment",
            ));
        }
        // A fixed colored Hybrid symbol is part of the printed mana price.
        // It neither pays nor changes the required counter-placement object.
        let counter_price_with_plain_hybrid = !activation
            && self.extended_mana.as_ref().is_some_and(|mana| {
                mana.x_count == 0
                    && matches!(mana.symbols.as_slice(),
                [SpecialManaSymbol::Hybrid { left, right }]
                    if *left != ManaColor::Colorless && *right != ManaColor::Colorless)
            });
        if self
            .objects
            .iter()
            .any(|term| matches!(term, ObjectCost::CounterPlacement { .. }))
            && (self.objects.len() != 1
                || self.x_units != 0
                || self.kicker.is_some()
                || !self.addons.is_empty()
                || !self.payment_modifiers.is_empty()
                || has_spell_only_modal_or_gift
                || (has_extended_mana && !counter_price_with_plain_hybrid))
        {
            return Err(Error::new(
                ErrorCode::UnsupportedCapability,
                "counter placement must be the sole additional payment",
            ));
        }
        if self
            .objects
            .iter()
            .any(|cost| matches!(cost, ObjectCost::RevealCreature { .. }))
            && (activation
                || self.objects.len() != 1
                || self.x_units != 0
                || self.has_kicker()
                || self.announced_x_objects
                || !self.addons.is_empty()
                || !self.payment_modifiers.is_empty()
                || has_extended_mana
                || has_spell_only_modal_or_gift
                || self.random_discard != 0)
        {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "creature reveal requires one ordinary printed spell price",
            ));
        }
        let alternative_count = self
            .objects
            .iter()
            .filter(|term| matches!(term, ObjectCost::Alternative { .. }))
            .count();
        if alternative_count > 1 {
            return Err(Error::new(
                ErrorCode::UnsupportedCapability,
                "At most one Alternative additional cost is admitted per CostSpec",
            ));
        }
        let legacy_object_count = self
            .objects
            .iter()
            .filter(|term| matches!(term, ObjectCost::Sacrifice { .. } | ObjectCost::Discard))
            .count();
        if (self.objects.len() > 1 && legacy_object_count > 1)
            || is_empty
            || self.x_units > 0 && self.kicker.is_some()
            || !self.addons.is_empty() && (activation || self.kicker.is_some())
            || !self.payment_modifiers.is_empty() && activation
            || has_spell_only_modal_or_gift && activation
            || modal_pricing_count > 1
            || self.addons.len() > 1
            || self.addons.iter().enumerate().any(|(index, addon)| {
                addon.slot.0 as usize != index || !mana_cost_is_nonzero(addon.mana)
            })
            || self.kicker_object.is_none()
                && self.kicker.is_some_and(|cost| !mana_cost_is_nonzero(cost))
        {
            return Err(Error::new(
                ErrorCode::UnsupportedCapability,
                "This combination of object, X or optional mana prices is not admitted",
            ));
        }
        for term in &self.objects {
            term.validate(activation)?;
        }
        let mut seen_modifiers = BTreeSet::new();
        for modifier in &self.payment_modifiers {
            modifier.validate()?;
            if !seen_modifiers.insert(modifier.dedup_key()) {
                return Err(Error::new(
                    ErrorCode::InvalidArtifact,
                    "Duplicate payment modifier on CostSpec",
                ));
            }
        }
        if let Some(extended) = &self.extended_mana {
            extended.validate()?;
        }
        if let Some(repeatable_modes) = &self.repeatable_modes {
            repeatable_modes.validate()?;
        }
        if let Some(gift) = &self.gift {
            gift.validate()?;
        }
        if let Some(mode_mana_prices) = &self.mode_mana_prices {
            mode_mana_prices.validate()?;
        }
        if let Some(escalate) = &self.escalate {
            escalate.validate()?;
        }
        if let Some(entwine) = &self.entwine {
            entwine.validate()?;
        }
        let mut seen_conspire_ids = BTreeSet::new();
        for conspire in &self.conspire {
            conspire.validate()?;
            if !seen_conspire_ids.insert(conspire.instance_id.as_str()) {
                return Err(Error::new(
                    ErrorCode::InvalidArtifact,
                    "Duplicate ConspireCostSpec instance_id on CostSpec",
                ));
            }
        }
        if let Some(bargain) = &self.bargain {
            bargain.validate()?;
        }
        if let Some(limit) = &self.cast_mode_limit {
            limit.validate()?;
        }
        if self.x_limit.is_some() && (activation || self.x_units == 0) {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "AnnouncedXLimit requires a spell CostSpec with positive x_units",
            ));
        }
        if let Some(replicate) = &self.replicate {
            replicate.validate()?;
            if !self.addons.iter().any(|addon| addon.slot == replicate.slot) {
                return Err(Error::new(
                    ErrorCode::InvalidArtifact,
                    "ReplicateCostSpec slot must reference an authored RepeatableAddon",
                ));
            }
        }
        if let Some(paid_entry_copy) = &self.paid_entry_copy {
            paid_entry_copy.validate()?;
            if self.squad_discard_slot().is_some()
                && (!self.objects.is_empty()
                    || self.random_discard != 0
                    || self.kicker.is_some()
                    || self.x_units != 0
                    || self.replicate.is_some()
                    || self.gift.is_some()
                    || self.addons.as_slice()
                        != [RepeatableAddon {
                            slot: CostSlotId(0),
                            mana: ManaCost {
                                generic: 1,
                                colored: [0; 6],
                            },
                        }])
            {
                return Err(Error::new(
                    ErrorCode::InvalidArtifact,
                    "discard squad requires one isolated generic mana addon and one discard per payment",
                ));
            }
            if !self
                .addons
                .iter()
                .any(|addon| addon.slot == paid_entry_copy.slot)
            {
                return Err(Error::new(
                    ErrorCode::InvalidArtifact,
                    "PaidEntryCopyCostSpec slot must reference an authored RepeatableAddon",
                ));
            }
        }
        let mut seen_casualty_ids = BTreeSet::new();
        for casualty in &self.casualty {
            casualty.validate()?;
            if !seen_casualty_ids.insert(casualty.instance_id.as_str()) {
                return Err(Error::new(
                    ErrorCode::InvalidArtifact,
                    "Duplicate CasualtyCostSpec instance_id on CostSpec",
                ));
            }
        }
        let _ = self.total_object_count()?;
        let life_total = self.checked_life_payment_total()?;
        if life_total > i32::MAX as u32 {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "Cost life payment total exceeds i32 range",
            ));
        }
        Ok(())
    }

    pub fn requires_v6(&self) -> bool {
        self.per_target_mana.is_some()
            || self.kicker_life.is_some()
            || self.kicker_object.is_some()
            || self.loyalty_x
            || !self.addons.is_empty()
            || !self.payment_modifiers.is_empty()
            || self
                .extended_mana
                .as_ref()
                .is_some_and(|extended| !extended.is_empty())
            || self
                .repeatable_modes
                .as_ref()
                .is_some_and(RepeatableModeSpec::requires_v6)
            || self.gift.as_ref().is_some_and(GiftCostSpec::requires_v6)
            || self
                .mode_mana_prices
                .as_ref()
                .is_some_and(ModeManaPriceSpec::requires_v6)
            || self
                .escalate
                .as_ref()
                .is_some_and(EscalateCostSpec::requires_v6)
            || self
                .entwine
                .as_ref()
                .is_some_and(EntwineCostSpec::requires_v6)
            || self.conspire.iter().any(ConspireCostSpec::requires_v6)
            || self
                .bargain
                .as_ref()
                .is_some_and(BargainCostSpec::requires_v6)
            || self
                .cast_mode_limit
                .as_ref()
                .is_some_and(CastModeLimitSpec::requires_v6)
            || self
                .replicate
                .as_ref()
                .is_some_and(ReplicateCostSpec::requires_v6)
            || self
                .paid_entry_copy
                .as_ref()
                .is_some_and(PaidEntryCopyCostSpec::requires_v6)
            || self.casualty.iter().any(CasualtyCostSpec::requires_v6)
            || self.x_min > 0
            || self.random_discard > 0
            || self.announced_x_objects
            || self.x_limit.is_some_and(AnnouncedXLimit::requires_v6)
            || self.objects.iter().any(ObjectCost::requires_v6)
    }

    pub fn object(&self, slot: CostSlotId) -> Option<&ObjectCost> {
        self.objects.get(usize::from(slot.0))
    }

    pub fn object_with_kicker(&self, slot: CostSlotId, kicked: bool) -> Option<&ObjectCost> {
        self.object(slot).or_else(|| {
            (kicked && usize::from(slot.0) == self.objects.len())
                .then_some(self.kicker_object.as_deref())
                .flatten()
        })
    }
}

fn is_five_color_any_output(output: &ManaOutput) -> bool {
    matches!(
        output,
        ManaOutput::OneFrom(ManaColorDomain::FixedColors(colors))
            if colors.len() == 5 && ManaColor::ALL[..5].iter().all(|color| colors.contains(color))
    )
}

fn is_admitted_sacrifice_output(output: &ManaOutput) -> bool {
    match output {
        ManaOutput::FixedBundle(bundle) => bundle.iter().any(|&amount| amount > 0),
        ManaOutput::MultipleOfOneColor { .. } | ManaOutput::Combination { .. } => {
            output.validate().is_ok()
        }
        _ => is_five_color_any_output(output),
    }
}

/// Existing ActivationSpec remains the one owner for all mana production.
/// This is the extra guard called for a nonzero input on its mana result.
///
/// For `sacrifice_source` mana, cost-level checks mirror
/// `events::mana_production::prepare_mana_production::is_v6_non_token_sacrifice`
/// for the fields available on `(ActivationCost, &ManaOutput)`. Runtime
/// preparation additionally enforces `catalog.schema_version() >= 6`,
/// `ObjectKind::Card`, non-Land Artifact/Creature types, empty requirements,
/// no spending restriction, `exact_mana_cost_payment`, and tap-free/Gold-token
/// rules (rejecting pre-v6 sacrifice and tap-free costless non-Gold tokens).
pub fn validate_priced_mana_input(cost: ActivationCost, output: &ManaOutput) -> Result<(), Error> {
    let has_mana_payment = cost.mana.generic > 0 || cost.mana.colored.iter().any(|&c| c > 0);
    let supported_non_mana = cost.loyalty_delta.is_none()
        && cost.crew_power.is_none()
        && cost.life_payment <= i32::MAX as u32;
    let supported_output = match output {
        ManaOutput::OneFrom(_) => true,
        ManaOutput::FixedBundle(bundle) => bundle.iter().copied().map(u64::from).sum::<u64>() >= 1,
        ManaOutput::MultipleOfOneColor { .. }
        | ManaOutput::Combination { .. }
        | ManaOutput::Quantity { .. }
        | ManaOutput::ControlledLandSubtypePair { .. }
        | ManaOutput::ControlledCreatureThreshold { .. }
        | ManaOutput::PublicBoard { .. }
        | ManaOutput::OpponentsAttackedThisTurn { .. }
        | ManaOutput::StorageSplit { .. }
        | ManaOutput::Scalar { .. }
        | ManaOutput::OneEachFromDomain { .. } => output.validate().is_ok(),
        ManaOutput::ChosenColor
        | ManaOutput::ChosenColorOption { .. }
        | ManaOutput::LandPotential { .. }
        | ManaOutput::LandPlayThisTurn { .. } => false,
    };
    if cost.tap_source
        && !cost.sacrifice_source
        && !cost.exile_source
        && supported_non_mana
        && has_mana_payment
        && supported_output
    {
        return Ok(());
    }
    if !cost.tap_source
        && !cost.sacrifice_source
        && !cost.exile_source
        && supported_non_mana
        && (has_mana_payment || cost.life_payment > 0)
        && supported_output
    {
        return Ok(());
    }
    if cost.sacrifice_source
        && !cost.exile_source
        && cost.life_payment == 0
        && cost.loyalty_delta.is_none()
        && cost.crew_power.is_none()
        && is_admitted_sacrifice_output(output)
    {
        return Ok(());
    }
    Err(Error::new(
        ErrorCode::UnsupportedCapability,
        "Priced mana requires nonzero mana plus tap (optional life payment; no sacrifice, exile, loyalty, or crew payment) for OneFrom, non-empty FixedBundle, or valid dynamic ManaOutput, or sacrificial mana (no exile, life, loyalty, or crew payment) for non-empty FixedBundle or five-color OneFrom",
    ))
}

/// Closed keyword grants permitted on a kicked self-entry counter declaration.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum KickerEntryKeyword {
    Flying,
    FirstStrike,
    Haste,
    Trample,
}

/// Authored kicked-entry +1/+1 counter replacement declaration bound to the
/// card's ordinary kicker payment receipt.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct KickerEntryCounterSpec {
    pub counter_amount: u32,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub keyword: Option<KickerEntryKeyword>,
}

impl KickerEntryCounterSpec {
    pub fn validate(&self) -> Result<(), Error> {
        if self.counter_amount == 0 || self.counter_amount > i32::MAX as u32 {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "Kicked entry requires a positive bounded +1/+1 counter count",
            ));
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn life_kicker_and_per_target_mana_are_nonempty_only_in_their_exact_spell_shape() {
        let kicker = CostSpec {
            kicker_life: Some(3),
            ..Default::default()
        };
        let strive = CostSpec {
            per_target_mana: Some(PerTargetManaCost {
                mana: ManaCost {
                    generic: 2,
                    colored: [0, 0, 0, 0, 1, 0],
                },
            }),
            ..Default::default()
        };
        for price in [kicker.clone(), strive.clone()] {
            assert!(price.validate().is_ok());
            assert!(price.validate_for_activation().is_err());
            assert!(
                CostSpec {
                    x_units: 1,
                    ..price
                }
                .validate()
                .is_err()
            );
        }
        assert!(CostSpec::default().validate().is_err());
        assert!(
            CostSpec {
                kicker_life: Some(0),
                ..kicker.clone()
            }
            .validate()
            .is_err()
        );
        assert!(
            CostSpec {
                per_target_mana: strive.per_target_mana,
                ..kicker
            }
            .validate()
            .is_err()
        );
    }

    #[test]
    fn widened_object_costs_and_payment_modifiers_validate_and_round_trip() {
        let spec = CostSpec {
            objects: vec![
                ObjectCost::TapOther { predicate: None },
                ObjectCost::TapMultiple {
                    count: 2,
                    source_relation: SourceRelation::Eligible,
                    predicate: None,
                },
                ObjectCost::ExileFromGraveyard {
                    count: 3,
                    source_relation: SourceRelation::Another,
                    predicate: None,
                },
                ObjectCost::DiscardMultiple {
                    count: 2,
                    source_relation: SourceRelation::Eligible,
                    predicate: None,
                },
                ObjectCost::LifePayment { amount: 2 },
            ],
            x_units: 0,
            kicker: None,
            addons: Vec::new(),
            payment_modifiers: vec![
                CostPaymentModifier::Convoke,
                CostPaymentModifier::Delve,
                CostPaymentModifier::Improvise,
                CostPaymentModifier::Affinity {
                    quality: "artifacts".into(),
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        controller: ControllerRelation::ContextController,
                        types_all: vec![CardType::Artifact],
                        ..ObjectPredicate::default()
                    },
                },
            ],
            extended_mana: Some(ExtendedManaCost {
                symbols: vec![
                    parse_special_mana_symbol("{W/U}").unwrap(),
                    parse_special_mana_symbol("{2/R}").unwrap(),
                    parse_special_mana_symbol("{U/P}").unwrap(),
                    parse_special_mana_symbol("{W/U/P}").unwrap(),
                    parse_special_mana_symbol("{S}").unwrap(),
                ],
                x_count: 1,
            }),
            ..CostSpec::default()
        };
        assert!(spec.validate().is_ok());
        assert!(spec.validate_for_activation().is_err());
        assert!(spec.requires_v6());
        assert_eq!(spec.checked_life_payment_total().unwrap(), 2);

        let encoded = serde_json::to_string(&spec).expect("serialize CostSpec");
        let decoded: CostSpec = serde_json::from_str(&encoded).expect("deserialize CostSpec");
        assert_eq!(decoded, spec);

        // Legacy JSON missing new defaulted fields deserializes seamlessly.
        let legacy: CostSpec = serde_json::from_str(r#"{"objects":[{"kind":"discard"}]}"#)
            .expect("legacy CostSpec deserialize");
        assert!(legacy.payment_modifiers.is_empty());
        assert!(legacy.extended_mana.is_none());
        assert!(legacy.validate().is_ok());

        // Reject invalid counts and life payments.
        assert!(
            ObjectCost::TapMultiple {
                count: 1,
                source_relation: SourceRelation::Eligible,
                predicate: None,
            }
            .validate(false)
            .is_err()
        );
        assert!(
            ObjectCost::DiscardMultiple {
                count: 1,
                source_relation: SourceRelation::Eligible,
                predicate: None,
            }
            .validate(false)
            .is_err()
        );
        assert!(
            ObjectCost::LifePayment { amount: 0 }
                .validate(false)
                .is_err()
        );
        assert!(
            CostPaymentModifier::Affinity {
                quality: "Artifacts".into(),
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: ControllerRelation::ContextController,
                    ..ObjectPredicate::default()
                },
            }
            .validate()
            .is_err()
        );
        let dup_mod = CostSpec {
            payment_modifiers: vec![CostPaymentModifier::Convoke, CostPaymentModifier::Convoke],
            ..CostSpec::default()
        };
        assert!(dup_mod.validate().is_err());
        assert!(spec.has_life_payment());
        assert!(spec.has_convoke());
        assert!(spec.has_delve());
        assert!(spec.has_improvise());
        assert!(spec.has_extended_mana());
        assert_eq!(spec.total_object_count().unwrap(), 8);
        assert!(CostPaymentModifier::Convoke.can_pay_color(ManaColor::Green));
        assert!(!CostPaymentModifier::Convoke.can_pay_color(ManaColor::Colorless));
        assert!(!CostPaymentModifier::Delve.can_pay_color(ManaColor::Black));
        assert!(
            parse_special_mana_symbol("{W/U}")
                .unwrap()
                .can_satisfy_mana(ManaColor::Blue, false)
        );
        assert!(
            !parse_special_mana_symbol("{W/U}")
                .unwrap()
                .can_satisfy_mana(ManaColor::Red, false)
        );
        assert!(
            parse_special_mana_symbol("{U/P}")
                .unwrap()
                .can_satisfy_with_life(2)
        );
        assert!(
            !parse_special_mana_symbol("{U/P}")
                .unwrap()
                .can_satisfy_with_life(1)
        );
        assert_eq!(
            parse_special_mana_symbol("{2/R}")
                .unwrap()
                .twobrid_generic_alternative(),
            Some(2)
        );
        assert!(
            parse_special_mana_symbol("{S}")
                .unwrap()
                .requires_snow_source()
        );
        assert!(
            parse_special_mana_symbol("{S}")
                .unwrap()
                .can_satisfy_mana(ManaColor::Colorless, true)
        );
        assert!(
            !parse_special_mana_symbol("{S}")
                .unwrap()
                .can_satisfy_mana(ManaColor::Colorless, false)
        );
    }

    #[test]
    fn special_mana_symbols_and_checked_arithmetic_prevent_overflow() {
        let ext = ExtendedManaCost {
            symbols: vec![
                parse_special_mana_symbol("{C/G}").unwrap(),
                parse_special_mana_symbol("{2/B}").unwrap(),
                parse_special_mana_symbol("{G/P}").unwrap(),
                parse_special_mana_symbol("{B/R/P}").unwrap(),
                parse_special_mana_symbol("{S}").unwrap(),
            ],
            x_count: 0,
        };
        assert!(ext.validate().is_ok());
        assert!(ext.has_hybrid());
        assert!(ext.has_twobrid());
        assert!(ext.has_phyrexian());
        assert!(ext.has_snow());
        assert_eq!(ext.checked_mana_value().unwrap(), 6);
        assert_eq!(ext.checked_snow_total().unwrap(), 1);
        assert_eq!(ext.checked_max_phyrexian_life().unwrap(), 4);

        assert!(parse_special_mana_symbol("{W/W}").is_err());
        assert!(parse_special_mana_symbol("{2/C}").is_err());
        assert!(parse_special_mana_symbol("{C/P}").is_err());
        assert!(parse_special_mana_symbol("{W/U").is_err());
        assert!(parse_special_mana_symbol("").is_err());

        let base = ManaCost {
            generic: 2,
            colored: [1, 0, 0, 0, 1, 0],
        };
        let extra = ManaCost {
            generic: 1,
            colored: [0, 1, 0, 0, 0, 0],
        };
        let sum = checked_mana_cost_add(base, extra).unwrap();
        assert_eq!(
            sum,
            ManaCost {
                generic: 3,
                colored: [1, 1, 0, 0, 1, 0],
            }
        );
        assert_eq!(
            saturating_mana_cost_sub_generic(sum, 5),
            ManaCost {
                generic: 0,
                colored: [1, 1, 0, 0, 1, 0],
            }
        );
        assert_eq!(checked_mana_cost_total_value(base, Some(&ext)).unwrap(), 10);
        assert!(
            checked_mana_cost_add(
                ManaCost {
                    generic: u16::MAX,
                    colored: [0; 6],
                },
                ManaCost {
                    generic: 1,
                    colored: [0; 6],
                },
            )
            .is_err()
        );
        assert!(
            checked_mana_cost_mul(
                ManaCost {
                    generic: 1000,
                    colored: [0; 6],
                },
                100,
            )
            .is_err()
        );
    }

    #[test]
    fn validate_priced_mana_input_accepts_one_from_and_nonempty_fixed_bundle() {
        let base_cost = ActivationCost {
            mana: ManaCost {
                generic: 1,
                colored: [0; 6],
            },
            tap_source: true,
            untap_source: false,
            sacrifice_source: false,
            exile_source: false,
            discard_source: false,
            life_payment: 0,
            loyalty_delta: None,
            crew_power: None,
            energy_payment: 0,
            selected_cost: None,
            station: None,
        };
        let colored_cost = ActivationCost {
            mana: ManaCost {
                generic: 0,
                colored: [1, 0, 0, 0, 0, 0],
            },
            tap_source: true,
            untap_source: false,
            sacrifice_source: false,
            exile_source: false,
            discard_source: false,
            life_payment: 0,
            loyalty_delta: None,
            crew_power: None,
            energy_payment: 0,
            selected_cost: None,
            station: None,
        };
        let bundle_two = ManaOutput::FixedBundle([0, 0, 0, 0, 2, 0]);
        let bundle_one = ManaOutput::FixedBundle([1, 0, 0, 0, 0, 0]);
        let one_from = ManaOutput::OneFrom(ManaColorDomain::FixedColors(vec![
            ManaColor::White,
            ManaColor::Blue,
        ]));

        assert!(validate_priced_mana_input(base_cost.clone(), &bundle_two).is_ok());
        assert!(validate_priced_mana_input(base_cost.clone(), &bundle_one).is_ok());
        assert!(validate_priced_mana_input(base_cost.clone(), &one_from).is_ok());
        assert!(validate_priced_mana_input(colored_cost, &one_from).is_ok());

        // Accept bounded life payment (Standing Stones shape) and require v6 gating
        let life_cost = ActivationCost {
            life_payment: 1,
            ..base_cost.clone()
        };
        assert!(!base_cost.requires_v6());
        assert!(life_cost.requires_v6());
        assert!(validate_priced_mana_input(life_cost.clone(), &bundle_two).is_ok());
        assert!(validate_priced_mana_input(life_cost, &one_from).is_ok());

        // Reject out-of-range life payment, sacrifice, exile, loyalty, and crew payments
        let huge_life = ActivationCost {
            life_payment: u32::MAX,
            ..base_cost.clone()
        };
        assert!(validate_priced_mana_input(huge_life, &one_from).is_err());
        let sac_cost = ActivationCost {
            sacrifice_source: true,
            ..base_cost.clone()
        };
        assert!(validate_priced_mana_input(sac_cost, &one_from).is_err());
        let exile_cost = ActivationCost {
            exile_source: true,
            ..base_cost.clone()
        };
        assert!(validate_priced_mana_input(exile_cost, &one_from).is_err());
        let loyalty_cost = ActivationCost {
            loyalty_delta: Some(-1),
            ..base_cost.clone()
        };
        assert!(validate_priced_mana_input(loyalty_cost, &one_from).is_err());
        let crew_cost = ActivationCost {
            crew_power: Some(2),
            ..base_cost.clone()
        };
        assert!(validate_priced_mana_input(crew_cost, &one_from).is_err());

        // Tap-free priced mana (e.g. mana filters / life-paid mana) is admitted; zero-cost stays rejected.
        let untap_cost = ActivationCost {
            tap_source: false,
            ..base_cost.clone()
        };
        assert!(validate_priced_mana_input(untap_cost, &bundle_two).is_ok());
        let zero_cost = ActivationCost {
            mana: ManaCost {
                generic: 0,
                colored: [0; 6],
            },
            tap_source: false,
            untap_source: false,
            sacrifice_source: false,
            exile_source: false,
            discard_source: false,
            life_payment: 0,
            loyalty_delta: None,
            crew_power: None,
            energy_payment: 0,
            selected_cost: None,
            station: None,
        };
        assert!(validate_priced_mana_input(zero_cost, &bundle_two).is_err());
        let zero_mana = ActivationCost {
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
            loyalty_delta: None,
            crew_power: None,
            energy_payment: 0,
            selected_cost: None,
            station: None,
        };
        assert!(validate_priced_mana_input(zero_mana, &one_from).is_err());
        assert!(
            validate_priced_mana_input(base_cost.clone(), &ManaOutput::FixedBundle([0; 6]))
                .is_err()
        );
        assert!(validate_priced_mana_input(base_cost, &ManaOutput::ChosenColor).is_err());
    }

    #[test]
    fn validate_priced_mana_input_accepts_valid_dynamic_outputs_and_rejects_invalid() {
        use crate::quantity::{QueryDomain, QueryQuantity, QueryReduction};

        let generic_cost = ActivationCost {
            mana: ManaCost {
                generic: 2,
                colored: [0; 6],
            },
            tap_source: true,
            untap_source: false,
            sacrifice_source: false,
            exile_source: false,
            discard_source: false,
            life_payment: 0,
            loyalty_delta: None,
            crew_power: None,
            energy_payment: 0,
            selected_cost: None,
            station: None,
        };
        let colored_cost = ActivationCost {
            mana: ManaCost {
                generic: 0,
                colored: [0, 0, 1, 0, 0, 0],
            },
            ..generic_cost.clone()
        };
        let battlefield_count = QueryQuantity {
            domain: QueryDomain::Battlefield,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..ObjectPredicate::default()
            },
            reduction: QueryReduction::Count,
        };
        let public_board = ManaOutput::PublicBoard {
            quantity: battlefield_count.clone(),
            color: ManaColor::Black,
            per_unit: 1,
        };
        let quantity = ManaOutput::Quantity {
            quantity: battlefield_count.clone(),
        };
        let pair = ManaOutput::ControlledLandSubtypePair {
            subtypes: ["forest".into(), "mountain".into()],
            output: [0, 0, 0, 1, 1, 0],
        };
        let threshold = ManaOutput::ControlledCreatureThreshold {
            minimum_count: 3,
            output: [0, 0, 0, 0, 2, 0],
            predicate: None,
        };
        let attacked = ManaOutput::OpponentsAttackedThisTurn {
            color: ManaColor::Red,
            per_opponent: 1,
        };

        assert!(validate_priced_mana_input(generic_cost.clone(), &public_board).is_ok());
        assert!(validate_priced_mana_input(colored_cost, &public_board).is_ok());
        assert!(validate_priced_mana_input(generic_cost.clone(), &quantity).is_ok());
        assert!(validate_priced_mana_input(generic_cost.clone(), &pair).is_ok());
        assert!(validate_priced_mana_input(generic_cost.clone(), &threshold).is_ok());
        assert!(validate_priced_mana_input(generic_cost.clone(), &attacked).is_ok());

        // Accept tap-free paid mana; reject zero mana and unsupported dynamic sacrifice
        assert!(
            validate_priced_mana_input(
                ActivationCost {
                    tap_source: false,
                    ..generic_cost.clone()
                },
                &public_board,
            )
            .is_ok()
        );
        assert!(
            validate_priced_mana_input(
                ActivationCost {
                    mana: ManaCost {
                        generic: 0,
                        colored: [0; 6],
                    },
                    ..generic_cost.clone()
                },
                &public_board,
            )
            .is_err()
        );
        assert!(
            validate_priced_mana_input(
                ActivationCost {
                    sacrifice_source: true,
                    ..generic_cost.clone()
                },
                &quantity,
            )
            .is_err()
        );
        // Accept bounded life payment on valid dynamic outputs; keep v6 requirement
        let life_cost = ActivationCost {
            life_payment: 1,
            ..generic_cost.clone()
        };
        assert!(life_cost.requires_v6());
        assert!(validate_priced_mana_input(life_cost.clone(), &threshold).is_ok());
        // Accept tap-free life payment on valid dynamic outputs
        assert!(
            validate_priced_mana_input(
                ActivationCost {
                    tap_source: false,
                    ..life_cost
                },
                &threshold,
            )
            .is_ok()
        );

        // Reject malformed dynamic outputs
        assert!(
            validate_priced_mana_input(
                generic_cost.clone(),
                &ManaOutput::PublicBoard {
                    quantity: battlefield_count,
                    color: ManaColor::Black,
                    per_unit: 0,
                },
            )
            .is_err()
        );
        assert!(
            validate_priced_mana_input(
                generic_cost.clone(),
                &ManaOutput::ControlledLandSubtypePair {
                    subtypes: ["forest".into(), "forest".into()],
                    output: [0, 0, 0, 0, 1, 0],
                },
            )
            .is_err()
        );
        assert!(
            validate_priced_mana_input(
                generic_cost.clone(),
                &ManaOutput::ControlledCreatureThreshold {
                    minimum_count: 0,
                    output: [0, 0, 0, 0, 1, 0],
                    predicate: None,
                },
            )
            .is_err()
        );
        assert!(
            validate_priced_mana_input(
                generic_cost,
                &ManaOutput::OpponentsAttackedThisTurn {
                    color: ManaColor::Red,
                    per_opponent: 0,
                },
            )
            .is_err()
        );
    }

    #[test]
    fn validate_priced_mana_input_admits_v6_sacrifice_shapes_and_rejects_extra_costs() {
        let generic = |n: u16| ManaCost {
            generic: n,
            colored: [0; 6],
        };
        let sac_cost = |mana: ManaCost, tap_source: bool| ActivationCost {
            mana,
            tap_source,
            untap_source: false,
            sacrifice_source: true,
            exile_source: false,
            discard_source: false,
            life_payment: 0,
            loyalty_delta: None,
            crew_power: None,
            energy_payment: 0,
            selected_cost: None,
            station: None,
        };
        let five_color =
            ManaOutput::OneFrom(ManaColorDomain::FixedColors(ManaColor::ALL[..5].to_vec()));

        // Priced tap+sacrifice mana rocks (Golden Egg, Omni-Cheese Pizza, Chromatic Star, Kaleidostone)
        assert!(validate_priced_mana_input(sac_cost(generic(1), true), &five_color).is_ok());
        assert!(
            validate_priced_mana_input(
                sac_cost(generic(5), true),
                &ManaOutput::FixedBundle([1, 1, 1, 1, 1, 0]),
            )
            .is_ok()
        );

        // Non-token tap-free sacrifice mana (Incubator Drone, Wild Cantor, Crosis's Attendant)
        assert!(
            validate_priced_mana_input(
                sac_cost(generic(0), false),
                &ManaOutput::FixedBundle([0, 0, 0, 0, 0, 1]),
            )
            .is_ok()
        );
        assert!(validate_priced_mana_input(sac_cost(generic(0), false), &five_color).is_ok());
        assert!(
            validate_priced_mana_input(
                sac_cost(generic(1), false),
                &ManaOutput::FixedBundle([0, 1, 1, 1, 0, 0]),
            )
            .is_ok()
        );

        // Colored priced sacrifice input
        let colored_sac = sac_cost(
            ManaCost {
                generic: 0,
                colored: [0, 0, 0, 1, 0, 0],
            },
            false,
        );
        assert!(
            validate_priced_mana_input(colored_sac, &ManaOutput::FixedBundle([0, 0, 0, 0, 1, 0]))
                .is_ok()
        );

        // Reject exile, life payment, loyalty, and crew payments on sacrifice mana
        let base_sac = sac_cost(generic(1), true);
        assert!(
            validate_priced_mana_input(
                ActivationCost {
                    exile_source: true,
                    ..base_sac.clone()
                },
                &five_color,
            )
            .is_err()
        );
        assert!(
            validate_priced_mana_input(
                ActivationCost {
                    life_payment: 1,
                    ..base_sac.clone()
                },
                &five_color,
            )
            .is_err()
        );
        assert!(
            validate_priced_mana_input(
                ActivationCost {
                    loyalty_delta: Some(-1),
                    ..base_sac.clone()
                },
                &five_color,
            )
            .is_err()
        );
        assert!(
            validate_priced_mana_input(
                ActivationCost {
                    crew_power: Some(2),
                    ..base_sac.clone()
                },
                &five_color,
            )
            .is_err()
        );

        // Reject non-five-color OneFrom, empty bundle, ChosenColor, and CommanderIdentity
        for bad_output in [
            ManaOutput::OneFrom(ManaColorDomain::FixedColors(vec![
                ManaColor::White,
                ManaColor::Blue,
            ])),
            ManaOutput::OneFrom(ManaColorDomain::CommanderIdentity),
            ManaOutput::OneFrom(ManaColorDomain::FixedColors(vec![
                ManaColor::White,
                ManaColor::Blue,
                ManaColor::Black,
                ManaColor::Red,
                ManaColor::Colorless,
            ])),
            ManaOutput::OneFrom(ManaColorDomain::FixedColors(ManaColor::ALL.to_vec())),
            ManaOutput::OneFrom(ManaColorDomain::FixedColors(vec![
                ManaColor::White,
                ManaColor::White,
                ManaColor::Blue,
                ManaColor::Black,
                ManaColor::Red,
            ])),
            ManaOutput::FixedBundle([0; 6]),
            ManaOutput::ChosenColor,
        ] {
            assert!(validate_priced_mana_input(base_sac.clone(), &bad_output).is_err());
        }

        // Non-sacrifice tap-free mana: zero mana remains rejected; paid mana is admitted
        assert!(
            validate_priced_mana_input(
                ActivationCost {
                    mana: generic(0),
                    tap_source: false,
                    untap_source: false,
                    sacrifice_source: false,
                    exile_source: false,
                    discard_source: false,
                    life_payment: 0,
                    loyalty_delta: None,
                    crew_power: None,
                    energy_payment: 0,
                    selected_cost: None,
                    station: None,
                },
                &five_color,
            )
            .is_err()
        );
        assert!(
            validate_priced_mana_input(
                ActivationCost {
                    mana: generic(1),
                    tap_source: false,
                    untap_source: false,
                    sacrifice_source: false,
                    exile_source: false,
                    discard_source: false,
                    life_payment: 0,
                    loyalty_delta: None,
                    crew_power: None,
                    energy_payment: 0,
                    selected_cost: None,
                    station: None,
                },
                &five_color,
            )
            .is_ok()
        );
    }

    #[test]
    fn splice_cost_spec_validates_roundtrip_and_host_quality() {
        let arcane_mana = SpliceCostSpec {
            quality: SpliceQuality::Arcane,
            mana: Some(ManaCost {
                generic: 1,
                colored: [0, 0, 0, 1, 0, 0],
            }),
            zone_change: None,
            tap: None,
        };
        assert!(arcane_mana.requires_v6());
        assert!(arcane_mana.validate().is_ok());
        let rt: SpliceCostSpec =
            serde_json::from_str(&serde_json::to_string(&arcane_mana).unwrap()).unwrap();
        assert_eq!(rt, arcane_mana);

        assert!(SpliceQuality::Arcane.matches_host_spell(&[CardType::Instant], &["Arcane".into()]));
        assert!(!SpliceQuality::Arcane.matches_host_spell(&[CardType::Instant], &[]));
        assert!(SpliceQuality::InstantOrSorcery.matches_host_spell(&[CardType::Sorcery], &[]));
        assert!(!SpliceQuality::InstantOrSorcery.matches_host_spell(&[CardType::Creature], &[]));

        let empty = SpliceCostSpec {
            quality: SpliceQuality::Arcane,
            mana: None,
            zone_change: None,
            tap: None,
        };
        assert!(empty.validate().is_err());
    }

    #[test]
    fn replicate_cost_spec_validates_roundtrip_and_requires_addon_slot() {
        let valid = CostSpec {
            addons: vec![RepeatableAddon {
                slot: CostSlotId(0),
                mana: ManaCost {
                    generic: 0,
                    colored: [0, 1, 0, 0, 0, 0],
                },
            }],
            replicate: Some(ReplicateCostSpec {
                instance_id: "front:replicate:line:1".into(),
                slot: CostSlotId(0),
            }),
            ..CostSpec::default()
        };
        assert!(valid.has_replicate());
        assert!(valid.requires_v6());
        assert!(valid.validate().is_ok());
        assert!(valid.validate_for_activation().is_err());

        let rt: CostSpec = serde_json::from_str(&serde_json::to_string(&valid).unwrap()).unwrap();
        assert_eq!(rt, valid);

        // Missing matching RepeatableAddon slot fails closed.
        let orphan = CostSpec {
            replicate: Some(ReplicateCostSpec {
                instance_id: "front:replicate:line:1".into(),
                slot: CostSlotId(0),
            }),
            ..CostSpec::default()
        };
        assert!(orphan.validate().is_err());

        // Blank instance_id fails closed.
        let blank_id = CostSpec {
            addons: vec![RepeatableAddon {
                slot: CostSlotId(0),
                mana: ManaCost {
                    generic: 0,
                    colored: [0, 1, 0, 0, 0, 0],
                },
            }],
            replicate: Some(ReplicateCostSpec {
                instance_id: "   ".into(),
                slot: CostSlotId(0),
            }),
            ..CostSpec::default()
        };
        assert!(blank_id.validate().is_err());

        // Backwards compatibility: JSON without `replicate` deserializes to `None`.
        let legacy: CostSpec = serde_json::from_str(r#"{"x_units":1}"#).unwrap();
        assert!(legacy.replicate.is_none());
    }

    #[test]
    fn random_discard_cost_spec_validates_for_activation_and_roundtrips() {
        let spec = CostSpec {
            random_discard: 2,
            ..CostSpec::default()
        };
        assert!(spec.requires_v6());
        assert!(spec.validate_for_activation().is_ok());
        assert!(spec.validate().is_err());
        assert!(
            CostSpec {
                random_discard: 1,
                ..Default::default()
            }
            .validate()
            .is_ok()
        );

        let encoded = serde_json::to_string(&spec).unwrap();
        assert!(encoded.contains("\"random_discard\":2"));
        let decoded: CostSpec = serde_json::from_str(&encoded).unwrap();
        assert_eq!(decoded, spec);

        let legacy: CostSpec = serde_json::from_str(r#"{"x_units":1}"#).unwrap();
        assert_eq!(legacy.random_discard, 0);

        let with_x = CostSpec {
            x_units: 1,
            random_discard: 1,
            ..CostSpec::default()
        };
        assert!(with_x.validate_for_activation().is_err());

        let with_object = CostSpec {
            objects: vec![ObjectCost::Discard],
            random_discard: 1,
            ..CostSpec::default()
        };
        assert!(with_object.validate_for_activation().is_err());
    }

    #[test]
    fn blight_object_cost_validates_activation_only_and_roundtrips() {
        let creature_pred = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::Any,
            types_any: vec![CardType::Creature],
            ..ObjectPredicate::default()
        };
        let blight = ObjectCost::Blight {
            amount: 2,
            predicate: creature_pred.clone(),
        };
        assert_eq!(blight.count(), 1);
        assert!(blight.requires_v6());
        assert!(!blight.requires_object_departure());
        assert!(!blight.is_tap_payment());
        assert!(blight.to_selected_cost().is_none());
        for types_any in [
            vec![],
            vec![CardType::Land],
            vec![CardType::Creature, CardType::Land],
        ] {
            let invalid = ObjectCost::Blight {
                amount: 2,
                predicate: ObjectPredicate {
                    types_any,
                    ..creature_pred.clone()
                },
            };
            assert!(invalid.validate(true).is_err());
        }
        let spec = CostSpec {
            objects: vec![blight.clone()],
            ..CostSpec::default()
        };
        assert!(spec.validate_for_activation().is_ok());
        assert!(spec.validate().is_err());

        let encoded = serde_json::to_string(&spec).unwrap();
        let decoded: CostSpec = serde_json::from_str(&encoded).unwrap();
        assert_eq!(decoded, spec);

        assert!(
            ObjectCost::Blight {
                amount: 0,
                predicate: creature_pred.clone(),
            }
            .validate(true)
            .is_err()
        );
        assert!(
            ObjectCost::Blight {
                amount: 1,
                predicate: ObjectPredicate {
                    exclude_source: true,
                    ..creature_pred.clone()
                },
            }
            .validate(true)
            .is_err()
        );
        assert!(
            ObjectCost::Blight {
                amount: 1,
                predicate: ObjectPredicate {
                    controller: ControllerRelation::ContextController,
                    ..creature_pred
                },
            }
            .validate(true)
            .is_err()
        );
    }
}
