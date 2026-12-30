//! Bounds, intent and exact payment for admitted fixed tap-for-one sources.

use std::collections::BTreeSet;

use crate::mana_search::{Pool, ordinary_mana_payment, select_unit_sources};

use super::choice_values;
use crate::game::artifacts::{AbilityId, ManaColor, ManaCost};
use crate::game::state::{ManaPool, ObjectRef};
use crate::game::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection};

pub(super) const PAYMENT: &str = "payment";
pub(super) const MANA_SOURCES: &str = "mana_sources";
const AUTO: &str = "auto";
const MANUAL: &str = "manual";
const SPEND: [&str; 6] = [
    "spend_w", "spend_u", "spend_b", "spend_r", "spend_g", "spend_c",
];

#[derive(Clone, Debug, Eq, PartialEq)]
pub(super) struct FundingSource {
    pub(super) object: ObjectRef,
    pub(super) ability: AbilityId,
    pub(super) color: ManaColor,
}

impl FundingSource {
    fn choice(&self) -> ChoiceValue {
        ChoiceValue::ManaSource {
            source: self.object,
            ability: self.ability.clone(),
        }
    }
}

#[derive(Clone, Copy, Debug)]
pub(super) struct Price {
    generic: i64,
    fixed: Pool,
}

impl Price {
    pub(super) fn new(mana: &ManaCost, prior_command_casts: u32) -> Self {
        Self {
            generic: i64::from(mana.generic) + 2 * i64::from(prior_command_casts),
            fixed: mana.colored.map(i64::from),
        }
    }

    fn total(self) -> i64 {
        self.fixed.iter().sum::<i64>() + self.generic
    }
}

#[derive(Debug)]
pub(super) struct PaymentPlan {
    pub(super) sources: Vec<FundingSource>,
    pub(super) remaining: ManaPool,
    pub(super) spent: ManaPool,
}

/// A single source contributes exactly one fixed unit in the admitted family.
/// Compute the maximum once per priority read; availability is quoted for
/// each spell without enumerating its payment combinations.
pub(super) fn potential_pool(pool: ManaPool, sources: &[FundingSource]) -> ManaPool {
    let mut potential = pool;
    for source in sources {
        let amount = &mut potential[source.color.index()];
        *amount = amount.saturating_add(1);
    }
    potential
}

pub(super) fn payable(potential: ManaPool, price: Price) -> bool {
    ordinary_mana_payment(potential.map(i64::from), price.fixed, price.generic, None).is_some()
}

pub(super) fn payment_slots(
    price: Price,
    potential: ManaPool,
    funding: &[FundingSource],
) -> Result<Vec<ChoiceSlot>, Error> {
    if price.total() == 0 {
        return Ok(Vec::new());
    }

    let mut slots = vec![ChoiceSlot {
        id: PAYMENT.into(),
        min: 0,
        max: 1,
        options: vec![
            ChoiceValue::Option { id: AUTO.into() },
            ChoiceValue::Option { id: MANUAL.into() },
        ],
    }];
    if !funding.is_empty() {
        slots.push(ChoiceSlot {
            id: MANA_SOURCES.into(),
            min: 0,
            max: u16::try_from(funding.len()).map_err(|_| {
                Error::new(
                    ErrorCode::UnsupportedCapability,
                    "too many simultaneous mana sources",
                )
            })?,
            options: funding.iter().map(FundingSource::choice).collect(),
        });
    }

    for (index, slot) in SPEND.iter().enumerate() {
        let minimum = price.fixed[index] as u32;
        let maximum = i64::from(potential[index]).min(price.fixed[index] + price.generic) as u32;
        if maximum > minimum {
            slots.push(ChoiceSlot {
                id: (*slot).into(),
                min: 0,
                max: 1,
                options: vec![ChoiceValue::NumberRange {
                    minimum,
                    maximum,
                    suggested: None,
                }],
            });
        }
    }
    Ok(slots)
}

