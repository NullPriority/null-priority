//! Quote the triggered Ward payment from the original controller's live count.

#[cfg(feature = "python")]
pub mod python {
    use pyo3::prelude::*;
    use pyo3::types::{PyAnyMethods, PyInt};

    #[pyfunction]
    pub fn experience_ward_generic_price(
        experience: Bound<'_, PyAny>,
    ) -> PyResult<Option<Py<PyAny>>> {
        if experience.cast_exact::<PyInt>().is_err() || experience.lt(0)? {
            return Ok(None);
        }
        Ok(Some(experience.unbind()))
    }
}
