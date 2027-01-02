//! Entry results of authenticated, unrestricted spell-cast mana lots.

#[allow(unused_imports)]
use crate::game::ext_prelude::*;

pub use np_rules_state_data::events::entry_precommit::mana_spend::{PaidEntryHaste};

use std::collections::BTreeSet;

use crate::game::artifacts::activation::CreatureCastManaRider;
use crate::game::artifacts::{CardType, Catalog, Keyword, ManaSpendRestriction};
use crate::game::events::{EventError, EventKind, event_at};
use crate::game::layers::{self, Modifier};
use crate::game::state::{ObjectRef, State};
use serde::{Deserialize, Serialize};


#[derive(Default)]
pub struct PaidEntryMana {
    pub haste: Option<PaidEntryHaste>,
    pub plus_one_counters: u32,
}

impl PaidEntryMana {
    fn add(&mut self, rider: CreatureCastManaRider, dragon: bool) -> Result<(), EventError> {
        use CreatureCastManaRider::*;
        match rider {
            Haste => self.haste = Some(PaidEntryHaste::ZoneObject),
            TemporaryHaste | DragonTemporaryHaste if rider == TemporaryHaste || dragon => {
                self.haste.get_or_insert(PaidEntryHaste::UntilEndOfTurn);
            }
            EntryPlusOneCounter => {
                self.plus_one_counters = self
                    .plus_one_counters
                    .checked_add(1)
                    .ok_or(EventError::Invalid("paid entry counter overflow"))?;
            }
            DragonTemporaryHaste => {}
            TemporaryHaste => unreachable!("temporary haste has no subtype requirement"),
        }
        Ok(())
    }
}

pub fn paid_entry_mana(
    host: &dyn crate::host::EventsZonesHost,
    state: &State,
    spell: ObjectRef,
) -> Result<PaidEntryMana, EventError> {
    let mut result = PaidEntryMana::default();
    let Some(entry) = crate::game::scheduler::stack(state).last().filter(|entry| {
        entry.object.source == Some(spell)
            && entry.object.kind == crate::game::scheduler::StackKind::Spell
            && !entry.is_copy
    }) else {
        return Ok(result);
    };
    let Some(paid) = entry.paid_cost.as_ref() else {
        return Ok(result);
    };
    if !paid.spent_sources.iter().any(|portion| {
        portion
            .production_event
            .and_then(|event| event_at(state, event))
            .is_some_and(|row| {
                matches!(
                    row.kind,
                    EventKind::ManaProduced {
                        restriction: Some(ManaSpendRestriction::CreatureCastRider(_)),
                        ..
                    }
                )
            })
    }) {
        return Ok(result);
    }
    let Some(cast_event) = entry.action_announcement else {
        return Err(EventError::Invalid(
            "entry mana needs the original cast announcement",
        ));
    };
    let Some(EventKind::SpellCast {
        seat,
        source,
        ability,
        spent_sources,
        facts,
        ..
    }) = event_at(state, cast_event).map(|row| &row.kind)
    else {
        return Err(EventError::Invalid(
            "entry mana lost its original committed cast",
        ));
    };
    if *seat != entry.object.controller
        || *seat != paid.payer
        || *source != spell
        || *ability != paid.ability
        || *spent_sources != paid.spent_sources
    {
        return Err(EventError::Invalid(
            "entry mana differs from the committed cast",
        ));
    }
    let Some(facts) = facts.as_ref().filter(|facts| {
        facts.reference == spell && facts.controller == *seat && facts.has_type(CardType::Creature)
    }) else {
        return Ok(result);
    };
    let dragon = facts.all_creature_types
        || facts
            .subtypes
            .iter()
            .any(|kind| kind.eq_ignore_ascii_case("dragon"));
    let mut counted = BTreeSet::new();
    for portion in spent_sources {
        let Some(production) = portion.production_event.filter(|event| *event < cast_event) else {
            continue;
        };
        let Some(EventKind::ManaProduced {
            seat: producer,
            source,
            restriction: Some(ManaSpendRestriction::CreatureCastRider(rider)),
            bundle,
            ..
        }) = event_at(state, production).map(|row| &row.kind)
        else {
            continue;
        };
        if producer != seat
            || *source != portion.source
            || portion.amounts == [0; 6]
            || portion
                .amounts
                .iter()
                .zip(host.mana_bundle_before(state, production, Some(cast_event), *bundle))
                .any(|(spent, produced)| *spent > produced)
        {
            return Err(EventError::Invalid(
                "entry mana lacks its original production",
            ));
        }
        if counted.insert(production) {
            result.add(*rider, dragon)?;
        }
    }
    Ok(result)
}

pub trait PaidEntryHasteExt: Sized {
    fn install(
        self,
        host: &dyn crate::host::EventsZonesHost,
        state: &mut State,
        catalog: &Catalog,
        recipient: ObjectRef,
    ) -> Result<(), EventError>;
}

impl PaidEntryHasteExt for PaidEntryHaste {
    fn install(
        self,
        host: &dyn crate::host::EventsZonesHost,
        state: &mut State,
        catalog: &Catalog,
        recipient: ObjectRef,
    ) -> Result<(), EventError> {
        match self {
            Self::ZoneObject => {
                host.add_zone_object_keywords(state, catalog, recipient, vec![Keyword::Haste])
            }
            Self::UntilEndOfTurn => host.add_until_end_of_turn(
                state,
                catalog,
                recipient,
                Modifier {
                    power: 0,
                    toughness: 0,
                    keywords: vec![Keyword::Haste],
                    remove_keywords: vec![],
                    protection: vec![],
                    granted_abilities: vec![],
                },
            ),
        }
        .map_err(EventError::Dependency)
    }
}

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;

    #[test]
    fn paid_entry_mana_distinguishes_dragon_qualification_and_haste_lifetimes() {
        use CreatureCastManaRider::*;
        let mut entry = PaidEntryMana::default();
        entry.add(DragonTemporaryHaste, false).unwrap();
        assert_eq!(entry.haste, None);
        entry.add(DragonTemporaryHaste, true).unwrap();
        assert_eq!(entry.haste, Some(PaidEntryHaste::UntilEndOfTurn));
        entry.add(Haste, false).unwrap();
        entry.add(TemporaryHaste, false).unwrap();
        assert_eq!(entry.haste, Some(PaidEntryHaste::ZoneObject));
        entry.add(EntryPlusOneCounter, true).unwrap();
        entry.add(EntryPlusOneCounter, false).unwrap();
        assert_eq!(entry.plus_one_counters, 2);
    }
}
