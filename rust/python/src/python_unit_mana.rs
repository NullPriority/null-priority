use pyo3::intern;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyFrozenSet, PyInt, PySet, PyString, PyTuple, PyType};
use std::collections::HashMap;

use _np_rules_native::mana_search::{self, Pool};
use _np_rules_native::ordered_mana::{self, FundingMode, OrderedStep};

type ColorKeys<'py> = [&'py Bound<'py, PyString>; 6];

fn color_keys(py: Python<'_>) -> ColorKeys<'_> {
    [
        intern!(py, "W"),
        intern!(py, "U"),
        intern!(py, "B"),
        intern!(py, "R"),
        intern!(py, "G"),
        intern!(py, "C"),
    ]
}

fn nonnegative_pool<'py>(value: &Bound<'py, PyAny>, keys: &ColorKeys<'py>) -> Option<Pool> {
    let value = value.cast_exact::<PyDict>().ok()?;
    if value.len() != keys.len()
        || !value
            .iter()
            .all(|(key, _)| key.is_exact_instance_of::<PyString>())
    {
        return None;
    }
    let mut amounts = [0; 6];
    for (index, key) in keys.iter().enumerate() {
        let amount = value.get_item(*key).ok()??;
        amounts[index] = nonnegative_amount(&amount)?;
    }
    Some(amounts)
}

fn nonnegative_amount(value: &Bound<'_, PyAny>) -> Option<i64> {
    let amount = value.cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?;
    (amount >= 0).then_some(amount)
}

fn exact_payment_fields(value: &Bound<'_, PyAny>, allows_generic: bool) -> Option<(Pool, i64)> {
    let value = value.cast_exact::<PyDict>().ok()?;
    let mut colors = [0; 6];
    let mut generic = 0;
    for (name, count) in value.iter() {
        let name = name.cast_exact::<PyString>().ok()?.to_str().ok()?;
        let count = nonnegative_amount(&count)?;
        if name == "GENERIC" && allows_generic {
            generic = count;
        } else {
            let index = mana_search::COLORS
                .iter()
                .position(|symbol| *symbol == name)?;
            colors[index] = count;
        }
    }
    Some((colors, generic))
}

fn exact_funding_demand(
    demand: &Bound<'_, PyAny>,
    frozen_map: Option<&Bound<'_, PyType>>,
) -> Option<(Pool, i64)> {
    let raw = if frozen_map.is_some_and(|kind| demand.get_type().is(kind)) {
        demand.getattr(intern!(demand.py(), "_lookup")).ok()?
    } else {
        demand.clone()
    };
    // These price options were normalized to six mana types and generic. An
    // incomplete or replaced mapping needs the ordinary ownership path.
    if raw.cast_exact::<PyDict>().ok()?.len() != 7 {
        return None;
    }
    exact_payment_fields(&raw, true)
}

#[pyfunction]
pub fn pay_ordinary_mana<'py>(
    pool: &Bound<'py, PyAny>,
    demand: &Bound<'py, PyAny>,
    payment: &Bound<'py, PyAny>,
) -> Option<(Bound<'py, PyDict>, Bound<'py, PyDict>)> {
    let (available, _) = exact_payment_fields(pool, false)?;
    let (fixed, generic) = exact_payment_fields(demand, true)?;
    let explicit = if payment.is_none() {
        None
    } else {
        Some(exact_payment_fields(payment, false)?.0)
    };
    let (remaining, spent) =
        mana_search::ordinary_mana_payment(available, fixed, generic, explicit)?;
    let py = pool.py();
    let rest = PyDict::new(py);
    let used = PyDict::new(py);
    for (index, key) in color_keys(py).into_iter().enumerate() {
        rest.set_item(key, remaining[index]).ok()?;
        used.set_item(key, spent[index]).ok()?;
    }
    Some((rest, used))
}

#[pyclass(frozen)]
pub struct PreparedUnitManaQuote {
    capacity: Pool,
    by_source: HashMap<String, Pool>,
}

