//! PyO3 bindings for `_np_rules_native::mana_search`.

use _np_rules_native::mana_search::{self, Bonus, Choice, Pool};
use pyo3::prelude::*;
use pyo3::types::PyTuple;

#[derive(FromPyObject)]
#[pyo3(from_item_all)]
pub struct Mode {
    pub base: Pool,
    pub multipliers: Vec<(u8, i64)>,
    pub bonuses: Vec<Bonus>,
    pub base_fundable: bool,
    pub conditional: bool,
    pub consumed: bool,
    pub life: i64,
}

impl From<Mode> for mana_search::Mode {
    fn from(mode: Mode) -> Self {
        Self {
            base: mode.base,
            multipliers: mode.multipliers,
            bonuses: mode.bonuses,
            base_fundable: mode.base_fundable,
            conditional: mode.conditional,
            consumed: mode.consumed,
            life: mode.life,
        }
    }
}

#[derive(FromPyObject)]
#[pyo3(from_item_all)]
pub struct Source {
    pub index: u8,
    pub snow: bool,
    pub modes: Vec<Mode>,
}

impl From<Source> for mana_search::Source {
    fn from(source: Source) -> Self {
        Self {
            index: source.index,
            snow: source.snow,
            modes: source.modes.into_iter().map(Into::into).collect(),
        }
    }
}

#[derive(FromPyObject)]
#[pyo3(from_item_all)]
pub struct Demand {
    pub fixed: Pool,
    pub reserve: Pool,
    pub generic: i64,
    pub snow: i64,
}

impl From<Demand> for mana_search::Demand {
    fn from(demand: Demand) -> Self {
        Self {
            fixed: demand.fixed,
            reserve: demand.reserve,
            generic: demand.generic,
            snow: demand.snow,
        }
    }
}

#[pyfunction]
pub fn select_mana_sources(
    py: Python<'_>,
    groups: Vec<Source>,
    initial: Pool,
    snow: Pool,
    demand: Demand,
    prefer_lower_life: bool,
) -> Option<(bool, Vec<Choice>, usize)> {
    let groups: Vec<mana_search::Source> = groups.into_iter().map(Into::into).collect();
    let demand: mana_search::Demand = demand.into();
    let search =
        || mana_search::select_mana_sources(&groups, initial, snow, &demand, prefer_lower_life);
    // Large searches use only owned native facts. Other games can make
    // progress while this actor waits for its ordered plan.
    if groups.len() >= 12 {
        py.detach(search)
    } else {
        search()
    }
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add("MANA_SEARCH_ABI", 3)?;
    module.add(
        "MANA_SEARCH_COLORS",
        PyTuple::new(module.py(), mana_search::COLORS)?,
    )?;
    module.add_function(wrap_pyfunction!(select_mana_sources, module)?)?;
    Ok(())
}
