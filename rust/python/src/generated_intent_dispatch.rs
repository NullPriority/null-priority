#![allow(unsafe_code)] // Audited Phase 5.1 FFI boundary inside np-python; keep np-rules-native safe.
// Generated from 9eb9e49010bffeb869ff3c4707f5c82604e78166 quorune/semantic_runtime/executor.py:_execute_single_intent by batch_object_functions.py.

#![allow(
    dead_code,
    non_snake_case,
    unused_imports,
    unused_mut,
    unused_variables,
    unused_parens
)]
use pyo3::exceptions::{
    PyAttributeError, PyBaseException, PyNameError, PyRuntimeError,
    PyStopIteration, PyTypeError, PyUnboundLocalError, PyValueError,
};
use pyo3::prelude::*;
use pyo3::sync::PyOnceLock;
use pyo3::{
    PyTypeInfo,
    types::{
        PyAny, PyBool, PyBytes, PyCFunction, PyDict, PyFloat, PyFrozenSet, PyIterator, PyList,
        PySet, PyString, PySuper, PyTuple, PyType,
    },
};
use std::ffi::CStr;

fn boolean(py: Python<'_>, value: bool) -> Bound<'_, PyAny> {
    PyBool::new(py, value).to_owned().into_any()
}
fn assertions_enabled() -> bool {
    // The supported CPython process sets this flag at interpreter startup.
    unsafe { pyo3::ffi::Py_OptimizeFlag == 0 }
}
fn docstrings_enabled() -> bool {
    // Compiled functions use the same CPython optimization setting as their caller.
    unsafe { pyo3::ffi::Py_OptimizeFlag < 2 }
}
fn lookup<'py>(
    globals: &Bound<'py, PyDict>,
    builtins: &Bound<'py, PyDict>,
    name: &str,
) -> PyResult<Bound<'py, PyAny>> {
    if let Some(value) = globals.get_item(name)? {
        return Ok(value);
    }
    builtins
        .get_item(name)?
        .ok_or_else(|| PyNameError::new_err(format!("name '{name}' is not defined")))
}
fn from_import<'py>(
    globals: &Bound<'py, PyDict>,
    statement: &CStr,
    locals: &[(&str, &Bound<'py, PyAny>)],
    code: &PyOnceLock<Py<PyAny>>,
) -> PyResult<Bound<'py, PyDict>> {
    let py = globals.py();
    let scope = PyDict::new(py);
    for (name, value) in locals {
        scope.set_item(name, *value)?;
    }
    // Compile the one generated import statement once. Execution still uses
    // the caller's globals, locals, relative imports, and import-hook policy.
    let code = code.get_or_try_init(py, || {
        // Both NUL-terminated strings remain alive across the compiler call.
        // CPython returns an owned code object or sets an exception.
        unsafe {
            Bound::from_owned_ptr_or_err(
                py,
                pyo3::ffi::Py_CompileString(
                    statement.as_ptr(),
                    c"<generated rules import>".as_ptr(),
                    pyo3::ffi::Py_file_input,
                ),
            )
        }
        .map(Bound::unbind)
    })?;
    // The compiled code and both scope mappings are alive throughout eval.
    // Its return is an owned Python reference and is discarded.
    unsafe {
        Bound::from_owned_ptr_or_err(
            py,
            pyo3::ffi::PyEval_EvalCode(code.as_ptr(), globals.as_ptr(), scope.as_ptr()),
        )
    }?;
    Ok(scope)
}
fn lookup_local<'py>(scope: &Bound<'py, PyDict>, name: &str) -> PyResult<Bound<'py, PyAny>> {
    scope
        .get_item(name)?
        .ok_or_else(|| PyUnboundLocalError::new_err(name.to_owned()))
}
fn delete_global(globals: &Bound<'_, PyDict>, name: &str) -> PyResult<()> {
    globals.del_item(name).map_err(|error| {
        if error.is_instance_of::<pyo3::exceptions::PyKeyError>(globals.py()) {
            PyNameError::new_err(format!("name '{name}' is not defined"))
        } else {
            error
        }
    })
}
fn clear_global(globals: &Bound<'_, PyDict>, name: &str) -> PyResult<()> {
    match globals.del_item(name) {
        Err(error) if error.is_instance_of::<pyo3::exceptions::PyKeyError>(globals.py()) => Ok(()),
        result => result,
    }
}
fn update_frame_local(
    locals: &Bound<'_, PyDict>,
    name: &str,
    value: Option<Bound<'_, PyAny>>,
) -> PyResult<()> {
    match value {
        Some(value) => locals.set_item(name, value),
        None => clear_global(locals, name),
    }
}
fn read_local_slot<'py>(
    slot: &Option<Bound<'py, PyAny>>,
    name: &str,
) -> PyResult<Bound<'py, PyAny>> {
    slot.as_ref().cloned().ok_or_else(|| {
        PyUnboundLocalError::new_err(format!(
            "cannot access local variable '{name}' where it is not associated with a value"
        ))
    })
}
fn read_free_slot<'py>(
    slot: &Option<Bound<'py, PyAny>>,
    name: &str,
) -> PyResult<Bound<'py, PyAny>> {
    slot.as_ref().cloned().ok_or_else(|| PyNameError::new_err(format!(
        "cannot access free variable '{name}' where it is not associated with a value in enclosing scope"
    )))
}
fn read_captured_cell<'py>(cell: &Bound<'py, PyAny>, name: &str) -> PyResult<Bound<'py, PyAny>> {
    match cell.getattr("cell_contents") {
        Err(error) if error.is_instance_of::<PyValueError>(cell.py()) => {
            read_free_slot(&None, name)
        }
        result => result,
    }
}
fn optional_cell<'py>(cell: &Bound<'py, PyAny>) -> PyResult<Option<Bound<'py, PyAny>>> {
    match cell.getattr("cell_contents") {
        Ok(value) => Ok(Some(value)),
        Err(error) if error.is_instance_of::<PyValueError>(cell.py()) => Ok(None),
        Err(error) => Err(error),
    }
}
fn read_own_cell<'py>(cell: &Bound<'py, PyAny>, name: &str) -> PyResult<Bound<'py, PyAny>> {
    read_local_slot(&optional_cell(cell)?, name)
}
fn clear_cell(cell: &Bound<'_, PyAny>) -> PyResult<()> {
    if optional_cell(cell)?.is_some() {
        cell.delattr("cell_contents")?;
    }
    Ok(())
}
fn create_cell<'py>(
    py: Python<'py>,
    value: Option<Bound<'py, PyAny>>,
) -> PyResult<Bound<'py, PyAny>> {
    static CELL_TYPE: PyOnceLock<Py<PyAny>> = PyOnceLock::new();
    let cls = CELL_TYPE
        .get_or_try_init(py, || {
            py.import("types")?.getattr("CellType").map(Bound::unbind)
        })?
        .bind(py);
    match value {
        Some(value) => cls.call1((value,)),
        None => cls.call0(),
    }
}
fn bind_generated_callable<'py>(
    py: Python<'py>,
    frame: &Bound<'py, PyDict>,
    declaration: &CStr,
) -> PyResult<Bound<'py, PyAny>> {
    // Only the Python calling convention is declared here. The callable body
    // and its actual globals and cells are carried by the Rust callback.
    py.run(declaration, Some(frame), None)?;
    lookup_local(frame, "build")
}
fn context_event(event: Bound<'_, PyAny>) -> PyResult<Bound<'_, PyAny>> {
    let tuple = event.cast_exact::<PyTuple>()?;
    let value = tuple.get_item(1)?;
    if tuple.get_item(0)?.is_truthy()? {
        Ok(value)
    } else {
        Err(PyErr::from_value(value))
    }
}
fn async_loop_iterator(value: Bound<'_, PyAny>) -> PyResult<Bound<'_, PyAny>> {
    unsafe extern "C" {
        fn PyObject_GetAIter(value: *mut pyo3::ffi::PyObject) -> *mut pyo3::ffi::PyObject;
    }
    // The value and Python attachment remain alive across the CPython API call.
    unsafe { Bound::from_owned_ptr_or_err(value.py(), PyObject_GetAIter(value.as_ptr())) }
}
fn async_loop_next<'py>(iterator: &Bound<'py, PyAny>) -> PyResult<Bound<'py, PyAny>> {
    static STEP: PyOnceLock<Py<PyAny>> = PyOnceLock::new();
    let py = iterator.py();
    let next = STEP.get_or_try_init(py, || {
        let scope = PyDict::new(py);
        // Use Python's async-for protocol on an adapter that returns the already
        // acquired iterator. This preserves special lookup and stop handling.
        py.run(
            c"class Once:
    def __init__(self, iterator): self.iterator = iterator
    def __aiter__(self): return self.iterator

async def step(iterator):
    async for value in Once(iterator):
        return True, value
    return False, None
",
            Some(&scope),
            None,
        )?;
        lookup_local(&scope, "step").map(Bound::unbind)
    })?;
    next.bind(py).call1((iterator,))
}
fn suspension_context<'py>(
    manager: Bound<'py, PyAny>,
    asynchronous: bool,
) -> PyResult<Bound<'py, PyAny>> {
    static WITH: PyOnceLock<Py<PyAny>> = PyOnceLock::new();
    static ASYNC_WITH: PyOnceLock<Py<PyAny>> = PyOnceLock::new();
    let py = manager.py();
    let cache = if asynchronous { &ASYNC_WITH } else { &WITH };
    let shim = cache.get_or_try_init(py, || {
        let scope = PyDict::new(py);
        scope.set_item("BaseException", py.get_type::<PyBaseException>())?;
        // CPython performs special method lookup and exception suppression.
        // Rust owns the paused body and decides when the guard advances.
        let source = if asynchronous {
            c"async def stage(manager):
    try:
        async with manager as value:
            yield (True, value)
    except BaseException as error:
        yield (False, error)
"
        } else {
            c"def stage(manager):
    try:
        with manager as value:
            yield (True, value)
    except BaseException as error:
        yield (False, error)
"
        };
        py.run(source, Some(&scope), None)?;
        lookup_local(&scope, "stage").map(Bound::unbind)
    })?;
    shim.bind(py).call1((manager,))
}
fn context_suspend_exit<'py>(
    guard: Bound<'py, PyAny>,
    failure: Option<Bound<'py, PyAny>>,
    asynchronous: bool,
) -> PyResult<Bound<'py, PyAny>> {
    static SETTLE: PyOnceLock<Py<PyAny>> = PyOnceLock::new();
    let py = guard.py();
    let step = match (asynchronous, failure) {
        (false, None) => guard.call_method1("send", (py.None(),)),
        (false, Some(error)) => guard.call_method1("throw", (error,)),
        (true, None) => guard.call_method1("asend", (py.None(),)),
        (true, Some(error)) => guard.call_method1("athrow", (error,)),
    };
    if asynchronous {
        let settle = SETTLE.get_or_try_init(py, || {
            let scope = PyDict::new(py);
            py.run(
                c"async def settle(step):
    try:
        return await step
    except StopAsyncIteration:
        return True, None
",
                Some(&scope),
                None,
            )?;
            lookup_local(&scope, "settle").map(Bound::unbind)
        })?;
        return settle.bind(py).call1((step?,));
    }
    match step {
        Ok(event) => context_event(event),
        Err(error) if error.is_instance_of::<PyStopIteration>(py) => Ok(py.None().into_bound(py)),
        Err(error) => Err(error),
    }
}
fn with_context<'py, T>(
    manager: Bound<'py, PyAny>,
    body: impl FnOnce(Bound<'py, PyAny>) -> PyResult<T>,
) -> PyResult<Option<T>> {
    static WITH: PyOnceLock<Py<PyAny>> = PyOnceLock::new();
    let py = manager.py();
    let shim = WITH.get_or_try_init(py, || {
        let scope = PyDict::new(py);
        scope.set_item("BaseException", py.get_type::<PyBaseException>())?;
        // CPython performs special method lookup and decides whether __exit__
        // suppresses the exception. Only the paused body is executed in Rust.
        py.run(c"def stage(manager):\n    try:\n        with manager as value:\n            yield (True, value)\n    except BaseException as error:\n        yield (False, error)\n", Some(&scope), None)?;
        Ok::<_, PyErr>(lookup_local(&scope, "stage")?.unbind())
    })?;
    let guard = shim.bind(py).call1((manager,))?;
    let entered = context_event(guard.call_method0("__next__")?)?;
    let (closed, returned) = match body(entered) {
        Ok(value) => (guard.call_method1("send", (py.None(),)), Some(value)),
        Err(error) => (guard.call_method1("throw", (error.value(py),)), None),
    };
    match closed {
        Err(error) if error.is_instance_of::<PyStopIteration>(py) => Ok(returned),
        Err(error) => Err(error),
        Ok(event) => context_event(event).map(|_| returned),
    }
}
fn cannot_iterate(value: &Bound<'_, PyAny>) -> bool {
    // The borrowed object and its class stay alive during both slot checks.
    unsafe {
        (*pyo3::ffi::Py_TYPE(value.as_ptr())).tp_iter.is_none()
            && pyo3::ffi::PySequence_Check(value.as_ptr()) == 0
    }
}
fn call_expanded<'py>(
    target: &Bound<'py, PyAny>,
    arguments: Bound<'py, PyAny>,
    keywords: Option<Bound<'py, PyDict>>,
    mapping: Option<Bound<'py, PyAny>>,
) -> PyResult<Bound<'py, PyAny>> {
    static SHIMS: PyOnceLock<Py<PyDict>> = PyOnceLock::new();
    let py = target.py();
    let shims = SHIMS.get_or_try_init(py, || {
        let scope = PyDict::new(py);
        // Let CALL_FUNCTION_EX validate expanded operands and format errors
        // against the real callable. The Rust caller sequences the operands.
        py.run(c"def positional(target, arguments):\n    return target(*arguments)\ndef keyword(target, arguments, keywords):\n    return target(*arguments, **keywords)\ndef with_mapping(target, arguments, keywords, mapping):\n    return target(*arguments, **keywords, **mapping)\n", Some(&scope), None)?;
        Ok::<_, PyErr>(scope.unbind())
    })?.bind(py);
    match (keywords, mapping) {
        (None, None) => lookup_local(shims, "positional")?.call1((target, arguments)),
        (Some(explicit), None) => {
            lookup_local(shims, "keyword")?.call1((target, arguments, explicit))
        }
        (Some(explicit), Some(rest)) => {
            lookup_local(shims, "with_mapping")?.call1((target, arguments, explicit, rest))
        }
        (None, Some(rest)) => lookup_local(shims, "keyword")?.call1((target, arguments, rest)),
    }
}
fn call_keyword_operands<'py>(
    target: &Bound<'py, PyAny>,
    positions: Bound<'py, PyAny>,
    operands: Bound<'py, PyAny>,
    declaration: &CStr,
    cached: &PyOnceLock<Py<PyAny>>,
) -> PyResult<Bound<'py, PyAny>> {
    let py = target.py();
    let invoke = cached
        .get_or_try_init(py, || {
            let frame = PyDict::new(py);
            py.run(declaration, Some(&frame), None)?;
            lookup_local(&frame, "invoke").map(Bound::unbind)
        })?
        .bind(py);
    invoke.call1((target, positions, operands))
}
fn extend_display<'py>(list: &Bound<'py, PyList>, value: Bound<'py, PyAny>) -> PyResult<()> {
    match list.call_method1("extend", (&value,)) {
        Ok(_) => Ok(()),
        Err(error) if error.is_instance_of::<PyTypeError>(value.py()) && cannot_iterate(&value) => {
            let kind = value.get_type().name()?;
            Err(PyTypeError::new_err(format!(
                "Value after * must be an iterable, not {}",
                kind
            )))
        }
        Err(error) => Err(error),
    }
}
fn merge_display<'py>(result: &Bound<'py, PyDict>, value: Bound<'py, PyAny>) -> PyResult<()> {
    // Both operands stay alive, and context is the normal Python mapping protocol.
    let status = unsafe { pyo3::ffi::PyDict_Merge(result.as_ptr(), value.as_ptr(), 1) };
    if status == 0 {
        return Ok(());
    }
    let error = PyErr::fetch(value.py());
    if error.is_instance_of::<PyAttributeError>(value.py()) {
        let kind = value.get_type().name()?;
        Err(PyTypeError::new_err(format!(
            "'{}' object is not a mapping",
            kind
        )))
    } else {
        Err(error)
    }
}
fn inplace_binary<'py>(
    left: Bound<'py, PyAny>,
    right: Bound<'py, PyAny>,
    operation: &str,
) -> PyResult<Bound<'py, PyAny>> {
    use pyo3::ffi::*;
    if operation == "pow" {
        let py = left.py();
        // The two operands and the None modulus remain attached through the call.
        return unsafe {
            Bound::from_owned_ptr_or_err(
                py,
                PyNumber_InPlacePower(left.as_ptr(), right.as_ptr(), Py_None()),
            )
        };
    }
    let apply: unsafe extern "C" fn(*mut PyObject, *mut PyObject) -> *mut PyObject = match operation
    {
        "add" => PyNumber_InPlaceAdd,
        "sub" => PyNumber_InPlaceSubtract,
        "mul" => PyNumber_InPlaceMultiply,
        "div" => PyNumber_InPlaceTrueDivide,
        "floor_div" => PyNumber_InPlaceFloorDivide,
        "rem" => PyNumber_InPlaceRemainder,
        "bitand" => PyNumber_InPlaceAnd,
        "bitor" => PyNumber_InPlaceOr,
        "bitxor" => PyNumber_InPlaceXor,
        "lshift" => PyNumber_InPlaceLshift,
        "rshift" => PyNumber_InPlaceRshift,
        "matmul" => PyNumber_InPlaceMatrixMultiply,
        _ => {
            return Err(PyTypeError::new_err(
                "unsupported generated in-place operation",
            ));
        }
    };
    // The Python operands remain alive. Each numeric slot returns an owned
    // reference or sets the current exception.
    unsafe { Bound::from_owned_ptr_or_err(left.py(), apply(left.as_ptr(), right.as_ptr())) }
}
fn slice_object<'py>(
    start: Bound<'py, PyAny>,
    stop: Bound<'py, PyAny>,
    step: Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyAny>> {
    // CPython borrows these operands and returns an owned slice object.
    unsafe {
        Bound::from_owned_ptr_or_err(
            start.py(),
            pyo3::ffi::PySlice_New(start.as_ptr(), stop.as_ptr(), step.as_ptr()),
        )
    }
}
fn unpack_iterator<'py>(value: &Bound<'py, PyAny>) -> PyResult<Bound<'py, PyIterator>> {
    match value.try_iter() {
        Ok(iterator) => Ok(iterator),
        Err(error) => {
            if cannot_iterate(value) && error.is_instance_of::<PyTypeError>(value.py()) {
                let kind = value.get_type().name()?;
                Err(PyTypeError::new_err(format!(
                    "cannot unpack non-iterable {} object",
                    kind
                )))
            } else {
                Err(error)
            }
        }
    }
}
fn unpack_fixed<'py>(value: Bound<'py, PyAny>, count: usize) -> PyResult<Vec<Bound<'py, PyAny>>> {
    let mut iterator = unpack_iterator(&value)?;
    let mut values = Vec::with_capacity(count);
    for index in 0..count {
        let item = iterator.next().ok_or_else(|| {
            PyValueError::new_err(format!(
                "not enough values to unpack (expected {count}, got {index})",
            ))
        })??;
        values.push(item);
    }
    if let Some(item) = iterator.next() {
        item?;
        return Err(PyValueError::new_err(format!(
            "too many values to unpack (expected {count})"
        )));
    }
    Ok(values)
}
fn unpack_extended<'py>(
    value: Bound<'py, PyAny>,
    before: usize,
    after: usize,
) -> PyResult<Vec<Bound<'py, PyAny>>> {
    let minimum = before + after;
    let short = |seen| {
        PyValueError::new_err(format!(
            "not enough values to unpack (expected at least {minimum}, got {seen})",
        ))
    };
    let mut iterator = unpack_iterator(&value)?;
    let mut values = Vec::with_capacity(minimum + 1);
    for index in 0..before {
        values.push(iterator.next().ok_or_else(|| short(index))??);
    }
    let rest = value
        .py()
        .get_type::<PyList>()
        .call1((iterator,))?
        .cast_into::<PyList>()?;
    let tail_start = rest
        .len()
        .checked_sub(after)
        .ok_or_else(|| short(before + rest.len()))?;
    let tail: PyResult<Vec<_>> = (tail_start..rest.len())
        .map(|index| rest.get_item(index))
        .collect();
    rest.del_slice(tail_start, rest.len())?;
    values.push(rest.into_any());
    values.extend(tail?);
    Ok(values)
}
fn require_generator_builtin(target: &Bound<'_, PyAny>, name: &str) -> PyResult<()> {
    let py = target.py();
    let matches = match name {
        "list" => target.is(&PyList::type_object(py)),
        "tuple" => target.is(&PyTuple::type_object(py)),
        "dict" => target.is(&PyDict::type_object(py)),
        "set" => target.is(&PySet::type_object(py)),
        "frozenset" => target.is(&PyFrozenSet::type_object(py)),
        "all" | "any" | "next" | "sum" | "sorted" | "min" | "max" => {
            target.is_exact_instance_of::<PyCFunction>()
                && target.getattr("__name__")?.extract::<&str>()? == name
                && target.getattr("__module__")?.extract::<&str>()? == "builtins"
        }
        _ => false,
    };
    if matches {
        Ok(())
    } else {
        Err(PyTypeError::new_err(format!(
            "generated iterator requires the standard {name} builtin"
        )))
    }
}
fn standard_frame_builtin(target: &Bound<'_, PyAny>, name: &str) -> PyResult<bool> {
    Ok(target.is_exact_instance_of::<PyCFunction>()
        && target.getattr("__name__")?.extract::<&str>()? == name
        && target.getattr("__module__")?.extract::<&str>()? == "builtins")
}
fn generator_step<T>(py: Python<'_>, evaluate: impl FnOnce() -> PyResult<T>) -> PyResult<T> {
    evaluate().map_err(|error| {
        if error.is_instance_of::<PyStopIteration>(py) {
            let wrapped = PyRuntimeError::new_err("generator raised StopIteration");
            // SetContext receives its own owned reference to the caught error.
            unsafe {
                pyo3::ffi::PyException_SetContext(
                    wrapped.value(py).as_ptr(),
                    error.value(py).clone().into_ptr(),
                )
            };
            wrapped.set_cause(py, Some(error));
            wrapped
        } else {
            error
        }
    })
}
type GeneratorStep =
    Box<dyn for<'a> FnMut(Python<'a>) -> PyResult<Option<Py<PyAny>>> + Send + Sync>;

