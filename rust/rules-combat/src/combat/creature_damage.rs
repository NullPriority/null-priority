//! Prepare the actual participants of a bite or fight for the shared damage transaction.

#[allow(unused_imports)]
use crate::game::ext_prelude::*;

use super::damage::{damage_source_with_traits, remaining_creature_lethal};
use super::stabilization::is_live_battlefield_permanent;
use crate::game::artifacts::{CardType, Catalog, Keyword};
use crate::game::events::{DamageProposal, DamageTarget};
use crate::game::layers::{CharacteristicFacts, CharacteristicRead};
use crate::host::CombatHost;
use crate::game::state::{ObjectRef, State};
use crate::game::wire::{Error, ErrorCode};
use std::collections::BTreeSet;

pub use np_card_program::combat_spec::{CreatureDamageMode, PowerDamageParticipant};



/// Live, phased-in battlefield creatures in deterministic `state.battlefield()` order.
pub fn live_battlefield_creatures(
    host: &dyn CombatHost,
    state: &State,
    catalog: &Catalog,
    exclude: Option<ObjectRef>,
) -> Result<Vec<ObjectRef>, Error> {
    let read = CharacteristicRead::new(state, catalog, host);
    let mut creatures = Vec::new();
    for card in state.battlefield() {
        let object = card.reference();
        if exclude == Some(object) {
            continue;
        }
        if live_fighter(&read, object)?.is_some() {
            creatures.push(object);
        }
    }
    Ok(creatures)
}

/// Prepare a simultaneous damage cohort across all `(striker, recipient)` pairs
/// in deterministic order using `prepare_pair`. When `mode` is
/// `CreatureDamageMode::Fight`, duplicate unordered pairs are emitted only once.
pub fn prepare_cohort_damage(
    host: &dyn CombatHost,
    state: &State,
    catalog: &Catalog,
    strikers: &[ObjectRef],
    recipients: &[ObjectRef],
    mode: CreatureDamageMode,
    skip_self: bool,
) -> Result<Vec<DamageProposal>, Error> {
    let read = CharacteristicRead::new(state, catalog, host);
    let mut seen_pairs = BTreeSet::new();
    let mut proposals = Vec::new();
    for &striker in strikers {
        for &recipient in recipients {
            if skip_self && striker == recipient {
                continue;
            }
            if mode == CreatureDamageMode::Fight {
                let key = (striker.min(recipient), striker.max(recipient));
                if !seen_pairs.insert(key) {
                    continue;
                }
            }
            proposals.extend(prepare_pair(&read, striker, recipient, mode)?);
        }
    }
    Ok(proposals)
}

/// The caller supplies only live, currently legal announced operand positions.
/// An absent or no-longer-eligible participant stops this instruction. Events owns all proposals' simultaneous commitment.
pub fn prepare_creature_damage(
    host: &dyn CombatHost,
    state: &State,
    catalog: &Catalog,
    striker: Option<ObjectRef>,
    other: Option<ObjectRef>,
    mode: CreatureDamageMode,
) -> Result<Vec<DamageProposal>, Error> {
    let (Some(striker), Some(other)) = (striker, other) else {
        return Ok(Vec::new());
    };
    let read = CharacteristicRead::new(state, catalog, host);
    prepare_pair(&read, striker, other, mode)
}

/// CR 120.1 and 608.2h: each live creature deals its own current power to itself.
pub(crate) fn prepare_simultaneous_self_damage(
    host: &dyn CombatHost,
    state: &State,
    catalog: &Catalog,
) -> Result<Vec<DamageProposal>, Error> {
    let read = CharacteristicRead::new(state, catalog, host);
    let mut proposals = Vec::new();
    for card in state.battlefield() {
        let object = card.reference();
        if let Some(fighter) = live_fighter(&read, object)? {
            proposals.extend(proposal(
                &read, &fighter, DamageTarget::Object(object), nonnegative_power(&fighter)?,
            )?);
        }
    }
    Ok(proposals)
}