fn manual_sources(
    offered: &[FundingSource],
    selected: &[ChoiceValue],
) -> Result<Vec<usize>, Error> {
    let mut seen = BTreeSet::new();
    let mut indices = Vec::with_capacity(selected.len());
    for value in selected {
        let ChoiceValue::ManaSource { source, ability } = value else {
            return Err(Error::new(
                ErrorCode::InvalidSelection,
                "expected a mana source ability",
            ));
        };
        let index = offered
            .iter()
            .position(|entry| entry.object == *source && entry.ability == *ability)
            .ok_or_else(|| {
                Error::new(
                    ErrorCode::IllegalAction,
                    "the selected mana source is no longer usable",
                )
            })?;
        if !seen.insert(index) {
            return Err(Error::new(
                ErrorCode::InvalidSelection,
                "a mana source can only be tapped once",
            ));
        }
        indices.push(index);
    }
    Ok(indices)
}

fn exact_payment(price: Price, selection: &Selection) -> Result<Option<Pool>, Error> {
    let mut explicit = None;
    for (index, slot) in SPEND.iter().enumerate() {
        match choice_values(selection, slot) {
            [] => {}
            [ChoiceValue::Number { value }] => {
                explicit.get_or_insert(price.fixed)[index] = i64::from(*value);
            }
            _ => {
                return Err(Error::new(
                    ErrorCode::InvalidSelection,
                    "expected one numeric spend amount",
                ));
            }
        }
    }
    Ok(explicit)
}

fn payment_pool(pool: Pool) -> Result<ManaPool, Error> {
    let mut converted = [0; 6];
    for (destination, quantity) in converted.iter_mut().zip(pool) {
        *destination = u32::try_from(quantity)
            .map_err(|_| Error::new(ErrorCode::InvalidState, "mana pool quantity overflow"))?;
    }
    Ok(converted)
}