#[pyclass]
struct EmittedGenerator {
    step: Option<GeneratorStep>,
}

#[pymethods]
impl EmittedGenerator {
    fn __iter__(this: PyRef<'_, Self>) -> PyRef<'_, Self> {
        this
    }

    fn __next__(&mut self, py: Python<'_>) -> PyResult<Option<Py<PyAny>>> {
        let value = match self.step.as_mut() {
            Some(step) => step(py),
            None => return Ok(None),
        };
        if !matches!(&value, Ok(Some(_))) {
            self.step = None;
        }
        value
    }
}

fn emitted_generator(
    py: Python<'_>,
    step: impl for<'a> FnMut(Python<'a>) -> PyResult<Option<Py<PyAny>>> + Send + Sync + 'static,
) -> PyResult<Bound<'_, EmittedGenerator>> {
    // The verified consuming builtins exhaust or discard the generator during
    // this call. Its owned Python references survive each resumed Rust step.
    Bound::new(
        py,
        EmittedGenerator {
            step: Some(Box::new(step)),
        },
    )
}
fn python_generator<'py>(source: Bound<'py, PyAny>, qualname: &str) -> PyResult<Bound<'py, PyAny>> {
    static FACTORY: PyOnceLock<Py<PyAny>> = PyOnceLock::new();
    let py = source.py();
    let factory = FACTORY
        .get_or_try_init(py, || {
            let globals = PyDict::new(py);
            // Python owns the public generator protocol. The cursor, filters,
            // payload and captured live cells belong to the generated Rust.
            py.run(
                c"def expose(source):
    for item in source:
        yield item
",
                Some(&globals),
                None,
            )?;
            lookup_local(&globals, "expose").map(Bound::unbind)
        })?
        .bind(py);
    let generator = factory.call1((source,))?;
    generator.setattr("__name__", "<genexpr>")?;
    generator.setattr("__qualname__", qualname)?;
    Ok(generator)
}

