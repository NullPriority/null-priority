//! Closed battlefield activation costs and mana production.

use serde::{Deserialize, Serialize};

use super::activation_requirements::ActivationRequirements;
use super::cost::CostSpec;
use super::{ManaColor, ManaCost};

pub type ManaBundle = [u32; 6];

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
    #[default]
    BattlefieldController,
    CyclingHand,
    OwnGraveyard,
}

impl ActivationAccess {
    fn is_battlefield(&self) -> bool {
        *self == Self::BattlefieldController
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ManaSpendRestriction {
    CreatureSpellOnly,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ActivationTiming {
    Priority,
    Sorcery,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ActivationCost {
    pub mana: ManaCost,
    pub tap_source: bool,
    pub sacrifice_source: bool,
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
    ChosenColor,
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
}

impl ActivationCost {
    pub fn reserves_source(self) -> bool {
        self.tap_source || self.sacrifice_source
    }

    pub fn costs_mana(self) -> bool {
        self.mana.generic > 0 || self.mana.colored.iter().any(|&amount| amount != 0)
    }
}

impl ActivationSpec {
    pub(crate) fn from_v1(output: ManaColor) -> Self {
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
                sacrifice_source: false,
            },
            result: ActivationResult::Mana(ManaOutput::FixedBundle(bundle)),
            spend_restriction: None,
            requirements: ActivationRequirements::default(),
        }
    }

    pub fn validate(&self, supplemental: Option<&CostSpec>) -> Result<(), &'static str> {
        self.requirements
            .validate()
            .map_err(|_| "invalid activation requirements")?;
        if self.access != ActivationAccess::BattlefieldController {
            return if self.timing == ActivationTiming::Priority
                && self.result == ActivationResult::Stack
                && !self.cost.tap_source
                && !self.cost.sacrifice_source
                && self.cost.costs_mana()
                && self.spend_restriction.is_none()
                && self.requirements.is_empty()
                && supplemental.is_none()
            {
                Ok(())
            } else {
                Err("Other-zone activation requires its exact fixed stack-ability mana price")
            };
        }
        if supplemental.is_some_and(|cost| {
            cost.objects.is_empty() || cost.x_units != 0 || cost.kicker.is_some()
        }) || !matches!(self.result, ActivationResult::Stack)
            && (supplemental.is_some() || !self.requirements.is_empty())
        {
            return Err(
                "Supplemental activation prices require an ordinary authored stack ability",
            );
        }
        if self.spend_restriction.is_some()
            && (self.timing != ActivationTiming::Priority
                || !self.cost.tap_source
                || self.cost.sacrifice_source
                || self.cost.costs_mana()
                || !matches!(&self.result, ActivationResult::Mana(ManaOutput::OneFrom(
                    ManaColorDomain::FixedColors(colors)
                )) if colors.as_slice() == &ManaColor::ALL[..5]))
        {
            return Err(
                "Restricted mana requires the exact unpriced five-color creature-only tap domain",
            );
        }
        match &self.result {
            ActivationResult::Stack
                if self.cost.costs_mana()
                    || self.cost.reserves_source()
                    || supplemental.is_some()
                    || self.requirements.source_counter.is_some()
                    || !self.requirements.price_options.is_empty() =>
            {
                Ok(())
            }
            // The whole-card validator binds this to exact ordinary Equip.
            ActivationResult::Stack if self.timing == ActivationTiming::Sorcery => Ok(()),
            ActivationResult::Stack => Err("unsupported activation with no payable cost"),
            ActivationResult::Mana(output) if self.is_tap_sacrifice_mana() => output.validate(),
            ActivationResult::Mana(output)
                if self.timing == ActivationTiming::Priority
                    && self.cost.tap_source
                    && !self.cost.sacrifice_source
                    && !self.cost.costs_mana() =>
            {
                output.validate()
            }
            ActivationResult::Mana(output) if self.timing == ActivationTiming::Priority => {
                super::cost::validate_priced_mana_input(self.cost, output)
                    .map_err(|_| "unsupported mana activation cost")?;
                output.validate()
            }
            ActivationResult::Mana(_) => Err("unsupported mana activation cost"),
        }
    }

    pub fn is_tap_sacrifice_mana(&self) -> bool {
        self.access == ActivationAccess::BattlefieldController
            && self.timing == ActivationTiming::Priority
            && self.cost.tap_source
            && self.cost.sacrifice_source
            && !self.cost.costs_mana()
            && self.spend_restriction.is_none()
            && matches!(&self.result,
                ActivationResult::Mana(ManaOutput::OneFrom(ManaColorDomain::FixedColors(colors)))
                if colors.as_slice() == &ManaColor::ALL[..5])
    }
}

impl ManaOutput {
    fn validate(&self) -> Result<(), &'static str> {
        match self {
            Self::FixedBundle(bundle) if bundle.iter().any(|&amount| amount > 0) => Ok(()),
            Self::OneFrom(ManaColorDomain::FixedColors(colors))
                if colors.len() >= 2 && colors.windows(2).all(|pair| pair[0] < pair[1]) =>
            {
                Ok(())
            }
            Self::OneFrom(ManaColorDomain::CommanderIdentity) => Ok(()),
            Self::ChosenColor => Ok(()),
            _ => Err("invalid fixed mana output or color domain"),
        }
    }

    pub(crate) fn unit_alternatives(&self) -> bool {
        match self {
            Self::FixedBundle(bundle) => {
                bundle
                    .iter()
                    .map(|&quantity| u64::from(quantity))
                    .sum::<u64>()
                    == 1
            }
            Self::OneFrom(_) | Self::ChosenColor => true,
        }
    }
}
