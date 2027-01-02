//! Target-dependent cost reads use the same object and stack identities as announcement.
#[allow(unused_imports)]
use crate::game::ext_prelude::*;

use crate::game::artifacts::{CardType, Catalog};
use crate::game::layers::CharacteristicRead;
use crate::game::scheduler::{StackKind, stack};
use crate::game::state::{AttachmentTarget, Card, State, Zone};
use crate::game::wire::{Error, ErrorCode, Target};
use crate::host::ActionsPaymentHost;
use std::collections::BTreeSet;

pub fn includes_attached_object(state: &State, source: &Card, targets: &[Target]) -> bool {
    matches!(source.attached_to, Some(AttachmentTarget::Object(object))
        if targets.contains(&Target::Object { object })
            && state.object(object).is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out))
}

pub fn includes_instant_or_sorcery(
    host: &dyn ActionsPaymentHost,
    state: &State,
    catalog: &Catalog,
    targets: &[Target],
) -> Result<bool, Error> {
    let frame = CharacteristicRead::new(host, state, catalog);
    for target in targets {
        let Target::Stack { stack: id } = *target else {
            continue;
        };
        let Some(entry) = stack(state)
            .iter()
            .find(|item| item.id == id && item.object.kind == StackKind::Spell)
        else {
            continue;
        };
        if let Some(source) = entry.object.source
            && let Some(facts) = frame.current(source)?
        {
            if facts.has_type(CardType::Instant) || facts.has_type(CardType::Sorcery) {
                return Ok(true);
            }
            continue;
        }
        if entry.is_copy {
            let definition = catalog.card(&entry.object.program.card).ok_or_else(|| {
                Error::new(ErrorCode::InvalidState, "Spell copy lost its definition")
            })?;
            let types = definition
                .secondary_face
                .as_ref()
                .filter(|face| {
                    face.abilities.iter().any(|ability| {
                        Some(ability.id.as_str()) == entry.object.program.ability.as_deref()
                    })
                })
                .map_or(definition.card_types.as_slice(), |face| {
                    face.card_types.as_slice()
                });
            if types.contains(&CardType::Instant) || types.contains(&CardType::Sorcery) {
                return Ok(true);
            }
        }
    }
    Ok(false)
}

pub fn distinct_count(
    host: &dyn ActionsPaymentHost,
    state: &State,
    catalog: &Catalog,
    targets: &[Target],
    creatures_only: bool,
) -> Result<i64, Error> {
    let mut unique = BTreeSet::new();
    let frame = CharacteristicRead::new(host, state, catalog);
    for &target in targets {
        if creatures_only {
            let Target::Object { object } = target else {
                continue;
            };
            if !frame.current(object)?.is_some_and(|facts| {
                facts.zone == Zone::Battlefield && facts.has_type(CardType::Creature)
            }) {
                continue;
            }
        }
        unique.insert(target);
    }
    Ok(i64::try_from(unique.len()).unwrap_or(i64::MAX))
}
