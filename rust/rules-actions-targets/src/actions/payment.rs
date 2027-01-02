//! Minimal shared payment quote DTOs and selection helpers used across
//! `actions.rs`, `declaration.rs`, `grouped_targets.rs`, `modal_targets.rs`, and `targets.rs`.

pub use np_rules_state_data::actions::payment::QuotedManaPrice;

use serde::{Deserialize, Serialize};

use crate::artifacts::ManaCost;
use crate::state::ManaPool;
use crate::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection};

pub const PAYMENT: &str = "payment";
pub const MANA_SOURCES: &str = "mana_sources";

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PaymentQuote {
    pub next: Vec<ChoiceSlot>,
    pub can_finish: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub price: Option<QuotedManaPrice>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub updates: Vec<QuoteDomainUpdate>,
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct QuoteDomainUpdate {
    pub slot: String,
    pub domain: QuotedSlotDomain,
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum QuotedSlotDomain {
    Unchanged,
    Inactive,
    Constrained {
        min: u16,
        max: u16,
        options: Vec<ChoiceValue>,
    },
}

impl QuoteDomainUpdate {
    pub fn constrained(slot: &ChoiceSlot) -> Self {
        Self {
            slot: slot.id.clone(),
            domain: QuotedSlotDomain::Constrained {
                min: slot.min,
                max: slot.max,
                options: slot.options.clone(),
            },
        }
    }

    pub fn inactive(slot: String) -> Self {
        Self {
            slot,
            domain: QuotedSlotDomain::Inactive,
        }
    }
}

/// Pure price accumulator used by `declaration.rs` and `actions.rs`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct Price {
    pub generic: i64,
    pub fixed: [i64; 6],
    pub snow: i64,
}

impl Price {
    pub fn new(mana: &ManaCost, prior_command_casts: u32) -> Self {
        Self {
            generic: i64::from(mana.generic)
                .saturating_add(2i64.saturating_mul(i64::from(prior_command_casts))),
            fixed: mana.colored.map(i64::from),
            snow: 0,
        }
    }

    pub fn with_snow(self, snow: u16) -> Self {
        Self {
            snow: self.snow.saturating_add(i64::from(snow)),
            ..self
        }
    }

    pub fn snow(self) -> i64 {
        self.snow
    }

    pub fn apply_discount(
        self,
        generic_reduction: i64,
        colored_reduction: [u32; 6],
    ) -> Result<Self, Error> {
        if generic_reduction < 0 {
            return Err(invalid_selection("Cost reduction cannot be negative"));
        }
        let generic = self
            .generic
            .checked_sub(generic_reduction)
            .filter(|&remaining| remaining >= 0)
            .ok_or_else(|| {
                invalid_selection("Payment discount exceeds the remaining generic mana cost")
            })?;
        let mut fixed = self.fixed;
        for color in 0..6 {
            let cut = i64::from(colored_reduction[color]);
            fixed[color] = fixed[color]
                .checked_sub(cut)
                .filter(|&remaining| remaining >= 0)
                .ok_or_else(|| {
                    invalid_selection("Colored payment discount exceeds the required colored mana")
                })?;
        }
        Ok(Self {
            generic,
            fixed,
            snow: self.snow,
        })
    }

    pub fn adjust_colors(mut self, delta: [i64; 5]) -> Self {
        for (pip, change) in self.fixed.iter_mut().zip(delta) {
            *pip = pip.saturating_add(change);
        }
        self
    }

    pub fn reduce_offering(mut self, credit: ManaCost) -> Self {
        let mut generic = i64::from(credit.generic);
        for (pip, reduction) in self.fixed.iter_mut().zip(credit.colored) {
            let available = i64::from(reduction);
            let matched = available.min((*pip).max(0));
            *pip -= matched;
            generic += available - matched;
        }
        self.reduce_generic(generic)
    }

    pub fn reduce_generic(self, reduction: i64) -> Self {
        Self {
            generic: self.generic.saturating_sub(reduction.max(0)),
            fixed: self.fixed.map(|value| value.max(0)),
            ..self
        }
    }

    pub fn add_generic(self, amount: i64) -> Self {
        Self {
            generic: self.generic.saturating_add(amount.max(0)),
            ..self
        }
    }

    pub fn add_fixed(self, added: &ManaCost) -> Self {
        self.add_repetitions(added, 1)
    }

    pub fn add_repetitions(self, added: &ManaCost, repetitions: u32) -> Self {
        let repetitions = i64::from(repetitions);
        Self {
            generic: self
                .generic
                .saturating_add(i64::from(added.generic).saturating_mul(repetitions)),
            fixed: std::array::from_fn(|index| {
                self.fixed[index]
                    .saturating_add(i64::from(added.colored[index]).saturating_mul(repetitions))
            }),
            snow: self.snow,
        }
    }

    pub fn advice(self) -> (ManaPool, u64) {
        let colored = self
            .fixed
            .map(|value| u32::try_from(value.max(0)).unwrap_or(u32::MAX));
        let generic = u64::try_from(self.generic.max(0).saturating_add(self.snow.max(0))).unwrap_or(0);
        (colored, generic)
    }
}

pub fn single_number(
    selection: &Selection,
    slot: &str,
    detail: &str,
) -> Result<Option<u32>, Error> {
    match super::choice_values(selection, slot) {
        [] => Ok(None),
        [ChoiceValue::Number { value }] => Ok(Some(*value)),
        _ => Err(invalid_selection(detail)),
    }
}

pub fn invalid_selection(message: impl Into<String>) -> Error {
    Error::new(ErrorCode::InvalidSelection, message)
}

pub fn number_range_slot(
    id: String,
    min: u16,
    minimum: u32,
    maximum: u32,
    suggested: Option<u32>,
) -> ChoiceSlot {
    ChoiceSlot {
        id,
        min,
        max: 1,
        options: vec![ChoiceValue::NumberRange {
            minimum,
            maximum,
            suggested,
        }],
    }
}