type SuspensionOutcome = PyResult<Option<(u8, Py<PyAny>)>>;
type SuspensionResult = PyResult<(u8, Py<PyAny>, Option<Py<PyAny>>)>;
type SuspensionStep =
    Box<dyn for<'a> FnMut(Python<'a>, Py<PyAny>, Option<PyErr>) -> SuspensionResult + Send + Sync>;

#[pyclass]
struct SuspensionCursor {
    step: Option<SuspensionStep>,
}

#[pymethods]
impl SuspensionCursor {
    fn resume(&mut self, py: Python<'_>, value: Py<PyAny>) -> SuspensionResult {
        self.advance(py, value, None)
    }

    fn fail(&mut self, py: Python<'_>, error: Bound<'_, PyAny>) -> SuspensionResult {
        self.advance(py, py.None(), Some(PyErr::from_value(error)))
    }
}

impl SuspensionCursor {
    fn advance(
        &mut self,
        py: Python<'_>,
        value: Py<PyAny>,
        raised: Option<PyErr>,
    ) -> SuspensionResult {
        let step = self
            .step
            .as_mut()
            .ok_or_else(|| PyRuntimeError::new_err("continuation is already complete"))?;
        let outcome = step(py, value, raised);
        if !matches!(&outcome, Ok((0 | 2 | 3, _, _))) {
            self.step = None;
        }
        outcome
    }
}

