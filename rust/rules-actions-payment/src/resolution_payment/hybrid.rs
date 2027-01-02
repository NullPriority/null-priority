//! Exact distributions of a repeated two-color payment.

use super::*;
use crate::game::state::Player;

fn split_id(request: &ResolutionManaRequest) -> Result<String, Error> {
    let [first, _] = request.hybrid_colors.ok_or_else(|| invalid("Missing hybrid colors"))?;
    Ok(format!("hybrid_{first:?}_amount").to_ascii_lowercase())
}

fn split_cost(request: &ResolutionManaRequest, first: u16) -> Result<ManaCost, Error> {
    let [left, right] = request.hybrid_colors.ok_or_else(|| invalid("Missing hybrid colors"))?;
    if request.hybrid_wb || request.life_cost != 0 || request.target_spell.is_some() || left >= right
        || right == ManaColor::Colorless || request.price.colored != [0; 6] || request.price.generic == 0
    {
        return Err(invalid("Invalid hybrid resolution price"));
    }
    let second = request.price.generic.checked_sub(first)
        .ok_or_else(|| invalid("Hybrid split exceeds its number of symbols"))?;
    let mut colored = [0; 6];
    colored[left.index()] = first;
    colored[right.index()] = second;
    Ok(ManaCost { generic: 0, colored })
}

fn window<'a>(
    state: &State, catalog: &Catalog, payer: &Player, sources: &'a [funding::FundingGroup],
    cost: ManaCost,
) -> Result<PaymentWindow<'a>, Error> {
    PaymentWindow::for_player(state, payer, catalog, SpendScope::Context(SpendContext::RESOLUTION),
        Price::new(&cost, 0), sources, None, false)
}

fn viable(
    state: &State, catalog: &Catalog, payer: &Player, sources: &[funding::FundingGroup],
    request: &ResolutionManaRequest,
) -> Result<Vec<u16>, Error> {
    split_cost(request, 0)?;
    if !window(state, catalog, payer, sources, request.price)?.payable() {
        return Ok(Vec::new());
    }
    let mut splits = Vec::new();
    for first in 0..=request.price.generic {
        if window(state, catalog, payer, sources, split_cost(request, first)?)?.payable() {
            splits.push(first);
        }
    }
    Ok(splits)
}

fn split_slot(request: &ResolutionManaRequest, choices: &[u16]) -> Result<ChoiceSlot, Error> {
    Ok(ChoiceSlot {
        id: split_id(request)?, min: 0, max: 1,
        options: choices.iter().map(|&amount| ChoiceValue::Number { value: u32::from(amount) }).collect(),
    })
}

pub fn selected_cost(
    state: &State, catalog: &Catalog, payer: &Player, request: &ResolutionManaRequest,
    sources: &[funding::FundingGroup], selection: Option<&Selection>,
) -> Result<ManaCost, Error> {
    if let Some(selection) = selection
        && let Some(amount) = single_number(selection, &split_id(request)?, "Choose one offered color split")?
    {
        let split = u16::try_from(amount).map_err(|_| invalid("Hybrid split exceeds its supported count"))?;
        return split_cost(request, split);
    }
    let first = viable(state, catalog, payer, sources, request)?.into_iter().next()
        .ok_or_else(|| invalid("No split can pay the resolving hybrid price"))?;
    split_cost(request, first)
}

pub fn slots(
    host: &dyn ActionsPaymentHost,
    state: &State,
    catalog: &Catalog,
    request: &ResolutionManaRequest,
) -> Result<Vec<ChoiceSlot>, Error> {
    let payer = live_player(state, request.payer)?;
    let sources = funding::discover(host, state, catalog, payer)?;
    let splits = viable(state, catalog, payer, &sources, request)?;
    if splits.is_empty() {
        return Ok(vec![answer_slot(false)]);
    }
    let mut payment = Vec::new();
    for &split in &splits {
        let choices = window(state, catalog, payer, &sources, split_cost(request, split)?)?.slots()?;
        crate::game::actions::declaration::merge_payment_slots(&mut payment, choices);
    }
    let mut slots = vec![answer_slot(true), split_slot(request, &splits)?];
    slots.extend(payment);
    Ok(slots)
}

pub fn quote(
    host: &dyn ActionsPaymentHost,
    state: &State,
    catalog: &Catalog,
    request: &ResolutionManaRequest,
    prefix: &Selection,
) -> Result<PaymentQuote, Error> {
    match answer(prefix)? {
        Some(Answer::Decline) => {
            ensure_only_answer_slot(prefix, "Declining cannot submit a mana payment")?;
            Ok(PaymentQuote { updates: vec![], next: vec![], can_finish: true, price: None })
        }
        None => {
            if !prefix.choices.is_empty() {
                return Err(invalid("Choose whether to pay before selecting a hybrid split"));
            }
            let payer = live_player(state, request.payer)?;
            let sources = funding::discover(host, state, catalog, payer)?;
            let splits = viable(state, catalog, payer, &sources, request)?;
            Ok(PaymentQuote {
                updates: vec![], next: vec![answer_slot(!splits.is_empty())],
                can_finish: false, price: None,
            })
        }
        Some(Answer::Pay) => {
            let payer = live_player(state, request.payer)?;
            let sources = funding::discover(host, state, catalog, payer)?;
            let splits = viable(state, catalog, payer, &sources, request)?;
            let mut next = Vec::new();
            if choice_values(prefix, &split_id(request)?).is_empty() && !splits.is_empty() {
                next.push(split_slot(request, &splits)?);
            }
            with_window(host, state, catalog, request, Some(prefix), |payment| {
                payment.quote(prefix, &payment.slots()?, next, true)
            })
        }
    }
}
