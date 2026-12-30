//! Drive the Catalog-normalized subset through the ordinary event owners.

use super::{
    EffectProgress, batch::canonical, cause, completed, effect_error, finish_damage, invalid_state,
    publish_draws_to,
};
use crate::game::artifacts::Catalog;
use crate::game::artifacts::instruction_path::InstructionPath;
use crate::game::events;
use crate::game::scheduler::StackEntry;
use crate::game::state::State;
use crate::game::wire::Error;

pub(super) fn prepare(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
) -> Result<Option<canonical::PreparedCanonicalEffect>, Error> {
    let ability = super::resolution_ability(catalog, entry)?
        .ok_or_else(|| invalid_state("normalized instruction has no exact ability identity"))?;
    let current = super::current_instruction(catalog, entry)?
        .ok_or_else(|| invalid_state("normalized instruction has no exact selected body"))?;
    let ability = &ability.id;
    let mode = current.mode;
    let effect = match mode {
        Some(mode) => catalog.normalized_effect_in_mode(ability, mode, path),
        None => catalog.normalized_effect(ability, path),
    }
    .ok_or_else(|| {
        invalid_state("normalized instruction is absent from the authenticated catalog path")
    })?;
    canonical::prepare(state, catalog, entry, effect, cause(entry))
}

pub(super) fn execute(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
) -> Result<Option<EffectProgress>, Error> {
    use canonical::PreparedCanonicalEffect::{Damage, Destruction, Draw, Life};

    Ok(match prepare(state, catalog, entry, path)? {
        Some(Damage(proposals)) => {
            if proposals.is_empty() {
                Some(completed(false))
            } else {
                let progress = events::prepare_damage_with_catalog(state, catalog, proposals)
                    .map_err(|error| effect_error(entry, error))?;
                Some(finish_damage(state, catalog, entry, progress)?)
            }
        }
        Some(Destruction(proposals)) => {
            if proposals.is_empty() {
                Some(completed(false))
            } else {
                let draft = events::prepare_destructions(state, catalog, proposals, Vec::new())
                    .map_err(|error| effect_error(entry, error))?;
                events::commit_destructions(state, catalog, draft)
                    .map_err(|error| effect_error(entry, error))?;
                Some(completed(true))
            }
        }
        Some(Draw { seat, amount }) => {
            if catalog.schema_version() >= 5 {
                Some(super::draws::start(state, catalog, entry, seat, amount)?)
            } else {
                publish_draws_to(state, catalog, entry, seat, amount)?;
                Some(completed(true))
            }
        }
        Some(Life(plan)) => {
            events::apply_life_batch(state, catalog, plan)
                .map_err(|error| effect_error(entry, error))?;
            Some(completed(true))
        }
        None => None,
    })
}
