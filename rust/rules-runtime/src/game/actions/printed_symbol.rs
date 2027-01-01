//! Exact printed payment branches for one hybrid or Phyrexian symbol.

use super::payment::Price;
use crate::game::artifacts::cast_permissions::CastMethod;
use crate::game::artifacts::cost::{CostSpec, PaidCostReceipt, PrintedSymbolPayment, SpecialManaSymbol};
use crate::game::artifacts::{AbilityId, Catalog};
use crate::game::events::{self, Event, EventError, EventId, EventKind};
use crate::game::state::{ObjectRef, SeatId, State, Zone};
use crate::game::wire::{ChoiceSlot, ChoiceValue, Error, Offer};
use std::collections::BTreeSet;

const SLOT: &str = "printed_mana_symbol";
const PHYREXIAN_LIFE: u32 = 2;

pub(super) fn branches(cost: Option<&CostSpec>) -> Option<[PrintedSymbolPayment; 2]> {
    use PrintedSymbolPayment::{Life, Mana};

    let extended = cost?.extended_mana.as_ref()?;
    if extended.x_count != 0 {
        return None;
    }
    let branches = match extended.symbols.as_slice() {
        [SpecialManaSymbol::Hybrid { left, right }] => [Mana { color: *left }, Mana { color: *right }],
        [SpecialManaSymbol::Phyrexian { color, life_cost }] if *life_cost == PHYREXIAN_LIFE =>
            [Mana { color: *color }, Life],
        _ => return None,
    };
    Some(branches)
}

pub(super) fn life_cost(payment: Option<PrintedSymbolPayment>) -> u32 {
    if payment == Some(PrintedSymbolPayment::Life) { PHYREXIAN_LIFE } else { 0 }
}

pub(super) fn add_mana(price: Price, branch: PrintedSymbolPayment) -> Price {
    match branch {
        PrintedSymbolPayment::Mana { color } => {
            let mut extra = crate::game::artifacts::ManaCost { generic: 0, colored: [0; 6] };
            extra.colored[color.index()] = 1;
            price.add_fixed(&extra)
        }
        PrintedSymbolPayment::Life => price,
    }
}

pub(super) fn slot(payment: PrintedSymbolPayment) -> ChoiceSlot {
    let value = match payment {
        PrintedSymbolPayment::Mana { color } => ChoiceValue::Number { value: color.index() as u32 },
        PrintedSymbolPayment::Life => ChoiceValue::Option { id: "pay_life".into() },
    };
    ChoiceSlot { id: SLOT.into(), min: 0, max: 1, options: vec![value] }
}

pub(super) fn matches_offer(offer: &Offer, payment: Option<PrintedSymbolPayment>) -> bool {
    let offered = offer.choices.iter().find(|choice| choice.id == SLOT);
    offered == payment.map(slot).as_ref()
}

pub(super) fn commit(
    state: &mut State, catalog: &Catalog, actor: SeatId, spell: ObjectRef,
    ability: &AbilityId, arrival: EventId, payment: PrintedSymbolPayment,
) -> Result<(), Error> {
    let witness = events::emit_caused(state, arrival, EventKind::PrintedManaSymbolPaid {
        spell, actor, ability: ability.clone(), payment,
    })?;
    if payment == PrintedSymbolPayment::Life {
        events::pay_life_with_event(state, catalog, actor, PHYREXIAN_LIFE, None, Some(witness))?
            .ok_or_else(|| super::reject("Phyrexian symbol payment lacks its committed life debit"))?;
    }
    Ok(())
}

pub(crate) fn validate_receipt(
    state: &State, action: &Event, paid: &PaidCostReceipt, authored: Option<&CostSpec>,
) -> Result<(), Error> {
    let witness = match &action.kind {
        EventKind::SpellCast { seat, source, origin, ability, .. } => events::journal(state).iter()
            .take_while(|event| event.id < action.id)
            .find_map(|event| match &event.kind {
                EventKind::PrintedManaSymbolPaid { spell, actor, ability: program, payment }
                    if spell == source && actor == seat && program == ability &&
                        event.cause.and_then(|id| events::event_at(state, id)).is_some_and(|arrival|
                            arrival.kind.matches_cast_arrival(*origin, paid.announced_source, *source)) =>
                    Some(*payment),
                _ => None,
            }),
        _ => None,
    };
    let expects_branch = paid.declaration.cast_method == CastMethod::Printed
        && matches!(&action.kind, EventKind::SpellCast { origin, .. } if *origin != Zone::Battlefield)
        && branches(authored).is_some();
    if paid.declaration.printed_symbol != witness || witness.is_some() != expects_branch
    {
        return Err(Error::new(crate::game::wire::ErrorCode::InvalidState,
            "Printed symbol declaration differs from the exact committed cast payment"));
    }
    Ok(())
}

pub(crate) fn validate_history(state: &State, catalog: &Catalog) -> Result<(), EventError> {
    let invalid = || EventError::Invalid("Printed symbol payment lacks its cast, authored branch or debit");
    let journal = events::journal(state);
    let mut seen = BTreeSet::new();
    for event in journal {
        let EventKind::PrintedManaSymbolPaid { spell, actor, ability, payment } = &event.kind else {
            continue;
        };
        let arrival = event.cause.and_then(|id| events::event_at(state, id)).ok_or_else(invalid)?;
        let EventKind::ZoneChanged { origin, to: Some(arrived), destination: Zone::Stack, .. } =
            &arrival.kind else { return Err(invalid()); };
        let action = journal.iter().find(|row| row.id > event.id
            && matches!(&row.kind, EventKind::SpellCast { seat, source, ability: program, origin: cast_origin, .. }
                if source == spell && seat == actor && program == ability && cast_origin == origin))
            .ok_or_else(invalid)?;
        let authored = catalog.ability(ability).ok_or_else(invalid)?;
        if catalog.schema_version() < 6 || arrived != spell || !seen.insert(*spell)
            || !matches!(authored.kind, crate::game::artifacts::AbilityKind::Spell)
            || !branches(authored.costs.as_ref()).is_some_and(|values| values.contains(payment))
        {
            return Err(invalid());
        }
        let mut debits = journal.iter().filter(|row| row.cause == Some(event.id)
            && matches!(row.kind, EventKind::LifeChanged { .. }));
        if *payment == PrintedSymbolPayment::Life {
            let debit = debits.next().ok_or_else(invalid)?;
            if debit.id >= action.id || !matches!(&debit.kind, EventKind::LifeChanged { seat, delta }
                if seat == actor && *delta == -(PHYREXIAN_LIFE as i32))
            {
                return Err(invalid());
            }
        }
        if debits.next().is_some() {
            return Err(invalid());
        }
    }
    Ok(())
}
