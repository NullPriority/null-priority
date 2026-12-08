//! Portable Harness price shapes and the exact end-step Infinity blink clause.

const END_STEP_BLINK: &str = "∞ — At the beginning of your end step, exile up to one other target nonland permanent you control, then return that card to the battlefield under its owner's control.";

fn infinity_end_step_blink_matches(text: &str) -> bool {
    text.eq_ignore_ascii_case(END_STEP_BLINK)
}

#[cfg(feature = "python")]
pub mod python {
    use pyo3::prelude::*;
    use pyo3::types::{PyBool, PyDict, PyInt};

    fn integer(value: &Bound<'_, PyAny>, expected: i64) -> PyResult<bool> {
        Ok(value.is_exact_instance_of::<PyInt>() && value.eq(expected)?)
    }

    fn boolean(value: &Bound<'_, PyAny>, expected: bool) -> PyResult<bool> {
        Ok(value.is_exact_instance_of::<PyBool>() && value.eq(expected)?)
    }

    #[pyfunction]
    pub fn native_harness_price_kind(
        cost: &Bound<'_, PyDict>,
        choices: &str,
        exact_creature_exile_choices: &str,
    ) -> PyResult<Option<&'static str>> {
        if cost.len() != 13 {
            return Ok(None);
        }
        let Some(mana) = cost.get_item("mana")? else {
            return Ok(None);
        };
        let Ok(mana) = mana.cast::<PyDict>() else {
            return Ok(None);
        };
        if mana.len() != 7 {
            return Ok(None);
        }
        let (kind, colored, generic) = if choices == "[]" {
            ("mana_tap", "W", 5)
        } else if choices == exact_creature_exile_choices {
            ("mana_tap_exile_creature", "B", 6)
        } else {
            return Ok(None);
        };
        for symbol in ["GENERIC", "W", "U", "B", "R", "G", "C"] {
            let Some(value) = mana.get_item(symbol)? else {
                return Ok(None);
            };
            let expected = if symbol == "GENERIC" {
                generic
            } else {
                i64::from(symbol == colored)
            };
            if !integer(&value, expected)? {
                return Ok(None);
            }
        }
        for field in [
            "tap_source",
            "untap_source",
            "discard_source",
            "sacrifice_source",
            "exile_source",
        ] {
            let Some(value) = cost.get_item(field)? else {
                return Ok(None);
            };
            if !boolean(&value, field == "tap_source")? {
                return Ok(None);
            }
        }
        for field in ["life_payment", "energy_payment"] {
            let Some(value) = cost.get_item(field)? else {
                return Ok(None);
            };
            if !integer(&value, 0)? {
                return Ok(None);
            }
        }
        for field in ["loyalty_delta", "source_counter_removal_cost"] {
            let Some(value) = cost.get_item(field)? else {
                return Ok(None);
            };
            if !value.is_none() {
                return Ok(None);
            }
        }
        for field in ["complex_symbols", "uncompiled_costs"] {
            let Some(value) = cost.get_item(field)? else {
                return Ok(None);
            };
            if !value.is_exact_instance_of::<pyo3::types::PyList>() || value.len()? != 0 {
                return Ok(None);
            }
        }
        if !cost.contains("choices")? {
            return Ok(None);
        }
        Ok(Some(kind))
    }

    #[pyfunction]
    pub fn native_infinity_end_step_blink_matches(text: &str) -> bool {
        super::infinity_end_step_blink_matches(text)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn infinity_blink_keeps_the_end_step_optional_other_and_owner_scope() {
        assert!(infinity_end_step_blink_matches(END_STEP_BLINK));
        for altered in [
            END_STEP_BLINK.replace("end step", "upkeep"),
            END_STEP_BLINK.replace("up to one other target", "target"),
            END_STEP_BLINK.replace("its owner's control", "your control"),
        ] {
            assert!(!infinity_end_step_blink_matches(&altered));
        }
    }
}