fn visit_excluded_sources(
    exclusions: &Bound<'_, PyAny>,
    mut visit: impl FnMut(&str),
) -> Option<()> {
    let mut apply = |source: Bound<'_, PyAny>| {
        visit(source.cast_exact::<PyString>().ok()?.to_str().ok()?);
        Some(())
    };
    if let Ok(set) = exclusions.cast_exact::<PySet>() {
        for source in set.iter() {
            apply(source)?;
        }
    } else if let Ok(set) = exclusions.cast_exact::<PyFrozenSet>() {
        for source in set.iter() {
            apply(source)?;
        }
    } else if !exclusions.is_none() {
        return None;
    }
    Some(())
}

#[pymethods]
impl PreparedUnitManaQuote {
    fn payable(
        &self,
        demand: &Bound<'_, PyAny>,
        starting_pool: &Bound<'_, PyAny>,
        exclusions: &Bound<'_, PyAny>,
    ) -> Option<bool> {
        let (fixed, generic) = exact_payment_fields(demand, true)?;
        let (starting, _) = exact_payment_fields(starting_pool, false)?;
        let mut capacity = self.capacity;
        visit_excluded_sources(exclusions, |source| {
            if let Some(removed) = self.by_source.get(source) {
                for (amount, decrement) in capacity.iter_mut().zip(removed) {
                    *amount -= decrement;
                }
            }
        })?;
        Some(unit_capacity_pays(capacity, starting, fixed, generic))
    }

    fn payable_batch(
        &self,
        demands: &Bound<'_, PyTuple>,
        starting_pool: &Bound<'_, PyAny>,
    ) -> Option<Vec<bool>> {
        let (starting, _) = exact_payment_fields(starting_pool, false)?;
        demands
            .iter()
            .map(|demand| {
                let (fixed, generic) = exact_payment_fields(&demand, true)?;
                Some(unit_capacity_pays(self.capacity, starting, fixed, generic))
            })
            .collect()
    }
}

fn unit_capacity_pays(capacity: Pool, starting: Pool, fixed: Pool, generic: i64) -> bool {
    let excess = std::array::from_fn::<_, 6, _>(|color| {
        i128::from(starting[color]) + i128::from(capacity[color]) - i128::from(fixed[color])
    });
    excess.iter().all(|&amount| amount >= 0) && excess.iter().sum::<i128>() >= i128::from(generic)
}

#[pyfunction]
pub fn prepare_unit_mana_quote(rows: Vec<(String, String)>) -> Option<PreparedUnitManaQuote> {
    let mut capacity = [0i64; 6];
    let mut by_source = HashMap::with_capacity(rows.len());
    for (source, symbol) in rows {
        let color = mana_search::COLORS
            .iter()
            .position(|&candidate| candidate == symbol)?;
        by_source.entry(source).or_insert([0i64; 6])[color] += 1;
        capacity[color] += 1;
    }
    Some(PreparedUnitManaQuote {
        capacity,
        by_source,
    })
}

#[pyfunction]
pub fn select_unit_mana_sources<'py>(
    colors: &Bound<'py, PyAny>,
    starting: &Bound<'py, PyAny>,
    fixed: &Bound<'py, PyAny>,
    reserve: &Bound<'py, PyAny>,
    total: &Bound<'py, PyAny>,
) -> Option<(bool, Vec<usize>)> {
    let keys = color_keys(colors.py());
    let pool = |value| nonnegative_pool(value, &keys);
    let colors = colors.cast_exact::<PyTuple>().ok()?;
    let colors: Vec<_> = colors
        .iter()
        .map(|value| {
            let value = value.cast_exact::<PyString>().ok()?.to_str().ok()?;
            mana_search::COLORS
                .iter()
                .position(|symbol| *symbol == value)
        })
        .collect::<Option<_>>()?;
    let total = total.cast_exact::<PyInt>().ok()?.extract::<i64>().ok()?;
    let selected = mana_search::select_unit_sources(
        &colors,
        pool(starting)?,
        pool(fixed)?,
        pool(reserve)?,
        total,
    );
    Some((selected.is_some(), selected.unwrap_or_default()))
}

