//! The declared-X price and sealed public object paid for a token-copy result.

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyInt};

#[pyfunction]
fn is_graveyard_artifact_copy_price(cost: &str) -> bool {
    cost == "{X}, {T}, Exile an artifact card with mana value X from your graveyard"
}

#[pyfunction]
fn is_paid_graveyard_artifact_copy_result(body: &str) -> bool {
    body == "Create two tokens that are copies of the exiled card. Activate only as a sorcery."
}

#[pyfunction]
fn snapshot_paid_graveyard_artifact<'py>(
    host: &Bound<'py, PyAny>,
    actor: &str,
    reference: &str,
    announced_x: &Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyDict>> {
    let py = host.py();
    if !announced_x.is_exact_instance_of::<PyInt>() || announced_x.lt(0)? {
        return Err(PyValueError::new_err(
            "The activation requires a declared mana value",
        ));
    }
    let kwargs = PyDict::new(py);
    kwargs.set_item(
        "zones",
        py.import("builtins")?
            .getattr("set")?
            .call1((["graveyard"],))?,
    )?;
    kwargs.set_item("owned_only", true)?;
    let card = host.call_method("_resolve_object", (actor, reference), Some(&kwargs))?;
    let public = host.call_method1("_public_object_query_result", (&card,))?;
    if !card.getattr("is_card_object")?.is_truthy()?
        || card.getattr("face_down")?.is_truthy()?
        || !public.getattr("types")?.contains("artifact")?
        || !public.getattr("mana_value")?.eq(announced_x)?
    {
        return Err(PyValueError::new_err(
            "Choose an artifact card in your graveyard with mana value X",
        ));
    }
    let receipt = PyDict::new(py);
    receipt.set_item("object_id", card.getattr("object_id")?)?;
    receipt.set_item("ref", card.getattr("ref")?)?;
    receipt.set_item(
        "snapshot",
        py.import("quorune.token_creation")?
            .getattr("token_copy_snapshot")?
            .call1((host, card))?,
    )?;
    Ok(receipt)
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(is_graveyard_artifact_copy_price, module)?)?;
    module.add_function(wrap_pyfunction!(
        is_paid_graveyard_artifact_copy_result,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(snapshot_paid_graveyard_artifact, module)?)?;
    Ok(())
}