fn suspension_cursor(
    py: Python<'_>,
    step: impl for<'a> FnMut(Python<'a>, Py<PyAny>, Option<PyErr>) -> SuspensionResult
    + Send
    + Sync
    + 'static,
) -> PyResult<Bound<'_, SuspensionCursor>> {
    Bound::new(
        py,
        SuspensionCursor {
            step: Some(Box::new(step)),
        },
    )
}

fn python_coroutine<'py>(
    cursor: Bound<'py, SuspensionCursor>,
    name: &str,
) -> PyResult<Bound<'py, PyAny>> {
    static FACTORY: PyOnceLock<Py<PyAny>> = PyOnceLock::new();
    let py = cursor.py();
    let factory = FACTORY.get_or_try_init(py, || {
        let frame = PyDict::new(py);
        // Provide Python's transport for arbitrary awaitables while Rust
        // selects the await operands, continuation and returned value.
        py.run(c"async def await_active(item, active):
    if active is None:
        return await item
    fields = (BaseException.__traceback__, BaseException.__context__, BaseException.__cause__, BaseException.__suppress_context__)
    saved = [field.__get__(active) for field in fields]
    try:
        raise active
    except BaseException:
        for field, value in zip(fields, saved):
            field.__set__(active, value)
        return await item

async def expose(cursor):
    mode, item, active = cursor.resume(None)
    while mode != 1:
        try:
            received = await await_active(item, active)
        except BaseException as failure:
            mode, item, active = cursor.fail(failure)
        else:
            mode, item, active = cursor.resume(received)
    return item
",
               Some(&frame), None)?;
        lookup_local(&frame, "expose").map(Bound::unbind)
    })?.bind(py);
    let coroutine = factory.call1((cursor,))?;
    coroutine.setattr("__qualname__", name)?;
    coroutine.setattr("__name__", name.rsplit('.').next().unwrap_or(name))?;
    Ok(coroutine)
}
fn python_async_generator<'py>(
    cursor: Bound<'py, SuspensionCursor>,
    name: &str,
) -> PyResult<Bound<'py, PyAny>> {
    static FACTORY: PyOnceLock<Py<PyAny>> = PyOnceLock::new();
    let py = cursor.py();
    let factory = FACTORY.get_or_try_init(py, || {
        let frame = PyDict::new(py);
        py.run(c"async def expose(cursor):
    mode, item, active = cursor.resume(None)
    while mode != 1:
        if active is None:
            try:
                if mode == 3:
                    sent = yield item
                else:
                    sent = await item
            except BaseException as failure:
                mode, item, active = cursor.fail(failure)
            else:
                mode, item, active = cursor.resume(sent)
        else:
            fields = (BaseException.__traceback__, BaseException.__context__, BaseException.__cause__, BaseException.__suppress_context__)
            saved = [field.__get__(active) for field in fields]
            try:
                raise active
            except BaseException:
                for field, value in zip(fields, saved):
                    field.__set__(active, value)
                try:
                    if mode == 3:
                        sent = yield item
                    else:
                        sent = await item
                except BaseException as failure:
                    mode, item, active = cursor.fail(failure)
                else:
                    mode, item, active = cursor.resume(sent)
",
               Some(&frame), None)?;
        lookup_local(&frame, "expose").map(Bound::unbind)
    })?.bind(py);
    let generator = factory.call1((cursor,))?;
    generator.setattr("__qualname__", name)?;
    generator.setattr("__name__", name.rsplit('.').next().unwrap_or(name))?;
    Ok(generator)
}
fn python_generator_function<'py>(
    cursor: Bound<'py, SuspensionCursor>,
    name: &str,
) -> PyResult<Bound<'py, PyAny>> {
    static FACTORY: PyOnceLock<Py<PyAny>> = PyOnceLock::new();
    let py = cursor.py();
    let factory = FACTORY.get_or_try_init(py, || {
        let frame = PyDict::new(py);
        py.run(c"def transfer(mode, item):
    if mode == 2:
        return (yield from item)
    return (yield item)

def transfer_active(mode, item, active):
    if active is None:
        return (yield from transfer(mode, item))
    fields = (BaseException.__traceback__, BaseException.__context__, BaseException.__cause__, BaseException.__suppress_context__)
    saved = [field.__get__(active) for field in fields]
    try:
        raise active
    except BaseException:
        for field, value in zip(fields, saved):
            field.__set__(active, value)
        return (yield from transfer(mode, item))

def expose(cursor):
    mode, item, active = cursor.resume(None)
    while mode != 1:
        try:
            sent = yield from transfer_active(mode, item, active)
        except BaseException as failure:
            mode, item, active = cursor.fail(failure)
        else:
            mode, item, active = cursor.resume(sent)
    return item
", Some(&frame), None)?;
        lookup_local(&frame, "expose").map(Bound::unbind)
    })?.bind(py);
    let generator = factory.call1((cursor,))?;
    generator.setattr("__qualname__", name)?;
    generator.setattr("__name__", name.rsplit('.').next().unwrap_or(name))?;
    Ok(generator)
}
fn exception_matches(error: &PyErr, caught: &Bound<'_, PyAny>) -> PyResult<bool> {
    fn valid(candidate: &Bound<'_, PyAny>) -> PyResult<bool> {
        Ok(candidate
            .cast::<PyType>()
            .ok()
            .map(|kind| kind.is_subclass_of::<PyBaseException>())
            .transpose()?
            .unwrap_or(false))
    }
    let py = caught.py();
    if let Ok(sequence) = caught.cast::<PyTuple>() {
        for candidate in sequence.iter() {
            if !valid(&candidate)? {
                return Err(PyTypeError::new_err(
                    "catching classes that do not inherit from BaseException is not allowed",
                ));
            }
        }
    } else if !valid(caught)? {
        return Err(PyTypeError::new_err(
            "catching classes that do not inherit from BaseException is not allowed",
        ));
    }
    Ok(error.matches(py, caught)?)
}
fn explicit_cause<'py>(error: Bound<'py, PyAny>, cause: Bound<'py, PyAny>) -> PyResult<PyErr> {
    let py = error.py();
    let error = PyErr::from_value(error);
    if cause.is_none() {
        error.set_cause(py, None);
    } else if cause.is_instance_of::<PyBaseException>()
        || cause
            .cast::<PyType>()
            .is_ok_and(|kind| kind.is_subclass_of::<PyBaseException>().unwrap_or(false))
    {
        error.set_cause(py, Some(PyErr::from_value(cause)));
    } else {
        return Err(PyTypeError::new_err(
            "exception causes must derive from BaseException",
        ));
    }
    Ok(error)
}
struct HandledException(
    *mut pyo3::ffi::PyObject,
    *mut pyo3::ffi::PyObject,
    *mut pyo3::ffi::PyObject,
);

