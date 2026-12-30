//! Prepare the actual participants of a bite or fight for the shared damage transaction.

use crate::game::artifacts::{CardType, Catalog};
use crate::game::events::{DamageProposal, DamageSource, DamageTarget};
use crate::game::layers::{CharacteristicFacts, CharacteristicRead};
use crate::game::state::{ObjectRef, State, Zone};
use crate::game::wire::{Error, ErrorCode};
use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CreatureDamageMode {
    OneSided,
    Fight,
}

/// The caller supplies only live, currently legal announced operand positions.
/// An absent or no-longer-eligible participant stops this instruction. Events owns all proposals' simultaneous commitment.
pub fn prepare_creature_damage(
    state: &State,
    catalog: &Catalog,
    striker: Option<ObjectRef>,
    other: Option<ObjectRef>,
    mode: CreatureDamageMode,
) -> Result<Vec<DamageProposal>, Error> {
    let (Some(striker), Some(other)) = (striker, other) else {
        return Ok(Vec::new());
    };
    let read = CharacteristicRead::new(state, catalog);
    let Some(first) = live_fighter(&read, striker)? else {
        return Ok(Vec::new());
    };
    let first_power = nonnegative_power(&first)?;

    if mode == CreatureDamageMode::Fight && striker == other {
        // CR 701.14c. A self-fight is one hit for twice current power.
        return Ok(proposal(&read, &first, striker, first_power * 2)?
            .into_iter()
            .collect());
    }
    let Some(second) = live_recipient(&read, other, mode)? else {
        return Ok(Vec::new());
    };
    let mut proposals = Vec::with_capacity(if mode == CreatureDamageMode::Fight {
        2
    } else {
        1
    });
    proposals.extend(proposal(&read, &first, other, first_power)?);
    if mode == CreatureDamageMode::Fight {
        proposals.extend(proposal(
            &read,
            &second,
            striker,
            nonnegative_power(&second)?,
        )?);
    }
    Ok(proposals)
}

fn live_fighter(
    read: &CharacteristicRead<'_>,
    object: ObjectRef,
) -> Result<Option<CharacteristicFacts>, Error> {
    live_recipient(read, object, CreatureDamageMode::Fight)
}

fn live_recipient(
    read: &CharacteristicRead<'_>,
    object: ObjectRef,
    mode: CreatureDamageMode,
) -> Result<Option<CharacteristicFacts>, Error> {
    if !read
        .state()
        .object(object)
        .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out)
    {
        return Ok(None);
    }
    Ok(read.current(object)?.filter(|facts| {
        facts.has_type(CardType::Creature)
            || mode == CreatureDamageMode::OneSided && facts.has_type(CardType::Planeswalker)
    }))
}

fn nonnegative_power(facts: &CharacteristicFacts) -> Result<u32, Error> {
    facts.power.map(|power| power.max(0) as u32).ok_or_else(|| {
        Error::new(
            ErrorCode::InvalidState,
            "A living creature has no effective power",
        )
    })
}

fn proposal(
    read: &CharacteristicRead<'_>,
    source: &CharacteristicFacts,
    recipient: ObjectRef,
    amount: u32,
) -> Result<Option<DamageProposal>, Error> {
    if amount == 0 {
        return Ok(None);
    }
    let commander = read.state().object(source.reference)?.commander;
    Ok(Some(DamageProposal {
        source: DamageSource::from_facts_for_catalog(source, commander, read.catalog()),
        target: DamageTarget::Object(recipient),
        amount,
        combat: false,
    }))
}
