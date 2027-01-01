//! Closed additional object prices and their authoritative payment linkage.

use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;

use super::action_targets::{DamageShare, DeclaredTargetGroup};
use super::activation_requirements::{PaidActivationPrice, PaidCounterCost};
use super::cast_permissions::CastMethod;
use super::selected_cost::{PayerAccess, SelectedCost, SelectedOperation, SourceRelation};
use super::{
    AbilityId, ActivationCost, CardType, ControllerRelation, CounterKind, ManaBundle, ManaColor,
    ManaColorDomain, ManaCost, ManaOutput, ObjectPredicate,
};
use crate::game::events::{DamageSource, EventId};
use crate::game::state::{
    ConsumedPlayPermission, ObjectRef, PlayPermissionId, SeatId, SpentManaPortion, Zone,
};
use crate::game::wire::{Error, ErrorCode};

/// Stable zero-based position in the normalized price, independent of targets.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Hash, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(transparent)]
pub struct CostSlotId(pub u16);

/// Stable normalized mode ordinal, never inferred from a selected target or price.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Hash, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(transparent)]
pub struct ModeId(pub u16);

impl CostSlotId {
    /// Reserved for a printed cost paid with the ability's own source.
    pub const SOURCE: Self = Self(u16::MAX);
    /// Reserved for CR 702.78 Conspire tap payments (distinct from `SOURCE`).
    pub const CONSPIRE_TAP: Self = Self(u16::MAX - 1);
    /// Reserved for CR 702.166 Bargain optional sacrifice payments.
    pub const BARGAIN_SACRIFICE: Self = Self(u16::MAX - 2);
    /// Reserved for CR 702.49 Ninjutsu unblocked-attacker return payments.
    pub const NINJUTSU_RETURN: Self = Self(u16::MAX - 3);
    /// Reserved for CR 702.153 Casualty optional creature sacrifice payments.
    pub const CASUALTY_SACRIFICE: Self = Self(u16::MAX - 4);
    /// Reserved for CR 602.2b / 701.9c random-discard activation cost payments.
    pub const RANDOM_DISCARD: Self = Self(u16::MAX - 5);
    /// Reserved for CR 702.47 Splice nonmana cost payments (tap / zone-change).
    pub const SPLICE_COST: Self = Self(u16::MAX - 6);
    /// Distinct from the source tap and all selected spell prices.
    pub const WATERBEND: Self = Self(u16::MAX - 7);
    pub const DISCARD_HAND: Self = Self(u16::MAX - 8);
}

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
            Error::new(ErrorCode::InvalidSelection, "Per-target payment count overflows")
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

/// Declared Conspire payment binding one `instance_id` to two tapped creatures (CR 702.78).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ConspirePayment {
    pub instance_id: String,
    pub creatures: [ObjectRef; 2],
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

/// Declared Casualty payment binding one `instance_id` to a sacrificed creature (CR 702.153).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CasualtyPayment {
    pub instance_id: String,
    pub creature: ObjectRef,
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