#[pyfunction]
pub fn unrestricted_snow_payment<'py>(
    pool: &Bound<'py, PyAny>,
    snowy: &Bound<'py, PyAny>,
    fixed: &Bound<'py, PyAny>,
    reserve: &Bound<'py, PyAny>,
    generic: &Bound<'py, PyAny>,
    required: &Bound<'py, PyAny>,
) -> Option<(bool, Pool)> {
    let keys = color_keys(pool.py());
    let allocated = mana_search::unrestricted_snow_payment(
        nonnegative_pool(pool, &keys)?,
        nonnegative_pool(snowy, &keys)?,
        nonnegative_pool(fixed, &keys)?,
        nonnegative_pool(reserve, &keys)?,
        nonnegative_amount(generic)?,
        nonnegative_amount(required)?,
    );
    Some((allocated.is_some(), allocated.unwrap_or_default()))
}

#[pyclass]
pub struct ExactManaPayments(mana_search::ManaPaymentBundles);

#[pymethods]
impl ExactManaPayments {
    fn __iter__(value: PyRef<'_, Self>) -> PyRef<'_, Self> {
        value
    }

    fn __next__<'py>(&mut self, py: Python<'py>) -> PyResult<Option<Bound<'py, PyDict>>> {
        let Some(bundle) = self.0.next() else {
            return Ok(None);
        };
        let result = PyDict::new(py);
        for (key, amount) in color_keys(py).into_iter().zip(bundle).rev() {
            if amount > 0 {
                result.set_item(key, amount)?;
            }
        }
        Ok(Some(result))
    }
}

#[pyfunction]
pub fn exact_mana_payments<'py>(
    pool: &Bound<'py, PyAny>,
    fixed: &Bound<'py, PyAny>,
    generic: &Bound<'py, PyAny>,
) -> Option<ExactManaPayments> {
    let fixed = fixed.cast_exact::<PyTuple>().ok()?;
    let mut amounts = [0; 6];
    if fixed.len() != amounts.len() {
        return None;
    }
    for (amount, value) in amounts.iter_mut().zip(fixed.iter()) {
        *amount = nonnegative_amount(&value)?;
    }
    Some(ExactManaPayments(mana_search::ManaPaymentBundles::new(
        nonnegative_pool(pool, &color_keys(pool.py()))?,
        amounts,
        nonnegative_amount(generic)?,
    )))
}

#[pyfunction]
#[pyo3(signature = (pool, demand, frozen_map=None))]
pub fn exact_mana_payments_from_demand(
    pool: &Bound<'_, PyAny>,
    demand: &Bound<'_, PyAny>,
    frozen_map: Option<&Bound<'_, PyType>>,
) -> Option<ExactManaPayments> {
    let (fixed, generic) = exact_funding_demand(demand, frozen_map)?;
    Some(ExactManaPayments(mana_search::ManaPaymentBundles::new(
        nonnegative_pool(pool, &color_keys(pool.py()))?,
        fixed,
        generic,
    )))
}

type FundingFields<'py> = (Bound<'py, PyAny>, Option<Bound<'py, PyAny>>);

fn funding_modes<'py>(
    fields: Vec<FundingFields<'py>>,
    frozen_map: Option<&Bound<'py, PyType>>,
) -> Option<Vec<FundingMode>> {
    fields
        .into_iter()
        .map(|(gain, option)| {
            Some(FundingMode {
                gain: exact_payment_fields(&gain, false)?.0,
                price: match option {
                    Some(option) => Some(exact_funding_demand(
                        &option.getattr(intern!(option.py(), "requirements")).ok()?,
                        frozen_map,
                    )?),
                    None => None,
                },
            })
        })
        .collect()
}

