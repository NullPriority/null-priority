//! PyO3 bindings for `_np_rules_native::ordered_mana`.

use _np_rules_native::mana_search::Pool;
use _np_rules_native::ordered_mana::{self, OrderedStep};
use pyo3::prelude::*;

#[derive(FromPyObject)]
#[pyo3(from_item_all)]
pub struct FundingMode {
    pub gain: Pool,
    pub price: Option<(Pool, i64)>,
}

impl From<FundingMode> for ordered_mana::FundingMode {
    fn from(mode: FundingMode) -> Self {
        Self {
            gain: mode.gain,
            price: mode.price,
        }
    }
}

#[pyfunction]
pub fn ordered_fixed_mana(
    py: Python<'_>,
    groups: Vec<Vec<FundingMode>>,
    initial: Pool,
    fixed: Pool,
    generic: i64,
    reserve: Pool,
) -> Option<(bool, Vec<OrderedStep>, Pool)> {
    let groups: Vec<Vec<ordered_mana::FundingMode>> = groups
        .into_iter()
        .map(|group| group.into_iter().map(Into::into).collect())
        .collect();
    py.detach(|| ordered_mana::ordered_unrestricted(&groups, initial, fixed, generic, reserve))
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add("ORDERED_FIXED_MANA_ABI", 1)?;
    module.add_function(wrap_pyfunction!(ordered_fixed_mana, module)?)?;
    Ok(())
}
