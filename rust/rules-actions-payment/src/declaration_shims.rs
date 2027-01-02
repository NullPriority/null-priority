//! Pure selection-parsing and slot-merging helpers extracted from
//! `rules-runtime/src/game/actions/declaration.rs` so payment modules remain
//! self-contained without host round-trips for string/selection parsing.

use std::collections::BTreeSet;

use np_rules_state_data::artifacts::cost::{
    CasualtyPayment, ConspirePayment, CostSpec, DeclaredAddon,
};
use np_rules_state_data::state::ObjectRef;
use np_rules_state_data::wire::{ChoiceSlot, ChoiceValue, Selection, Error};

use crate::actions_root::choice_values;
use crate::payment::invalid_selection;

pub(crate) const CONSPIRE_SLOT: &str = "conspire";
pub(crate) const BARGAIN_SLOT: &str = "bargain";
pub(crate) const CASUALTY_SLOT: &str = "casualty";
pub(crate) const SPLICE_SLOT: &str = "splice";

#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub struct Terms {
    pub announced_x: Option<u32>,
    pub kicker_paid: bool,
    pub entwine_paid: bool,
    pub addon: Option<DeclaredAddon>,
}

impl Terms {
    pub(crate) fn checked_price(
        self,
        quote: &crate::cast_costs::CastQuote<'_>,
    ) -> Result<crate::payment::Price, Error> {
        if !quote.path.method.permits_announced_mana_x() && self.announced_x.is_some_and(|x| x != 0)
        {
            return Err(invalid_selection(
                "This fixed alternate price requires X to be zero",
            ));
        }
        let mut price = quote.before_reduction;
        if let Some(x) = self.announced_x {
            let x_units = quote
                .ability
                .costs
                .as_ref()
                .map_or(0, |spec| spec.x_units);
            price = price.add_generic(i64::from(x).saturating_mul(i64::from(x_units)));
        }
        if self.kicker_paid {
            if let Some(kicker) = quote.ability.costs.as_ref().and_then(|c| c.kicker.as_ref()) {
                price = price.add_repetitions(kicker, 1);
            }
        }
        if self.entwine_paid {
            if let Some(entwine) = quote.ability.costs.as_ref().and_then(|c| c.entwine.as_ref()) {
                price = price.add_repetitions(&entwine.mana, 1);
            }
        }
        if let Some(addon) = self.addon {
            if let Some(spec) = quote
                .ability
                .costs
                .as_ref()
                .and_then(|c| c.addons.iter().find(|a| a.slot == addon.slot))
            {
                price = price.add_repetitions(&spec.mana, addon.repetitions);
            }
        }
        Ok(quote.adjust_total(price))
    }
}

#[derive(Clone, Debug, Default, Eq, PartialEq)]
pub struct OfferedPrice {
    pub declaration: Vec<ChoiceSlot>,
    pub payment: Vec<ChoiceSlot>,
}

pub(crate) fn conspire_slot_name(index: usize) -> String {
    if index == 0 {
        CONSPIRE_SLOT.to_owned()
    } else {
        format!("{CONSPIRE_SLOT}_{index}")
    }
}

pub(crate) fn is_conspire_slot(id: &str) -> bool {
    id == CONSPIRE_SLOT
        || id
            .strip_prefix("conspire_")
            .and_then(|rest| rest.parse::<usize>().ok())
            .is_some_and(|idx| idx > 0 && conspire_slot_name(idx) == id)
}

pub(crate) fn casualty_slot_name(index: usize) -> String {
    if index == 0 {
        CASUALTY_SLOT.to_owned()
    } else {
        format!("{CASUALTY_SLOT}_{index}")
    }
}

pub(crate) fn is_casualty_slot(id: &str) -> bool {
    id == CASUALTY_SLOT
        || id
            .strip_prefix("casualty_")
            .and_then(|rest| rest.parse::<usize>().ok())
            .is_some_and(|idx| idx > 0 && casualty_slot_name(idx) == id)
}

pub(crate) fn splice_cost_slot_name(source: ObjectRef) -> String {
    format!("splice_cost_{}", source.id.0)
}

pub(crate) fn is_splice_cost_slot(id: &str) -> bool {
    id.strip_prefix("splice_cost_")
        .and_then(|rest| rest.parse::<u64>().ok())
        .is_some_and(|raw| id == format!("splice_cost_{raw}"))
}

pub(crate) fn splice_target_slot_name(source: ObjectRef, index: usize) -> String {
    format!("splice_target_{}_{index}", source.id.0)
}

pub(crate) fn is_splice_target_slot(id: &str) -> bool {
    let Some(rest) = id.strip_prefix("splice_target_") else {
        return false;
    };
    let Some((card_raw, idx_raw)) = rest.split_once('_') else {
        return false;
    };
    card_raw.parse::<u64>().ok().is_some_and(|card| {
        idx_raw
            .parse::<usize>()
            .ok()
            .is_some_and(|idx| id == format!("splice_target_{card}_{idx}"))
    })
}

