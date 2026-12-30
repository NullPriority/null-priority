//! Prepare the actual participants of a bite or fight for the shared damage transaction.

use super::damage::remaining_creature_lethal;
use crate::game::artifacts::{CardType, Catalog, Keyword};
use crate::game::events::{DamageProposal, DamageSource, DamageTarget};
use crate::game::layers::{CharacteristicFacts, CharacteristicRead};
use crate::game::state::{ObjectRef, State, Zone};
use crate::game::wire::{Error, ErrorCode};
use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CreatureDamageMode {
    OneSided,
    Fight,
    TrampleExcess,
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
    prepare_pair(&read, striker, other, mode)
}

/// Prepare selected pairings as one simultaneous damage cohort. Effects owns
/// the token and opposing rosters and their checked public pairing grant.
pub fn prepare_fight_cohort(
    state: &State,
    catalog: &Catalog,
    pairs: &[(ObjectRef, ObjectRef)],
) -> Result<Vec<DamageProposal>, Error> {
    let mut members = BTreeSet::new();
    if pairs
        .iter()
        .any(|&(fighter, opponent)| !members.insert(fighter) || !members.insert(opponent))
    {
        return Err(Error::new(
            ErrorCode::InvalidSelection,
            "Distinct fight pairings cannot use any participant twice",
        ));
    }
    let read = CharacteristicRead::new(state, catalog);
    let mut proposals = Vec::new();
    for &(fighter, opponent) in pairs {
        proposals.extend(prepare_pair(
            &read,
            fighter,
            opponent,
            CreatureDamageMode::Fight,
        )?);
    }
    Ok(proposals)
}

fn prepare_pair(
    read: &CharacteristicRead<'_>,
    striker: ObjectRef,
    other: ObjectRef,
    mode: CreatureDamageMode,
) -> Result<Vec<DamageProposal>, Error> {
    let Some(first) = live_fighter(read, striker)? else {
        return Ok(Vec::new());
    };
    let first_power = nonnegative_power(&first)?;

    if mode == CreatureDamageMode::Fight && striker == other {
        // CR 701.14c. A self-fight is one hit for twice current power.
        return Ok(
            proposal(read, &first, DamageTarget::Object(striker), first_power * 2)?
                .into_iter()
                .collect(),
        );
    }
    let Some(second) = live_recipient(read, other, mode)? else {
        return Ok(Vec::new());
    };
    let mut proposals = Vec::with_capacity(if mode == CreatureDamageMode::OneSided {
        1
    } else {
        2
    });
    let amount = if mode == CreatureDamageMode::TrampleExcess {
        if first.controller == second.controller {
            return Ok(Vec::new());
        }
        if first.has_keyword(Keyword::Trample) {
            first_power.min(excess_threshold(
                &read,
                &second,
                first.has_keyword(Keyword::Deathtouch),
            )?)
        } else {
            first_power
        }
    } else {
        first_power
    };
    proposals.extend(proposal(
        &read,
        &first,
        DamageTarget::Object(other),
        amount,
    )?);
    if mode == CreatureDamageMode::TrampleExcess {
        proposals.extend(proposal(
            read,
            &first,
            DamageTarget::Player(second.controller),
            first_power - amount,
        )?);
    }
    if mode == CreatureDamageMode::Fight {
        proposals.extend(proposal(
            read,
            &second,
            DamageTarget::Object(striker),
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

fn excess_threshold(
    read: &CharacteristicRead<'_>,
    recipient: &CharacteristicFacts,
    deathtouch: bool,
) -> Result<u32, Error> {
    let card = read.state().object(recipient.reference)?;
    let toughness = recipient.toughness.ok_or_else(|| {
        Error::new(
            ErrorCode::InvalidState,
            "Trample excess requires current creature toughness",
        )
    })?;
    let creature = remaining_creature_lethal(toughness, card.marked_damage, deathtouch);
    let mut threshold = creature;
    if recipient.has_type(CardType::Planeswalker) {
        threshold = threshold.min(card.counters.get("loyalty").copied().unwrap_or_default());
    }
    if recipient.has_type(CardType::Battle) {
        threshold = threshold.min(card.counters.get("defense").copied().unwrap_or_default());
    }
    Ok(threshold)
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
    recipient: DamageTarget,
    amount: u32,
) -> Result<Option<DamageProposal>, Error> {
    if amount == 0 {
        return Ok(None);
    }
    let commander = read.state().object(source.reference)?.commander;
    Ok(Some(DamageProposal {
        source: DamageSource::from_facts_for_catalog(source, commander, read.catalog()),
        target: recipient,
        amount,
        combat: false,
    }))
}