pub(super) fn plan(
    starting: ManaPool,
    price: Price,
    funding: &[FundingSource],
    selection: &Selection,
) -> Result<PaymentPlan, Error> {
    let manual = match choice_values(selection, PAYMENT) {
        [] => false,
        [ChoiceValue::Option { id }] if id == AUTO => false,
        [ChoiceValue::Option { id }] if id == MANUAL => true,
        _ => {
            return Err(Error::new(
                ErrorCode::InvalidSelection,
                "expected an offered payment method",
            ));
        }
    };
    let source_choices = choice_values(selection, MANA_SOURCES);
    let explicit = exact_payment(price, selection)?;
    let mut pool = starting.map(i64::from);
    let indices = if manual {
        manual_sources(funding, source_choices)?
    } else {
        if !source_choices.is_empty() || explicit.is_some() {
            return Err(Error::new(
                ErrorCode::InvalidSelection,
                "explicit spend or mana sources require manual payment",
            ));
        }
        let mut headroom = starting.map(|quantity| u32::MAX - quantity);
        let eligible: Vec<_> = funding
            .iter()
            .enumerate()
            .filter_map(|(index, source)| {
                let color = source.color.index();
                let capacity = &mut headroom[color];
                if *capacity == 0 {
                    return None;
                }
                *capacity -= 1;
                Some((index, color))
            })
            .collect();
        let colors: Vec<_> = eligible.iter().map(|&(_, color)| color).collect();
        select_unit_sources(&colors, pool, price.fixed, [0; 6], price.total())
            .ok_or_else(|| Error::new(ErrorCode::IllegalAction, "not enough mana for the spell"))?
            .into_iter()
            .map(|choice| eligible[choice].0)
            .collect()
    };

    let mut sources = Vec::with_capacity(indices.len());
    for index in indices {
        let source = &funding[index];
        let quantity = &mut pool[source.color.index()];
        *quantity += 1;
        if *quantity > i64::from(u32::MAX) {
            return Err(Error::new(
                ErrorCode::InvalidSelection,
                "selected mana sources overflow the mana pool",
            ));
        }
        sources.push(source.clone());
    }

    let (remaining, spent) = ordinary_mana_payment(pool, price.fixed, price.generic, explicit)
        .ok_or_else(|| {
            Error::new(
                ErrorCode::InvalidSelection,
                "the payment does not cover the spell's exact cost",
            )
        })?;
    Ok(PaymentPlan {
        sources,
        remaining: payment_pool(remaining)?,
        spent: payment_pool(spent)?,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    use crate::game::state::ObjectId;
    use crate::game::wire::ChoiceInput;

    fn source(id: u64, color: ManaColor) -> FundingSource {
        FundingSource {
            object: ObjectRef {
                id: ObjectId(id),
                incarnation: 1,
            },
            ability: format!("fixture-mana-{id}"),
            color,
        }
    }

    fn red_and_generic(generic: u16) -> Price {
        Price::new(
            &ManaCost {
                generic,
                colored: [0, 0, 0, 1, 0, 0],
            },
            0,
        )
    }

    fn manual(selected: Vec<ChoiceValue>) -> Selection {
        Selection {
            choices: vec![
                ChoiceInput {
                    slot: PAYMENT.into(),
                    values: vec![ChoiceValue::Option { id: MANUAL.into() }],
                },
                ChoiceInput {
                    slot: MANA_SOURCES.into(),
                    values: selected,
                },
            ],
        }
    }

    #[test]
    fn auto_selects_the_required_color_and_only_enough_sources() {
        let sources = [
            source(1, ManaColor::Blue),
            source(2, ManaColor::Red),
            source(3, ManaColor::Green),
        ];
        let resolved = plan([0; 6], red_and_generic(1), &sources, &Selection::default()).unwrap();
        assert_eq!(resolved.sources, [sources[0].clone(), sources[1].clone()]);
        assert_eq!(resolved.spent, [0, 1, 0, 1, 0, 0]);
        assert_eq!(resolved.remaining, [0; 6]);

        let pool = [0, 0, 0, 2, 0, 0];
        let resolved = plan(pool, red_and_generic(1), &sources, &Selection::default()).unwrap();
        assert!(resolved.sources.is_empty());
        assert_eq!(resolved.spent, pool);
    }

    #[test]
    fn manual_order_and_spend_are_explicit_and_require_exact_payment() {
        let sources = [source(1, ManaColor::Blue), source(2, ManaColor::Red)];
        let mut selection = manual(vec![sources[1].choice(), sources[0].choice()]);
        selection.choices.push(ChoiceInput {
            slot: "spend_b".into(),
            values: vec![ChoiceValue::Number { value: 1 }],
        });
        let pool = [0, 0, 1, 0, 0, 0];
        let resolved = plan(pool, red_and_generic(1), &sources, &selection).unwrap();
        assert_eq!(resolved.sources, [sources[1].clone(), sources[0].clone()]);
        assert_eq!(resolved.spent, [0, 0, 1, 1, 0, 0]);
        assert_eq!(resolved.remaining, [0, 1, 0, 0, 0, 0]);

        selection.choices[2].values = vec![ChoiceValue::Number { value: 0 }];
        assert!(plan(pool, red_and_generic(1), &sources, &selection).is_err());
        selection.choices[2].values = vec![ChoiceValue::Number { value: 2 }];
        assert!(plan(pool, red_and_generic(1), &sources, &selection).is_err());
    }

    #[test]
    fn duplicate_or_wrong_color_funding_cannot_pay() {
        let sources = [source(1, ManaColor::Blue), source(2, ManaColor::Red)];
        let duplicate = manual(vec![sources[1].choice(), sources[1].choice()]);
        let short = manual(vec![sources[0].choice()]);
        assert!(plan([0; 6], red_and_generic(1), &sources, &duplicate).is_err());
        assert!(plan([0; 6], red_and_generic(0), &sources, &short).is_err());
        assert!(!payable(
            potential_pool([0; 6], &sources[..1]),
            red_and_generic(0)
        ));
    }

    #[test]
    fn manual_quote_keeps_large_legal_color_domain_compact() {
        let price = Price::new(
            &ManaCost {
                generic: 1,
                colored: [0; 6],
            },
            2_000_000_000,
        );
        let pool = [4_000_000_001, 0, 0, 0, 0, 0];
        assert!(payable(pool, price));
        let slots = payment_slots(price, pool, &[]).unwrap();
        assert_eq!(slots.len(), 2);
        assert_eq!(
            slots[1].options,
            vec![ChoiceValue::NumberRange {
                minimum: 0,
                maximum: 4_000_000_001,
                suggested: None
            }]
        );
    }
}
