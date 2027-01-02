//! Local resolution frames for checked repeated-mode declarations.

use super::{bindings, checked_mode_parts, invalid_state, resolution_ability};
use crate::host::EffectsCoreHost;
use np_rules_state_data::artifacts::{AbilityDefinition, Catalog, TargetRequirement, target_plan};
use np_rules_state_data::scheduler::StackEntry;
use np_rules_state_data::state::State;
use np_rules_state_data::wire::Error;
use std::ops::Range;

pub struct Occurrence<'a> {
    pub requirements: &'a [TargetRequirement],
    pub range: Range<usize>,
}

pub fn active<'a>(
    host: &dyn EffectsCoreHost,
    catalog: &'a Catalog,
    ability: &'a AbilityDefinition,
    entry: &StackEntry,
) -> Result<Option<Occurrence<'a>>, Error> {
    if !entry.reflexive_body.is_empty()
        || !target_plan::uses_occurrence_local_modes(ability, catalog.schema_version())
    {
        return Ok(None);
    }
    let mut instruction = entry.instruction;
    let mut target_start = 0;
    for body in checked_mode_parts(host, ability, entry)? {
        let target_end = target_start + body.targets.len();
        if instruction < body.instructions.len() {
            return Ok(Some(Occurrence {
                requirements: body.targets,
                range: target_start..target_end,
            }));
        }
        instruction -= body.instructions.len();
        target_start = target_end;
    }
    Ok(None)
}

pub fn frame(
    host: &dyn EffectsCoreHost,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<Option<StackEntry>, Error> {
    let Some(ability) = resolution_ability(host, catalog, entry)? else {
        return Ok(None);
    };
    let Some(occurrence) = active(host, catalog, ability, entry)? else {
        return Ok(None);
    };
    super::target_bindings(host, catalog, Some(ability), entry)?;
    let mut scoped = entry.clone();
    scoped.object.targets = entry
        .object
        .targets
        .get(occurrence.range)
        .ok_or_else(|| invalid_state("mode occurrence lost its declared targets"))?
        .to_vec();
    Ok(Some(scoped))
}

pub fn legal(
    host: &dyn EffectsCoreHost,
    catalog: &Catalog,
    state: &State,
    scoped: &StackEntry,
) -> Result<bool, Error> {
    let ability = resolution_ability(host, catalog, scoped)?
        .ok_or_else(|| invalid_state("mode occurrence lost its ability"))?;
    let occurrence = active(host, catalog, ability, scoped)?
        .ok_or_else(|| invalid_state("mode occurrence lost its body"))?;
    for (requirement, target) in occurrence.requirements.iter().zip(&scoped.object.targets) {
        if !host.target_is_legal(
            state,
            catalog,
            bindings::target_context(scoped),
            requirement,
            target,
        )? {
            return Ok(false);
        }
    }
    Ok(true)
}
