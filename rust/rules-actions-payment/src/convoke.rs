//! Exact object-and-color admission for CR 702.51 Convoke.
use std::collections::{BTreeMap, BTreeSet};

use crate::game::actions::payment::Price;
use crate::game::artifacts::ManaColor;
use crate::game::state::{ObjectId, ObjectRef};
use crate::game::wire::{ChoiceSlot, ChoiceValue, Error};

pub fn augment_offer(
    state: &crate::game::state::State,
    catalog: &crate::game::artifacts::Catalog,
    player: &crate::game::state::Player,
    quote: &crate::game::actions::cast_costs::CastQuote<'_>,
    funding: &[crate::game::actions::funding::FundingGroup],
    modifier_slots: &[ChoiceSlot],
    prices: &mut Option<crate::game::actions::declaration::OfferedPrice>,
) -> Result<(), Error> {
    let Some(slot) = modifier_slots.iter().find(|slot| slot.id == crate::game::actions::object_payment::CONVOKE_SLOT)
        else { return Ok(()); };
    let funding_ids = funding.iter().map(|group| group.source.id).collect();
    let fuel = |paid: &[ObjectRef]| funding.iter().filter(|group|
        !paid.iter().any(|object| object.id == group.source.id)).cloned().collect::<Vec<_>>();
    if let Some((remaining, paid)) = affordable(quote.price, slot, &BTreeSet::new(), &funding_ids,
        |price, selected| {
            Ok(crate::game::actions::spell_payment(state, player, catalog, price, quote.spend_scope, &fuel(selected))?.payable())
        })?
    {
        let payment = crate::game::actions::spell_payment(state, player, catalog, remaining, quote.spend_scope, &fuel(&paid))?.slots()?;
        if let Some(prices) = prices {
            crate::game::actions::declaration::merge_payment_slots(&mut prices.payment, payment);
        } else {
            *prices = Some(crate::game::actions::declaration::OfferedPrice { declaration: vec![], payment });
        }
    }
    Ok(())
}

pub fn colored_choice(object: ObjectRef, color: ManaColor) -> ChoiceValue {
    ChoiceValue::Option {
        id: format!("convoke_{}_{}_{}", object.id.0, object.incarnation, color.index()),
    }
}

pub fn read_choice(value: &ChoiceValue) -> Option<(ObjectRef, Option<ManaColor>)> {
    if let ChoiceValue::CostObject { object } = value {
        return Some((*object, None));
    }
    let ChoiceValue::Option { id } = value else { return None; };
    let id = id.strip_prefix("convoke_")?;
    let (identity, rest) = id.split_once('_')?;
    let (incarnation, index) = rest.split_once('_')?;
    let object = ObjectRef { id: ObjectId(identity.parse().ok()?), incarnation: incarnation.parse().ok()? };
    let color = *ManaColor::ALL.get(index.parse::<usize>().ok()?)?;
    (color != ManaColor::Colorless && colored_choice(object, color) == *value).then_some((object, Some(color)))
}

/// Find an actually fundable discounted fixed price. Reserve the chosen
/// creatures up front, so a tap cannot also fund the same cast as mana.
/// The caller supplies the normal affordability solver for the residual price.
pub fn affordable(
    price: Price,
    slot: &ChoiceSlot,
    excluded: &BTreeSet<ObjectId>,
    funding_objects: &BTreeSet<ObjectId>,
    mut payable: impl FnMut(Price, &[ObjectRef]) -> Result<bool, Error>,
) -> Result<Option<(Price, Vec<ObjectRef>)>, Error> {
    let mut candidates = BTreeMap::<ObjectRef, Vec<Option<ManaColor>>>::new();
    for (object, color) in slot.options.iter().filter_map(read_choice) {
        if !excluded.contains(&object.id) {
            candidates.entry(object).or_default().push(color);
        }
    }
    // Choices with the same price and reserved mana sources have the same
    // affordability. Check a representative and always retain its exact ids.
    let mut states = vec![(price, Vec::<ObjectRef>::new())];
    for (object, mut colors) in candidates {
        colors.sort();
        colors.dedup();
        let mut next = states.clone();
        for (price, used) in states {
            for &color in &colors {
                let mut colored = [0; 6];
                if let Some(color) = color {
                    colored[color.index()] = 1;
                }
                let Ok(remaining) = price.apply_discount(i64::from(color.is_none()), colored) else {
                    continue;
                };
                let mut paid = used.clone();
                paid.push(object);
                if payable(remaining, &paid)? {
                    return Ok(Some((remaining, paid)));
                }
                next.push((remaining, paid));
            }
        }
        let mut seen = BTreeSet::new();
        next.retain(|(price, used)| {
            let used_funding: Vec<_> = used.iter().map(|object| object.id)
                .filter(|id| funding_objects.contains(id)).collect();
            seen.insert((price.advice(), used_funding))
        });
        states = next;
    }
    Ok(None)
}
