//! Required public roles for APNAP keep choices and their simultaneous complement.

#[allow(unused_imports)]
use crate::ext_prelude::*;

use super::*;
use np_card_program::artifacts::private_selection::{KeepPermanentRole, KeepPermanentTypes};

type Role = (KeepPermanentRole, &'static [CardType]);

pub fn chooser(
    host: &dyn crate::host::EffectsPrivateHost,
    entry: &StackEntry,
    seat: SeatId,
    choice: np_card_program::artifacts::private_selection::KeepChoiceActor,
) -> Result<SeatId, Error> {
    use np_card_program::artifacts::private_selection::KeepChoiceActor;
    let controller_chooses = match choice {
        KeepChoiceActor::AffectedPlayer => false,
        KeepChoiceActor::Controller => true,
        KeepChoiceActor::ControllerIfBlackAndRedSpent if entry.is_copy => false,
        KeepChoiceActor::ControllerIfBlackAndRedSpent => {
            let spent = &host.bindings_paid_spell_receipt(entry)?.mana_spent;
            spent[ManaColor::Black.index()] > 0 && spent[ManaColor::Red.index()] > 0
        }
    };
    Ok(if controller_chooses {
        entry.object.controller
    } else {
        seat
    })
}

fn roles(mode: KeepPermanentTypes) -> &'static [Role] {
    use CardType::*;
    const ARTIFACT: Role = (KeepPermanentRole::Artifact, &[Artifact]);
    const CREATURE: Role = (KeepPermanentRole::Creature, &[Creature]);
    const ENCHANTMENT: Role = (KeepPermanentRole::Enchantment, &[Enchantment]);
    const LAND: Role = (KeepPermanentRole::Land, &[Land]);
    const PLANESWALKER: Role = (KeepPermanentRole::Planeswalker, &[Planeswalker]);
    const BATTLE: Role = (KeepPermanentRole::Battle, &[Battle]);
    match mode {
        KeepPermanentTypes::FourNonlandTypes | KeepPermanentTypes::FourTypesKeepLands => {
            &[ARTIFACT, CREATURE, ENCHANTMENT, PLANESWALKER]
        }
        KeepPermanentTypes::AllPermanentTypes => {
            &[ARTIFACT, CREATURE, ENCHANTMENT, LAND, PLANESWALKER, BATTLE]
        }
        KeepPermanentTypes::ArtifactCreatureEnchantmentLand => {
            &[ARTIFACT, CREATURE, ENCHANTMENT, LAND]
        }
        KeepPermanentTypes::OneCreatureOrPlaneswalker => &[(
            KeepPermanentRole::CreatureOrPlaneswalker,
            &[Creature, Planeswalker],
        )],
    }
}

pub struct KeepPlan {
    domain: Vec<ObjectRef>,
    roles: Vec<(KeepPermanentRole, Vec<ObjectRef>)>,
}

impl KeepPlan {
    pub(super) fn read(
        host: &dyn crate::host::EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        seat: SeatId,
        mode: KeepPermanentTypes,
    ) -> Result<Self, Error> {
        let definitions = roles(mode);
        let mut plan = Self {
            domain: Vec::new(),
            roles: definitions
                .iter()
                .map(|(name, _)| (*name, Vec::new()))
                .collect(),
        };
        for card in state.battlefield().filter(|card| !card.phased_out) {
            let object = card.reference();
            let Some(facts) = host.current_characteristics(state, catalog, object)?
            else {
                continue;
            };
            if facts.controller != seat
                || (mode == KeepPermanentTypes::FourNonlandTypes && facts.has_type(CardType::Land))
                || (mode == KeepPermanentTypes::OneCreatureOrPlaneswalker
                    && !definitions[0].1.iter().any(|&kind| facts.has_type(kind)))
            {
                continue;
            }
            if mode != KeepPermanentTypes::FourTypesKeepLands || !facts.has_type(CardType::Land) {
                plan.domain.push(object);
            }
            for ((_, eligible), (_, types)) in plan.roles.iter_mut().zip(definitions) {
                if types.iter().any(|&kind| facts.has_type(kind)) {
                    eligible.push(object);
                }
            }
        }
        plan.roles.retain(|(_, eligible)| !eligible.is_empty());
        Ok(plan)
    }

    pub(super) fn has_choice(&self) -> bool {
        !self.roles.is_empty()
    }

    pub(super) fn offered(&self) -> (Vec<ObjectRef>, u16) {
        let mut objects: Vec<_> = self
            .roles
            .iter()
            .flat_map(|(_, eligible)| eligible)
            .copied()
            .collect();
        objects.sort_unstable();
        objects.dedup();
        (objects, self.roles.len() as u16)
    }

    pub(super) fn slots(&self) -> Vec<ChoiceSlot> {
        self.roles
            .iter()
            .map(|(slot, eligible)| ChoiceSlot {
                id: slot.slot().into(),
                min: 1,
                max: 1,
                options: eligible
                    .iter()
                    .map(|&object| ChoiceValue::Target {
                        target: Target::Object { object },
                    })
                    .collect(),
            })
            .collect()
    }

    pub(super) fn decode(&self, choices: &Selection) -> Result<Vec<ObjectRef>, Error> {
        let fail = || {
            Error::new(
                ErrorCode::InvalidSelection,
                "choose exactly one eligible permanent per offered role",
            )
        };
        if choices.choices.len() != self.roles.len() {
            return Err(fail());
        }
        let selected: Vec<_> = self
            .roles
            .iter()
            .map(|(role, _)| {
                let choice = choices
                    .choices
                    .iter()
                    .find(|choice| choice.slot == role.slot())
                    .ok_or_else(fail)?;
                match choice.values.as_slice() {
                    [
                        ChoiceValue::Target {
                            target: Target::Object { object },
                        },
                    ] => Ok(*object),
                    _ => Err(fail()),
                }
            })
            .collect::<Result<_, _>>()?;
        if !self.valid(&selected) {
            return Err(fail());
        }
        Ok(selected)
    }

    // Saved selections retain one reference per role in canonical order.
    // A multitype permanent can fulfill multiple roles and is kept only once.
    pub(super) fn valid(&self, selected: &[ObjectRef]) -> bool {
        selected.len() == self.roles.len()
            && self
                .roles
                .iter()
                .zip(selected)
                .all(|((_, eligible), object)| eligible.contains(object))
    }

    pub(super) fn receipts(
        &self,
        kept: &[ObjectRef],
    ) -> Result<Vec<(KeepPermanentRole, ObjectRef)>, Error> {
        if !self.valid(kept) {
            return Err(invalid_state("permanent choices do not match their roles"));
        }
        Ok(self
            .roles
            .iter()
            .zip(kept)
            .map(|((role, _), &object)| (*role, object))
            .collect())
    }

    pub(super) fn sacrifice(self, kept: &[ObjectRef]) -> Result<Vec<ObjectRef>, Error> {
        if !self.valid(kept) {
            return Err(invalid_state(
                "permanent keep choices changed before sacrifice",
            ));
        }
        Ok(self
            .domain
            .into_iter()
            .filter(|object| !kept.contains(object))
            .collect())
    }
}