impl Drop for HandledException {
    fn drop(&mut self) {
        // SetExcInfo takes ownership of the references acquired by GetExcInfo.
        unsafe { pyo3::ffi::PyErr_SetExcInfo(self.0, self.1, self.2) };
    }
}

fn with_exception_context<T>(
    py: Python<'_>,
    original: PyErr,
    run: impl FnOnce(&PyErr) -> PyResult<T>,
) -> PyResult<T> {
    let original_value = original.value(py);
    let null = std::ptr::null_mut();
    let mut previous = HandledException(null, null, null);
    // CPython 3.11 and newer derive the type and traceback from the exception.
    // Save its owned references and restore them even if the callback unwinds.
    unsafe {
        pyo3::ffi::PyErr_GetExcInfo(&mut previous.0, &mut previous.1, &mut previous.2);
        pyo3::ffi::PyErr_SetExcInfo(null, original_value.clone().into_ptr(), null);
    }
    let result = run(&original);
    drop(previous);
    result.map_err(|error| {
        if !error.value(py).is(original_value) {
            // The new error may already carry a context from a Python callback.
            let error_value = error.value(py);
            if let None = unsafe {
                Bound::from_owned_ptr_or_opt(
                    py,
                    pyo3::ffi::PyException_GetContext(error_value.as_ptr()),
                )
            } {
                let mut prior = original_value.clone().into_any();
                let mut seen = std::collections::HashSet::new();
                while prior.as_ptr() != error_value.as_ptr() && seen.insert(prior.as_ptr()) {
                    if let Some(context) = unsafe {
                        Bound::from_owned_ptr_or_opt(
                            py,
                            pyo3::ffi::PyException_GetContext(prior.as_ptr()),
                        )
                    } {
                        prior = context;
                    } else {
                        unsafe {
                            pyo3::ffi::PyException_SetContext(
                                error_value.as_ptr(),
                                original_value.clone().into_ptr(),
                            )
                        };
                        break;
                    }
                }
            }
        }
        error
    })
}
enum StatementFlow<'py> {
    Next,
    Return(Bound<'py, PyAny>),
    Break,
    Continue,
}

fn finish_try<'py>(
    py: Python<'py>,
    outcome: PyResult<StatementFlow<'py>>,
    finalize: impl FnOnce() -> PyResult<StatementFlow<'py>>,
) -> PyResult<StatementFlow<'py>> {
    match outcome {
        Ok(pending) => match finalize()? {
            StatementFlow::Next => Ok(pending),
            replacement => Ok(replacement),
        },
        Err(error) => with_exception_context(py, error, |active| match finalize()? {
            StatementFlow::Next => Err(active.clone_ref(py)),
            replacement => Ok(replacement),
        }),
    }
}

fn reraise_active_exception(py: Python<'_>) -> PyErr {
    let mut kind = std::ptr::null_mut();
    let mut value = std::ptr::null_mut();
    let mut traceback = std::ptr::null_mut();
    // CPython supplies owned references to the handled exception and its metadata.
    let value = unsafe {
        pyo3::ffi::PyErr_GetExcInfo(&mut kind, &mut value, &mut traceback);
        drop(Bound::from_owned_ptr_or_opt(py, kind));
        drop(Bound::from_owned_ptr_or_opt(py, traceback));
        Bound::from_owned_ptr_or_opt(py, value)
    };
    match value {
        Some(value) if !value.is_none() => PyErr::from_value(value),
        _ => PyRuntimeError::new_err("No active exception to reraise"),
    }
}
fn format_object<'py>(
    value: Bound<'py, PyAny>,
    specification: Bound<'py, PyAny>,
    conversion: i32,
) -> PyResult<Bound<'py, PyAny>> {
    let py = value.py();
    let converted = match conversion {
        -1 => value,
        115 => value.str()?.into_any(),
        114 => value.repr()?.into_any(),
        // CPython returns an owned reference or sets the current exception.
        97 => unsafe {
            Bound::from_owned_ptr_or_err(py, pyo3::ffi::PyObject_ASCII(value.as_ptr()))?
        },
        _ => return Err(PyTypeError::new_err("unknown f-string conversion")),
    };
    // The parser supplies a string format specification. Both borrowed
    // arguments remain alive, and CPython transfers ownership of the result.
    unsafe {
        Bound::from_owned_ptr_or_err(
            py,
            pyo3::ffi::PyObject_Format(converted.as_ptr(), specification.as_ptr()),
        )
    }
}