/// One revealed CR 702.47 Splice card payment committed onto a host spell.
///
/// `source` is the exact hand-card incarnation (which remains in its owner's
/// hand per CR 702.47d), `card` is its definition id for resolution lookup, and
/// `cost_objects` records any distinct objects tapped or moved to pay a
/// nonmana splice cost.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SplicePayment {
    pub source: ObjectRef,
    pub card: super::CardId,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub cost_objects: Vec<ObjectRef>,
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
            Self::Phyrexian { color, life_cost } => {
                color != ManaColor::Colorless && life_cost == 2
            }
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
    pub(crate) fn colors_within_identity(&self, identity: &[ManaColor]) -> bool {
        let contains = |color| color == ManaColor::Colorless || identity.contains(&color);
        self.symbols.iter().copied().all(|symbol| match symbol {
            SpecialManaSymbol::Hybrid { left, right }
            | SpecialManaSymbol::HybridPhyrexian { left, right, .. } => contains(left) && contains(right),
            SpecialManaSymbol::Twobrid { color, .. } | SpecialManaSymbol::Phyrexian { color, .. } => contains(color),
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
    let invalid = || Error::new(ErrorCode::InvalidArtifact, "Invalid special mana symbol token");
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

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DeclaredAddon {
    pub slot: CostSlotId,
    pub repetitions: u32,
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
    RevealCreature { colorless: bool },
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
                ErrorCode::InvalidArtifact, "creature reveal must be an additional spell cost",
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
            Self::TapOther { predicate } => {
                SelectedCost::tap_other(predicate.clone()).validate()
            }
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
                if activation || *amount != 1 || predicate != &(ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_any: vec![CardType::Creature],
                    ..Default::default()
                }) {
                    return Err(Error::new(ErrorCode::InvalidArtifact,
                        "spell counter placement requires one payer-controlled creature"));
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

fn add_colored_requirement(
    required: &mut [u32; 6],
    unit: [u16; 6],
    multiplier: u32,
    overflow_detail: &'static str,
) -> Result<(), Error> {
    for (total, added) in required.iter_mut().zip(unit) {
        let term = u32::from(added)
            .checked_mul(multiplier)
            .ok_or_else(|| Error::new(ErrorCode::InvalidState, overflow_detail))?;
        *total = total
            .checked_add(term)
            .ok_or_else(|| Error::new(ErrorCode::InvalidState, overflow_detail))?;
    }
    Ok(())
}

fn validate_spent_sources(
    mana_spent: ManaBundle,
    spent_sources: &[SpentManaPortion],
) -> Result<(), Error> {
    let mut unattributed = mana_spent;
    for payment in spent_sources {
        if payment.amounts == [0; 6] || payment.production_event.is_some_and(|id| id.0 == 0) {
            return Err(Error::new(
                ErrorCode::InvalidState,
                "Paid mana provenance contains an empty or invalid lot",
            ));
        }
        for (remaining, taken) in unattributed.iter_mut().zip(payment.amounts) {
            *remaining = remaining.checked_sub(taken).ok_or_else(|| {
                Error::new(
                    ErrorCode::InvalidState,
                    "Attributed mana exceeds the actual final debit",
                )
            })?;
        }
    }
    Ok(())
}

pub(crate) fn validate_required_colored_mana(
    mana_spent: ManaBundle,
    declaration: &CostDeclaration,
    cost: Option<&CostSpec>,
) -> Result<(), Error> {
    let mut required_colored = [0u32; 6];
    if declaration.kicker_paid && !cost.is_some_and(|spec| spec.kicker_life.is_some()) {
        let Some(kicker) = cost.and_then(|spec| spec.kicker.as_ref()) else {
            return Err(Error::new(
                ErrorCode::InvalidState,
                "Kicker payment receipt lacks its authored kicker price",
            ));
        };
        add_colored_requirement(
            &mut required_colored,
            kicker.colored,
            1,
            "Kicker colored mana requirement overflowed",
        )?;
    }
    for declared in &declaration.addons {
        let Some(approved) = cost.and_then(|spec| {
            spec.addons
                .iter()
                .find(|addon| addon.slot == declared.slot)
        }) else {
            return Err(Error::new(
                ErrorCode::InvalidState,
                "Repeatable addon receipt lacks its authored price slot",
            ));
        };
        add_colored_requirement(
            &mut required_colored,
            approved.mana.colored,
            declared.repetitions,
            "Repeatable addon colored mana requirement overflowed",
        )?;
    }
    if mana_spent
        .iter()
        .zip(required_colored)
        .any(|(&spent, required)| spent < required)
    {
        return Err(Error::new(
            ErrorCode::InvalidState,
            "Paid mana is insufficient for the declared kicker or repeatable addon count",
        ));
    }
    Ok(())
}

fn selected_kicker_object_is_supported(term: &SelectedCost) -> bool {
    use crate::game::artifacts::CardType::{Artifact, Creature, Land};
    if term.access != PayerAccess::ControlledBattlefield || term.source_relation != SourceRelation::Eligible {
        return false;
    }
    let Some(predicate) = &term.predicate else { return false };
    let simple = |types_all, types_any| ObjectPredicate { zones: vec![Zone::Battlefield],
        types_all, types_any, ..ObjectPredicate::default() };
    match (term.operation, term.count) {
        (SelectedOperation::Sacrifice | SelectedOperation::ReturnToOwnerHand, 1)
            if predicate == &simple(vec![Creature], vec![]) => true,
        (SelectedOperation::Sacrifice, 1) if predicate == &simple(vec![], vec![Artifact, Creature]) => true,
        (SelectedOperation::Sacrifice, 1 | 2) => predicate == &simple(vec![Land], vec![]),
        _ => false,
    }
}

impl CostSpec {
    pub fn has_kicker(&self) -> bool {
        self.kicker.is_some() || self.kicker_life.is_some()
    }

    pub fn kicked_life_amount(&self, paid: bool) -> u32 {
        if paid { self.kicker_life.unwrap_or(0) } else { 0 }
    }

    pub fn validate_per_target_price(&self) -> Result<(), Error> {
        let Some(price) = &self.per_target_mana else { return Ok(()) };
        if !mana_cost_is_nonzero(price.mana)
            || self != &(Self { per_target_mana: Some(price.clone()), ..Default::default() })
        {
            return Err(Error::new(ErrorCode::InvalidArtifact, "Per-target mana requires a positive standalone fixed price"));
        }
        Ok(())
    }

    /// A single unfiltered, explicitly selected discard from the payer's hand.
    pub fn is_single_hand_discard(&self) -> bool {
        let [ObjectCost::Selected { term }] = self.objects.as_slice() else { return false; };
        term.is_discard()
            && term.count == 1
            && term.source_relation == SourceRelation::Eligible
            && term.predicate.as_ref() == Some(&ObjectPredicate {
                zones: vec![Zone::Hand],
                ..ObjectPredicate::default()
            })
            && self == &Self { objects: self.objects.clone(), ..Self::default() }
    }

    pub fn validate(&self) -> Result<(), Error> {
        self.validate_per_target_price()?;
        if let Some(amount) = self.kicker_life
            && (amount == 0 || amount > i32::MAX as u32
                || self != &(Self { kicker_life: Some(amount), ..Default::default() }))
        {
            return Err(Error::new(ErrorCode::InvalidArtifact, "Life kicker requires one positive standalone payment"));
        }
        if let Some(object) = &self.kicker_object {
            let closed = matches!(object.as_ref(), ObjectCost::Selected { term }
                if selected_kicker_object_is_supported(term));
            if !closed || self.kicker.is_none() || self != &(Self {
                kicker: self.kicker, kicker_object: Some(object.clone()), ..Default::default()
            }) {
                return Err(Error::new(ErrorCode::InvalidArtifact, "Selected kicker requires one standalone object price"));
            }
            object.validate(false)?;
        }
        self.validate_shape(false)
    }

    pub fn validate_for_activation(&self) -> Result<(), Error> {
        if self.kicker_life.is_some() || self.kicker_object.is_some() {
            return Err(Error::new(ErrorCode::InvalidArtifact, "Nonmana kicker cannot price an activation"));
        }
        if self.per_target_mana.is_some() {
            return Err(Error::new(ErrorCode::InvalidArtifact, "Per-target spell price cannot price an activation"));
        }
        self.validate_shape(true)
    }

    pub fn checked_life_payment_total(&self) -> Result<u32, Error> {
        self.objects.iter().try_fold(0u32, |acc, term| match term {
            ObjectCost::LifePayment { amount } => acc.checked_add(*amount).ok_or_else(|| {
                Error::new(ErrorCode::InvalidArtifact, "Cost life payment total overflow")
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
            zones: vec![crate::game::state::Zone::Battlefield],
            controller: super::object_predicate::ControllerRelation::ContextController,
            types_any: vec![super::CardType::Creature],
            ..Default::default()
        };
        *self == Self { objects: vec![ObjectCost::Sacrifice { predicate }], ..Default::default() }
    }

    pub fn has_announced_x_discard(&self) -> bool {
        self.announced_x_objects && self.x_units <= 1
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
        self.paid_entry_copy.as_ref()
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
        self.objects
            .iter()
            .enumerate()
            .filter_map(|(index, term)| u16::try_from(index).ok().map(|slot| (CostSlotId(slot), term)))
    }

    pub fn life_payment_slots(&self) -> impl Iterator<Item = (CostSlotId, u32)> + '_ {
        self.object_slots()
            .filter_map(|(slot, term)| term.life_payment_amount().map(|amount| (slot, amount)))
    }

    fn validate_shape(&self, activation: bool) -> Result<(), Error> {
        if self.loyalty_x {
            if activation && self == &(Self { loyalty_x: true, ..Self::default() }) {
                return Ok(());
            }
            return Err(Error::new(ErrorCode::InvalidArtifact, "loyalty X must be a standalone activation cost"));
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
                _ => return Err(Error::new(ErrorCode::InvalidArtifact,
                    "announced object cost requires one selected unit")),
            };
            let creature = ObjectPredicate {
                zones: vec![unit.access.zone()],
                types_all: vec![CardType::Creature],
                ..Default::default()
            };
            let legal = match (unit.operation, unit.access, unit.source_relation) {
                (SelectedOperation::Exile, PayerAccess::OwnGraveyard, SourceRelation::Another) =>
                    unit.predicate.as_ref().is_none_or(|p| p == &creature),
                (SelectedOperation::Sacrifice, PayerAccess::ControlledBattlefield, SourceRelation::Eligible) =>
                    unit.predicate.as_ref() == Some(&creature),
                (SelectedOperation::Discard, PayerAccess::OwnHand, SourceRelation::Another) =>
                    match unit.predicate.as_ref() {
                        None => self.x_units == 0,
                        Some(predicate) => predicate == &creature || predicate == &ObjectPredicate {
                            zones: vec![Zone::Hand], types_all: vec![CardType::Land], ..Default::default()
                        },
                    },
                _ => false,
            };
            if !legal || activation || self.x_units > 1 || self.kicker.is_some()
                || self.x_limit.is_some() || !self.addons.is_empty() || self.random_discard != 0
                || has_extended_mana || has_spell_only_modal_or_gift || !self.payment_modifiers.is_empty()
            {
                return Err(Error::new(ErrorCode::InvalidArtifact, "unsupported announced object price"));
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
        let counter_price_with_plain_hybrid = !activation && self.extended_mana.as_ref().is_some_and(
            |mana| mana.x_count == 0 && matches!(mana.symbols.as_slice(),
                [SpecialManaSymbol::Hybrid { left, right }]
                    if *left != ManaColor::Colorless && *right != ManaColor::Colorless),
        );
        if self.objects.iter().any(|term| matches!(term, ObjectCost::CounterPlacement { .. }))
            && (self.objects.len() != 1 || self.x_units != 0 || self.kicker.is_some()
                || !self.addons.is_empty() || !self.payment_modifiers.is_empty()
                || has_spell_only_modal_or_gift || (has_extended_mana && !counter_price_with_plain_hybrid))
        {
            return Err(Error::new(ErrorCode::UnsupportedCapability,
                "counter placement must be the sole additional payment"));
        }
        if self.objects.iter().any(|cost| matches!(cost, ObjectCost::RevealCreature { .. }))
            && (activation || self.objects.len() != 1 || self.x_units != 0 || self.has_kicker()
                || self.announced_x_objects || !self.addons.is_empty() || !self.payment_modifiers.is_empty()
                || has_extended_mana || has_spell_only_modal_or_gift || self.random_discard != 0)
        {
            return Err(Error::new(ErrorCode::InvalidArtifact, "creature reveal requires one ordinary printed spell price"));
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
            || self
                .addons
                .iter()
                .enumerate()
                .any(|(index, addon)| addon.slot.0 as usize != index || !mana_cost_is_nonzero(addon.mana))
            || self.kicker_object.is_none() && self.kicker.is_some_and(|cost| !mana_cost_is_nonzero(cost))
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
                && (!self.objects.is_empty() || self.random_discard != 0 || self.kicker.is_some()
                    || self.x_units != 0 || self.replicate.is_some() || self.gift.is_some()
                    || self.addons.as_slice() != [RepeatableAddon {
                        slot: CostSlotId(0), mana: ManaCost { generic: 1, colored: [0; 6] },
                    }])
            {
                return Err(Error::new(ErrorCode::InvalidArtifact,
                    "discard squad requires one isolated generic mana addon and one discard per payment"));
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
        self.per_target_mana.is_some() || self.kicker_life.is_some() || self.kicker_object.is_some()
            || self.loyalty_x || !self.addons.is_empty()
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

    pub(crate) fn object_with_kicker(&self, slot: CostSlotId, kicked: bool) -> Option<&ObjectCost> {
        self.object(slot).or_else(|| {
            (kicked && usize::from(slot.0) == self.objects.len())
                .then_some(self.kicker_object.as_deref()).flatten()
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
        ManaOutput::FixedBundle(bundle) => {
            bundle.iter().copied().map(u64::from).sum::<u64>() >= 1
        }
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

/// The declared payment branch for the printed special mana symbols.
/// The single-symbol alternatives retain their historical wire.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum PrintedSymbolPayment {
    Mana { color: super::ManaColor },
    Life,
    Aggregate {
        generic: u16,
        colored: [u16; 6],
        snow: u16,
        life: u32,
    },
}

/// Choice data bound by the authoritative action declaration. X and optional
/// price commitments belong on this same declaration when those variants ship.
#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CostDeclaration {
    pub objects: Vec<ObjectCostChoice>,
    #[serde(default, skip_serializing_if = "CastMethod::is_printed")]
    pub cast_method: CastMethod,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub play_permission: Option<PlayPermissionId>,
    /// Resolution-only authority is distinct from a consumed public play grant.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub resolution_parent: Option<crate::game::state::StackId>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub announced_x: Option<u32>,
    /// Only a verified retained record can carry Y. No current spell grants it.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub announced_y: Option<u32>,
    #[serde(default, skip_serializing_if = "is_false")]
    pub kicker_paid: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub entwine_paid: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub mode: Option<ModeId>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub declared_modes: Vec<ModeId>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub addons: Vec<DeclaredAddon>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub target_groups: Vec<DeclaredTargetGroup>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub damage_shares: Vec<DamageShare>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub gift_recipient: Option<SeatId>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub alternative_option: Option<u8>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub conspire_paid: Vec<ConspirePayment>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub bargain_sacrifice: Option<ObjectRef>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub casualty_paid: Vec<CasualtyPayment>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub splice_paid: Vec<SplicePayment>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub waterbend: Option<WaterbendPayment>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub payer_cost: Option<super::activation_requirements::PayerCostReceipt>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub colored_life_sources: Vec<crate::game::actions::colored_life::Authority>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub printed_symbol: Option<PrintedSymbolPayment>,
}

/// Locked before payment, independent of subsequent changes to cost modifiers.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct WaterbendPayment {
    pub adjusted_generic: u16,
    pub taps: Vec<(ObjectRef, EventId)>,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ObjectCostChoice {
    pub slot: CostSlotId,
    #[serde(default, skip_serializing_if = "is_zero")]
    pub occurrence: u16,
    pub object: ObjectRef,
}

impl CostDeclaration {
    /// Check immutable slot shape. Action commitment checks actual legality,
    /// reservation, consent and availability against its staged state.
    pub fn validate_for(&self, cost: Option<&CostSpec>) -> Result<(), Error> {
        let has_alternative = cost.is_some_and(CostSpec::has_alternative);
        if let Some(idx) = self.alternative_option {
            if idx > 1 {
                return Err(Error::new(
                    ErrorCode::InvalidSelection,
                    "alternative_option must be 0 or 1",
                ));
            }
            if !has_alternative {
                return Err(Error::new(
                    ErrorCode::InvalidSelection,
                    "alternative_option requires an authored Alternative cost",
                ));
            }
        } else if has_alternative {
            return Err(Error::new(
                ErrorCode::InvalidSelection,
                "Alternative cost requires alternative_option to be 0 or 1",
            ));
        }
        let x_count = if cost.is_some_and(|spec| spec.announced_x_objects) {
            Some(self.announced_x.and_then(|x| u16::try_from(x).ok()).ok_or_else(|| {
                Error::new(ErrorCode::InvalidSelection, "selected X price needs a bounded announced X")
            })?)
        } else {
            None
        };
        let authored: Vec<(usize, u16)> = cost
            .into_iter()
            .flat_map(|spec| spec.objects.iter().chain(spec.kicker_object.as_deref().filter(|_| self.kicker_paid)))
            .enumerate()
            .flat_map(|(slot, term)| {
                let count = match (term, self.alternative_option) {
                    (ObjectCost::Alternative { options }, Some(idx)) => options
                        .get(usize::from(idx))
                        .map_or(0, AlternativeCostOption::count),
                    _ => x_count.unwrap_or_else(|| term.count()),
                };
                (0..count).map(move |occurrence| (slot, occurrence))
            })
            .collect();
        let addons = cost
            .into_iter()
            .flat_map(|spec| spec.addons.iter())
            .map(|addon| addon.slot);
        let escape_slot = cost.map_or(0, |spec| spec.objects.len());
        let has_remove_counter = cost.is_some_and(|spec| {
            spec.objects
                .iter()
                .any(|term| matches!(term, ObjectCost::RemoveCounter { .. }))
        });
        let objects_match = if let Some(slot) = cost.and_then(CostSpec::squad_discard_slot) {
            authored.is_empty() && self.repetitions(slot).is_some_and(|count|
                usize::try_from(count).ok() == Some(self.objects.len())
                && count <= u16::MAX as u32
                && self.objects.iter().enumerate().all(|(i, choice)|
                    choice.slot == slot && usize::from(choice.occurrence) == i))
        } else if has_remove_counter {
            let spec = cost.expect("checked above");
            let mut expected = Vec::new();
            let mut ok = true;
            for (slot_idx, term) in spec.objects.iter().enumerate() {
                if let ObjectCost::RemoveCounter { distributed, .. } = term {
                    let chosen: Vec<_> = self
                        .objects
                        .iter()
                        .filter(|c| usize::from(c.slot.0) == slot_idx)
                        .collect();
                    let len_ok = if *distributed {
                        matches!(chosen.len(), 1 | 2)
                    } else {
                        chosen.len() == 1
                    };
                    if !len_ok {
                        ok = false;
                        break;
                    }
                    for occ in 0..chosen.len() {
                        expected.push((slot_idx, occ as u16));
                    }
                } else {
                    let count = match (term, self.alternative_option) {
                        (ObjectCost::Alternative { options }, Some(idx)) => options
                            .get(usize::from(idx))
                            .map_or(0, AlternativeCostOption::count),
                        _ => term.count(),
                    };
                    for occ in 0..count {
                        expected.push((slot_idx, occ));
                    }
                }
            }
            ok && self
                .objects
                .iter()
                .map(|choice| (usize::from(choice.slot.0), choice.occurrence))
                .eq(expected)
        } else if self.cast_method == CastMethod::Escape
            && self.objects.len() > authored.len()
        {
            let (prefix, escape_choices) = self.objects.split_at(authored.len());
            prefix
                .iter()
                .map(|choice| (usize::from(choice.slot.0), choice.occurrence))
                .eq(authored.iter().copied())
                && escape_choices
                    .iter()
                    .enumerate()
                    .all(|(occurrence, choice)| {
                        usize::from(choice.slot.0) == escape_slot
                            && usize::from(choice.occurrence) == occurrence
                    })
        } else {
            self.objects
                .iter()
                .map(|choice| (usize::from(choice.slot.0), choice.occurrence))
                .eq(authored.iter().copied())
        };
        let mut physical_sources = BTreeSet::new();
        // Resolving printed-price offers may bind the separate Awaken program.
        // The native child receipt verifies the method against its exact parent and quote.
        if self.resolution_parent.is_some_and(|id| id.0 == 0
            || !matches!(self.cast_method, CastMethod::WithoutManaCost | CastMethod::Printed | CastMethod::Awaken)
            || self.play_permission.is_some())
            || (self.cast_method == CastMethod::WithoutManaCost
                && self.play_permission.is_none()
                && self.resolution_parent.is_none())
            || (matches!(self.cast_method, CastMethod::Flashback | CastMethod::Escape | CastMethod::WebSlinging | CastMethod::GraveyardDiscard | CastMethod::GraveyardPaid | CastMethod::JumpStart | CastMethod::Aftermath | CastMethod::Harmonize | CastMethod::Offering | CastMethod::Sneak)
                && self.play_permission.is_some())
            || (!self.cast_method.permits_announced_mana_x() && self.announced_x.is_some_and(|x| x != 0))
            || self.announced_y.is_some() && self.announced_x.is_none()
            || self.announced_x.is_some()
                != cost.is_some_and(|spec| spec.x_units > 0 || spec.loyalty_x || spec.has_announced_x_life() || spec.announced_x_objects)
            || cost.is_some_and(|spec| {
                spec.x_min > 0 && self.announced_x.is_some_and(|x| x < u32::from(spec.x_min))
            })
            || self.kicker_paid && !cost.is_some_and(CostSpec::has_kicker)
            || self.entwine_paid && !cost.is_some_and(|spec| spec.entwine.is_some())
            || self.gift_recipient.is_some() && !cost.is_some_and(|spec| spec.gift.is_some())
            || self.mode.is_some() && !self.declared_modes.is_empty()
            || !self.addons.iter().map(|addon| addon.slot).eq(addons)
            || !objects_match
            || self
                .objects
                .iter()
                .any(|choice| !physical_sources.insert(choice.object.id))
        {
            return Err(Error::new(
                ErrorCode::InvalidSelection,
                "Additional price choices do not bind the exact object cost slots",
            ));
        }
        if let Some(pec) = cost.and_then(|spec| spec.paid_entry_copy.as_ref())
            && let Some(max) = pec.keyword.max_repetitions()
            && self.repetitions(pec.slot).is_some_and(|count| count > max)
        {
            return Err(Error::new(
                ErrorCode::InvalidSelection,
                "Offspring additional cost may be paid at most once",
            ));
        }
        if let Some(bargain_obj) = self.bargain_sacrifice {
            if !cost.is_some_and(CostSpec::has_bargain) {
                return Err(Error::new(
                    ErrorCode::InvalidSelection,
                    "bargain_sacrifice requires an authored Bargain cost",
                ));
            }
            if !physical_sources.insert(bargain_obj.id) {
                return Err(Error::new(
                    ErrorCode::InvalidSelection,
                    "bargain_sacrifice cannot reuse a permanent committed to another cost slot",
                ));
            }
        }
        if !self.casualty_paid.is_empty() {
            let mut seen_casualty = BTreeSet::new();
            for payment in &self.casualty_paid {
                let valid_instance = cost.is_some_and(|spec| {
                    spec.casualty
                        .iter()
                        .any(|entry| entry.instance_id == payment.instance_id)
                });
                if !valid_instance {
                    return Err(Error::new(
                        ErrorCode::InvalidSelection,
                        "casualty_paid names an unauthored Casualty instance_id",
                    ));
                }
                if !seen_casualty.insert(payment.instance_id.as_str()) {
                    return Err(Error::new(
                        ErrorCode::InvalidSelection,
                        "casualty_paid contains a duplicate instance_id",
                    ));
                }
                if !physical_sources.insert(payment.creature.id) {
                    return Err(Error::new(
                        ErrorCode::InvalidSelection,
                        "Casualty payment cannot reuse a creature already committed to a cost",
                    ));
                }
            }
        }
        if !self.conspire_paid.is_empty() {
            let mut seen_conspire = BTreeSet::new();
            for payment in &self.conspire_paid {
                let valid_instance = cost.is_some_and(|spec| {
                    spec.conspire
                        .iter()
                        .any(|entry| entry.instance_id == payment.instance_id)
                });
                if !valid_instance {
                    return Err(Error::new(
                        ErrorCode::InvalidSelection,
                        "conspire_paid names an unauthored Conspire instance_id",
                    ));
                }
                if !seen_conspire.insert(payment.instance_id.as_str()) {
                    return Err(Error::new(
                        ErrorCode::InvalidSelection,
                        "conspire_paid contains a duplicate instance_id",
                    ));
                }
                if payment.creatures[0].id == payment.creatures[1].id {
                    return Err(Error::new(
                        ErrorCode::InvalidSelection,
                        "Conspire payment requires two distinct creatures",
                    ));
                }
                if !physical_sources.insert(payment.creatures[0].id)
                    || !physical_sources.insert(payment.creatures[1].id)
                {
                    return Err(Error::new(
                        ErrorCode::InvalidSelection,
                        "Conspire payment cannot reuse a creature already committed to a cost",
                    ));
                }
            }
        }
        if !self.splice_paid.is_empty() {
            let mut seen_splice = BTreeSet::new();
            for payment in &self.splice_paid {
                if payment.card.trim().is_empty() {
                    return Err(Error::new(
                        ErrorCode::InvalidSelection,
                        "splice_paid requires a non-empty card definition id",
                    ));
                }
                if !seen_splice.insert(payment.source.id) {
                    return Err(Error::new(
                        ErrorCode::InvalidSelection,
                        "The same card cannot be spliced onto a spell more than once",
                    ));
                }
                for &cost_obj in &payment.cost_objects {
                    if !physical_sources.insert(cost_obj.id) {
                        return Err(Error::new(
                            ErrorCode::InvalidSelection,
                            "Splice cost payment cannot reuse an object already committed to a cost",
                        ));
                    }
                }
            }
        }
        let modes = self.modes();
        if self.entwine_paid {
            let Some(entwine) = cost.and_then(|spec| spec.entwine.as_ref()) else {
                return Err(Error::new(
                    ErrorCode::InvalidSelection,
                    "entwine_paid requires an authored Entwine cost",
                ));
            };
            if modes != entwine.mode_ids.as_slice() {
                return Err(Error::new(
                    ErrorCode::InvalidSelection,
                    "Declared modes must match all entwine mode_ids in order when entwine is paid",
                ));
            }
        }
        if !modes.is_empty() {
            if let Some(entwine) = cost.and_then(|spec| spec.entwine.as_ref()) {
                if !self.entwine_paid && modes.iter().any(|mode| !entwine.mode_ids.contains(mode)) {
                    return Err(Error::new(
                        ErrorCode::InvalidSelection,
                        "Declared modes must belong to entwine mode_ids",
                    ));
                }
            }
            if let Some(limit) = cost.and_then(|spec| spec.cast_mode_limit.as_ref()) {
                let mut seen = BTreeSet::new();
                if modes.len() > usize::from(limit.max_modes())
                    || modes.iter().any(|mode| !seen.insert(*mode))
                {
                    return Err(Error::new(
                        ErrorCode::InvalidSelection,
                        "Declared modes violate cast_mode_limit bounds or distinctness",
                    ));
                }
            }
            if let Some(repeatable) = cost.and_then(|spec| spec.repeatable_modes.as_ref()) {
                if modes.len() > usize::from(repeatable.count)
                    || modes.iter().any(|mode| !repeatable.mode_ids.contains(mode))
                {
                    return Err(Error::new(
                        ErrorCode::InvalidSelection,
                        "Declared modes violate repeatable_modes count or allowed mode_ids",
                    ));
                }
            }
            if let Some(prices) = cost.and_then(|spec| spec.mode_mana_prices.as_ref()) {
                if modes.len() > usize::from(prices.max_modes)
                    || modes
                        .iter()
                        .any(|mode| usize::from(mode.0) >= prices.mode_costs.len())
                {
                    return Err(Error::new(
                        ErrorCode::InvalidSelection,
                        "Declared modes violate mode_mana_prices max_modes or mode_costs bounds",
                    ));
                }
            }
            if let Some(escalate) = cost.and_then(|spec| spec.escalate.as_ref()) {
                if modes.len() > usize::from(escalate.mode_count)
                    || modes
                        .iter()
                        .any(|mode| usize::from(mode.0) >= usize::from(escalate.mode_count))
                {
                    return Err(Error::new(
                        ErrorCode::InvalidSelection,
                        "Declared modes violate escalate mode_count bounds",
                    ));
                }
            }
        }
        Ok(())
    }

    pub fn repetitions(&self, slot: CostSlotId) -> Option<u32> {
        self.addons
            .iter()
            .find(|addon| addon.slot == slot)
            .map(|addon| addon.repetitions)
    }

    pub fn modes(&self) -> &[ModeId] {
        if let Some(mode) = self.mode.as_ref() {
            std::slice::from_ref(mode)
        } else {
            &self.declared_modes
        }
    }

    pub fn is_bargained(&self, instance_id: Option<&str>, cost: Option<&CostSpec>) -> bool {
        if self.bargain_sacrifice.is_none() {
            return false;
        }
        match instance_id {
            None => true,
            Some(id) => cost
                .and_then(|spec| spec.bargain.as_ref())
                .is_some_and(|bargain| bargain.instance_id == id),
        }
    }

    pub fn conspire_payment(&self, instance_id: &str) -> Option<&ConspirePayment> {
        self.conspire_paid
            .iter()
            .find(|payment| payment.instance_id == instance_id)
    }

    pub fn casualty_payment(&self, instance_id: &str) -> Option<&CasualtyPayment> {
        self.casualty_paid
            .iter()
            .find(|payment| payment.instance_id == instance_id)
    }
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

    /// Resolve the entering counter count strictly from the verified paid-cost
    /// receipt. Fails closed when the receipt is invalid or forged.
    pub fn counters_for(
        &self,
        receipt: &PaidCostReceipt,
        cost: Option<&CostSpec>,
    ) -> Result<u32, Error> {
        self.validate()?;
        receipt.validate_for(cost)?;
        if !receipt.declaration.kicker_paid {
            return Ok(0);
        }
        if !cost.is_some_and(CostSpec::has_kicker) {
            return Err(Error::new(
                ErrorCode::InvalidState,
                "Kicked entry receipt lacks its authored kicker price",
            ));
        }
        Ok(self.counter_amount)
    }
}

/// Exact old incarnation and committed paid-departure event, never a current
/// object search or an unverified caller-supplied observation.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PaidObjectCost {
    pub slot: CostSlotId,
    #[serde(default, skip_serializing_if = "is_zero")]
    pub occurrence: u16,
    pub object: ObjectRef,
    pub departure_event: EventId,
    #[serde(default, skip_serializing_if = "is_false")]
    pub tap_paid: bool,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct PaidGrantedPlay {
    pub permission: ConsumedPlayPermission,
    pub arrival: EventId,
}

/// Sealed after authoritative payment. The announced source is the original
/// incarnation before moving to stack or paying a source cost.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PaidCostReceipt {
    pub payer: SeatId,
    pub announced_source: ObjectRef,
    pub ability: AbilityId,
    pub declaration: CostDeclaration,
    pub mana_spent: ManaBundle,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub spent_sources: Vec<SpentManaPortion>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub default_destination: Option<Zone>,
    #[serde(default, skip_serializing_if = "is_false")]
    pub intrinsic_counter_prohibition: bool,
    pub objects: Vec<PaidObjectCost>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub source_damage: Option<DamageSource>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub source_payment: Option<PaidObjectCost>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub counter: Option<PaidCounterCost>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub activation_price: Option<PaidActivationPrice>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) granted_play: Option<PaidGrantedPlay>,
}

impl PaidCostReceipt {
    pub(crate) fn total_mana_spent(&self) -> Result<u32, Error> {
        self.mana_spent.into_iter().try_fold(0u32, |sum, units| {
            sum.checked_add(units)
                .ok_or_else(|| Error::new(ErrorCode::InvalidState, "Paid mana total overflow"))
        })
    }

    /// Distinct WUBRG colors in the actual final committed payment. Concrete
    /// count and colorless mana are retained separately in `mana_spent`.
    pub fn mana_colors_spent(&self) -> impl Iterator<Item = super::ManaColor> + '_ {
        super::ManaColor::ALL.into_iter().filter(|&color| {
            color != super::ManaColor::Colorless && self.mana_spent[color.index()] != 0
        })
    }

    pub fn is_bargained(&self, instance_id: Option<&str>, cost: Option<&CostSpec>) -> bool {
        self.declaration.is_bargained(instance_id, cost)
    }

    pub fn conspire_paid(&self) -> &[ConspirePayment] {
        &self.declaration.conspire_paid
    }

    pub fn casualty_paid(&self) -> &[CasualtyPayment] {
        &self.declaration.casualty_paid
    }

    pub fn splice_paid(&self) -> &[SplicePayment] {
        &self.declaration.splice_paid
    }

    /// Verify the link structure after restore. Scheduler/event authority
    /// must also verify each paid event's actor, ability, cause and old ref.
    pub fn validate_for(&self, cost: Option<&CostSpec>) -> Result<(), Error> {
        self.declaration
            .validate_for(cost)
            .map_err(|error| Error::new(ErrorCode::InvalidState, error.to_string()))?;
        let mut departures = BTreeSet::new();
        validate_spent_sources(self.mana_spent, &self.spent_sources)?;
        validate_required_colored_mana(self.mana_spent, &self.declaration, cost)?;
        if cost.is_some_and(|spec| spec.kicker_life.is_some()) {
            self.validate_life_payment_receipt(cost)?;
            if self.activation_price.is_some() != self.declaration.kicker_paid {
                return Err(Error::new(ErrorCode::InvalidState, "Life kicker witness differs from declared payment"));
            }
        }
        if self.ability.is_empty()
            || self.default_destination.is_some_and(|zone| {
                !matches!(zone, Zone::Battlefield | Zone::Graveyard | Zone::Exile | Zone::Hand)
            })
            || self
                .granted_play
                .as_ref()
                .map(|grant| grant.permission.id())
                != self.declaration.play_permission
            || self.granted_play.as_ref().is_some_and(|grant| {
                grant.permission.actor() != self.payer
                    || grant.permission.object() != self.announced_source
                    || grant.arrival.0 == 0
            })
            || self.source_damage.is_some_and(|source| {
                source.object != Some(self.announced_source) || source.controller != self.payer
            })
            || self.source_payment.is_some_and(|paid| {
                paid.slot != CostSlotId::SOURCE
                    || paid.occurrence != 0
                    || paid.tap_paid
                    || paid.object != self.announced_source
                    || paid.departure_event.0 == 0
                    || !departures.insert(paid.departure_event)
            })
            || self.counter.is_some_and(|paid| {
                paid.object != self.announced_source
                    || paid.amount == 0
                    || paid.removal.0 == 0
                    || !departures.insert(paid.removal)
            })
            || self.activation_price.is_some_and(|price| {
                price
                    .life_payment
                    .is_some_and(|event| event.0 == 0 || !departures.insert(event))
            })
            || self.objects.len() != self.declaration.objects.len()
            || self
                .objects
                .iter()
                .zip(&self.declaration.objects)
                .any(|(paid, selected)| {
                    let spec_object = cost
                        .and_then(|spec| spec.object_with_kicker(selected.slot, self.declaration.kicker_paid))
                        .and_then(|term| match (term, self.declaration.alternative_option) {
                            (ObjectCost::Alternative { options }, Some(idx)) => {
                                match options.get(usize::from(idx)) {
                                    Some(AlternativeCostOption::Object(inner)) => Some(inner),
                                    _ => None,
                                }
                            }
                            _ => Some(term),
                        });
                    let expects_tap = matches!(
                        spec_object,
                        Some(ObjectCost::TapOther { .. } | ObjectCost::TapMultiple { .. })
                    ) || matches!(
                        spec_object,
                        Some(ObjectCost::Selected { term })
                            if term.operation == SelectedOperation::Tap
                    );
                    let forbids_source = matches!(
                        spec_object,
                        Some(ObjectCost::TapOther { .. })
                            | Some(ObjectCost::TapMultiple {
                                source_relation: SourceRelation::Another,
                                ..
                            })
                            | Some(ObjectCost::ExileFromGraveyard {
                                source_relation: SourceRelation::Another,
                                ..
                            })
                            | Some(ObjectCost::RemoveCounter {
                                source_relation: SourceRelation::Another,
                                ..
                            })
                    ) || matches!(
                        spec_object,
                        Some(ObjectCost::Selected { term })
                            if (term.access == PayerAccess::OwnGraveyard
                                || term.operation == SelectedOperation::Tap)
                                && term.source_relation == SourceRelation::Another
                    ) || (spec_object.is_none()
                        && (self.declaration.cast_method == CastMethod::Escape
                            || cost.and_then(CostSpec::squad_discard_slot) == Some(selected.slot)));
                    paid.slot != selected.slot
                        || paid.occurrence != selected.occurrence
                        || paid.object != selected.object
                        || paid.departure_event.0 == 0
                        || (paid.tap_paid && !expects_tap)
                        || (forbids_source && paid.object.id == self.announced_source.id)
                        || !departures.insert(paid.departure_event)
                })
        {
            return Err(Error::new(
                ErrorCode::InvalidState,
                "Paid object receipts do not link to their declared incarnations",
            ));
        }
        Ok(())
    }

    /// Verify that any authored `ObjectCost::LifePayment` or
    /// `ObjectCost::AnnouncedXLife` total on `cost` is backed by a nonzero
    /// committed life-payment event on this receipt.
    pub fn validate_life_payment_receipt(&self, cost: Option<&CostSpec>) -> Result<u32, Error> {
        let (fixed, announced_x_life_count) = match cost {
            Some(spec) => (
                spec.checked_life_payment_total()?
                    .checked_add(spec.kicked_life_amount(self.declaration.kicker_paid))
                    .ok_or_else(|| Error::new(ErrorCode::InvalidState, "Life kicker total overflows"))?,
                spec.objects
                    .iter()
                    .filter(|term| matches!(term, ObjectCost::AnnouncedXLife))
                    .count(),
            ),
            None => (0, 0),
        };
        let x_life = if announced_x_life_count > 0 {
            let announced_x = self.declaration.announced_x.ok_or_else(|| {
                Error::new(
                    ErrorCode::InvalidState,
                    "Paid cost receipt lacks announced_x for AnnouncedXLife cost",
                )
            })?;
            let count = u32::try_from(announced_x_life_count).map_err(|_| {
                Error::new(
                    ErrorCode::InvalidState,
                    "AnnouncedXLife cost count overflow",
                )
            })?;
            announced_x.checked_mul(count).ok_or_else(|| {
                Error::new(
                    ErrorCode::InvalidState,
                    "AnnouncedXLife life payment total overflow",
                )
            })?
        } else {
            0
        };
        let required = fixed.checked_add(x_life).ok_or_else(|| {
            Error::new(
                ErrorCode::InvalidState,
                "Cost life payment total overflow",
            )
        })?;
        if required > i32::MAX as u32 {
            return Err(Error::new(
                ErrorCode::InvalidState,
                "Cost life payment total exceeds i32 range",
            ));
        }
        if required == 0 {
            return Ok(0);
        }
        let has_event = self
            .activation_price
            .and_then(|price| price.life_payment)
            .is_some_and(|event| event.0 != 0);
        if !has_event {
            return Err(Error::new(
                ErrorCode::InvalidState,
                "Paid cost receipt lacks a committed life-payment event for LifePayment cost",
            ));
        }
        Ok(required)
    }

    /// Return the committed repetition count for an exact repeatable addon slot,
    /// without fabricating a default when the slot is absent.
    pub fn paid_addon_count(&self, slot: CostSlotId) -> Option<u32> {
        (!self.ability.is_empty())
            .then(|| self.declaration.repetitions(slot))
            .flatten()
    }

    /// Validate the full receipt (including non-reducible colored mana and
    /// overflow checks) and return the verified paid count for `slot`.
    pub fn checked_addon_count(
        &self,
        cost: Option<&CostSpec>,
        slot: CostSlotId,
    ) -> Result<u32, Error> {
        self.validate_for(cost)?;
        if !cost.is_some_and(|spec| spec.addons.iter().any(|addon| addon.slot == slot)) {
            return Err(Error::new(
                ErrorCode::InvalidState,
                "Requested repeatable addon slot is not authored on this cost",
            ));
        }
        self.paid_addon_count(slot).ok_or_else(|| {
            Error::new(
                ErrorCode::InvalidState,
                "Paid cost receipt is missing the requested repeatable addon count",
            )
        })
    }

    pub fn object_for_slot(&self, slot: CostSlotId) -> Option<&PaidObjectCost> {
        let mut payments = self.objects.iter().filter(|paid| paid.slot == slot);
        let payment = payments.next()?;
        payments.next().is_none().then_some(payment)
    }

    pub fn departure_for_source(&self) -> Option<&PaidObjectCost> {
        self.source_payment.as_ref().or_else(|| {
            self.objects
                .iter()
                .find(|paid| paid.object == self.announced_source)
        })
    }
}

#[cfg(test)]
mod tests {

    #[test]
    fn life_kicker_and_per_target_mana_are_nonempty_only_in_their_exact_spell_shape() {
        let kicker = CostSpec { kicker_life: Some(3), ..Default::default() };
        let strive = CostSpec {
            per_target_mana: Some(PerTargetManaCost { mana: ManaCost {
                generic: 2, colored: [0, 0, 0, 0, 1, 0],
            }}),
            ..Default::default()
        };
        for price in [kicker.clone(), strive.clone()] {
            assert!(price.validate().is_ok());
            assert!(price.validate_for_activation().is_err());
            assert!(CostSpec { x_units: 1, ..price }.validate().is_err());
        }
        assert!(CostSpec::default().validate().is_err());
        assert!(CostSpec { kicker_life: Some(0), ..kicker.clone() }.validate().is_err());
        assert!(CostSpec { per_target_mana: strive.per_target_mana, ..kicker }.validate().is_err());
    }

    use super::*;
    use crate::game::state::ObjectId;

    fn obj(id: u64) -> ObjectRef {
        ObjectRef {
            id: ObjectId(id),
            incarnation: 1,
        }
    }

    fn escape_decl(objects: Vec<ObjectCostChoice>) -> CostDeclaration {
        CostDeclaration {
            cast_method: CastMethod::Escape,
            objects,
            ..CostDeclaration::default()
        }
    }

    #[test]
    fn escape_declaration_admits_graveyard_exile_objects() {
        let valid = escape_decl(vec![
            ObjectCostChoice {
                slot: CostSlotId(0),
                occurrence: 0,
                object: obj(10),
            },
            ObjectCostChoice {
                slot: CostSlotId(0),
                occurrence: 1,
                object: obj(11),
            },
        ]);
        assert!(valid.validate_for(None).is_ok());

        let receipt = PaidCostReceipt {
            payer: SeatId(0),
            announced_source: obj(5),
            ability: "card:spell".into(),
            declaration: valid.clone(),
            mana_spent: [1, 0, 0, 0, 0, 0],
            spent_sources: Vec::new(),
            default_destination: Some(Zone::Battlefield),
            intrinsic_counter_prohibition: false,
            objects: vec![
                PaidObjectCost {
                    slot: CostSlotId(0),
                    occurrence: 0,
                    object: obj(10),
                    departure_event: EventId(1),
                    tap_paid: false,
                },
                PaidObjectCost {
                    slot: CostSlotId(0),
                    occurrence: 1,
                    object: obj(11),
                    departure_event: EventId(2),
                    tap_paid: false,
                },
            ],
            source_damage: None,
            source_payment: None,
            counter: None,
            activation_price: None,
            granted_play: None,
        };
        assert!(receipt.validate_for(None).is_ok());

        // Rejects self-exile on Escape receipt.
        let mut self_exile = receipt.clone();
        self_exile.declaration.objects[0].object = obj(5);
        self_exile.objects[0].object = obj(5);
        assert!(self_exile.validate_for(None).is_err());

        // Rejects tap_paid on Escape exile choice.
        let mut tapped = receipt;
        tapped.objects[0].tap_paid = true;
        assert!(tapped.validate_for(None).is_err());

        // Rejects non-Escape unexpected objects.
        let printed = CostDeclaration {
            cast_method: CastMethod::Printed,
            ..valid
        };
        assert!(printed.validate_for(None).is_err());

        // Rejects wrong slot, non-consecutive occurrences, duplicate physical objects, play_permission.
        assert!(
            escape_decl(vec![ObjectCostChoice {
                slot: CostSlotId(1),
                occurrence: 0,
                object: obj(10),
            }])
            .validate_for(None)
            .is_err()
        );
        assert!(
            escape_decl(vec![ObjectCostChoice {
                slot: CostSlotId(0),
                occurrence: 1,
                object: obj(10),
            }])
            .validate_for(None)
            .is_err()
        );
        assert!(
            escape_decl(vec![
                ObjectCostChoice {
                    slot: CostSlotId(0),
                    occurrence: 0,
                    object: obj(10),
                },
                ObjectCostChoice {
                    slot: CostSlotId(0),
                    occurrence: 1,
                    object: obj(10),
                },
            ])
            .validate_for(None)
            .is_err()
        );
        let with_perm = CostDeclaration {
            play_permission: Some(serde_json::from_str::<PlayPermissionId>("1").unwrap()),
            ..escape_decl(vec![])
        };
        assert!(with_perm.validate_for(None).is_err());
    }

    #[test]
    fn resolving_cast_requires_one_authority_and_excludes_paid_alternatives() {
        use crate::game::state::StackId;
        let mut declaration = CostDeclaration {
            cast_method: CastMethod::WithoutManaCost,
            ..Default::default()
        };
        assert!(declaration.validate_for(None).is_err());
        declaration.resolution_parent = Some(StackId(0));
        assert!(declaration.validate_for(None).is_err());
        declaration.resolution_parent = Some(StackId(3));
        declaration.validate_for(None).unwrap();
        declaration.play_permission = Some(serde_json::from_str::<PlayPermissionId>("1").unwrap());
        assert!(declaration.validate_for(None).is_err());
        declaration.play_permission = None;
        declaration.cast_method = CastMethod::Printed;
        declaration.validate_for(None).unwrap();
        declaration.cast_method = CastMethod::Escape;
        assert!(declaration.validate_for(None).is_err());
    }

    #[test]
    fn station_tap_other_receipt_forbids_source() {
        let station_spec = CostSpec {
            objects: vec![ObjectCost::Selected {
                term: SelectedCost::tap_other(Some(ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_any: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                })),
            }],
            ..CostSpec::default()
        };
        assert!(station_spec.validate_for_activation().is_ok());

        let make_receipt = |tapped_obj: ObjectRef| {
            let decl = CostDeclaration {
                objects: vec![ObjectCostChoice {
                    slot: CostSlotId(0),
                    occurrence: 0,
                    object: tapped_obj,
                }],
                ..CostDeclaration::default()
            };
            PaidCostReceipt {
                payer: SeatId(0),
                announced_source: obj(5),
                ability: "rammer:station".into(),
                declaration: decl,
                mana_spent: [0; 6],
                spent_sources: Vec::new(),
                default_destination: None,
                intrinsic_counter_prohibition: false,
                objects: vec![PaidObjectCost {
                    slot: CostSlotId(0),
                    occurrence: 0,
                    object: tapped_obj,
                    departure_event: EventId(1),
                    tap_paid: true,
                }],
                source_damage: None,
                source_payment: None,
                counter: None,
                activation_price: None,
                granted_play: None,
            }
        };

        assert!(make_receipt(obj(10)).validate_for(Some(&station_spec)).is_ok());
        assert!(make_receipt(obj(5)).validate_for(Some(&station_spec)).is_err());
    }

    #[test]
    fn announced_x_life_validates_round_trips_and_requires_receipt_event() {
        use super::super::activation_requirements::PriceOptionId;

        let spec = CostSpec {
            objects: vec![ObjectCost::AnnouncedXLife],
            ..CostSpec::default()
        };
        assert!(spec.validate().is_ok());
        assert!(spec.requires_v6());
        assert!(spec.has_life_payment());
        assert!(spec.has_announced_x_life());
        assert_eq!(spec.checked_life_payment_total().unwrap(), 0);
        assert_eq!(spec.total_object_count().unwrap(), 0);
        assert!(!ObjectCost::AnnouncedXLife.requires_object_departure());
        assert!(ObjectCost::AnnouncedXLife.to_selected_cost().is_none());

        let encoded = serde_json::to_string(&spec).expect("serialize AnnouncedXLife CostSpec");
        assert!(encoded.contains(r#""kind":"announced_x_life""#));
        let decoded: CostSpec =
            serde_json::from_str(&encoded).expect("deserialize AnnouncedXLife CostSpec");
        assert_eq!(decoded, spec);

        assert!(CostDeclaration::default().validate_for(Some(&spec)).is_err());
        let zero_x = CostDeclaration {
            announced_x: Some(0),
            ..CostDeclaration::default()
        };
        assert!(zero_x.validate_for(Some(&spec)).is_ok());
        let decl = CostDeclaration {
            announced_x: Some(3),
            ..CostDeclaration::default()
        };
        assert!(decl.validate_for(Some(&spec)).is_ok());

        let base_receipt = PaidCostReceipt {
            payer: SeatId(0),
            announced_source: obj(5),
            ability: "card:toxic_deluge".into(),
            declaration: decl,
            mana_spent: [0, 0, 1, 0, 0, 0],
            spent_sources: Vec::new(),
            default_destination: Some(Zone::Graveyard),
            intrinsic_counter_prohibition: false,
            objects: Vec::new(),
            source_damage: None,
            source_payment: None,
            counter: None,
            activation_price: None,
            granted_play: None,
        };
        assert!(base_receipt.validate_life_payment_receipt(Some(&spec)).is_err());

        let zero_receipt = PaidCostReceipt {
            declaration: zero_x,
            ..base_receipt.clone()
        };
        assert_eq!(
            zero_receipt
                .validate_life_payment_receipt(Some(&spec))
                .unwrap(),
            0
        );

        let paid_receipt = PaidCostReceipt {
            activation_price: Some(PaidActivationPrice {
                option: PriceOptionId(0),
                life_payment: Some(EventId(7)),
            }),
            ..base_receipt
        };
        assert_eq!(
            paid_receipt
                .validate_life_payment_receipt(Some(&spec))
                .unwrap(),
            3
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
        assert!(ObjectCost::LifePayment { amount: 0 }.validate(false).is_err());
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
        assert!(parse_special_mana_symbol("{W/U}").unwrap().can_satisfy_mana(ManaColor::Blue, false));
        assert!(!parse_special_mana_symbol("{W/U}").unwrap().can_satisfy_mana(ManaColor::Red, false));
        assert!(parse_special_mana_symbol("{U/P}").unwrap().can_satisfy_with_life(2));
        assert!(!parse_special_mana_symbol("{U/P}").unwrap().can_satisfy_with_life(1));
        assert_eq!(parse_special_mana_symbol("{2/R}").unwrap().twobrid_generic_alternative(), Some(2));
        assert!(parse_special_mana_symbol("{S}").unwrap().requires_snow_source());
        assert!(parse_special_mana_symbol("{S}").unwrap().can_satisfy_mana(ManaColor::Colorless, true));
        assert!(!parse_special_mana_symbol("{S}").unwrap().can_satisfy_mana(ManaColor::Colorless, false));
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
        assert!(validate_priced_mana_input(base_cost.clone(), &ManaOutput::FixedBundle([0; 6])).is_err());
        assert!(validate_priced_mana_input(base_cost, &ManaOutput::ChosenColor).is_err());
    }

    #[test]
    fn validate_priced_mana_input_accepts_valid_dynamic_outputs_and_rejects_invalid() {
        use crate::game::artifacts::quantity::{QueryDomain, QueryQuantity, QueryReduction};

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
        let five_color = ManaOutput::OneFrom(ManaColorDomain::FixedColors(
            ManaColor::ALL[..5].to_vec(),
        ));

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
    fn w6m_spell_price_costs_validate_round_trip_and_require_v6() {
        let generic = |n: u16| ManaCost {
            generic: n,
            colored: [0; 6],
        };
        let repeatable = CostSpec {
            repeatable_modes: Some(RepeatableModeSpec {
                count: 3,
                mode_ids: vec![ModeId(0), ModeId(1), ModeId(2)],
            }),
            ..CostSpec::default()
        };
        assert!(repeatable.validate().is_ok());
        assert!(repeatable.validate_for_activation().is_err());
        assert!(repeatable.requires_v6());
        assert!(repeatable.has_repeatable_modes());

        let rep_decl = CostDeclaration {
            declared_modes: vec![ModeId(0), ModeId(0), ModeId(2)],
            ..CostDeclaration::default()
        };
        assert!(rep_decl.validate_for(Some(&repeatable)).is_ok());
        let bad_rep_decl = CostDeclaration {
            declared_modes: vec![ModeId(0), ModeId(3)],
            ..CostDeclaration::default()
        };
        assert!(bad_rep_decl.validate_for(Some(&repeatable)).is_err());
        let over_rep_decl = CostDeclaration {
            declared_modes: vec![ModeId(0), ModeId(1), ModeId(2), ModeId(0)],
            ..CostDeclaration::default()
        };
        assert!(over_rep_decl.validate_for(Some(&repeatable)).is_err());

        for kind in [
            GiftKind::Card,
            GiftKind::ExtraTurn,
            GiftKind::Fish,
            GiftKind::Food,
            GiftKind::Treasure,
            GiftKind::Octopus,
        ] {
            let gift_spec = CostSpec {
                gift: Some(GiftCostSpec { kind }),
                ..CostSpec::default()
            };
            assert!(gift_spec.validate().is_ok());
            assert!(gift_spec.validate_for_activation().is_err());
            assert!(gift_spec.requires_v6());
            assert!(gift_spec.has_gift());
            let encoded = serde_json::to_string(&gift_spec).expect("serialize gift CostSpec");
            let decoded: CostSpec =
                serde_json::from_str(&encoded).expect("deserialize gift CostSpec");
            assert_eq!(decoded, gift_spec);
        }

        let gift_spec = CostSpec {
            gift: Some(GiftCostSpec {
                kind: GiftKind::Treasure,
            }),
            ..CostSpec::default()
        };
        let promised = CostDeclaration {
            gift_recipient: Some(SeatId(1)),
            ..CostDeclaration::default()
        };
        assert!(promised.validate_for(Some(&gift_spec)).is_ok());
        assert!(CostDeclaration::default().validate_for(Some(&gift_spec)).is_ok());
        assert!(promised.validate_for(Some(&repeatable)).is_err());
        assert!(promised.validate_for(None).is_err());
        assert!(!GiftKind::Card.is_token_gift());
        assert!(!GiftKind::ExtraTurn.is_token_gift());
        assert!(GiftKind::Fish.is_token_gift());
        assert!(GiftKind::Food.is_token_gift());
        assert!(GiftKind::Treasure.is_token_gift());
        assert!(GiftKind::Octopus.is_token_gift());

        let spree = CostSpec {
            mode_mana_prices: Some(ModeManaPriceSpec {
                mode_costs: vec![generic(0), generic(2), generic(5)],
                max_modes: 3,
            }),
            ..CostSpec::default()
        };
        assert!(spree.validate().is_ok());
        assert!(spree.validate_for_activation().is_err());
        assert!(spree.requires_v6());
        assert!(spree.has_mode_mana_prices());
        let spree_decl = CostDeclaration {
            declared_modes: vec![ModeId(0), ModeId(2)],
            ..CostDeclaration::default()
        };
        assert!(spree_decl.validate_for(Some(&spree)).is_ok());
        let bad_spree_decl = CostDeclaration {
            declared_modes: vec![ModeId(3)],
            ..CostDeclaration::default()
        };
        assert!(bad_spree_decl.validate_for(Some(&spree)).is_err());

        for kind in [
            EscalateKind::Mana(generic(2)),
            EscalateKind::TapCreature,
            EscalateKind::Discard,
        ] {
            let esc = CostSpec {
                escalate: Some(EscalateCostSpec {
                    kind,
                    mode_count: 3,
                }),
                ..CostSpec::default()
            };
            assert!(esc.validate().is_ok());
            assert!(esc.validate_for_activation().is_err());
            assert!(esc.requires_v6());
            assert!(esc.has_escalate());
            let encoded = serde_json::to_string(&esc).expect("serialize escalate CostSpec");
            let decoded: CostSpec =
                serde_json::from_str(&encoded).expect("deserialize escalate CostSpec");
            assert_eq!(decoded, esc);
        }

        // Composing gift with a modal pricing spec is admitted; combining two modal pricing specs is not.
        let combo = CostSpec {
            repeatable_modes: repeatable.repeatable_modes.clone(),
            gift: gift_spec.gift,
            ..CostSpec::default()
        };
        assert!(combo.validate().is_ok());
        let conflict = CostSpec {
            repeatable_modes: repeatable.repeatable_modes.clone(),
            mode_mana_prices: spree.mode_mana_prices.clone(),
            ..CostSpec::default()
        };
        assert!(conflict.validate().is_err());

        // Invalid individual specs fail validation.
        assert!(
            RepeatableModeSpec {
                count: 0,
                mode_ids: vec![ModeId(0)],
            }
            .validate()
            .is_err()
        );
        assert!(
            RepeatableModeSpec {
                count: 2,
                mode_ids: Vec::new(),
            }
            .validate()
            .is_err()
        );
        assert!(
            RepeatableModeSpec {
                count: 2,
                mode_ids: vec![ModeId(0), ModeId(0)],
            }
            .validate()
            .is_err()
        );
        assert!(
            ModeManaPriceSpec {
                mode_costs: Vec::new(),
                max_modes: 1,
            }
            .validate()
            .is_err()
        );
        assert!(
            ModeManaPriceSpec {
                mode_costs: vec![generic(1)],
                max_modes: 0,
            }
            .validate()
            .is_err()
        );
        assert!(
            ModeManaPriceSpec {
                mode_costs: vec![generic(1)],
                max_modes: 2,
            }
            .validate()
            .is_err()
        );
        assert!(
            EscalateCostSpec {
                kind: EscalateKind::Mana(generic(0)),
                mode_count: 3,
            }
            .validate()
            .is_err()
        );
        assert!(
            EscalateCostSpec {
                kind: EscalateKind::Discard,
                mode_count: 1,
            }
            .validate()
            .is_err()
        );

        // Legacy JSON missing new optional fields deserializes cleanly.
        let legacy: CostSpec = serde_json::from_str(r#"{"objects":[{"kind":"discard"}]}"#)
            .expect("legacy CostSpec deserialize");
        assert!(legacy.repeatable_modes.is_none());
        assert!(legacy.gift.is_none());
        assert!(legacy.mode_mana_prices.is_none());
        assert!(legacy.escalate.is_none());
        assert!(legacy.entwine.is_none());
        let legacy_decl: CostDeclaration = serde_json::from_str(r#"{"objects":[]}"#)
            .expect("legacy CostDeclaration deserialize");
        assert!(legacy_decl.gift_recipient.is_none());
        assert!(legacy_decl.alternative_option.is_none());
    }

    #[test]
    fn entwine_cost_spec_validates_round_trips_and_requires_v6() {
        let generic = |n: u16| ManaCost {
            generic: n,
            colored: [0; 6],
        };
        let entwine = CostSpec {
            entwine: Some(EntwineCostSpec {
                mode_ids: vec![ModeId(0), ModeId(1)],
                mana: generic(2),
            }),
            ..CostSpec::default()
        };
        assert!(entwine.validate().is_ok());
        assert!(entwine.validate_for_activation().is_err());
        assert!(entwine.requires_v6());
        assert!(entwine.has_entwine());
        let encoded = serde_json::to_string(&entwine).expect("serialize entwine CostSpec");
        let decoded: CostSpec =
            serde_json::from_str(&encoded).expect("deserialize entwine CostSpec");
        assert_eq!(decoded, entwine);

        // Combining entwine with another modal pricing spec fails closed.
        let conflict = CostSpec {
            entwine: entwine.entwine.clone(),
            repeatable_modes: Some(RepeatableModeSpec {
                count: 2,
                mode_ids: vec![ModeId(0), ModeId(1)],
            }),
            ..CostSpec::default()
        };
        assert!(conflict.validate().is_err());

        // Reject fewer than 2 modes, duplicate mode_ids, and zero mana cost.
        assert!(
            EntwineCostSpec {
                mode_ids: vec![ModeId(0)],
                mana: generic(2),
            }
            .validate()
            .is_err()
        );
        assert!(
            EntwineCostSpec {
                mode_ids: vec![ModeId(0), ModeId(0)],
                mana: generic(2),
            }
            .validate()
            .is_err()
        );
        assert!(
            EntwineCostSpec {
                mode_ids: vec![ModeId(0), ModeId(1)],
                mana: generic(0),
            }
            .validate()
            .is_err()
        );

        // CostDeclaration enforces entwine_paid mode selection and round-trips cleanly.
        let paid_ok = CostDeclaration {
            entwine_paid: true,
            declared_modes: vec![ModeId(0), ModeId(1)],
            ..CostDeclaration::default()
        };
        assert!(paid_ok.validate_for(Some(&entwine)).is_ok());
        let encoded_decl =
            serde_json::to_string(&paid_ok).expect("serialize entwine CostDeclaration");
        let decoded_decl: CostDeclaration =
            serde_json::from_str(&encoded_decl).expect("deserialize entwine CostDeclaration");
        assert_eq!(decoded_decl, paid_ok);

        // Reject missing cost spec, empty modes, partial modes, and reversed mode order when paid.
        assert!(paid_ok.validate_for(None).is_err());
        assert!(
            CostDeclaration {
                entwine_paid: true,
                ..CostDeclaration::default()
            }
            .validate_for(Some(&entwine))
            .is_err()
        );
        assert!(
            CostDeclaration {
                entwine_paid: true,
                mode: Some(ModeId(0)),
                ..CostDeclaration::default()
            }
            .validate_for(Some(&entwine))
            .is_err()
        );
        assert!(
            CostDeclaration {
                entwine_paid: true,
                declared_modes: vec![ModeId(1), ModeId(0)],
                ..CostDeclaration::default()
            }
            .validate_for(Some(&entwine))
            .is_err()
        );

        // Unpaid declaration accepts a single in-range mode and rejects an out-of-range mode.
        assert!(
            CostDeclaration {
                entwine_paid: false,
                mode: Some(ModeId(0)),
                ..CostDeclaration::default()
            }
            .validate_for(Some(&entwine))
            .is_ok()
        );
        assert!(
            CostDeclaration {
                entwine_paid: false,
                mode: Some(ModeId(2)),
                ..CostDeclaration::default()
            }
            .validate_for(Some(&entwine))
            .is_err()
        );
    }

    #[test]
    fn alternative_cost_validates_round_trips_and_binds_option() {
        let dragon_pred = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::ContextController,
            subtypes_any: vec!["dragon".into()],
            ..ObjectPredicate::default()
        };
        let mana_alt = ObjectCost::Alternative {
            options: Box::new([
                AlternativeCostOption::RevealFromHand {
                    subtype: "dragon".into(),
                },
                AlternativeCostOption::Mana(ManaCost {
                    generic: 2,
                    colored: [0; 6],
                }),
            ]),
        };
        let spec = CostSpec {
            objects: vec![mana_alt.clone()],
            ..CostSpec::default()
        };
        assert!(spec.validate().is_ok());
        assert!(spec.requires_v6());
        assert!(spec.has_alternative());
        assert!(mana_alt.has_choice());
        assert!(!mana_alt.requires_object_departure());
        assert!(mana_alt.to_selected_cost().is_none());
        assert!(mana_alt.alternative_options().is_some());

        let encoded = serde_json::to_string(&spec).expect("serialize Alternative CostSpec");
        let decoded: CostSpec =
            serde_json::from_str(&encoded).expect("deserialize Alternative CostSpec");
        assert_eq!(decoded, spec);

        // Missing or out-of-range alternative_option rejected.
        assert!(CostDeclaration::default().validate_for(Some(&spec)).is_err());
        assert!(
            CostDeclaration {
                alternative_option: Some(2),
                ..CostDeclaration::default()
            }
            .validate_for(Some(&spec))
            .is_err()
        );
        assert!(
            CostDeclaration {
                alternative_option: Some(0),
                ..CostDeclaration::default()
            }
            .validate_for(None)
            .is_err()
        );
        // Option 0 (RevealFromHand) binds 1 object choice; option 1 (Mana) binds 0.
        assert!(
            CostDeclaration {
                alternative_option: Some(0),
                objects: vec![ObjectCostChoice {
                    slot: CostSlotId(0),
                    occurrence: 0,
                    object: obj(42),
                }],
                ..CostDeclaration::default()
            }
            .validate_for(Some(&spec))
            .is_ok()
        );
        assert!(
            CostDeclaration {
                alternative_option: Some(0),
                ..CostDeclaration::default()
            }
            .validate_for(Some(&spec))
            .is_err()
        );
        assert!(
            CostDeclaration {
                alternative_option: Some(1),
                ..CostDeclaration::default()
            }
            .validate_for(Some(&spec))
            .is_ok()
        );

        // Cover Object, Behold, and CounterPlacement variants.
        let obj_behold = CostSpec {
            objects: vec![ObjectCost::Alternative {
                options: Box::new([
                    AlternativeCostOption::Object(ObjectCost::Discard),
                    AlternativeCostOption::Behold {
                        subtype: "dragon".into(),
                    },
                ]),
            }],
            ..CostSpec::default()
        };
        assert!(obj_behold.validate().is_ok());
        let counter_alt = CostSpec {
            objects: vec![ObjectCost::Alternative {
                options: Box::new([
                    AlternativeCostOption::CounterPlacement {
                        amount: 1,
                        counter: CounterKind::PlusOnePlusOne,
                        predicate: dragon_pred.clone(),
                    },
                    AlternativeCostOption::Mana(ManaCost {
                        generic: 1,
                        colored: [0; 6],
                    }),
                ]),
            }],
            ..CostSpec::default()
        };
        assert!(counter_alt.validate().is_ok());

        // Reject nested Alternative, empty/non-normalized subtype, zero counter amount, and multiple Alternative slots.
        let nested = ObjectCost::Alternative {
            options: Box::new([
                AlternativeCostOption::Object(mana_alt.clone()),
                AlternativeCostOption::Mana(ManaCost {
                    generic: 1,
                    colored: [0; 6],
                }),
            ]),
        };
        assert!(nested.validate(false).is_err());
        assert!(
            AlternativeCostOption::RevealFromHand {
                subtype: "Dragon".into(),
            }
            .validate(false)
            .is_err()
        );
        assert!(
            AlternativeCostOption::Behold {
                subtype: String::new(),
            }
            .validate(false)
            .is_err()
        );
        assert!(
            AlternativeCostOption::CounterPlacement {
                amount: 0,
                counter: CounterKind::PlusOnePlusOne,
                predicate: dragon_pred,
            }
            .validate(false)
            .is_err()
        );
        let double_alt = CostSpec {
            objects: vec![mana_alt.clone(), mana_alt],
            ..CostSpec::default()
        };
        assert!(double_alt.validate().is_err());
    }

    #[test]
    fn conspire_and_bargain_specs_validate_roundtrip_and_enforce_disjointness() {
        use crate::game::state::ObjectId;

        let obj = |id: u64| ObjectRef {
            id: ObjectId(id),
            incarnation: 1,
        };

        // Conspire spec validation, requires_v6, and serde round-trip.
        let conspire_spec = CostSpec {
            conspire: vec![
                ConspireCostSpec {
                    instance_id: "front:conspire:1".into(),
                },
                ConspireCostSpec {
                    instance_id: "front:conspire:2".into(),
                },
            ],
            ..CostSpec::default()
        };
        assert!(conspire_spec.requires_v6());
        assert!(conspire_spec.has_conspire());
        assert!(conspire_spec.validate().is_ok());
        assert!(conspire_spec.validate_for_activation().is_err());

        let roundtrip: CostSpec =
            serde_json::from_str(&serde_json::to_string(&conspire_spec).unwrap()).unwrap();
        assert_eq!(roundtrip, conspire_spec);

        let empty_conspire = CostSpec {
            conspire: vec![ConspireCostSpec {
                instance_id: "   ".into(),
            }],
            ..CostSpec::default()
        };
        assert!(empty_conspire.validate().is_err());

        let dup_conspire = CostSpec {
            conspire: vec![
                ConspireCostSpec {
                    instance_id: "front:conspire:1".into(),
                },
                ConspireCostSpec {
                    instance_id: "front:conspire:1".into(),
                },
            ],
            ..CostSpec::default()
        };
        assert!(dup_conspire.validate().is_err());

        // Conspire declaration: unpaid, single paid, two disjoint paid, and illegal reuse.
        assert!(CostDeclaration::default().validate_for(Some(&conspire_spec)).is_ok());
        let paid_one = CostDeclaration {
            conspire_paid: vec![ConspirePayment {
                instance_id: "front:conspire:1".into(),
                creatures: [obj(10), obj(11)],
            }],
            ..CostDeclaration::default()
        };
        assert!(paid_one.validate_for(Some(&conspire_spec)).is_ok());
        assert!(paid_one.conspire_payment("front:conspire:1").is_some());
        assert!(paid_one.conspire_payment("front:conspire:2").is_none());
        let paid_one_rt: CostDeclaration =
            serde_json::from_str(&serde_json::to_string(&paid_one).unwrap()).unwrap();
        assert_eq!(paid_one_rt, paid_one);

        let paid_two_disjoint = CostDeclaration {
            conspire_paid: vec![
                ConspirePayment {
                    instance_id: "front:conspire:1".into(),
                    creatures: [obj(10), obj(11)],
                },
                ConspirePayment {
                    instance_id: "front:conspire:2".into(),
                    creatures: [obj(12), obj(13)],
                },
            ],
            ..CostDeclaration::default()
        };
        assert!(paid_two_disjoint.validate_for(Some(&conspire_spec)).is_ok());

        let same_creature = CostDeclaration {
            conspire_paid: vec![ConspirePayment {
                instance_id: "front:conspire:1".into(),
                creatures: [obj(10), obj(10)],
            }],
            ..CostDeclaration::default()
        };
        assert!(same_creature.validate_for(Some(&conspire_spec)).is_err());

        let reused_across_instances = CostDeclaration {
            conspire_paid: vec![
                ConspirePayment {
                    instance_id: "front:conspire:1".into(),
                    creatures: [obj(10), obj(11)],
                },
                ConspirePayment {
                    instance_id: "front:conspire:2".into(),
                    creatures: [obj(11), obj(12)],
                },
            ],
            ..CostDeclaration::default()
        };
        assert!(reused_across_instances.validate_for(Some(&conspire_spec)).is_err());

        let unknown_instance = CostDeclaration {
            conspire_paid: vec![ConspirePayment {
                instance_id: "front:conspire:99".into(),
                creatures: [obj(10), obj(11)],
            }],
            ..CostDeclaration::default()
        };
        assert!(unknown_instance.validate_for(Some(&conspire_spec)).is_err());

        // Bargain spec validation, requires_v6, optional None, and source disjointness.
        let bargain_spec = CostSpec {
            bargain: Some(BargainCostSpec {
                instance_id: "front:bargain:1".into(),
                generic_reduction: 0,
            }),
            ..CostSpec::default()
        };
        assert!(bargain_spec.requires_v6());
        assert!(bargain_spec.has_bargain());
        assert!(bargain_spec.validate().is_ok());
        assert!(bargain_spec.validate_for_activation().is_err());

        let bargain_rt: CostSpec =
            serde_json::from_str(&serde_json::to_string(&bargain_spec).unwrap()).unwrap();
        assert_eq!(bargain_rt, bargain_spec);

        let empty_bargain = CostSpec {
            bargain: Some(BargainCostSpec {
                instance_id: String::new(),
                generic_reduction: 0,
            }),
            ..CostSpec::default()
        };
        assert!(empty_bargain.validate().is_err());

        let unpaid_bargain = CostDeclaration::default();
        assert!(unpaid_bargain.validate_for(Some(&bargain_spec)).is_ok());
        assert!(!unpaid_bargain.is_bargained(None, Some(&bargain_spec)));
        assert!(!unpaid_bargain.is_bargained(Some("front:bargain:1"), Some(&bargain_spec)));

        let paid_bargain = CostDeclaration {
            bargain_sacrifice: Some(obj(20)),
            ..CostDeclaration::default()
        };
        assert!(paid_bargain.validate_for(Some(&bargain_spec)).is_ok());
        assert!(paid_bargain.validate_for(None).is_err());
        assert!(paid_bargain.is_bargained(None, Some(&bargain_spec)));
        assert!(paid_bargain.is_bargained(Some("front:bargain:1"), Some(&bargain_spec)));
        assert!(!paid_bargain.is_bargained(Some("front:bargain:2"), Some(&bargain_spec)));

        let combined = CostSpec {
            objects: vec![ObjectCost::Discard],
            conspire: vec![ConspireCostSpec {
                instance_id: "front:conspire:1".into(),
            }],
            bargain: Some(BargainCostSpec {
                instance_id: "front:bargain:1".into(),
                generic_reduction: 0,
            }),
            ..CostSpec::default()
        };
        let overlap_bargain_conspire = CostDeclaration {
            objects: vec![ObjectCostChoice {
                slot: CostSlotId(0),
                occurrence: 0,
                object: obj(30),
            }],
            bargain_sacrifice: Some(obj(20)),
            conspire_paid: vec![ConspirePayment {
                instance_id: "front:conspire:1".into(),
                creatures: [obj(20), obj(21)],
            }],
            ..CostDeclaration::default()
        };
        assert!(overlap_bargain_conspire.validate_for(Some(&combined)).is_err());

        let overlap_bargain_object = CostDeclaration {
            objects: vec![ObjectCostChoice {
                slot: CostSlotId(0),
                occurrence: 0,
                object: obj(20),
            }],
            bargain_sacrifice: Some(obj(20)),
            ..CostDeclaration::default()
        };
        assert!(overlap_bargain_object.validate_for(Some(&combined)).is_err());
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
    fn cast_mode_limit_cost_spec_validates_roundtrips_and_enforces_decl_bounds() {
        for condition in [
            CastModeLimitCondition::ControlsCommander,
            CastModeLimitCondition::ControlsWizard,
        ] {
            let spec = CostSpec {
                cast_mode_limit: Some(CastModeLimitSpec { condition }),
                ..CostSpec::default()
            };
            assert!(spec.requires_v6());
            assert!(spec.has_cast_mode_limit());
            assert!(spec.validate().is_ok());
            assert!(spec.validate_for_activation().is_err());
            let encoded = serde_json::to_string(&spec).expect("serialize cast_mode_limit");
            let decoded: CostSpec =
                serde_json::from_str(&encoded).expect("deserialize cast_mode_limit");
            assert_eq!(decoded, spec);

            let one = CostDeclaration {
                declared_modes: vec![ModeId(0)],
                ..CostDeclaration::default()
            };
            let two = CostDeclaration {
                declared_modes: vec![ModeId(0), ModeId(1)],
                ..CostDeclaration::default()
            };
            let three = CostDeclaration {
                declared_modes: vec![ModeId(0), ModeId(1), ModeId(2)],
                ..CostDeclaration::default()
            };
            let dup = CostDeclaration {
                declared_modes: vec![ModeId(1), ModeId(1)],
                ..CostDeclaration::default()
            };
            assert!(one.validate_for(Some(&spec)).is_ok());
            assert!(two.validate_for(Some(&spec)).is_ok());
            assert!(three.validate_for(Some(&spec)).is_err());
            assert!(dup.validate_for(Some(&spec)).is_err());
        }

        let conflict = CostSpec {
            cast_mode_limit: Some(CastModeLimitSpec {
                condition: CastModeLimitCondition::ControlsCommander,
            }),
            entwine: Some(EntwineCostSpec {
                mode_ids: vec![ModeId(0), ModeId(1)],
                mana: ManaCost {
                    generic: 1,
                    colored: [0; 6],
                },
            }),
            ..CostSpec::default()
        };
        assert!(conflict.validate().is_err());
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
    fn discard_squad_needs_ordered_distinct_payments_for_every_repetition() {
        let slot = CostSlotId(0);
        let mut spec = CostSpec {
            addons: vec![RepeatableAddon { slot, mana: ManaCost { generic:1, colored:[0;6] } }],
            paid_entry_copy: Some(PaidEntryCopyCostSpec {
                instance_id:"squad-test".into(), keyword:PaidEntryCopyKeyword::SquadWithDiscard, slot,
            }),
            ..Default::default()
        };
        spec.validate().unwrap();
        let mut decl = CostDeclaration {
            addons: vec![DeclaredAddon { slot, repetitions:0 }], ..Default::default()
        };
        decl.validate_for(Some(&spec)).unwrap();
        decl.addons[0].repetitions = 2;
        assert!(decl.validate_for(Some(&spec)).is_err());
        decl.objects = vec![ObjectCostChoice { slot, occurrence:0, object:obj(2) },
            ObjectCostChoice { slot, occurrence:1, object:obj(3) }];
        decl.validate_for(Some(&spec)).unwrap();
        decl.objects[1].object = obj(2);
        assert!(decl.validate_for(Some(&spec)).is_err());
        decl.objects[1].object = obj(3);
        decl.objects[1].occurrence = 0;
        assert!(decl.validate_for(Some(&spec)).is_err());
        spec.addons[0].mana.generic = 2;
        assert!(spec.validate().is_err());
    }

    #[test]
    fn paid_entry_copy_spec_validates_offspring_and_squad_caps() {
        let make_spec = |keyword: PaidEntryCopyKeyword| CostSpec {
            addons: vec![RepeatableAddon {
                slot: CostSlotId(0),
                mana: ManaCost {
                    generic: 1,
                    colored: [0, 0, 0, 1, 0, 0],
                },
            }],
            paid_entry_copy: Some(PaidEntryCopyCostSpec {
                instance_id: "front:n1".into(),
                keyword,
                slot: CostSlotId(0),
            }),
            ..CostSpec::default()
        };
        let offspring = make_spec(PaidEntryCopyKeyword::Offspring);
        assert!(offspring.has_paid_entry_copy());
        assert!(offspring.requires_v6());
        assert!(offspring.validate().is_ok());
        assert!(offspring.validate_for_activation().is_err());
        let rt: CostSpec =
            serde_json::from_str(&serde_json::to_string(&offspring).unwrap()).unwrap();
        assert_eq!(rt, offspring);

        let decl = |repetitions: u32| CostDeclaration {
            addons: vec![DeclaredAddon {
                slot: CostSlotId(0),
                repetitions,
            }],
            ..CostDeclaration::default()
        };
        assert!(decl(0).validate_for(Some(&offspring)).is_ok());
        assert!(decl(1).validate_for(Some(&offspring)).is_ok());
        assert!(decl(2).validate_for(Some(&offspring)).is_err());

        let squad = make_spec(PaidEntryCopyKeyword::Squad);
        assert!(squad.validate().is_ok());
        assert!(decl(0).validate_for(Some(&squad)).is_ok());
        assert!(decl(1).validate_for(Some(&squad)).is_ok());
        assert!(decl(3).validate_for(Some(&squad)).is_ok());

        let orphan = CostSpec {
            paid_entry_copy: Some(PaidEntryCopyCostSpec {
                instance_id: "front:n1".into(),
                keyword: PaidEntryCopyKeyword::Squad,
                slot: CostSlotId(0),
            }),
            ..CostSpec::default()
        };
        assert!(orphan.validate().is_err());

        let blank_id = CostSpec {
            addons: vec![RepeatableAddon {
                slot: CostSlotId(0),
                mana: ManaCost {
                    generic: 2,
                    colored: [0; 6],
                },
            }],
            paid_entry_copy: Some(PaidEntryCopyCostSpec {
                instance_id: "   ".into(),
                keyword: PaidEntryCopyKeyword::Offspring,
                slot: CostSlotId(0),
            }),
            ..CostSpec::default()
        };
        assert!(blank_id.validate().is_err());

        let legacy: CostSpec = serde_json::from_str(r#"{"x_units":1}"#).unwrap();
        assert!(legacy.paid_entry_copy.is_none());
    }

    #[test]
    fn casualty_cost_spec_and_declaration_validate_roundtrip_and_disjointness() {
        let obj = |id: u64| ObjectRef {
            id: crate::game::state::ObjectId(id),
            incarnation: 1,
        };
        let casualty_spec = CostSpec {
            x_units: 1,
            casualty: vec![
                CasualtyCostSpec {
                    instance_id: "front:casualty:line:1".into(),
                    minimum_power: 3,
                },
                CasualtyCostSpec {
                    instance_id: "front:casualty:line:2".into(),
                    minimum_power: 1,
                },
            ],
            ..CostSpec::default()
        };
        assert!(casualty_spec.requires_v6());
        assert!(casualty_spec.has_casualty());
        assert!(casualty_spec.validate().is_ok());
        assert!(casualty_spec.validate_for_activation().is_err());

        let rt: CostSpec =
            serde_json::from_str(&serde_json::to_string(&casualty_spec).unwrap()).unwrap();
        assert_eq!(rt, casualty_spec);

        let zero_power = CostSpec {
            casualty: vec![CasualtyCostSpec {
                instance_id: "front:casualty:line:1".into(),
                minimum_power: 0,
            }],
            ..CostSpec::default()
        };
        assert!(zero_power.validate().is_err());

        let empty_id = CostSpec {
            casualty: vec![CasualtyCostSpec {
                instance_id: String::new(),
                minimum_power: 1,
            }],
            ..CostSpec::default()
        };
        assert!(empty_id.validate().is_err());

        let dup_id = CostSpec {
            casualty: vec![
                CasualtyCostSpec {
                    instance_id: "front:casualty:line:1".into(),
                    minimum_power: 1,
                },
                CasualtyCostSpec {
                    instance_id: "front:casualty:line:1".into(),
                    minimum_power: 2,
                },
            ],
            ..CostSpec::default()
        };
        assert!(dup_id.validate().is_err());

        let unpaid = CostDeclaration {
            announced_x: Some(2),
            ..CostDeclaration::default()
        };
        assert!(unpaid.validate_for(Some(&casualty_spec)).is_ok());
        assert!(unpaid.casualty_payment("front:casualty:line:1").is_none());

        let paid_one = CostDeclaration {
            announced_x: Some(2),
            casualty_paid: vec![CasualtyPayment {
                instance_id: "front:casualty:line:1".into(),
                creature: obj(41),
            }],
            ..CostDeclaration::default()
        };
        assert!(paid_one.validate_for(Some(&casualty_spec)).is_ok());
        assert!(paid_one.validate_for(None).is_err());
        assert!(paid_one.casualty_payment("front:casualty:line:1").is_some());
        let paid_rt: CostDeclaration =
            serde_json::from_str(&serde_json::to_string(&paid_one).unwrap()).unwrap();
        assert_eq!(paid_rt, paid_one);

        let unknown_instance = CostDeclaration {
            announced_x: Some(0),
            casualty_paid: vec![CasualtyPayment {
                instance_id: "front:casualty:line:99".into(),
                creature: obj(41),
            }],
            ..CostDeclaration::default()
        };
        assert!(unknown_instance.validate_for(Some(&casualty_spec)).is_err());

        let reused_creature = CostDeclaration {
            announced_x: Some(0),
            casualty_paid: vec![
                CasualtyPayment {
                    instance_id: "front:casualty:line:1".into(),
                    creature: obj(41),
                },
                CasualtyPayment {
                    instance_id: "front:casualty:line:2".into(),
                    creature: obj(41),
                },
            ],
            ..CostDeclaration::default()
        };
        assert!(reused_creature.validate_for(Some(&casualty_spec)).is_err());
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
        assert!(CostSpec { random_discard: 1, ..Default::default() }.validate().is_ok());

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
    fn announced_x_bounds_are_scoped_to_their_price_kind() {
        let activation = CostSpec {
            x_units: 1,
            x_min: 1,
            ..CostSpec::default()
        };
        assert!(activation.validate_for_activation().is_ok());
        assert!(activation.validate().is_err());
        assert!(activation.requires_v6());
        for x in [0, 1, 2] {
            let declaration = CostDeclaration {
                announced_x: Some(x),
                ..CostDeclaration::default()
            };
            assert_eq!(declaration.validate_for(Some(&activation)).is_ok(), x >= 1);
        }
        let spell = CostSpec {
            x_units: 1,
            x_limit: Some(AnnouncedXLimit::PlayersInGame),
            ..CostSpec::default()
        };
        assert!(spell.validate().is_ok());
        assert!(spell.validate_for_activation().is_err());
        assert!(spell.requires_v6());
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
        for types_any in [vec![], vec![CardType::Land], vec![CardType::Creature, CardType::Land]] {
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