#[pyclass(frozen)]
pub struct PreparedFixedManaQuote {
    modes: Vec<Vec<FundingMode>>,
    by_source: HashMap<String, usize>,
}

#[pymethods]
impl PreparedFixedManaQuote {
    fn payable(
        &self,
        demand: &Bound<'_, PyAny>,
        starting_pool: &Bound<'_, PyAny>,
        exclusions: &Bound<'_, PyAny>,
    ) -> Option<bool> {
        let (fixed, generic) = exact_funding_demand(demand, None)?;
        let initial = nonnegative_pool(starting_pool, &color_keys(demand.py()))?;
        let mut excluded = 0;
        visit_excluded_sources(exclusions, |source| {
            if let Some(&position) = self.by_source.get(source) {
                excluded |= 1u128 << position;
            }
        })?;
        demand.py().detach(|| {
            ordered_mana::ordered_unrestricted_excluding(
                &self.modes,
                initial,
                fixed,
                generic,
                [0; 6],
                excluded,
                None,
            )
            .map(|(payable, _, _)| payable)
        })
    }
}

#[pyfunction]
#[pyo3(signature = (sources, frozen_map=None))]
pub fn prepare_fixed_mana_quote<'py>(
    sources: Vec<(Bound<'py, PyString>, Vec<FundingFields<'py>>)>,
    frozen_map: Option<&Bound<'py, PyType>>,
) -> Option<PreparedFixedManaQuote> {
    if sources.len() > ordered_mana::SOURCE_LIMIT {
        return None;
    }
    let mut modes = Vec::with_capacity(sources.len());
    let mut by_source = HashMap::with_capacity(sources.len());
    for (position, (source, fields)) in sources.into_iter().enumerate() {
        if by_source
            .insert(source.to_str().ok()?.to_owned(), position)
            .is_some()
        {
            return None;
        }
        modes.push(funding_modes(fields, frozen_map)?);
    }
    Some(PreparedFixedManaQuote { modes, by_source })
}

#[pyfunction]
#[pyo3(signature = (groups, initial, fixed, generic, reserve, frozen_map=None, life_debits=None, life_available=None))]
pub fn ordered_fixed_mana_from_fields<'py>(
    py: Python<'py>,
    groups: Vec<Vec<FundingFields<'py>>>,
    initial: &Bound<'py, PyAny>,
    fixed: &Bound<'py, PyAny>,
    generic: &Bound<'py, PyAny>,
    reserve: &Bound<'py, PyAny>,
    frozen_map: Option<&Bound<'py, PyType>>,
    life_debits: Option<Vec<Vec<Bound<'py, PyAny>>>>,
    life_available: Option<&Bound<'py, PyAny>>,
) -> Option<(bool, Vec<OrderedStep>, Pool)> {
    let keys = color_keys(py);
    let initial = nonnegative_pool(initial, &keys)?;
    let fixed = nonnegative_pool(fixed, &keys)?;
    let reserve = nonnegative_pool(reserve, &keys)?;
    let generic = nonnegative_amount(generic)?;
    let modes = groups
        .into_iter()
        .map(|group| funding_modes(group, frozen_map))
        .collect::<Option<Vec<_>>>()?;
    let debits;
    let life_budget = match (life_debits, life_available) {
        (None, None) => None,
        (Some(groups), Some(available)) => {
            debits = groups
                .into_iter()
                .map(|group| {
                    group
                        .iter()
                        .map(nonnegative_amount)
                        .collect::<Option<Vec<_>>>()
                })
                .collect::<Option<Vec<_>>>()?;
            Some(ordered_mana::LifeBudget {
                initial: nonnegative_amount(available)?,
                debits: &debits,
            })
        }
        _ => return None,
    };
    py.detach(|| {
        ordered_mana::ordered_unrestricted_excluding(
            &modes,
            initial,
            fixed,
            generic,
            reserve,
            0,
            life_budget,
        )
    })
}