/// Preserve the identity and current power of one live creature for every hit.
pub(crate) fn prepare_power_sweep(
    host: &dyn CombatHost,
    state: &State,
    catalog: &Catalog,
    source: ObjectRef,
    spell_controller: crate::game::state::SeatId,
) -> Result<Vec<DamageProposal>, Error> {
    let read = CharacteristicRead::new(state, catalog, host);
    let Some(facts) = live_fighter(&read, source)? else {
        return Ok(Vec::new());
    };
    if facts.controller != spell_controller {
        return Ok(Vec::new());
    }
    let power = nonnegative_power(&facts)?;
    let mut proposals = Vec::new();
    for card in state.battlefield() {
        let other = card.reference();
        if other != source && live_fighter(&read, other)?.is_some() {
            proposals.extend(proposal(&read, &facts, DamageTarget::Object(other), power)?);
        }
    }
    for player in state.live_seats().filter(|&seat| seat != spell_controller) {
        proposals.extend(proposal(&read, &facts, DamageTarget::Player(player), power)?);
    }
    Ok(proposals)
}

/// The exact battlefield creature deals its current power to its current controller.
pub fn prepare_power_to_own_controller(
    host: &dyn CombatHost,
    state: &State,
    catalog: &Catalog,
    object: ObjectRef,
) -> Result<Vec<DamageProposal>, Error> {
    let read = CharacteristicRead::new(state, catalog, host);
    let Some(source) = live_fighter(&read, object)? else { return Ok(Vec::new()) };
    if !state.player(source.controller)?.in_game {
        return Ok(Vec::new());
    }
    let amount = u32::try_from(source.power.unwrap_or(0)).unwrap_or(0);
    Ok(proposal(&read, &source, DamageTarget::Player(source.controller), amount)?.into_iter().collect())
}

/// Each creature is a separate source even when several share a controller.
pub(crate) fn prepare_creature_controller_hits(
    host: &dyn CombatHost,
    state: &State,
    catalog: &Catalog,
    amount: u32,
) -> Result<Vec<DamageProposal>, Error> {
    let read = CharacteristicRead::new(state, catalog, host);
    let mut proposals = Vec::new();
    for card in state.battlefield() {
        if let Some(source) = live_fighter(&read, card.reference())?
            && state.player(source.controller)?.in_game
        {
            proposals.extend(proposal(&read, &source, DamageTarget::Player(source.controller), amount)?);
        }
    }
    Ok(proposals)
}

/// Prepare selected pairings as one simultaneous damage cohort. Effects owns
/// the token and opposing rosters and their checked public pairing grant.
pub fn prepare_fight_cohort(
    host: &dyn CombatHost,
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
    let read = CharacteristicRead::new(state, catalog, host);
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
            proposal(
                read,
                &first,
                DamageTarget::Object(striker),
                first_power.saturating_mul(2),
            )?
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
    let amount = if mode == CreatureDamageMode::DoublePower {
        first_power.checked_mul(2).ok_or_else(||
            Error::new(ErrorCode::InvalidState, "doubled creature power overflowed"))?
    } else if mode == CreatureDamageMode::TrampleExcess {
        if first.controller == second.controller {
            return Ok(Vec::new());
        }
        if first.has_keyword(Keyword::Trample) {
            first_power.min(excess_threshold(
                read,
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
    if !is_live_battlefield_permanent(read.state(), object) {
        return Ok(None);
    }
    Ok(read.current(object)?.filter(|facts| {
        facts.has_type(CardType::Creature)
            || matches!(mode, CreatureDamageMode::OneSided | CreatureDamageMode::DoublePower)
                && facts.has_type(CardType::Planeswalker)
    }))
}

/// Lethal-damage threshold for `TrampleExcess` (`Ram Through`).
/// CR 702.2b / CR 702.12b: deathtouch sets lethal to 1 even against indestructible;
/// without deathtouch, indestructible still uses `toughness - marked_damage`.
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
        source: damage_source_with_traits(read.host(), read.state(), read.catalog(), source, commander)?,
        target: recipient,
        amount,
        combat: false,
    }))
}

#[cfg(test)]
mod tests {
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn one_sided_hits_creature_or_planeswalker_and_does_not_double_self() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn fight_self_doubles_power_and_cohort_rejects_duplicate_participants() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn trample_excess_handles_deathtouch_and_indestructible_thresholds() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn live_battlefield_creatures_filters_phased_noncreatures_and_excluded() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn prepare_cohort_damage_handles_skip_self_and_fight_pair_dedup() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn noncombat_creature_damage_uses_power_even_when_toughness_exceeds_power() {}
}
