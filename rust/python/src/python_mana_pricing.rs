//! Evaluate closed ordinary mana prices before the funding search.

use _np_rules_native::mana_search::COLORS;
use pyo3::intern;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyInt, PyString, PyTuple, PyType};

#[derive(Clone, Copy, Default, PartialEq, Eq)]
struct OrdinaryMana {
    generic: i128,
    fixed: [i128; 6],
}

impl OrdinaryMana {
    fn read(value: &Bound<'_, PyAny>) -> Option<Self> {
        let mut mana = Self::default();
        for (key, amount) in value.cast_exact::<PyDict>().ok()?.iter() {
            let key = key.cast_exact::<PyString>().ok()?.to_str().ok()?;
            let amount = integer(&amount)?;
            if amount < 0 {
                return None;
            }
            if key == "GENERIC" {
                mana.generic = amount;
            } else {
                let index = COLORS.iter().position(|&color| color == key)?;
                mana.fixed[index] = amount;
            }
        }
        Some(mana)
    }

    fn to_dict(self, py: Python<'_>) -> PyResult<Bound<'_, PyDict>> {
        let result = PyDict::new(py);
        result.set_item(intern!(py, "GENERIC"), self.generic)?;
        for (color, amount) in COLORS.into_iter().zip(self.fixed) {
            result.set_item(color, amount)?;
        }
        Ok(result)
    }

    fn reduce(&mut self, discount: Self) {
        self.generic = (self.generic - discount.generic).max(0);
        for (due, discount) in self.fixed.iter_mut().zip(discount.fixed) {
            let matched = (*due).min(discount);
            *due -= matched;
            // Clamp each spillover separately to avoid summing discounts that
            // can exceed the signed range even though the price always fits.
            self.generic = (self.generic - (discount - matched)).max(0);
        }
    }
}

fn integer(value: &Bound<'_, PyAny>) -> Option<i128> {
    value.cast_exact::<PyInt>().ok()?.extract().ok()
}

#[pyfunction]
pub fn reduce_ordinary_mana_dict<'py>(
    requirements: &Bound<'py, PyAny>,
    reduction: &Bound<'py, PyAny>,
) -> PyResult<Option<Bound<'py, PyDict>>> {
    let py = requirements.py();
    let (Some(mut requirements), Some(reduction)) = (
        OrdinaryMana::read(requirements),
        OrdinaryMana::read(reduction),
    ) else {
        return Ok(None);
    };
    requirements.reduce(reduction);
    requirements.to_dict(py).map(Some)
}

struct PriceSteps {
    base: OrdinaryMana,
    minimum: Vec<OrdinaryMana>,
    unrestricted: Vec<OrdinaryMana>,
    snow: bool,
}

impl PriceSteps {
    fn add(&mut self, discount: OrdinaryMana, minimum: i128) -> Option<()> {
        match minimum {
            0 => self.unrestricted.push(discount),
            1 if discount.fixed == [0; 6] => self.minimum.push(discount),
            _ => return None,
        }
        Some(())
    }

    fn read(
        requirements: &Bound<'_, PyAny>,
        modifiers: &Bound<'_, PyAny>,
        own_reductions: &Bound<'_, PyAny>,
        snow_payment: &Bound<'_, PyAny>,
        frozen_type: &Bound<'_, PyType>,
        reduction_type: &Bound<'_, PyType>,
        modifier_type: &Bound<'_, PyType>,
    ) -> Option<Self> {
        let py = requirements.py();
        let snow = integer(snow_payment)?;
        if snow < 0 {
            return None;
        }
        let mut steps = Self {
            base: OrdinaryMana::read(requirements)?,
            minimum: Vec::new(),
            unrestricted: Vec::new(),
            snow: snow > 0,
        };
        for reduction in own_reductions.cast_exact::<PyTuple>().ok()?.iter() {
            if !reduction.get_type().is(reduction_type) {
                return None;
            }
            let mana = reduction.getattr(intern!(py, "mana")).ok()?;
            if !mana.get_type().is(frozen_type) {
                return None;
            }
            let fields = mana.getattr(intern!(py, "_lookup")).ok()?;
            let minimum = integer(&reduction.getattr(intern!(py, "minimum_mana")).ok()?)?;
            steps.add(OrdinaryMana::read(&fields)?, minimum)?;
        }
        for modifier in modifiers.cast_exact::<PyTuple>().ok()?.iter() {
            if !modifier.get_type().is(modifier_type) {
                return None;
            }
            let adjustment = integer(&modifier.getattr(intern!(py, "generic_adjustment")).ok()?)?;
            let minimum = integer(&modifier.getattr(intern!(py, "minimum_mana")).ok()?)?;
            if adjustment > 0 && minimum == 0 {
                steps.base.generic = steps.base.generic.checked_add(adjustment)?;
            } else if adjustment < 0 {
                steps.add(
                    OrdinaryMana {
                        generic: adjustment.checked_neg()?,
                        ..Default::default()
                    },
                    minimum,
                )?;
            } else {
                return None;
            }
        }
        Some(steps)
    }

    fn simulate(&self, minimum_first: bool) -> OrdinaryMana {
        let mut price = self.base;
        let orders = if minimum_first {
            [true, false]
        } else {
            [false, true]
        };
        for minimum in orders {
            let steps = if minimum {
                &self.minimum
            } else {
                &self.unrestricted
            };
            for &discount in steps {
                let floor = minimum && price.generic > 0 && price.fixed == [0; 6] && !self.snow;
                price.reduce(discount);
                if floor {
                    price.generic = price.generic.max(1);
                }
            }
        }
        price
    }
}

#[pyfunction]
pub fn stock_ordinary_activation_prices<'py>(
    requirements: &Bound<'py, PyAny>,
    modifiers: &Bound<'py, PyAny>,
    own_reductions: &Bound<'py, PyAny>,
    snow_payment: &Bound<'py, PyAny>,
    frozen_type: &Bound<'py, PyType>,
    reduction_type: &Bound<'py, PyType>,
    modifier_type: &Bound<'py, PyType>,
) -> PyResult<Option<Vec<(&'static str, Bound<'py, PyDict>)>>> {
    let Some(steps) = PriceSteps::read(
        requirements,
        modifiers,
        own_reductions,
        snow_payment,
        frozen_type,
        reduction_type,
        modifier_type,
    ) else {
        return Ok(None);
    };
    let py = requirements.py();
    let first = steps.simulate(true);
    let mut results = vec![("minimum_first", first.to_dict(py)?)];
    if !steps.minimum.is_empty() && !steps.unrestricted.is_empty() {
        let second = steps.simulate(false);
        if second != first {
            results.push(("unrestricted_first", second.to_dict(py)?));
        }
    }
    Ok(Some(results))
}