#[pyfunction]
fn dispatch_semantic_intent<'py>(
    arguments: &Bound<'py, PyTuple>,
    globals: &Bound<'py, PyDict>,
    builtins: &Bound<'py, PyDict>,
    route: usize,
) -> PyResult<Bound<'py, PyAny>> {
    let py = arguments.py();
    if arguments.len() != 2 {
        return Err(PyTypeError::new_err("expected bound arguments"));
    }
    let mut py_sink = arguments.get_item(0)?;
    let mut py_intent = arguments.get_item(1)?;
    match route {
        0 => {
            return Ok(
                (lookup(globals, builtins, "execute_creation_intent")?).call1(PyTuple::new(
                    py,
                    Vec::<Bound<'_, PyAny>>::from([py_sink.clone(), py_intent.clone()]),
                )?)?,
            );
        }
        1 => {
            let imported = {
                static CODE: PyOnceLock<Py<PyAny>> = PyOnceLock::new();
                from_import(
                    globals,
                    c"from ..rules.city_blessing import award_citys_blessing",
                    &[("intent", &py_intent), ("sink", &py_sink)],
                    &CODE,
                )?
            };
            let mut py_award_citys_blessing = lookup_local(&imported, "award_citys_blessing")?;
            return Ok(PyTuple::new(
                py,
                Vec::<Bound<'_, PyAny>>::from([(py_intent.clone()).getattr("player")?, {
                    let target = py_award_citys_blessing.clone();
                    let args = PyTuple::new(
                        py,
                        Vec::<Bound<'_, PyAny>>::from([
                            py_sink.clone(),
                            (py_intent.clone()).getattr("player")?,
                        ]),
                    )?;
                    let keywords = PyDict::new(py);
                    keywords.set_item("reason", (py_intent.clone()).getattr("reason")?)?;
                    target.call(args, Some(&keywords))?
                }]),
            )?
            .into_any());
        }
        2 => {
            return Ok((lookup(globals, builtins, "execute_stack_intent")?).call1(
                PyTuple::new(
                    py,
                    Vec::<Bound<'_, PyAny>>::from([py_sink.clone(), py_intent.clone()]),
                )?,
            )?);
        }
        3 => {
            return Ok(
                (lookup(globals, builtins, "_execute_player_intent")?).call1(PyTuple::new(
                    py,
                    Vec::<Bound<'_, PyAny>>::from([py_sink.clone(), py_intent.clone()]),
                )?)?,
            );
        }
        4 => {
            return Ok(
                (lookup(globals, builtins, "_execute_tap_state_intent")?).call1(PyTuple::new(
                    py,
                    Vec::<Bound<'_, PyAny>>::from([py_sink.clone(), py_intent.clone()]),
                )?)?,
            );
        }
        5 => {
            let mut py_result = {
                let target =
                    (lookup(globals, builtins, "tap_state")?).getattr("untap_all_creatures")?;
                let args = PyTuple::new(py, Vec::<Bound<'_, PyAny>>::from([py_sink.clone()]))?;
                let keywords = PyDict::new(py);
                keywords.set_item("actor", (py_intent.clone()).getattr("actor")?)?;
                keywords.set_item("reason", (py_intent.clone()).getattr("reason")?)?;
                target.call(args, Some(&keywords))?
            };
            return Ok(PyTuple::new(
                py,
                Vec::<Bound<'_, PyAny>>::from([
                    PyString::new(py, "creatures").into_any(),
                    py_result.clone(),
                ]),
            )?
            .into_any());
        }
        6 => {
            return Ok(
                (lookup(globals, builtins, "_execute_permanent_object_intent")?).call1(
                    PyTuple::new(
                        py,
                        Vec::<Bound<'_, PyAny>>::from([py_sink.clone(), py_intent.clone()]),
                    )?,
                )?,
            );
        }
        7 => {
            return Ok(PyTuple::new(
                py,
                Vec::<Bound<'_, PyAny>>::from([
                    (py_intent.clone()).getattr("controller")?,
                    (lookup(globals, builtins, "queue_paid_damage")?).call1(PyTuple::new(
                        py,
                        Vec::<Bound<'_, PyAny>>::from([py_sink.clone(), py_intent.clone()]),
                    )?)?,
                ]),
            )?
            .into_any());
        }
        8 => {
            let imported = {
                static CODE: PyOnceLock<Py<PyAny>> = PyOnceLock::new();
                from_import(
                    globals,
                    c"from ..permanent_transform import commit_source_flip",
                    &[("intent", &py_intent), ("sink", &py_sink)],
                    &CODE,
                )?
            };
            let mut py_commit_source_flip = lookup_local(&imported, "commit_source_flip")?;
            return Ok(PyTuple::new(
                py,
                Vec::<Bound<'_, PyAny>>::from([
                    (py_intent.clone()).getattr("card_ref")?,
                    (py_commit_source_flip.clone()).call1(PyTuple::new(
                        py,
                        Vec::<Bound<'_, PyAny>>::from([py_sink.clone(), py_intent.clone()]),
                    )?)?,
                ]),
            )?
            .into_any());
        }
        9 => {
            return Ok(
                (lookup(globals, builtins, "_execute_mana_or_designation_intent")?).call1(
                    PyTuple::new(
                        py,
                        Vec::<Bound<'_, PyAny>>::from([py_sink.clone(), py_intent.clone()]),
                    )?,
                )?,
            );
        }
        10 => {
            let mut py_result = ((py_sink.clone()).getattr("become_monstrous_intent")?).call1(
                PyTuple::new(py, Vec::<Bound<'_, PyAny>>::from([py_intent.clone()]))?,
            )?;
            return Ok(PyTuple::new(
                py,
                Vec::<Bound<'_, PyAny>>::from([
                    (py_intent.clone()).getattr("object_ref")?,
                    py_result.clone(),
                ]),
            )?
            .into_any());
        }
        11 => {
            let mut py_result = ((py_sink.clone()).getattr("become_renowned_intent")?).call1(
                PyTuple::new(py, Vec::<Bound<'_, PyAny>>::from([py_intent.clone()]))?,
            )?;
            return Ok(PyTuple::new(
                py,
                Vec::<Bound<'_, PyAny>>::from([
                    (py_intent.clone()).getattr("object_ref")?,
                    py_result.clone(),
                ]),
            )?
            .into_any());
        }
        12 => {
            return Ok(
                (lookup(globals, builtins, "_execute_recording_intent")?).call1(PyTuple::new(
                    py,
                    Vec::<Bound<'_, PyAny>>::from([py_sink.clone(), py_intent.clone()]),
                )?)?,
            );
        }
        13 => {
            let mut py_result = ((py_sink.clone()).getattr("move_object_intent")?).call1(
                PyTuple::new(py, Vec::<Bound<'_, PyAny>>::from([py_intent.clone()]))?,
            )?;
            return Ok(PyTuple::new(
                py,
                Vec::<Bound<'_, PyAny>>::from([
                    (py_intent.clone()).getattr("object_ref")?,
                    py_result.clone(),
                ]),
            )?
            .into_any());
        }
        14 => {
            let mut py_result =
                (lookup(globals, builtins, "resolve_unearth_intent")?).call1(PyTuple::new(
                    py,
                    Vec::<Bound<'_, PyAny>>::from([py_sink.clone(), py_intent.clone()]),
                )?)?;
            return Ok(PyTuple::new(
                py,
                Vec::<Bound<'_, PyAny>>::from([
                    (py_intent.clone()).getattr("card_ref")?,
                    py_result.clone(),
                ]),
            )?
            .into_any());
        }
        15 => {
            let mut py_result =
                (lookup(globals, builtins, "resolve_ninjutsu_entry")?).call1(PyTuple::new(
                    py,
                    Vec::<Bound<'_, PyAny>>::from([py_sink.clone(), py_intent.clone()]),
                )?)?;
            return Ok(PyTuple::new(
                py,
                Vec::<Bound<'_, PyAny>>::from([
                    (py_intent.clone()).getattr("source_ref")?,
                    py_result.clone(),
                ]),
            )?
            .into_any());
        }
        16 => {
            let mut py_result =
                (lookup(globals, builtins, "resolve_encore_tokens")?).call1(PyTuple::new(
                    py,
                    Vec::<Bound<'_, PyAny>>::from([py_sink.clone(), py_intent.clone()]),
                )?)?;
            return Ok(PyTuple::new(
                py,
                Vec::<Bound<'_, PyAny>>::from([
                    (py_intent.clone()).getattr("source_ref")?,
                    py_result.clone(),
                ]),
            )?
            .into_any());
        }
        17 => {
            let mut py_result =
                (lookup(globals, builtins, "resolve_self_zone_move")?).call1(PyTuple::new(
                    py,
                    Vec::<Bound<'_, PyAny>>::from([py_sink.clone(), py_intent.clone()]),
                )?)?;
            return Ok(PyTuple::new(
                py,
                Vec::<Bound<'_, PyAny>>::from([
                    (py_intent.clone()).getattr("card_ref")?,
                    py_result.clone(),
                ]),
            )?
            .into_any());
        }
        18 => {
            let mut py_result = ((py_sink.clone()).getattr("exploit_sacrifice_intent")?).call1(
                PyTuple::new(py, Vec::<Bound<'_, PyAny>>::from([py_intent.clone()]))?,
            )?;
            return Ok(PyTuple::new(
                py,
                Vec::<Bound<'_, PyAny>>::from([
                    (py_intent.clone()).getattr("actor")?,
                    py_result.clone(),
                ]),
            )?
            .into_any());
        }
        19 => {
            let mut py_result =
                ((py_sink.clone()).getattr("move_objects_simultaneously_intent")?).call1(
                    PyTuple::new(py, Vec::<Bound<'_, PyAny>>::from([py_intent.clone()]))?,
                )?;
            return Ok(PyTuple::new(
                py,
                Vec::<Bound<'_, PyAny>>::from([
                    (py_intent.clone()).getattr("actor")?,
                    py_result.clone(),
                ]),
            )?
            .into_any());
        }
        20 => {
            return Ok(
                (lookup(globals, builtins, "_execute_resolving_cast_choice")?).call1(
                    PyTuple::new(
                        py,
                        Vec::<Bound<'_, PyAny>>::from([py_sink.clone(), py_intent.clone()]),
                    )?,
                )?,
            );
        }
        21 => {
            return Ok(
                (lookup(globals, builtins, "_execute_library_intent")?).call1(PyTuple::new(
                    py,
                    Vec::<Bound<'_, PyAny>>::from([py_sink.clone(), py_intent.clone()]),
                )?)?,
            );
        }
        22 => {
            let _ = ((py_sink.clone()).getattr("record_zone_move_intent")?).call1(PyTuple::new(
                py,
                Vec::<Bound<'_, PyAny>>::from([py_intent.clone()]),
            )?)?;
            return Ok(PyTuple::new(
                py,
                Vec::<Bound<'_, PyAny>>::from([
                    (py_intent.clone()).getattr("object_ref")?,
                    py.None().into_bound(py),
                ]),
            )?
            .into_any());
        }
        23 => {
            return Ok(
                (lookup(globals, builtins, "execute_life_intent")?).call1(PyTuple::new(
                    py,
                    Vec::<Bound<'_, PyAny>>::from([py_sink.clone(), py_intent.clone()]),
                )?)?,
            );
        }
        24 => {
            return Ok(
                (lookup(globals, builtins, "_execute_counter_placement_intent")?).call1(
                    PyTuple::new(
                        py,
                        Vec::<Bound<'_, PyAny>>::from([py_sink.clone(), py_intent.clone()]),
                    )?,
                )?,
            );
        }
        25 => {
            let mut py_result =
                (lookup(globals, builtins, "execute_counter_removal")?).call1(PyTuple::new(
                    py,
                    Vec::<Bound<'_, PyAny>>::from([py_sink.clone(), py_intent.clone()]),
                )?)?;
            return Ok(PyTuple::new(
                py,
                Vec::<Bound<'_, PyAny>>::from([
                    lookup(globals, builtins, "_COUNTER_RESULT_KEY")?,
                    py_result.clone(),
                ]),
            )?
            .into_any());
        }
        26 => {
            return Ok(PyTuple::new(
                py,
                Vec::<Bound<'_, PyAny>>::from([
                    lookup(globals, builtins, "_COUNTER_RESULT_KEY")?,
                    ((py_sink.clone()).getattr("remove_counter_batch_intent")?).call1(
                        PyTuple::new(py, Vec::<Bound<'_, PyAny>>::from([py_intent.clone()]))?,
                    )?,
                ]),
            )?
            .into_any());
        }
        27 => {
            return Ok(PyTuple::new(
                py,
                Vec::<Bound<'_, PyAny>>::from([
                    lookup(globals, builtins, "_COUNTER_RESULT_KEY")?,
                    ((py_sink.clone()).getattr("remove_loyalty_for_impulse_intent")?).call1(
                        PyTuple::new(py, Vec::<Bound<'_, PyAny>>::from([py_intent.clone()]))?,
                    )?,
                ]),
            )?
            .into_any());
        }
        28 => {
            return Ok(PyTuple::new(
                py,
                Vec::<Bound<'_, PyAny>>::from([
                    lookup(globals, builtins, "_COUNTER_RESULT_KEY")?,
                    ((py_sink.clone()).getattr("commit_saga_lore_reward_intent")?).call1(
                        PyTuple::new(py, Vec::<Bound<'_, PyAny>>::from([py_intent.clone()]))?,
                    )?,
                ]),
            )?
            .into_any());
        }
        29 => {
            let imported = {
                static CODE: PyOnceLock<Py<PyAny>> = PyOnceLock::new();
                from_import(
                    globals,
                    c"from ..rules.counter_movement import execute_counter_movement",
                    &[("intent", &py_intent), ("sink", &py_sink)],
                    &CODE,
                )?
            };
            let mut py_execute_counter_movement =
                lookup_local(&imported, "execute_counter_movement")?;
            return Ok(PyTuple::new(
                py,
                Vec::<Bound<'_, PyAny>>::from([
                    lookup(globals, builtins, "_COUNTER_RESULT_KEY")?,
                    (py_execute_counter_movement.clone()).call1(PyTuple::new(
                        py,
                        Vec::<Bound<'_, PyAny>>::from([py_sink.clone(), py_intent.clone()]),
                    )?)?,
                ]),
            )?
            .into_any());
        }
        30 => {
            let mut py_result = ((py_sink.clone()).getattr("remove_all_counters_intent")?).call1(
                PyTuple::new(py, Vec::<Bound<'_, PyAny>>::from([py_intent.clone()]))?,
            )?;
            return Ok(PyTuple::new(
                py,
                Vec::<Bound<'_, PyAny>>::from([
                    lookup(globals, builtins, "_COUNTER_RESULT_KEY")?,
                    py_result.clone(),
                ]),
            )?
            .into_any());
        }
        31 => {
            let _ = ((py_sink.clone()).getattr("player_outcome_intent")?).call1(PyTuple::new(
                py,
                Vec::<Bound<'_, PyAny>>::from([py_intent.clone()]),
            )?)?;
            return Ok(PyTuple::new(
                py,
                Vec::<Bound<'_, PyAny>>::from([
                    PyString::new(py, "players").into_any(),
                    py.None().into_bound(py),
                ]),
            )?
            .into_any());
        }
        32 => {
            let mut py_result = ((py_sink.clone()).getattr("create_token_intent")?).call1(
                PyTuple::new(py, Vec::<Bound<'_, PyAny>>::from([py_intent.clone()]))?,
            )?;
            return Ok(PyTuple::new(
                py,
                Vec::<Bound<'_, PyAny>>::from([
                    (py_intent.clone()).getattr("controller")?,
                    py_result.clone(),
                ]),
            )?
            .into_any());
        }
        33 => {
            let mut py_result =
                ((py_sink.clone()).getattr("copy_controlled_tokens_intent")?).call1(
                    PyTuple::new(py, Vec::<Bound<'_, PyAny>>::from([py_intent.clone()]))?,
                )?;
            return Ok(PyTuple::new(
                py,
                Vec::<Bound<'_, PyAny>>::from([
                    (py_intent.clone()).getattr("controller")?,
                    py_result.clone(),
                ]),
            )?
            .into_any());
        }
        34 => {
            let mut py_result = ((py_sink.clone()).getattr("add_subtype_intent")?).call1(
                PyTuple::new(py, Vec::<Bound<'_, PyAny>>::from([py_intent.clone()]))?,
            )?;
            return Ok(PyTuple::new(
                py,
                Vec::<Bound<'_, PyAny>>::from([
                    (py_intent.clone()).getattr("object_ref")?,
                    py_result.clone(),
                ]),
            )?
            .into_any());
        }
        35 => {
            let mut py_result =
                ((py_sink.clone()).getattr("grant_zone_object_keyword_intent")?).call1(
                    PyTuple::new(py, Vec::<Bound<'_, PyAny>>::from([py_intent.clone()]))?,
                )?;
            return Ok(PyTuple::new(
                py,
                Vec::<Bound<'_, PyAny>>::from([
                    {
                        let first = (py_intent.clone()).getattr("object_ref")?;
                        if first.is_truthy()? {
                            first
                        } else {
                            (py_intent.clone()).getattr("actor")?
                        }
                    },
                    py_result.clone(),
                ]),
            )?
            .into_any());
        }
        36 => {
            let mut py_result = ((py_sink.clone()).getattr("proliferate_intent")?).call1(
                PyTuple::new(py, Vec::<Bound<'_, PyAny>>::from([py_intent.clone()]))?,
            )?;
            return Ok(PyTuple::new(
                py,
                Vec::<Bound<'_, PyAny>>::from([
                    (py_intent.clone()).getattr("actor")?,
                    py_result.clone(),
                ]),
            )?
            .into_any());
        }
        37 => {
            let mut py_result =
                ((py_sink.clone()).getattr("deal_fixed_damage_set_intent")?).call1(
                    PyTuple::new(py, Vec::<Bound<'_, PyAny>>::from([py_intent.clone()]))?,
                )?;
            return Ok(PyTuple::new(
                py,
                Vec::<Bound<'_, PyAny>>::from([
                    (py_intent.clone()).getattr("source_ref")?,
                    py_result.clone(),
                ]),
            )?
            .into_any());
        }
        38 => {
            let mut py_result = ((py_sink.clone()).getattr("apply_domain_effect_intent")?).call1(
                PyTuple::new(py, Vec::<Bound<'_, PyAny>>::from([py_intent.clone()]))?,
            )?;
            return Ok(PyTuple::new(
                py,
                Vec::<Bound<'_, PyAny>>::from([
                    (py_intent.clone()).getattr("operation")?,
                    py_result.clone(),
                ]),
            )?
            .into_any());
        }
        _ => {
            return Err(PyErr::from_value(
                (lookup(globals, builtins, "TypeError")?).call1(PyTuple::new(
                    py,
                    Vec::<Bound<'_, PyAny>>::from([PyString::new(py, "").call_method1(
                        "join",
                        (Vec::<Bound<'_, PyAny>>::from([
                            PyString::new(py, "Unsupported semantic intent ").into_any(),
                            format_object(
                                ((lookup(globals, builtins, "type")?).call1(PyTuple::new(
                                    py,
                                    Vec::<Bound<'_, PyAny>>::from([py_intent.clone()]),
                                )?)?)
                                .getattr("__name__")?,
                                PyString::new(py, "").into_any(),
                                -1,
                            )?,
                        ]),),
                    )?]),
                )?)?,
            ));
        }
    }
}

