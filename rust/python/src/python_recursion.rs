#![allow(unsafe_code)] // Audited Phase 5.1 FFI boundary inside np-python; keep np-rules-native safe.
use pyo3::{ffi, prelude::*};
use std::ffi::CStr;

pub(crate) struct RecursiveCall<'py> {
    _py: Python<'py>,
}

impl<'py> RecursiveCall<'py> {
    pub(crate) fn enter(py: Python<'py>, context: &CStr) -> PyResult<Self> {
        // SAFETY: Holding this Python token keeps the thread attached. Only a
        // successful enter is paired with leave in Drop.
        if unsafe { ffi::Py_EnterRecursiveCall(context.as_ptr()) } != 0 {
            return Err(PyErr::fetch(py));
        }
        Ok(Self { _py: py })
    }
}

impl Drop for RecursiveCall<'_> {
    fn drop(&mut self) {
        // SAFETY: The guard remains on the attached thread that entered.
        unsafe { ffi::Py_LeaveRecursiveCall() }
    }
}
