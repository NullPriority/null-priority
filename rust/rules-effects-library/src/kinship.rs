//! Kinship runtime helpers (CR 207.2c, CR 205.3m, CR 702.73a).

#[allow(unused_imports)]
use crate::ext_prelude::*;

use std::collections::BTreeSet;

use np_card_program::artifacts::instruction_path::{InstructionBranch, InstructionPath};
use np_card_program::artifacts::{Keyword, Operation};
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::scheduler::StackEntry;
use np_rules_state_data::state::{ObjectRef, State};
use np_rules_state_data::wire::Error;

use crate::compat::{completed, invalid_state};
use crate::host::{EffectProgress, EffectsLibraryHost};

/// Canonical creature-type snapshot extracted for Kinship comparison (CR 205.3m).
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct CreatureTypeSnapshot {
    pub(crate) all_creature_types: bool,
    pub(crate) creature_types: BTreeSet<String>,
}

impl CreatureTypeSnapshot {
    /// Extract only recognized CR 205.3m creature subtypes (case-insensitive).
    pub(crate) fn from_subtypes(subtypes: &[String], all_creature_types: bool) -> Self {
        let mut creature_types = BTreeSet::new();
        for raw in subtypes {
            let lower = raw.trim().to_ascii_lowercase();
            if np_card_program::vocabulary::CREATURE_SUBTYPES
                .binary_search(&lower.as_str())
                .is_ok()
            {
                creature_types.insert(lower);
            }
        }
        Self {
            all_creature_types,
            creature_types,
        }
    }

    pub(crate) fn has_any_creature_type(&self) -> bool {
        self.all_creature_types || !self.creature_types.is_empty()
    }

    pub(crate) fn shares_creature_type_with(&self, other: &Self) -> bool {
        if self.all_creature_types {
            return other.has_any_creature_type();
        }
        if other.all_creature_types {
            return self.has_any_creature_type();
        }
        self.creature_types
            .iter()
            .any(|subtype| other.creature_types.contains(subtype))
    }
}

/// Resolve the ability source's creature types from live battlefield facts,
/// falling back to LKI if the source left the battlefield before resolution (CR 608.2h).
pub fn source_creature_types(
    host: &dyn EffectsLibraryHost,
    state: &State,
    catalog: &Catalog,
    source: ObjectRef,
) -> Result<Option<CreatureTypeSnapshot>, Error> {
    if let Some(facts) = host.current_characteristics(state, catalog, source)? {
        return Ok(Some(CreatureTypeSnapshot::from_subtypes(
            &facts.subtypes,
            facts.all_creature_types,
        )));
    }
    let Some(card) = state.cards.get(&source.id) else {
        return Ok(None);
    };
    let Some(def) = catalog.card(&card.definition) else {
        return Ok(None);
    };
    let all_types = def.keywords.contains(&Keyword::Changeling);
    Ok(Some(CreatureTypeSnapshot::from_subtypes(
        &def.subtypes,
        all_types,
    )))
}

/// Read the top library card's creature types from its printed definition.
pub fn library_card_creature_types(
    state: &State,
    catalog: &Catalog,
    card: ObjectRef,
) -> Result<CreatureTypeSnapshot, Error> {
    let obj = state.object(card).map_err(|error| invalid_state(error.to_string()))?;
    let def = catalog
        .card(&obj.definition)
        .ok_or_else(|| invalid_state("kinship top card definition is missing from catalog"))?;
    let all_types = def.keywords.contains(&Keyword::Changeling);
    Ok(CreatureTypeSnapshot::from_subtypes(&def.subtypes, all_types))
}

/// Execute `Operation::KinshipReveal { followup }`.
pub fn execute_kinship_reveal(
    host: &dyn EffectsLibraryHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    operation: &Operation,
    current_path: &InstructionPath,
) -> Result<EffectProgress, Error> {
    let Operation::KinshipReveal { followup } = operation else {
        return Err(invalid_state("expected Operation::KinshipReveal"));
    };
    if followup.is_empty() {
        return Err(invalid_state(
            "kinship reveal requires at least one followup operation",
        ));
    }
    let controller = entry.object.controller;
    let Some(source_ref) = entry.object.source else {
        return Ok(completed(false));
    };
    let Some(top_card) = state.top_of_library(controller) else {
        return Ok(completed(false));
    };
    let Some(source_types) = source_creature_types(host, state, catalog, source_ref)? else {
        return Ok(completed(false));
    };
    let top_types = library_card_creature_types(state, catalog, top_card)?;
    if !source_types.shares_creature_type_with(&top_types) {
        return Ok(completed(false));
    }
    host.publish_selected_library_reveal(state, controller, &[top_card], host.effect_cause(entry))
        .map_err(|error| invalid_state(error.to_string()))?;
    if let Some(child_path) = host.enter_branch(operation, current_path, InstructionBranch::Then)? {
        return host.execute_v4_path(state, catalog, entry, child_path);
    }
    Ok(completed(true))
}

#[cfg(test)]
mod tests {
    #[allow(unused_imports)]
    use crate::ext_prelude::*;
    use super::*;

    fn s(items: &[&str]) -> Vec<String> {
        items.iter().map(|item| (*item).to_owned()).collect()
    }

    #[test]
    fn shared_creature_type_matches_case_insensitively() {
        let source = CreatureTypeSnapshot::from_subtypes(&s(&["Elemental", "Shaman"]), false);
        let top = CreatureTypeSnapshot::from_subtypes(&s(&["shaman"]), false);
        assert!(source.shares_creature_type_with(&top));
        assert!(top.shares_creature_type_with(&source));
    }

    #[test]
    fn non_creature_subtypes_do_not_match() {
        let source = CreatureTypeSnapshot::from_subtypes(&s(&["Equipment", "Forest"]), false);
        let top = CreatureTypeSnapshot::from_subtypes(&s(&["equipment", "forest"]), false);
        assert!(!source.has_any_creature_type());
        assert!(!source.shares_creature_type_with(&top));
    }

    #[test]
    fn changeling_matches_any_creature_type_but_not_typeless() {
        let changeling = CreatureTypeSnapshot::from_subtypes(&[], true);
        let kithkin = CreatureTypeSnapshot::from_subtypes(&s(&["Kithkin", "Scout"]), false);
        let instant = CreatureTypeSnapshot::from_subtypes(&s(&["Arcane"]), false);
        let typeless = CreatureTypeSnapshot::from_subtypes(&[], false);

        assert!(changeling.shares_creature_type_with(&kithkin));
        assert!(kithkin.shares_creature_type_with(&changeling));
        assert!(!changeling.shares_creature_type_with(&instant));
        assert!(!changeling.shares_creature_type_with(&typeless));
    }

    #[test]
    fn disjoint_creature_types_do_not_match() {
        let goblin = CreatureTypeSnapshot::from_subtypes(&s(&["Goblin", "Warrior"]), false);
        let wolf = CreatureTypeSnapshot::from_subtypes(&s(&["Elf", "Shaman"]), false);
        assert!(!goblin.shares_creature_type_with(&wolf));
    }

    #[test]
    fn mixed_creature_and_non_creature_subtypes_ignore_non_creature() {
        let source = CreatureTypeSnapshot::from_subtypes(&s(&["Aura", "Goblin"]), false);
        let top_aura = CreatureTypeSnapshot::from_subtypes(&s(&["Aura"]), false);
        let top_goblin = CreatureTypeSnapshot::from_subtypes(&s(&["Goblin"]), false);
        assert!(!source.shares_creature_type_with(&top_aura));
        assert!(source.shares_creature_type_with(&top_goblin));
    }
}