pub fn install(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add(
        "SEMANTIC_INTENT_SOURCE_SHA256",
        "9b9e9b41b1cdb84967c66012151c311f8f5c366500529eabcd068a4e42368959",
    )?;
    module.add("SEMANTIC_INTENT_ABI", 1)?;
    module.add(
        "SEMANTIC_INTENT_SELECTORS",
        vec![
            vec!["CREATION_INTENT_TYPES"],
            vec!["AscendIntent"],
            vec!["STACK_INTENT_TYPES"],
            vec!["PLAYER_INTENT_TYPES"],
            vec!["TAP_STATE_INTENT_TYPES"],
            vec!["UntapAllCreaturesIntent"],
            vec!["PERMANENT_OBJECT_INTENT_TYPES"],
            vec!["PaidDepartureDamageIntent"],
            vec!["FlipSourcePermanentIntent"],
            vec![
                "NameStickerPlacementIntent",
                "AddManaIntent",
                "SetCardDesignationIntent",
            ],
            vec!["BecomeMonstrousIntent"],
            vec!["BecomeRenownedIntent"],
            vec!["RECORDING_INTENT_TYPES"],
            vec!["ZoneMoveIntent"],
            vec!["UnearthIntent"],
            vec!["NinjutsuEntryIntent"],
            vec!["EncoreTokensIntent"],
            vec!["SelfZoneMoveIntent"],
            vec!["ExploitSacrificeIntent"],
            vec!["MoveObjectsSimultaneouslyIntent"],
            vec!["RESOLVING_CAST_CHOICE_INTENTS"],
            vec!["LIBRARY_INTENT_TYPES"],
            vec!["RecordZoneMoveIntent"],
            vec!["LIFE_INTENT_TYPES"],
            vec!["COUNTER_PLACEMENT_INTENT_TYPES"],
            vec!["RemoveCountersIntent"],
            vec!["RemoveCounterBatchIntent"],
            vec!["LoyaltyRemovalForImpulseIntent"],
            vec!["SagaLoreRewardIntent"],
            vec!["COUNTER_MOVEMENT_INTENT_TYPES"],
            vec![
                "RemoveAllCountersIntent",
                "AllPermanentCountersThenTokenExileIntent",
                "RemoveAllOpponentCountersIntent",
            ],
            vec!["EliminatePlayersIntent", "WinGameIntent"],
            vec!["CreateTokenIntent"],
            vec!["CopyControlledTokensIntent"],
            vec!["AddSubtypeIntent"],
            vec!["GrantZoneObjectKeywordIntent"],
            vec!["ProliferateIntent"],
            vec!["DealFixedDamageSetIntent"],
            vec!["DomainEffectIntent"],
        ],
    )?;
    module.add_function(wrap_pyfunction!(dispatch_semantic_intent, module)?)
}
