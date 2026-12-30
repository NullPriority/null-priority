//! Closed battlefield activation costs and mana production.

use serde::{Deserialize, Serialize};

use super::activation_requirements::ActivationRequirements;
use super::cost::CostSpec;
use super::quantity::QueryQuantity;
use super::{ManaColor, ManaCost};

pub type ManaBundle = [u32; 6];

fn is_zero(value: &u32) -> bool {
    *value == 0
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
    #[default]
    BattlefieldController,
    CyclingHand,
    OwnGraveyard,
    GraveyardOwner,
    ExileOwner,
    HandOwner,
}

impl ActivationAccess {
    fn is_battlefield(&self) -> bool {
        *self == Self::BattlefieldController
    }

    pub const fn is_owner_zone_v6(self) -> bool {
        matches!(self, Self::GraveyardOwner | Self::ExileOwner | Self::HandOwner)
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
    #[serde(default, skip_serializing_if = "is_zero")]
    pub life_payment: u32,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub loyalty_delta: Option<i32>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub crew_power: Option<u32>,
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
    Quantity { quantity: QueryQuantity },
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

    pub const fn has_non_mana_payment(self) -> bool {
        self.life_payment > 0 || self.loyalty_delta.is_some() || self.crew_power.is_some()
    }

    pub const fn requires_v6(self) -> bool {
        self.has_non_mana_payment()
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
                life_payment: 0,
                loyalty_delta: None,
                crew_power: None,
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
        if self.cost.crew_power == Some(0) {
            return Err("crew power requirement must be positive");
        }
        if self.cost.loyalty_delta.is_some()
            && (self.access != ActivationAccess::BattlefieldController
                || self.timing != ActivationTiming::Sorcery
                || self.result != ActivationResult::Stack
                || self.cost.crew_power.is_some())
        {
            return Err("loyalty activation requires a battlefield sorcery stack ability");
        }
        if self.cost.crew_power.is_some()
            && (self.access != ActivationAccess::BattlefieldController
                || self.result != ActivationResult::Stack
                || self.cost.reserves_source()
                || self.cost.costs_mana())
        {
            return Err("crew activation requires a battlefield stack ability without tap, sacrifice or mana cost");
        }
        if self.access != ActivationAccess::BattlefieldController {
            let valid_price = if self.access.is_owner_zone_v6() {
                self.cost.costs_mana() || self.cost.life_payment > 0
            } else {
                self.timing == ActivationTiming::Priority
                    && self.cost.costs_mana()
                    && !self.cost.has_non_mana_payment()
            };
            return if valid_price
                && self.result == ActivationResult::Stack
                && !self.cost.reserves_source()
                && self.cost.loyalty_delta.is_none()
                && self.cost.crew_power.is_none()
                && self.spend_restriction.is_none()
                && self.requirements.is_empty()
                && supplemental.is_none()
            {
                Ok(())
            } else {
                Err("Other-zone activation requires its exact fixed stack-ability price")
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
                    || self.cost.has_non_mana_payment()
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
    pub const fn requires_v6(&self) -> bool {
        matches!(self, Self::Quantity { .. })
    }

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
            Self::Quantity { quantity } => quantity
                .validate()
                .map_err(|_| "invalid dynamic mana quantity"),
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
            Self::Quantity { .. } => false,
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::ObjectPredicate;
    use crate::game::artifacts::quantity::{QueryDomain, QueryReduction};
    use crate::game::state::Zone;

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
            sacrifice_source: false,
            life_payment: 0,
            loyalty_delta: None,
            crew_power: None,
        }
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
}
