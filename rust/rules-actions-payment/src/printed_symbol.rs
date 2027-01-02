//! Exact and replayable payment branches for printed special mana symbols.

#[allow(unused_imports)]
use crate::game::ext_prelude::*;

use crate::game::actions::payment::Price;
use crate::game::artifacts::cast_permissions::CastMethod;
use crate::game::artifacts::cost::{CostSpec, PaidCostReceipt, PrintedSymbolPayment, SpecialManaSymbol};
use crate::game::artifacts::{AbilityId, Catalog};
use crate::game::events::{self, Event, EventError, EventId, EventKind};
use crate::game::state::{ObjectRef, SeatId, State, Zone};
use crate::game::wire::{ChoiceSlot, ChoiceValue, Error, Offer};
use crate::host::ActionsPaymentHost;
use std::collections::BTreeSet;

pub const SLOT: &str = "printed_mana_symbol";
const PHYREXIAN_LIFE: u32 = 2;

/// Limits the size of an issued offer family and the work needed to authenticate
/// a saved payment. Five authored special symbols are the largest distinct
/// printed costs in the current inventory.
const MAX_AGGREGATES: usize = 4096;
const MAX_AUTHORED_SYMBOLS: usize = 64;

#[derive(Clone, Copy, Debug, Default, Eq, Ord, PartialEq, PartialOrd)]
struct Aggregate {
    generic: u16,
    colored: [u16; 6],
    snow: u16,
    life: u32,
}

impl Aggregate {
    fn pip(mut self, color: crate::game::artifacts::ManaColor) -> Option<Self> {
        let amount = &mut self.colored[color.index()];
        *amount = amount.checked_add(1)?;
        Some(self)
    }

    fn with_generic(mut self, amount: u16) -> Option<Self> {
        self.generic = self.generic.checked_add(amount)?;
        Some(self)
    }

    fn with_snow(mut self, amount: u16) -> Option<Self> {
        self.snow = self.snow.checked_add(amount)?;
        Some(self)
    }

    fn with_life(mut self, amount: u32) -> Option<Self> {
        self.life = self.life.checked_add(amount).filter(|&value| value <= i32::MAX as u32)?;
        Some(self)
    }

    fn choices(self, symbol: SpecialManaSymbol) -> [Option<Self>; 3] {
        match symbol {
            SpecialManaSymbol::Hybrid { left, right } => [self.pip(left), self.pip(right), None],
            SpecialManaSymbol::Twobrid { generic, color } =>
                [self.pip(color), self.with_generic(generic), None],
            SpecialManaSymbol::Phyrexian { color, life_cost } =>
                [self.pip(color), self.with_life(life_cost), None],
            SpecialManaSymbol::HybridPhyrexian { left, right, life_cost } =>
                [self.pip(left), self.pip(right), self.with_life(life_cost)],
            SpecialManaSymbol::Snow { amount } => [self.with_snow(amount), None, None],
        }
    }

    fn checked_payment(self) -> PrintedSymbolPayment {
        PrintedSymbolPayment::Aggregate {
            generic: self.generic, colored: self.colored, snow: self.snow, life: self.life,
        }
    }
}

