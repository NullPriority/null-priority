//! Local resolution frames for checked repeated-mode declarations.

use super::{bindings, checked_mode_parts, invalid_state, resolution_ability};
use crate::game::actions;
use crate::game::artifacts::{AbilityDefinition, Catalog, TargetRequirement, target_plan};
use crate::game::scheduler::StackEntry;
use crate::game::state::State;
use crate::game::wire::Error;
use std::ops::Range;

pub(super) struct Occurrence<'a> {
    pub(super) requirements: &'a [TargetRequirement],
    pub(super) range: Range<usize>,
}

pub(super) fn active<'a>(
    catalog: &'a Catalog, ability: &'a AbilityDefinition, entry: &StackEntry,
) -> Result<Option<Occurrence<'a>>, Error> {
    if !entry.reflexive_body.is_empty()
        || !target_plan::uses_occurrence_local_modes(ability, catalog.schema_version())
    {
        return Ok(None);
    }
    let mut instruction = entry.instruction;
    let mut target_start = 0;
    for body in checked_mode_parts(ability, entry)? {
        let target_end = target_start + body.targets.len();
        if instruction < body.instructions.len() {
            return Ok(Some(Occurrence { requirements: body.targets, range: target_start..target_end }));
        }
        instruction -= body.instructions.len();
        target_start = target_end;
    }
    Ok(None)
}

pub(super) fn frame(catalog: &Catalog, entry: &StackEntry) -> Result<Option<StackEntry>, Error> {
    let Some(ability) = resolution_ability(catalog, entry)? else { return Ok(None) };
    let Some(occurrence) = active(catalog, ability, entry)? else { return Ok(None) };
    // Start and restore both arrive with the complete declaration. The local projection is
    // ephemeral. Its original mode roster and stack instruction still seal the authored path.
    super::target_bindings(catalog, Some(ability), entry)?;
    let mut scoped = entry.clone();
    scoped.object.targets = entry.object.targets.get(occurrence.range)
        .ok_or_else(|| invalid_state("mode occurrence lost its declared targets"))?.to_vec();
    Ok(Some(scoped))
}

pub(super) fn legal(catalog: &Catalog, state: &State, scoped: &StackEntry) -> Result<bool, Error> {
    let ability = resolution_ability(catalog, scoped)?
        .ok_or_else(|| invalid_state("mode occurrence lost its ability"))?;
    let occurrence = active(catalog, ability, scoped)?
        .ok_or_else(|| invalid_state("mode occurrence lost its body"))?;
    for (requirement, target) in occurrence.requirements.iter().zip(&scoped.object.targets) {
        if !actions::target_is_legal(state, catalog, bindings::target_context(scoped), requirement, target)? {
            return Ok(false);
        }
    }
    Ok(true)
}
