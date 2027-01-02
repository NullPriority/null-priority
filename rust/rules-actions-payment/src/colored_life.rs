//! Optional life-priced reductions are selected before paying the frozen spell price.

#[allow(unused_imports)]
use crate::game::ext_prelude::*;

pub use np_rules_state_data::actions::colored_life::{Authority, Payment};

use crate::game::actions::cast_costs::CastQuote;
use crate::game::actions::payment::Price;
use crate::game::artifacts::{AbilityId, AbilityKind, Catalog, CastCostModifier, ManaColor};
use crate::game::events::{self, EventError, EventId, EventKind};
use crate::game::state::{ObjectRef, SeatId, State, Zone};
use crate::game::wire::{ChoiceSlot, ChoiceValue, Error, Selection};
use crate::host::ActionsPaymentHost;
use serde::{Deserialize, Serialize};

const LIFE_PER_SOURCE: u32 = 2;
const SLOT_PREFIX: &str = "colored_life_";


pub fn is_slot(id: &str) -> bool {
    id.starts_with(SLOT_PREFIX)
}

fn slot_id(index: usize) -> String {
    format!("{SLOT_PREFIX}{index}")
}

pub struct Plan(Vec<Authority>);

impl Plan {
    pub fn read(
        host: &dyn ActionsPaymentHost,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        quote: &CastQuote<'_>,
        selection: &Selection,
    ) -> Result<Self, Error> {
        let mut chosen = Vec::new();
        for (index, authority) in quote.colored_life_sources.iter().enumerate() {
            match crate::game::actions::choice_values(selection, &slot_id(index)) {
                [] => {}
                [ChoiceValue::CostObject { object }] if *object == authority.source => {
                    chosen.push(authority.clone());
                }
                _ => return Err(crate::game::actions::reject("Life reduction choice lacks its active source")),
            }
        }
        if selection.choices.iter().any(|input| {
            input.slot.starts_with(SLOT_PREFIX)
                && !quote.colored_life_sources.iter().enumerate()
                    .any(|(index, _)| input.slot == slot_id(index))
        }) {
            return Err(crate::game::actions::reject("An unoffered life reduction was selected"));
        }
        if !host.can_pay_life_with_catalog(state, catalog, actor, life_amount(chosen.len())?)? {
            return Err(crate::game::actions::reject("Insufficient life for the announced colored reductions"));
        }
        Ok(Self(chosen))
    }

    pub fn check_with_other_life(
        &self,
        host: &dyn ActionsPaymentHost,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        other: u32,
    ) -> Result<u32, Error> {
        let total = other.checked_add(life_amount(self.0.len())?)
            .ok_or_else(|| crate::game::actions::reject("Combined life costs exceed the supported life total"))?;
        if !self.0.is_empty() && !host.can_pay_life_with_catalog(state, catalog, actor, total)? {
            return Err(crate::game::actions::reject("Combined life costs exceed available life"));
        }
        Ok(total)
    }

    pub fn remaining_quote<'a>(&self, quote: &CastQuote<'a>) -> CastQuote<'a> {
        let mut remaining = quote.clone();
        remaining.colored_life_sources.retain(|authority| !self.0.contains(authority));
        remaining
    }

    pub fn authorities(&self) -> &[Authority] {
        &self.0
    }

    pub fn reductions(&self) -> [i64; 5] {
        counts(&self.0)
    }

    pub fn commit(
        self,
        host: &dyn ActionsPaymentHost,
        state: &mut State,
        catalog: &Catalog,
        actor: SeatId,
        spell: ObjectRef,
        ability: &AbilityId,
        arrival: EventId,
    ) -> Result<(), Error> {
        if self.0.is_empty() {
            return Ok(());
        }
        if !host.can_pay_life_with_catalog(state, catalog, actor, life_amount(self.0.len())?)? {
            return Err(crate::game::actions::reject("Combined life costs exceed available life"));
        }
        let mut payments = Vec::new();
        for authority in self.0 {
            let debit = host.pay_life_with_event(state, catalog, actor, LIFE_PER_SOURCE, None, Some(arrival))?
                .ok_or_else(|| crate::game::actions::reject("Colored reduction lacks its committed life debit"))?;
            payments.push(Payment { authority, debit });
        }
        host.emit_caused(state, arrival, EventKind::ColoredLifeReductionPaid {
            spell, actor, ability: ability.clone(), payments,
        })?;
        Ok(())
    }
}

fn life_amount(count: usize) -> Result<u32, Error> {
    u32::try_from(count).ok().and_then(|count| count.checked_mul(LIFE_PER_SOURCE))
        .ok_or_else(|| crate::game::actions::reject("Colored life payment exceeds the supported life total"))
}

fn counts(sources: &[Authority]) -> [i64; 5] {
    let mut reductions = [0; 5];
    for source in sources {
        reductions[source.color.index()] += 1;
    }
    reductions
}

pub fn slots(
    host: &dyn ActionsPaymentHost,
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    quote: &CastQuote<'_>,
) -> Result<Vec<ChoiceSlot>, Error> {
    if quote.colored_life_sources.is_empty()
        || !host.can_pay_life_with_catalog(state, catalog, actor, LIFE_PER_SOURCE)?
    {
        return Ok(Vec::new());
    }
    Ok(quote.colored_life_sources.iter().enumerate().map(|(index, authority)| ChoiceSlot {
        id: slot_id(index),
        min: 0,
        max: 1,
        options: vec![ChoiceValue::CostObject { object: authority.source }],
    }).collect())
}

pub fn optimistic_price(quote: &CastQuote<'_>, raw: Price) -> Price {
    quote.adjust_total_with_life_reductions(raw, counts(&quote.colored_life_sources))
}