/// Enumerate unique payments by total, reducing each frontier before the
/// next symbol. Distinct assignments with identical prices share one offer.
pub fn branches(cost: Option<&CostSpec>) -> Option<Vec<PrintedSymbolPayment>> {
    use PrintedSymbolPayment::{Life, Mana};

    let extended = cost?.extended_mana.as_ref()?;
    let symbols = extended.symbols.as_slice();
    if extended.x_count != 0 || symbols.is_empty() || symbols.len() > MAX_AUTHORED_SYMBOLS
        || symbols.iter().any(|symbol| symbol.validate().is_err() || match symbol {
            SpecialManaSymbol::Twobrid { generic, .. } => *generic != 2,
            SpecialManaSymbol::Phyrexian { life_cost, .. }
                | SpecialManaSymbol::HybridPhyrexian { life_cost, .. } => *life_cost != PHYREXIAN_LIFE,
            _ => false,
        })
    {
        return None;
    }
    // Reject an input whose full range exceeds the retained price carrier,
    // even if smaller alternatives from the same cost would fit.
    symbols.iter().try_fold(Aggregate::default(), |maximum, symbol| match *symbol {
        SpecialManaSymbol::Twobrid { generic, .. } => maximum.with_generic(generic),
        SpecialManaSymbol::Snow { amount } => maximum.with_snow(amount),
        SpecialManaSymbol::Phyrexian { life_cost, .. }
            | SpecialManaSymbol::HybridPhyrexian { life_cost, .. } => maximum.with_life(life_cost),
        SpecialManaSymbol::Hybrid { .. } => Some(maximum),
    })?;
    match symbols {
        [SpecialManaSymbol::Hybrid { left, right }] =>
            return Some(vec![Mana { color: *left }, Mana { color: *right }]),
        [SpecialManaSymbol::Phyrexian { color, life_cost }] if *life_cost == PHYREXIAN_LIFE =>
            return Some(vec![Mana { color: *color }, Life]),
        _ => {}
    }

    let mut frontier = BTreeSet::from([Aggregate::default()]);
    for &symbol in symbols {
        let mut next = BTreeSet::new();
        for partial in frontier {
            for price in partial.choices(symbol).into_iter().flatten() {
                next.insert(price);
                if next.len() > MAX_AGGREGATES {
                    return None;
                }
            }
        }
        if next.is_empty() {
            return None;
        }
        frontier = next;
    }
    Some(frontier.into_iter().map(Aggregate::checked_payment).collect())
}

pub fn life_cost(payment: Option<PrintedSymbolPayment>) -> u32 {
    match payment {
        Some(PrintedSymbolPayment::Life) => PHYREXIAN_LIFE,
        Some(PrintedSymbolPayment::Aggregate { life, .. }) => life,
        _ => 0,
    }
}

pub fn add_mana(price: Price, branch: PrintedSymbolPayment) -> Price {
    use crate::game::artifacts::ManaCost;
    match branch {
        PrintedSymbolPayment::Mana { color } => {
            let mut extra = ManaCost { generic: 0, colored: [0; 6] };
            extra.colored[color.index()] = 1;
            price.add_fixed(&extra)
        }
        PrintedSymbolPayment::Life => price,
        PrintedSymbolPayment::Aggregate { generic, colored, snow, .. } =>
            price.add_fixed(&ManaCost { generic, colored }).with_snow(snow),
    }
}

pub fn slot(payment: PrintedSymbolPayment) -> ChoiceSlot {
    let value = match payment {
        PrintedSymbolPayment::Mana { color } => ChoiceValue::Number { value: color.index() as u32 },
        PrintedSymbolPayment::Life => ChoiceValue::Option { id: "pay_life".into() },
        PrintedSymbolPayment::Aggregate { generic, colored: [w, u, b, r, g, c], snow, life } =>
            ChoiceValue::Option { id: format!("aggregate:{generic}:{w},{u},{b},{r},{g},{c}:{snow}:{life}") },
    };
    ChoiceSlot { id: SLOT.into(), min: 0, max: 1, options: vec![value] }
}

pub fn matches_offer(offer: &Offer, payment: Option<PrintedSymbolPayment>) -> bool {
    let mut offered = offer.choices.iter().filter(|choice| choice.id == SLOT);
    offered.next() == payment.map(slot).as_ref() && offered.next().is_none()
}

pub fn commit(
    host: &dyn ActionsPaymentHost,
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    spell: ObjectRef,
    ability: &AbilityId,
    arrival: EventId,
    payment: PrintedSymbolPayment,
) -> Result<(), Error> {
    let witness = host.emit_caused(state, arrival, EventKind::PrintedManaSymbolPaid {
        spell, actor, ability: ability.clone(), payment,
    })?;
    let life = life_cost(Some(payment));
    if life != 0 {
        host.pay_life_with_event(state, catalog, actor, life, None, Some(witness))?
            .ok_or_else(|| crate::game::actions::reject("Phyrexian symbol payment lacks its committed life debit"))?;
    }
    Ok(())
}

