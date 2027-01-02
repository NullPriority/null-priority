//! Deterministic random own-graveyard return (`Operation::ReturnRandomGraveyardCards`).

#[allow(unused_imports)]
use crate::ext_prelude::*;

use std::collections::BTreeMap;

use crate::compat::{cause, completed, effect_error, invalid_state, EffectProgress};
use crate::host::{CharacteristicRead, EffectsZonesHost, ZoneProgress};
use np_card_program::artifacts::instruction::{RandomGraveyardCount, RandomGraveyardSubject};
use np_card_program::artifacts::CardType;
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::events::zone::{ZoneOptions, ZoneProposal};
use np_rules_state_data::scheduler::StackEntry;
use np_rules_state_data::state::{ObjectRef, State, Zone};
use np_rules_state_data::wire::Error;

pub(crate) const RANDOM_GRAVEYARD_RETURN_STREAM: &str = "return-random-graveyard-cards";

fn resolve_count(
    host: &dyn EffectsZonesHost,
    catalog: &Catalog,
    entry: &StackEntry,
    count: RandomGraveyardCount,
) -> Result<usize, Error> {
    let raw = match count {
        RandomGraveyardCount::Fixed(n) => n,
        RandomGraveyardCount::CastXEffectAmount { coefficient } => {
            let (costs, declaration) = host.bindings_paid_spell_declaration(catalog, entry)?;
            if costs.x_units == 0 && !costs.has_announced_x_life() {
                return Err(invalid_state(
                    "random graveyard return X amount lacks its authored variable cost",
                ));
            }
            let x = declaration.announced_x.ok_or_else(|| {
                invalid_state("random graveyard return X quantity is missing its announced value")
            })?;
            x.checked_mul(coefficient).ok_or_else(|| {
                invalid_state("random graveyard return X quantity overflowed u32")
            })?
        }
    };
    usize::try_from(raw)
        .map_err(|_| invalid_state("random graveyard return count exceeds addressable size"))
}

fn subject_matches(
    subject: RandomGraveyardSubject,
    subtype: Option<&str>,
    has_type: impl Fn(CardType) -> bool,
    subtypes: &[String],
) -> bool {
    let type_ok = match subject {
        RandomGraveyardSubject::Card => true,
        RandomGraveyardSubject::CreatureCard => has_type(CardType::Creature),
        RandomGraveyardSubject::InstantCard => has_type(CardType::Instant),
        RandomGraveyardSubject::InstantOrSorceryCard => {
            has_type(CardType::Instant) || has_type(CardType::Sorcery)
        }
    };
    if !type_ok {
        return false;
    }
    match subtype {
        None => true,
        Some(expected) => subtypes
            .iter()
            .any(|actual| actual.eq_ignore_ascii_case(expected)),
    }
}

pub fn execute(
    host: &dyn EffectsZonesHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    count: RandomGraveyardCount,
    subject: RandomGraveyardSubject,
    subtype: Option<&str>,
    creature_to_battlefield: bool,
) -> Result<EffectProgress, Error> {
    let take_limit = resolve_count(host, catalog, entry, count)?;
    if take_limit == 0 {
        return Ok(completed(false));
    }

    let controller = entry.object.controller;
    let mut matching: Vec<(ObjectRef, bool)> = Vec::new();
    {
        let frame = CharacteristicRead::new(host, state, catalog);
        for &id in state.objects_in(controller, Zone::Graveyard) {
            let card = state
                .card(id)
                .ok_or_else(|| invalid_state("graveyard object is missing from state"))?;
            if card.owner != controller || card.zone != Zone::Graveyard {
                return Err(invalid_state(
                    "graveyard membership disagrees with card owner or zone",
                ));
            }
            let reference = card.reference();
            let Some(facts) = frame.current(reference)? else {
                continue;
            };
            if subject_matches(subject, subtype, |t| facts.has_type(t), &facts.subtypes) {
                matching.push((reference, facts.has_type(CardType::Creature)));
            }
        }
    }
    matching.sort_unstable_by_key(|(reference, _)| *reference);

    if matching.is_empty() {
        return Ok(completed(false));
    }

    let take = take_limit.min(matching.len());
    if take < matching.len() {
        for index in 0..take {
            let remaining = (matching.len() - index) as u64;
            let offset = host
                .random_below(state, Some(RANDOM_GRAVEYARD_RETURN_STREAM), remaining)
                .map_err(|error| effect_error(entry, error))? as usize;
            matching.swap(index, index + offset);
        }
        matching.truncate(take);
    }

    let mut proposals = Vec::with_capacity(matching.len());
    for (object, is_creature) in matching {
        let (destination, dest_controller) = if creature_to_battlefield && is_creature {
            (Zone::Battlefield, Some(controller))
        } else {
            (Zone::Hand, None)
        };
        let proposal = ZoneProposal::for_object(state, object, destination, dest_controller)
            .map_err(|error| effect_error(entry, error))?;
        proposals.push(proposal);
    }

    let ZoneProgress::Complete(draft) = host
        .prepare_zone_with_options(
            state,
            catalog,
            proposals,
            ZoneOptions {
                cause: cause(entry),
                ..ZoneOptions::default()
            },
        )
        .map_err(|error| effect_error(entry, error))?
    else {
        return Err(invalid_state(
            "return random graveyard cards encountered an unrepresented destination choice",
        ));
    };
    host.commit_zone_change_with_demands(state, catalog, draft, BTreeMap::new())
        .map_err(|error| effect_error(entry, error))?;
    Ok(completed(true))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn subject_matches_filters_types_and_subtype_case_insensitively() {
        assert!(subject_matches(
            RandomGraveyardSubject::Card,
            None,
            |_| false,
            &[]
        ));
        assert!(subject_matches(
            RandomGraveyardSubject::CreatureCard,
            Some("elf"),
            |t| t == CardType::Creature,
            &["Elf".into()]
        ));
        assert!(!subject_matches(
            RandomGraveyardSubject::CreatureCard,
            Some("goblin"),
            |t| t == CardType::Creature,
            &["Elf".into()]
        ));
        assert!(subject_matches(
            RandomGraveyardSubject::InstantOrSorceryCard,
            None,
            |t| t == CardType::Sorcery,
            &[]
        ));
    }

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn empty_graveyard_returns_not_applied_without_rng_advance() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn fewer_than_n_matching_cards_returns_all_without_rng_advance() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn same_seed_selects_identical_cards_deterministically() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn subtype_filter_matches_zombie_only() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn creature_branch_puts_creature_on_battlefield() {}
}