/// Search counts by color rather than subsets of equivalent physical sources.
pub fn payable(
    host: &dyn ActionsPaymentHost,
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    quote: &CastQuote<'_>,
    raw: Price,
    other_life: u32,
    mut test: impl FnMut(Price) -> Result<bool, Error>,
) -> Result<bool, Error> {
    if quote.colored_life_sources.is_empty() {
        return test(quote.adjust_total(raw));
    }
    if !host.can_pay_life_with_catalog(state, catalog, actor, other_life)? {
        return Ok(false);
    }
    if test(quote.adjust_total(raw))? {
        return Ok(true);
    }
    let Some(min_life) = other_life.checked_add(LIFE_PER_SOURCE) else {
        return Ok(false);
    };
    if !host.can_pay_life_with_catalog(state, catalog, actor, min_life)? {
        return Ok(false);
    }
    let budget = (i64::from(state.player(actor)?.life) - i64::from(other_life))
        / i64::from(LIFE_PER_SOURCE);
    let (colored, _) = raw.advice();
    let mut caps = counts(&quote.colored_life_sources);
    for (cap, pip) in caps.iter_mut().zip(colored) {
        *cap = (*cap).min(i64::try_from(pip).unwrap_or(i64::MAX));
    }
    affordable_counts(caps, budget, |reductions| {
        test(quote.adjust_total_with_life_reductions(raw, reductions))
    })
}

fn affordable_counts(
    caps: [i64; 5],
    budget: i64,
    mut test: impl FnMut([i64; 5]) -> Result<bool, Error>,
) -> Result<bool, Error> {
    fn visit(
        caps: [i64; 5], budget: i64, index: usize, reductions: &mut [i64; 5],
        test: &mut impl FnMut([i64; 5]) -> Result<bool, Error>,
    ) -> Result<bool, Error> {
        let remaining = caps[index..].iter().sum::<i64>();
        if budget >= remaining {
            reductions[index..].copy_from_slice(&caps[index..]);
            return test(*reductions);
        }
        // If even the largest possible reduction fails, so do all descendants.
        reductions[index..].copy_from_slice(&caps[index..]);
        if !test(*reductions)? {
            return Ok(false);
        }
        let min = (budget - (remaining - caps[index])).max(0);
        for count in (min..=caps[index].min(budget)).rev() {
            reductions[index] = count;
            if visit(caps, budget - count, index + 1, reductions, test)? {
                return Ok(true);
            }
        }
        Ok(false)
    }
    visit(caps, budget, 0, &mut [0; 5], &mut test)
}

pub fn validate_history(
    host: &dyn ActionsPaymentHost,
    state: &State,
    catalog: &Catalog,
) -> Result<(), EventError> {
    use std::collections::BTreeSet;
    let controller_at_payment = |s: &State, at: EventId, src: ObjectRef| host.controller_at_payment(s, at, src);

    let bad = || EventError::Invalid("Colored life reduction has an invalid cast, authority or debit");
    let journal = events::journal(state);
    let mut spells = BTreeSet::new();
    let mut all_debits = BTreeSet::new();
    for row in journal {
        let EventKind::ColoredLifeReductionPaid { spell, actor, ability, payments } = &row.kind else {
            continue;
        };
        let arrival = row.cause.and_then(|id| events::event_at(state, id)).ok_or_else(bad)?;
        let cast_facts = journal.iter().find_map(|cast| match &cast.kind {
            EventKind::SpellCast { seat, source, origin, ability: program, facts: Some(facts), .. }
                if cast.id > row.id && seat == actor && source == spell && program == ability
                    && matches!(&arrival.kind, EventKind::ZoneChanged {
                        origin: arrived_from, to: Some(object), destination: Zone::Stack, ..
                    } if object == spell && arrived_from == origin) => Some(facts),
            _ => None,
        }).ok_or_else(bad)?;
        if catalog.schema_version() < 6 || payments.is_empty() || !spells.insert(*spell)
            || !payments.windows(2).all(|pair| pair[0].authority < pair[1].authority)
        {
            return Err(bad());
        }
        for payment in payments {
            let authority = &payment.authority;
            let parent = catalog.card_for_ability(&authority.ability).ok_or_else(bad)?;
            let expected = CastCostModifier::optional_life_colored_reduction(authority.color);
            let debit = events::event_at(state, payment.debit).ok_or_else(bad)?;
            if authority.source.id == spell.id
                || state.retained_object_definition(authority.source.id) != Some(parent.id.as_str())
                || controller_at_payment(state, arrival.id, authority.source) != Some(*actor)
                || !catalog.ability(&authority.ability).is_some_and(|ability| {
                    matches!(&ability.kind, AbilityKind::CastCost { modifier } if *modifier == expected)
                })
                || !cast_facts.colors.contains(&authority.color)
                || !cast_facts.types.iter().any(|kind| expected.predicate.types_any.contains(kind))
                || !all_debits.insert(debit.id)
                || !(arrival.id < debit.id && debit.id < row.id)
                || debit.cause != Some(arrival.id)
                || !matches!(&debit.kind, EventKind::LifeChanged { seat, delta }
                    if seat == actor && *delta == -(LIFE_PER_SOURCE as i32))
            {
                return Err(bad());
            }
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;

    #[test]
    fn colored_life_affordability_combines_colors_under_one_budget() {
        let caps = [0, 2, 0, 0, 2];
        let covers = |counts: [i64; 5]| Ok(counts[1] >= 1 && counts[4] >= 1);
        assert!(!affordable_counts(caps, 1, covers).unwrap());
        assert!(affordable_counts(caps, 2, covers).unwrap());
    }
}