pub fn validate_receipt(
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

pub fn validate_history(state: &State, catalog: &Catalog) -> Result<(), EventError> {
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
        let host = catalog.card_for_ability(ability).ok_or_else(invalid)?;
        if catalog.schema_version() < 6 || arrived != spell || !seen.insert(*spell)
            || state.retained_object_definition(spell.id) != Some(host.id.as_str())
            || !matches!(authored.kind, crate::game::artifacts::AbilityKind::Spell)
            || !branches(authored.costs.as_ref()).is_some_and(|values| values.contains(payment))
        {
            return Err(invalid());
        }
        let mut debits = journal.iter().filter(|row| row.cause == Some(event.id)
            && matches!(row.kind, EventKind::LifeChanged { .. }));
        let life = life_cost(Some(*payment));
        if life != 0 {
            let debit = debits.next().ok_or_else(invalid)?;
            if debit.id >= action.id || !matches!(&debit.kind, EventKind::LifeChanged { seat, delta }
                if seat == actor && delta.is_negative() && delta.unsigned_abs() == life)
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


#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use crate::game::artifacts::{ManaColor, cost::ExtendedManaCost};

    fn cost(symbols: Vec<SpecialManaSymbol>) -> CostSpec {
        CostSpec { extended_mana: Some(ExtendedManaCost { symbols, x_count: 0 }), ..Default::default() }
    }

    #[test]
    fn aggregate_printed_symbols_deduplicate_equivalent_assignments() {
        use ManaColor::{Green, Red, White, Blue};
        let symbols = vec![
            SpecialManaSymbol::Hybrid { left: White, right: Blue },
            SpecialManaSymbol::Hybrid { left: White, right: Blue },
            SpecialManaSymbol::Phyrexian { color: Red, life_cost: 2 },
            SpecialManaSymbol::Phyrexian { color: Red, life_cost: 2 },
            SpecialManaSymbol::Twobrid { generic: 2, color: Green },
            SpecialManaSymbol::Snow { amount: 1 },
        ];
        let price = cost(symbols.clone());
        let branches = branches(Some(&price)).unwrap();
        assert_eq!(branches.len(), 18);
        let expected = PrintedSymbolPayment::Aggregate {
            generic: 0, colored: [1, 1, 0, 0, 1, 0], snow: 1, life: 4,
        };
        assert_eq!(branches.iter().filter(|&&choice| choice == expected).count(), 1);
        assert!(branches.contains(&PrintedSymbolPayment::Aggregate {
            generic: 2, colored: [2, 0, 0, 1, 0, 0], snow: 1, life: 2,
        }));

        let hybrid_phyrexian = cost(vec![SpecialManaSymbol::HybridPhyrexian {
            left: White, right: Blue, life_cost: 2,
        }]);
        let alternatives = super::branches(Some(&hybrid_phyrexian)).unwrap();
        assert_eq!(alternatives.len(), 3);
        assert!(alternatives.contains(&PrintedSymbolPayment::Aggregate {
            generic: 0, colored: [0; 6], snow: 0, life: 2,
        }));
    }

    #[test]
    fn printed_symbol_branch_bounds_fail_closed_and_single_wire_stays_stable() {
        use ManaColor::{Red, White};
        let repeated = SpecialManaSymbol::Hybrid { left: White, right: Red };
        let exact = branches(Some(&cost(vec![repeated]))).unwrap();
        assert_eq!(exact, vec![PrintedSymbolPayment::Mana { color: White }, PrintedSymbolPayment::Mana { color: Red }]);
        assert_eq!(slot(exact[0]).options, [ChoiceValue::Number { value: White.index() as u32 }]);
        assert_eq!(slot(PrintedSymbolPayment::Life).options, [ChoiceValue::Option { id: "pay_life".into() }]);
        assert_eq!(serde_json::to_value(PrintedSymbolPayment::Life).unwrap(), serde_json::json!({"kind":"life"}));
        assert!(branches(Some(&cost(vec![repeated; MAX_AUTHORED_SYMBOLS + 1]))).is_none());

        let overflowing = vec![
            SpecialManaSymbol::Snow { amount: u16::MAX },
            SpecialManaSymbol::Snow { amount: 1 },
        ];
        assert!(branches(Some(&cost(overflowing))).is_none());
        let broad = ManaColor::ALL[..5].iter().flat_map(|&color| {
            std::iter::repeat_n(SpecialManaSymbol::Phyrexian { color, life_cost: 2 }, 6)
        }).collect();
        assert!(branches(Some(&cost(broad))).is_none());
    }
}