pub(crate) fn read_splice_sources(selection: &Selection) -> Result<Vec<ObjectRef>, Error> {
    let mut seen = BTreeSet::new();
    let mut sources = Vec::new();
    for value in choice_values(selection, SPLICE_SLOT) {
        let ChoiceValue::CostObject { object } = value else {
            return Err(invalid_selection(
                "The selected splice source must be a cost object choice",
            ));
        };
        if !seen.insert(object.id) {
            return Err(invalid_selection(
                "The same card cannot be spliced onto a spell more than once",
            ));
        }
        sources.push(*object);
    }
    Ok(sources)
}

pub(crate) fn read_conspire_payments(
    spec: Option<&CostSpec>,
    selection: &Selection,
) -> Result<Vec<ConspirePayment>, Error> {
    let conspire_specs = spec.map_or(&[][..], |cost| cost.conspire.as_slice());
    for input in &selection.choices {
        if is_conspire_slot(&input.slot) {
            let allowed = (0..conspire_specs.len()).any(|idx| conspire_slot_name(idx) == input.slot);
            if !allowed {
                return Err(invalid_selection("The selected conspire slot was not admitted"));
            }
        }
    }
    let mut payments = Vec::new();
    for (idx, conspire) in conspire_specs.iter().enumerate() {
        let values = choice_values(selection, &conspire_slot_name(idx));
        match values {
            [] => {}
            [
                ChoiceValue::CostObject { object: c0 },
                ChoiceValue::CostObject { object: c1 },
            ] => {
                if c0.id == c1.id {
                    return Err(invalid_selection(
                        "Conspire requires two distinct creatures",
                    ));
                }
                payments.push(ConspirePayment {
                    instance_id: conspire.instance_id.clone(),
                    creatures: [*c0, *c1],
                });
            }
            _ => {
                return Err(invalid_selection(
                    "Conspire requires either zero or two cost object choices",
                ));
            }
        }
    }
    Ok(payments)
}

pub(crate) fn read_bargain_sacrifice(
    spec: Option<&CostSpec>,
    selection: &Selection,
) -> Result<Option<ObjectRef>, Error> {
    let bargain_allowed = spec.is_some_and(CostSpec::has_bargain);
    match choice_values(selection, BARGAIN_SLOT) {
        [] => Ok(None),
        [ChoiceValue::CostObject { object }] if bargain_allowed => Ok(Some(*object)),
        _ => Err(invalid_selection(
            "The selected bargain sacrifice was not admitted",
        )),
    }
}

pub(crate) fn read_casualty_payments(
    spec: Option<&CostSpec>,
    selection: &Selection,
) -> Result<Vec<CasualtyPayment>, Error> {
    let casualty_specs = spec.map_or(&[][..], |cost| cost.casualty.as_slice());
    for input in &selection.choices {
        if is_casualty_slot(&input.slot) {
            let allowed =
                (0..casualty_specs.len()).any(|idx| casualty_slot_name(idx) == input.slot);
            if !allowed {
                return Err(invalid_selection(
                    "The selected casualty slot was not admitted",
                ));
            }
        }
    }
    let mut payments = Vec::new();
    for (idx, casualty) in casualty_specs.iter().enumerate() {
        match choice_values(selection, &casualty_slot_name(idx)) {
            [] => {}
            [ChoiceValue::CostObject { object }] => {
                payments.push(CasualtyPayment {
                    instance_id: casualty.instance_id.clone(),
                    creature: *object,
                });
            }
            _ => {
                return Err(invalid_selection(
                    "Casualty requires either zero or one cost object choice",
                ));
            }
        }
    }
    Ok(payments)
}

pub(crate) fn merge_payment_slots(all: &mut Vec<ChoiceSlot>, alternative: Vec<ChoiceSlot>) {
    for slot in alternative {
        let Some(existing) = all.iter_mut().find(|item| item.id == slot.id) else {
            all.push(slot);
            continue;
        };
        for option in slot.options {
            if let ChoiceValue::NumberRange {
                minimum,
                maximum,
                suggested,
            } = option
            {
                if let Some((lower, upper, existing_suggested)) =
                    existing.options.iter_mut().find_map(|item| match item {
                        ChoiceValue::NumberRange {
                            minimum,
                            maximum,
                            suggested,
                        } => Some((minimum, maximum, suggested)),
                        _ => None,
                    })
                {
                    *lower = (*lower).min(minimum);
                    *upper = (*upper).max(maximum);
                    *existing_suggested = existing_suggested
                        .or(suggested)
                        .map(|value| value.clamp(*lower, *upper));
                } else {
                    existing.options.push(ChoiceValue::NumberRange {
                        minimum,
                        maximum,
                        suggested,
                    });
                }
            } else if !existing.options.contains(&option) {
                existing.options.push(option);
            }
        }
        existing.min = existing.min.min(slot.min);
        existing.max = existing.max.max(slot.max);
    }
}
