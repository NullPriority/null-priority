//! Kinship runtime helpers (CR 207.2c, CR 205.3m, CR 702.73a).
//!
//! Resolves `Operation::KinshipReveal { followup }`:
//! - Controller looks at the top card of their library (private if not revealed).
//! - Compares canonical CR 205.3m creature subtypes between the ability source
//!   (live battlefield characteristics via `layers::facts::current_characteristics`,
//!   falling back to LKI via `state.object_lki` when the source left the
//!   battlefield per CR 608.2h) and the top card of the library (including
//!   `Keyword::Changeling` / `all_creature_types` per CR 702.73a).
//! - If no creature type is shared (or library is empty), returns `Skipped`
//!   without revealing the card.
//! - If a creature type is shared, publicly reveals the top card via
//!   `events::publish_selected_library_reveal` and executes `followup` along
//!   `InstructionBranch::Then` so nested choices (e.g., APNAP discard) suspend,
//!   replay, and roll back cleanly.

use std::collections::BTreeSet;

use super::{cause, completed, creature_type, invalid_state, path, EffectProgress};
use crate::game::artifacts::instruction_path::{InstructionBranch, InstructionPath};
use crate::game::artifacts::{Catalog, Keyword, Operation};
use crate::game::events;
use crate::game::layers;
use crate::game::scheduler::StackEntry;
use crate::game::state::{ObjectRef, State};
use crate::game::wire::Error;

/// Canonical creature-type snapshot extracted for Kinship comparison (CR 205.3m).
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct CreatureTypeSnapshot {
    pub(crate) all_creature_types: bool,
    pub(crate) creature_types: BTreeSet<String>,
}

impl CreatureTypeSnapshot {
    /// Extract only recognized CR 205.3m creature subtypes (case-insensitive).
    /// Non-creature subtypes (e.g., `Equipment`, `Aura`, `Arcane`, `Forest`) are excluded.
    pub(crate) fn from_subtypes(subtypes: &[String], all_creature_types: bool) -> Self {
        let mut creature_types = BTreeSet::new();
        for raw in subtypes {
            let lower = raw.trim().to_ascii_lowercase();
            if creature_type::TYPES.binary_search(&lower.as_str()).is_ok() {
                creature_types.insert(lower);
            }
        }
        Self {
            all_creature_types,
            creature_types,
        }
    }

    /// True if this object has at least one creature type.
    pub(crate) fn has_any_creature_type(&self) -> bool {
        self.all_creature_types || !self.creature_types.is_empty()
    }

    /// True if `self` and `other` share at least one creature type (CR 205.3m, CR 702.73a).
    /// A permanent with no creature types (e.g., a face-down 2/2 manifest creature)
    /// shares a creature type with nothing—not even a Changeling.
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
pub(crate) fn source_creature_types(
    state: &State,
    catalog: &Catalog,
    source: ObjectRef,
) -> Result<Option<CreatureTypeSnapshot>, Error> {
    if let Some(facts) = layers::current_characteristics(state, catalog, source)? {
        return Ok(Some(CreatureTypeSnapshot::from_subtypes(
            &facts.subtypes,
            facts.all_creature_types,
        )));
    }
    let Ok(lki) = state.object_lki(source) else {
        return Ok(None);
    };
    let Some(def) = catalog.card(&lki.definition) else {
        return Ok(None);
    };
    let all_types = def.keywords.contains(&Keyword::Changeling);
    Ok(Some(CreatureTypeSnapshot::from_subtypes(
        &def.subtypes,
        all_types,
    )))
}

/// Read the top library card's creature types from its printed definition
/// (Changeling applies in all zones as a CDA per CR 604.3 / CR 702.73a).
pub(crate) fn library_card_creature_types(
    state: &State,
    catalog: &Catalog,
    card: ObjectRef,
) -> Result<CreatureTypeSnapshot, Error> {
    let obj = state
        .object(card)
        .map_err(|error| invalid_state(error))?;
    let def = catalog
        .card(&obj.definition)
        .ok_or_else(|| invalid_state("kinship top card definition is missing from catalog"))?;
    let all_types = def.keywords.contains(&Keyword::Changeling);
    Ok(CreatureTypeSnapshot::from_subtypes(&def.subtypes, all_types))
}

/// Execute `Operation::KinshipReveal { followup }`.
pub(crate) fn execute_kinship_reveal(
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
    let Some(source_types) = source_creature_types(state, catalog, source_ref)? else {
        return Ok(completed(false));
    };
    let top_types = library_card_creature_types(state, catalog, top_card)?;
    if !source_types.shares_creature_type_with(&top_types) {
        return Ok(completed(false));
    }
    events::publish_selected_library_reveal(state, controller, &[top_card], cause(entry))
        .map_err(|error| invalid_state(error))?;
    if let Some(child_path) = path::enter_branch(operation, current_path, InstructionBranch::Then)?
    {
        return super::execute_v4_path(state, catalog, entry, child_path);
    }
    Ok(completed(true))
}

#[cfg(test)]
mod tests {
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
