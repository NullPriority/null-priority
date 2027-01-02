#![allow(unsafe_code)] // Audited Phase 5.1 FFI boundary inside np-python; keep np-rules-native safe.
use np_python_bridge::python_recursion::RecursiveCall;
use pyo3::exceptions::PyKeyError;
use pyo3::intern;
use pyo3::prelude::*;
use pyo3::sync::PyOnceLock;
use pyo3::types::{
    PyBool, PyBytes, PyDict, PyFloat, PyInt, PyList, PySet, PyString, PyTuple, PyType,
    PyWeakrefReference,
};
use std::cell::RefCell;
use std::collections::HashMap;
use std::ptr;

const MAX_CACHED_FROZEN_TYPES: usize = 512;

struct FrozenLayoutEntry {
    weakref: Py<PyWeakrefReference>,
    version_tag: u32,
    layout: Py<PyAny>,
}

struct FrozenLayoutCache {
    tx_mod: Option<Py<PyAny>>,
    tx_dict: Option<Py<PyDict>>,
    copy_mod: Option<Py<PyAny>>,
    copy_globals: Option<Py<PyDict>>,
    copyreg_mod: Option<Py<PyAny>>,
    copyreg_dict: Option<Py<PyDict>>,
    protocol_fn: usize,
    protocol_code: usize,
    object_new: usize,
    dispatch_dict: Option<Py<PyDict>>,
    dispatch_table: Option<Py<PyDict>>,
    entries: HashMap<usize, FrozenLayoutEntry>,
}

impl FrozenLayoutCache {
    fn new() -> Self {
        Self {
            tx_mod: None,
            tx_dict: None,
            copy_mod: None,
            copy_globals: None,
            copyreg_mod: None,
            copyreg_dict: None,
            protocol_fn: 0,
            protocol_code: 0,
            object_new: 0,
            dispatch_dict: None,
            dispatch_table: None,
            entries: HashMap::new(),
        }
    }
}

thread_local! {
    static FROZEN_LAYOUT_CACHE: RefCell<FrozenLayoutCache> = RefCell::new(FrozenLayoutCache::new());
}

#[inline]
fn type_version_tag(kind: &Bound<'_, PyType>) -> u32 {
    unsafe { (*(kind.as_ptr() as *const pyo3::ffi::PyTypeObject)).tp_version_tag }
}

#[inline]
unsafe fn dict_get_ptr(
    dict: *mut pyo3::ffi::PyObject,
    key: *mut pyo3::ffi::PyObject,
) -> *mut pyo3::ffi::PyObject {
    let value = unsafe { pyo3::ffi::PyDict_GetItemWithError(dict, key) };
    if value.is_null() && !unsafe { pyo3::ffi::PyErr_Occurred() }.is_null() {
        unsafe { pyo3::ffi::PyErr_Clear() };
    }
    value
}

fn fast_validate_frozen_cache_state<'py>(
    py: Python<'py>,
    protocol_fn: &Bound<'py, PyAny>,
    new_fn: &Bound<'py, PyAny>,
) -> Option<(Bound<'py, PyDict>, Bound<'py, PyDict>)> {
    let fn_ptr = protocol_fn.as_ptr();
    if unsafe { pyo3::ffi::PyFunction_Check(fn_ptr) } == 0 {
        return None;
    }
    let code_ptr = unsafe { pyo3::ffi::PyFunction_GetCode(fn_ptr) } as usize;
    let new_ptr = new_fn.as_ptr() as usize;
    let sys_modules = unsafe { pyo3::ffi::PyImport_GetModuleDict() };
    if sys_modules.is_null() {
        return None;
    }
    let tx_name = intern!(py, "quorune.transaction_snapshot").as_ptr();
    let copy_name = intern!(py, "copy").as_ptr();
    let copyreg_name = intern!(py, "copyreg").as_ptr();
    let stock_fn_name = intern!(py, "_stock_frozen_copy_fields").as_ptr();
    let dispatch_name = intern!(py, "_deepcopy_dispatch").as_ptr();
    let table_name = intern!(py, "dispatch_table").as_ptr();

    FROZEN_LAYOUT_CACHE.with(|cell| {
        let cache = cell.borrow();
        if cache.protocol_fn != fn_ptr as usize
            || cache.protocol_code != code_ptr
            || cache.object_new != new_ptr
        {
            return None;
        }
        let tx_mod = cache.tx_mod.as_ref()?.as_ptr();
        let tx_dict = cache.tx_dict.as_ref()?.as_ptr();
        let copy_mod = cache.copy_mod.as_ref()?.as_ptr();
        let copy_globals = cache.copy_globals.as_ref()?.as_ptr();
        let copyreg_mod = cache.copyreg_mod.as_ref()?.as_ptr();
        let copyreg_dict = cache.copyreg_dict.as_ref()?.as_ptr();
        let dispatch = cache.dispatch_dict.as_ref()?;
        let dispatch_table = cache.dispatch_table.as_ref()?;
        unsafe {
            if dict_get_ptr(sys_modules, tx_name) != tx_mod
                || dict_get_ptr(sys_modules, copy_name) != copy_mod
                || dict_get_ptr(sys_modules, copyreg_name) != copyreg_mod
                || dict_get_ptr(tx_dict, stock_fn_name) != fn_ptr
                || dict_get_ptr(copy_globals, dispatch_name) != dispatch.as_ptr()
                || dict_get_ptr(copyreg_dict, table_name) != dispatch_table.as_ptr()
                || dict_get_ptr(copy_globals, table_name) != dispatch_table.as_ptr()
            {
                return None;
            }
        }
        Some((dispatch.bind(py).clone(), dispatch_table.bind(py).clone()))
    })
}

fn validate_frozen_cache_state<'py>(
    py: Python<'py>,
    protocol_fn: &Bound<'py, PyAny>,
    new_fn: &Bound<'py, PyAny>,
) -> Option<(Bound<'py, PyDict>, Bound<'py, PyDict>)> {
    if let Some(hit) = fast_validate_frozen_cache_state(py, protocol_fn, new_fn) {
        return Some(hit);
    }
    let fn_ptr = protocol_fn.as_ptr();
    if unsafe { pyo3::ffi::PyFunction_Check(fn_ptr) } == 0 {
        return None;
    }
    let object_new = py
        .get_type::<PyAny>()
        .getattr(intern!(py, "__new__"))
        .ok()?;
    if !new_fn.is(&object_new) {
        return None;
    }
    let tx_mod = py
        .import(intern!(py, "quorune.transaction_snapshot"))
        .ok()?;
    let stock_fn = tx_mod
        .getattr(intern!(py, "_stock_frozen_copy_fields"))
        .ok()?;
    if !protocol_fn.is(&stock_fn) {
        return None;
    }
    let copy_mod = py.import(intern!(py, "copy")).ok()?;
    let copyreg_mod = py.import(intern!(py, "copyreg")).ok()?;
    if unsafe {
        pyo3::ffi::PyModule_CheckExact(tx_mod.as_ptr()) == 0
            || pyo3::ffi::PyModule_CheckExact(copy_mod.as_ptr()) == 0
            || pyo3::ffi::PyModule_CheckExact(copyreg_mod.as_ptr()) == 0
    } {
        return None;
    }
    let tx_dict = tx_mod
        .getattr(intern!(py, "__dict__"))
        .ok()?
        .cast_into_exact::<PyDict>()
        .ok()?;
    let copy_globals = copy_mod
        .getattr(intern!(py, "__dict__"))
        .ok()?
        .cast_into_exact::<PyDict>()
        .ok()?;
    let copyreg_dict = copyreg_mod
        .getattr(intern!(py, "__dict__"))
        .ok()?
        .cast_into_exact::<PyDict>()
        .ok()?;
    let dispatch = copy_globals
        .get_item(intern!(py, "_deepcopy_dispatch"))
        .ok()??
        .cast_into_exact::<PyDict>()
        .ok()?;
    let dispatch_table = copyreg_dict
        .get_item(intern!(py, "dispatch_table"))
        .ok()??
        .cast_into_exact::<PyDict>()
        .ok()?;
    let global_dt = copy_globals
        .get_item(intern!(py, "dispatch_table"))
        .ok()??;
    if !global_dt.is(&dispatch_table) {
        return None;
    }
    let code_ptr = unsafe { pyo3::ffi::PyFunction_GetCode(fn_ptr) } as usize;
    let fn_addr = fn_ptr as usize;
    let new_addr = new_fn.as_ptr() as usize;
    let retired = FROZEN_LAYOUT_CACHE.with(|cell| {
        let mut cache = cell.borrow_mut();
        let unchanged = cache.protocol_fn == fn_addr
            && cache.protocol_code == code_ptr
            && cache.object_new == new_addr
            && cache
                .tx_mod
                .as_ref()
                .is_some_and(|m| m.bind(py).is(&tx_mod))
            && cache
                .tx_dict
                .as_ref()
                .is_some_and(|d| d.bind(py).is(&tx_dict))
            && cache
                .copy_mod
                .as_ref()
                .is_some_and(|m| m.bind(py).is(&copy_mod))
            && cache
                .copy_globals
                .as_ref()
                .is_some_and(|g| g.bind(py).is(&copy_globals))
            && cache
                .copyreg_mod
                .as_ref()
                .is_some_and(|m| m.bind(py).is(&copyreg_mod))
            && cache
                .copyreg_dict
                .as_ref()
                .is_some_and(|d| d.bind(py).is(&copyreg_dict))
            && cache
                .dispatch_dict
                .as_ref()
                .is_some_and(|d| d.bind(py).is(&dispatch))
            && cache
                .dispatch_table
                .as_ref()
                .is_some_and(|d| d.bind(py).is(&dispatch_table));
        if unchanged {
            None
        } else {
            Some(std::mem::replace(
                &mut *cache,
                FrozenLayoutCache {
                    tx_mod: Some(tx_mod.into_any().unbind()),
                    tx_dict: Some(tx_dict.unbind()),
                    copy_mod: Some(copy_mod.into_any().unbind()),
                    copy_globals: Some(copy_globals.unbind()),
                    copyreg_mod: Some(copyreg_mod.into_any().unbind()),
                    copyreg_dict: Some(copyreg_dict.unbind()),
                    protocol_fn: fn_addr,
                    protocol_code: code_ptr,
                    object_new: new_addr,
                    dispatch_dict: Some(dispatch.clone().unbind()),
                    dispatch_table: Some(dispatch_table.clone().unbind()),
                    entries: HashMap::new(),
                },
            ))
        }
    });
    // Drop retired Python references after releasing the RefCell borrow.
    drop(retired);
    Some((dispatch, dispatch_table))
}

#[path = "python_transaction_snapshot.rs"]
pub(crate) mod transaction;

#[inline]
pub(crate) fn is_exact_wire_scalar(value: &Bound<'_, PyAny>) -> bool {
    value.is_none()
        || value.is_exact_instance_of::<PyString>()
        || value.is_exact_instance_of::<PyInt>()
        || value.is_exact_instance_of::<PyBool>()
        || value.is_exact_instance_of::<PyFloat>()
}

fn is_atom<const JOURNAL: bool>(value: &Bound<'_, PyAny>) -> bool {
    is_exact_wire_scalar(value) || (!JOURNAL && value.is_exact_instance_of::<PyBytes>())
}

struct ReadCopy<'py, 'config, const MEMOIZE: bool = true, const JOURNAL: bool = false> {
    journal: Option<transaction::JournalTypes<'py>>,
    memo: HashMap<usize, Bound<'py, PyAny>>,
    python_memo: Option<Bound<'py, PyDict>>,
    deepcopy: Option<&'config Bound<'py, PyAny>>,
    deepcopy_compatible: bool,
    use_python_recursion_limit: bool,
    copy_atomic_tuples: bool,
    frozen_slots: Option<&'config Bound<'py, PyTuple>>,
    frozen_cache_dispatches: Option<Option<(Bound<'py, PyDict>, Bound<'py, PyDict>)>>,
    frozen_layouts: HashMap<usize, Bound<'py, PyAny>>,
    frozen_sources: Vec<Bound<'py, PyAny>>,
    delegations: usize,
}

impl<'py, 'config, const MEMOIZE: bool, const JOURNAL: bool>
    ReadCopy<'py, 'config, MEMOIZE, JOURNAL>
{
    fn new(deepcopy_compatible: bool, deepcopy: Option<&'config Bound<'py, PyAny>>) -> Self {
        Self {
            journal: None,
            memo: HashMap::new(),
            python_memo: None,
            deepcopy,
            deepcopy_compatible,
            use_python_recursion_limit: deepcopy.is_some(),
            copy_atomic_tuples: false,
            frozen_slots: None,
            frozen_cache_dispatches: None,
            frozen_layouts: HashMap::new(),
            frozen_sources: Vec::new(),
            delegations: 0,
        }
    }

    fn recalled(&self, identity: usize) -> PyResult<Option<Bound<'py, PyAny>>> {
        if !MEMOIZE {
            return Ok(None);
        }
        match &self.python_memo {
            Some(memo) => memo.get_item(identity),
            None => Ok(self.memo.get(&identity).cloned()),
        }
    }

    fn remember(&mut self, identity: usize, value: Bound<'py, PyAny>) -> PyResult<()> {
        if !MEMOIZE {
            return Ok(());
        }
        if let Some(memo) = &self.python_memo {
            memo.set_item(identity, value)?;
        } else {
            self.memo.insert(identity, value);
        }
        Ok(())
    }

    fn delegate(&mut self, value: &Bound<'py, PyAny>) -> PyResult<Option<Bound<'py, PyAny>>> {
        let Some(deepcopy) = self.deepcopy else {
            return Ok(None);
        };
        // Keep one authoritative memo when a Python-owned object first uses its
        // copy protocol. Objects on either side can refer to the same containers.
        if self.python_memo.is_none() {
            let memo = PyDict::new(value.py());
            for (identity, copied) in self.memo.drain() {
                memo.set_item(identity, copied)?;
            }
            self.python_memo = Some(memo);
        }
        // A Python copy hook can replace model slots or copyreg readers.
        self.delegations += 1;
        self.frozen_layouts.clear();
        self.frozen_cache_dispatches = None;
        deepcopy.call1((value, &self.python_memo)).map(Some)
    }

    fn copy_frozen_slots(
        &mut self,
        value: &Bound<'py, PyAny>,
        depth: usize,
    ) -> PyResult<Option<Bound<'py, PyAny>>> {
        let Some(protocol) = self.frozen_slots else {
            return Ok(None);
        };
        if let Some(copied) = self.recalled(value.as_ptr() as usize)? {
            return Ok(Some(copied));
        }
        let kind = value.get_type();
        let address = kind.as_ptr() as usize;
        let py = value.py();
        let layout = if let Some(layout) = self.frozen_layouts.get(&address) {
            layout.clone()
        } else {
            let protocol_fn = protocol.get_item(0)?;
            let new_fn = protocol.get_item(1)?;
            let dispatches = match &self.frozen_cache_dispatches {
                Some(state) => state.clone(),
                None => {
                    let state = validate_frozen_cache_state(py, &protocol_fn, &new_fn);
                    self.frozen_cache_dispatches = Some(state.clone());
                    state
                }
            };
            if self.deepcopy.is_none() && dispatches.is_none() {
                // Pass 1 must never execute unverified or monkeypatched hooks.
                return Ok(None);
            }
            let version = type_version_tag(&kind);
            let cached = if let Some((dispatch, dispatch_table)) = &dispatches
                && version != 0
                && !dispatch.contains(&kind)?
                && !dispatch_table.contains(&kind)?
            {
                FROZEN_LAYOUT_CACHE.with(|cell| {
                    let cache = cell.borrow();
                    let entry = cache.entries.get(&address)?;
                    if entry.version_tag != version {
                        return None;
                    }
                    let live = unsafe { pyo3::ffi::PyWeakref_GetObject(entry.weakref.as_ptr()) };
                    if live != kind.as_ptr() {
                        return None;
                    }
                    Some(entry.layout.bind(py).clone())
                })
            } else {
                None
            };
            let layout = if let Some(hit) = cached {
                hit
            } else {
                let computed = protocol_fn.call1((&kind,))?;
                let cacheable = computed.is_exact_instance_of::<PyBool>()
                    || computed.is_exact_instance_of::<PyTuple>();
                if cacheable
                    && dispatches.is_some()
                    && version != 0
                    && let Ok(weakref) = PyWeakrefReference::new(&kind)
                {
                    let (dispatch, dispatch_table) = dispatches.as_ref().unwrap();
                    if !dispatch.contains(&kind)? && !dispatch_table.contains(&kind)? {
                        FROZEN_LAYOUT_CACHE.with(|cell| {
                            let mut cache = cell.borrow_mut();
                            if cache.entries.len() >= MAX_CACHED_FROZEN_TYPES {
                                cache.entries.clear();
                            }
                            cache.entries.insert(
                                address,
                                FrozenLayoutEntry {
                                    weakref: weakref.unbind(),
                                    version_tag: version,
                                    layout: computed.clone().unbind(),
                                },
                            );
                        });
                    }
                }
                computed
            };
            self.frozen_layouts.insert(address, layout.clone());
            layout
        };
        if layout.is_exact_instance_of::<PyBool>() {
            let attributes = value.getattr(intern!(value.py(), "__dict__"))?;
            let has_hook = attributes
                .cast_exact::<PyDict>()?
                .contains(intern!(value.py(), "__deepcopy__"))?;
            return Ok((!has_hook).then(|| value.clone()));
        }
        let Ok(fields) = layout.cast_into_exact::<PyTuple>() else {
            return Ok(None);
        };
        // Dataclass's generated getstate collects all field references before
        // any nested copy invokes a callback.
        let original = fields
            .iter()
            .map(|name| value.getattr(name.cast_into_exact::<PyString>()?))
            .collect::<PyResult<Vec<_>>>()?;
        let result = protocol.get_item(1)?.call1((&kind,))?;
        self.remember(value.as_ptr() as usize, result.clone())?;
        self.frozen_sources.push(value.clone());
        let before = self.delegations;
        let mut copied_fields = Vec::with_capacity(original.len());
        for field in original {
            let previous = std::mem::replace(&mut self.deepcopy_compatible, true);
            let copied = self.copy(&field, depth + 1);
            self.deepcopy_compatible = previous;
            let Some(copied) = copied? else {
                return Ok(None);
            };
            copied_fields.push(copied);
        }
        if self.delegations == before {
            for (name, copied) in fields.iter().zip(copied_fields) {
                // The stock layout proved each name is an actual writable
                // member descriptor. Dataclasses' generated __setstate__
                // uses object.__setattr__, which invokes this generic path.
                let status = unsafe {
                    pyo3::ffi::PyObject_GenericSetAttr(
                        result.as_ptr(),
                        name.as_ptr(),
                        copied.as_ptr(),
                    )
                };
                if status == -1 {
                    return Err(PyErr::fetch(value.py()));
                }
            }
        } else {
            // Like deepcopy's reconstruction, resolve setstate after the
            // children have had the opportunity to run their copy hooks.
            result.call_method1(
                intern!(value.py(), "__setstate__"),
                (PyList::new(value.py(), copied_fields)?,),
            )?;
        }
        Ok(Some(result))
    }

    fn copy(
        &mut self,
        value: &Bound<'py, PyAny>,
        depth: usize,
    ) -> PyResult<Option<Bound<'py, PyAny>>> {
        if is_atom::<JOURNAL>(value) {
            return Ok(Some(value.clone()));
        }
        let identity = value.as_ptr() as usize;
        if let Some(copied) = self.recalled(identity)? {
            return Ok(Some(copied));
        }
        let _recursion = if self.use_python_recursion_limit {
            Some(RecursiveCall::enter(
                value.py(),
                c" while copying a characteristic snapshot",
            )?)
        } else {
            if depth == 100 {
                return Ok(None);
            }
            None
        };
        if let Ok(dict) = value.cast_exact::<PyDict>() {
            if self.deepcopy.is_none() && !JOURNAL {
                return self.copy_builtin_dictionary(dict, identity, depth);
            }
            if dict.iter().all(|(key, item)| {
                key.is_exact_instance_of::<PyString>() && is_atom::<JOURNAL>(&item)
            }) {
                let result = dict.copy()?.into_any();
                self.remember(identity, result.clone())?;
                return Ok(Some(result));
            }
            if self.deepcopy.is_some()
                && !dict
                    .iter()
                    .all(|(key, _)| key.is_exact_instance_of::<PyString>())
            {
                return self.delegate(value);
            }
            let result = PyDict::new(value.py());
            self.remember(identity, result.clone().into_any())?;
            if self.deepcopy.is_some() {
                // Live Python iterators preserve the errors and list traversal
                // semantics of a copy hook that edits the source graph.
                self.copy_pairs(&result, live_dict_items(dict)?, depth)
            } else {
                self.copy_pairs(&result, dict.iter().map(Ok), depth)
            }
        } else if let Ok(list) = value.cast_exact::<PyList>() {
            if list.iter().all(|item| is_atom::<JOURNAL>(&item)) {
                let result = list.get_slice(0, list.len()).into_any();
                self.remember(identity, result.clone())?;
                return Ok(Some(result));
            }
            let result = PyList::empty(value.py());
            self.remember(identity, result.clone().into_any())?;
            if self.deepcopy.is_some() {
                self.copy_items(&result, list.try_iter()?, depth)
            } else {
                self.copy_items(&result, list.iter().map(Ok), depth)
            }
        } else if let Ok(tuple) = value.cast_exact::<PyTuple>() {
            let mut remaining = tuple.iter_borrowed();
            let Some(first_nested) = remaining.find(|item| !is_atom::<JOURNAL>(item)) else {
                let copied = if self.copy_atomic_tuples {
                    PyTuple::new(value.py(), tuple.iter_borrowed())?.into_any()
                } else {
                    value.clone()
                };
                return Ok(Some(copied));
            };
            // Keep the classified scalar prefix and resume at the first
            // nested value. Tuple membership stays fixed during copying.
            let prefix = tuple.len() - remaining.len() - 1;
            let start_copy = |count| {
                let mut items = Vec::with_capacity(tuple.len());
                items.extend(
                    tuple
                        .iter_borrowed()
                        .take(count)
                        .map(|item| item.to_owned()),
                );
                items
            };
            let mut items = (!self.deepcopy_compatible).then(|| start_copy(prefix));
            for (offset, item) in std::iter::once(first_nested).chain(remaining).enumerate() {
                let item = item.to_owned();
                let Some(copied) = self.copy(&item, depth + 1)? else {
                    return Ok(None);
                };
                if let Some(items) = &mut items {
                    items.push(copied);
                } else if !copied.is(&item) {
                    let mut detached = start_copy(prefix + offset);
                    detached.push(copied);
                    items = Some(detached);
                }
            }
            let Some(items) = items else {
                return Ok(Some(value.clone()));
            };
            // A tuple can participate in a cycle through a mutable child. The
            // innermost visit installs the identity to be used by both ends.
            if let Some(copied) = self.recalled(identity)? {
                return Ok(Some(copied));
            }
            let copied = PyTuple::new(value.py(), items)?.into_any();
            self.remember(identity, copied.clone())?;
            Ok(Some(copied))
        } else if JOURNAL {
            self.copy_journal_object(value, depth)
        } else if value
            .is_exact_instance_of::<crate::python_compiled_activation::CompiledActivationModels>()
        {
            Ok(Some(value.clone()))
        } else if let Some(copied) = self.copy_frozen_slots(value, depth)? {
            Ok(Some(copied))
        } else {
            self.delegate(value)
        }
    }

    fn copy_builtin_dictionary(
        &mut self,
        dict: &Bound<'py, PyDict>,
        identity: usize,
        depth: usize,
    ) -> PyResult<Option<Bound<'py, PyAny>>> {
        // Updating a cloned table can compare other keys with the same hash.
        // Check every key before any insertion can run a custom comparison.
        if !plain_dictionary_keys(dict) {
            return Ok(None);
        }
        // Copy the table once. Only non-scalar values may need replacement
        // and this path never runs a Python deepcopy hook during traversal.
        let result = dict.copy()?;
        self.remember(identity, result.clone().into_any())?;
        let complete = self.detach_builtin_dictionary_values(dict, depth, |key, value| {
            result.set_item(key, value)
        })?;
        Ok(complete.then(|| result.into_any()))
    }

    fn detach_builtin_dictionary_values(
        &mut self,
        dict: &Bound<'py, PyDict>,
        depth: usize,
        mut replace: impl FnMut(Bound<'py, PyAny>, Bound<'py, PyAny>) -> PyResult<()>,
    ) -> PyResult<bool> {
        for (key, value) in dict.iter() {
            if is_atom::<JOURNAL>(&value) {
                continue;
            }
            let Some(detached) = self.copy(&value, depth + 1)? else {
                return Ok(false);
            };
            if !detached.is(&value) {
                replace(key, detached)?;
            }
        }
        Ok(true)
    }

    fn copy_pairs(
        &mut self,
        result: &Bound<'py, PyDict>,
        pairs: impl Iterator<Item = PyResult<(Bound<'py, PyAny>, Bound<'py, PyAny>)>>,
        depth: usize,
    ) -> PyResult<Option<Bound<'py, PyAny>>> {
        for pair in pairs {
            let (key, item) = pair?;
            if self.deepcopy.is_none() && !key.is_exact_instance_of::<PyString>() {
                return Ok(None);
            }
            let Some(copied) = self.copy(&item, depth + 1)? else {
                return Ok(None);
            };
            result.set_item(key, copied)?;
        }
        Ok(Some(result.clone().into_any()))
    }

    fn copy_items(
        &mut self,
        result: &Bound<'py, PyList>,
        items: impl Iterator<Item = PyResult<Bound<'py, PyAny>>>,
        depth: usize,
    ) -> PyResult<Option<Bound<'py, PyAny>>> {
        for item in items {
            let Some(copied) = self.copy(&item?, depth + 1)? else {
                return Ok(None);
            };
            result.append(copied)?;
        }
        Ok(Some(result.clone().into_any()))
    }
}

fn plain_dictionary_keys(dict: &Bound<'_, PyDict>) -> bool {
    dict.iter()
        .all(|(key, _)| key.is_exact_instance_of::<PyString>())
}

fn live_dict_items<'py>(
    dict: &Bound<'py, PyDict>,
) -> PyResult<impl Iterator<Item = PyResult<(Bound<'py, PyAny>, Bound<'py, PyAny>)>>> {
    let items = dict.call_method0(intern!(dict.py(), "items"))?;
    Ok(items.try_iter()?.map(|entry| {
        let pair = entry?.cast_into_exact::<PyTuple>()?;
        Ok((pair.get_item(0)?, pair.get_item(1)?))
    }))
}

#[pyfunction]
pub fn same_ordered_objects(
    current: &Bound<'_, PyAny>,
    snapshot: &Bound<'_, PyAny>,
) -> Option<bool> {
    let snapshot = snapshot.cast_exact::<PyTuple>().ok()?;
    if let Ok(rows) = current.cast_exact::<PyList>() {
        return Some(
            rows.len() == snapshot.len()
                && rows
                    .iter()
                    .zip(snapshot.iter())
                    .all(|(row, old)| row.is(&old)),
        );
    }
    let rows = current.cast_exact::<PyTuple>().ok()?;
    Some(
        rows.is(snapshot)
            || (rows.len() == snapshot.len()
                && rows
                    .iter()
                    .zip(snapshot.iter())
                    .all(|(row, old)| row.is(&old))),
    )
}

#[pyfunction]
#[pyo3(signature = (value, *, deepcopy_compatible=false))]
pub fn copy_characteristic_read<'py>(
    value: &Bound<'py, PyAny>,
    deepcopy_compatible: bool,
) -> PyResult<Option<Bound<'py, PyAny>>> {
    ReadCopy::<true>::new(deepcopy_compatible, None).copy(value, 0)
}

#[inline]
fn is_root_immutable(value: &Bound<'_, PyAny>) -> bool {
    is_atom::<false>(value)
        || value
            .cast_exact::<PyTuple>()
            .is_ok_and(|tuple| tuple.len() == 0)
}

fn copy_characteristic_snapshot_inner<'py>(
    value: &Bound<'py, PyAny>,
    deepcopy: &Bound<'py, PyAny>,
    deepcopy_compatible: bool,
    frozen_slots: Option<&Bound<'py, PyTuple>>,
) -> PyResult<Bound<'py, PyAny>> {
    if is_root_immutable(value) {
        return Ok(value.clone());
    }
    // Start with fast builtin traversal (including verified stock frozen
    // dataclasses and Enums when frozen_slots is provided). If it encounters
    // custom data, non-str dict keys, or non-stock hooks, abandon Pass 1
    // cleanly and restart with live iterators and one memo shared by hooks.
    let copied = {
        let mut builtins = ReadCopy::<true>::new(deepcopy_compatible, None);
        builtins.use_python_recursion_limit = !deepcopy_compatible;
        if !deepcopy_compatible {
            builtins.frozen_slots = frozen_slots;
        }
        builtins.copy(value, 0)?
    };
    if let Some(copied) = copied {
        return Ok(copied);
    }
    if deepcopy_compatible {
        return deepcopy.call1((value,));
    }
    let mut copier = ReadCopy::<true>::new(false, Some(deepcopy));
    copier.frozen_slots = frozen_slots;
    match copier.copy(value, 0)? {
        Some(copied) => Ok(copied),
        None => deepcopy.call1((value,)),
    }
}

#[pyfunction]
#[pyo3(signature = (value, deepcopy, *, deepcopy_compatible=false, frozen_slots=None))]
pub fn copy_characteristic_snapshot<'py>(
    value: &Bound<'py, PyAny>,
    deepcopy: &Bound<'py, PyAny>,
    deepcopy_compatible: bool,
    frozen_slots: Option<&Bound<'py, PyTuple>>,
) -> PyResult<Bound<'py, PyAny>> {
    copy_characteristic_snapshot_inner(value, deepcopy, deepcopy_compatible, frozen_slots)
}

#[pyfunction]
pub fn copy_characteristic_mapping_snapshot<'py>(
    base: &Bound<'py, PyAny>,
    deepcopy: &Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyAny>> {
    let base = base.cast_exact::<PyDict>()?;
    let root = base
        .get_type()
        .call1((base,))?
        .cast_into_exact::<PyDict>()?;
    let replacements = if plain_dictionary_keys(&root) {
        // Nothing reachable from this new shallow root refers to the root
        // itself. A backedge to base must copy base as a distinct child.
        let mut copy = ReadCopy::<true>::new(true, None);
        let mut replacements = Vec::new();
        let complete = copy.detach_builtin_dictionary_values(&root, 0, |key, value| {
            replacements.push((key, value));
            Ok(())
        })?;
        complete.then_some(replacements)
    } else {
        None
    };
    let Some(replacements) = replacements else {
        return deepcopy.call1((&root,));
    };
    for (key, value) in replacements {
        root.set_item(key, value)?;
    }
    Ok(root.into_any())
}

#[pyfunction]
pub fn materialize_catalog_record<'py>(
    fields: &Bound<'py, PyDict>,
    constructor: &Bound<'py, PyAny>,
    deepcopy: &Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyAny>> {
    // The cached arguments come from a SQLite row and independent JSON
    // documents. None of their mutable containers are shared with a caller.
    let mut copier = ReadCopy::<false>::new(true, None);
    let copied = match copier.copy(fields.as_any(), 0)? {
        Some(copied) => copied,
        None => deepcopy.call1((fields,))?,
    };
    constructor.call((), Some(copied.cast::<PyDict>()?))
}

/// Immutable argument layout for a row already decoded by the catalog owner.
#[pyclass(frozen)]
pub struct PreparedCatalogRecord {
    fields: Py<PyDict>,
    mutable_keys: Vec<Py<PyString>>,
}

#[pyfunction]
pub fn prepare_catalog_record(
    fields: &Bound<'_, PyDict>,
) -> PyResult<Option<PreparedCatalogRecord>> {
    if !fields.is_exact_instance_of::<PyDict>() {
        return Ok(None);
    }
    let mut mutable_keys = Vec::new();
    for (key, value) in fields.iter() {
        let Ok(key) = key.cast_into_exact::<PyString>() else {
            return Ok(None);
        };
        let immutable = is_atom::<false>(&value)
            || value
                .cast_exact::<PyTuple>()
                .is_ok_and(|tuple| tuple.iter().all(|item| is_atom::<false>(&item)));
        if !immutable {
            mutable_keys.push(key.unbind());
        }
    }
    Ok(Some(PreparedCatalogRecord {
        fields: fields.copy()?.unbind(),
        mutable_keys,
    }))
}

#[pymethods]
impl PreparedCatalogRecord {
    fn materialize<'py>(
        &self,
        constructor: &Bound<'py, PyAny>,
        deepcopy: &Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyAny>> {
        let py = constructor.py();
        let fields = self.fields.bind(py);
        let copied = fields.copy()?;
        let mut copier = ReadCopy::<false>::new(true, None);
        for key in &self.mutable_keys {
            let key = key.bind(py);
            let Some(value) = fields.get_item(key)? else {
                return materialize_catalog_record(fields, constructor, deepcopy);
            };
            let Some(detached) = copier.copy(&value, 1)? else {
                return materialize_catalog_record(fields, constructor, deepcopy);
            };
            if !detached.is(&value) {
                copied.set_item(key, detached)?;
            }
        }
        constructor.call((), Some(&copied))
    }
}

fn cached_snapshot_fields<'py>(
    snapshot: &Bound<'py, PyAny>,
) -> PyResult<Option<Bound<'py, PyDict>>> {
    if let Ok(fields) = snapshot.cast_exact::<PyDict>() {
        return Ok(Some(fields.clone()));
    }
    let Ok(snapshot) = snapshot.cast_exact::<PyTuple>() else {
        return Ok(None);
    };
    if snapshot.len() != 2 {
        return Ok(None);
    }
    Ok(snapshot.get_item(0)?.cast_exact::<PyDict>().ok().cloned())
}

// Detach just the requested field. Unknown types use the host's usual copy
// protocol for the snapshot.
#[pyfunction]
pub fn lookup_cached_characteristic_scalar<'py>(
    snapshot: &Bound<'py, PyAny>,
    field: &Bound<'py, PyString>,
    default: &Bound<'py, PyAny>,
    miss: &Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyAny>> {
    let Some(fields) = cached_snapshot_fields(snapshot)? else {
        return Ok(miss.clone());
    };
    Ok(match fields.get_item(field)? {
        Some(value) if is_atom::<false>(&value) => value,
        Some(value) => ReadCopy::<true>::new(false, None)
            .copy(&value, 0)?
            .unwrap_or_else(|| miss.clone()),
        None => default.clone(),
    })
}

/// Return the first stock battlefield printing misses in state order.
#[pyfunction]
pub fn uncached_battlefield_catalog_ids<'py>(
    cards: &Bound<'py, PyDict>,
    card_type: &Bound<'py, PyType>,
    cached: &Bound<'py, PyDict>,
) -> PyResult<Bound<'py, PyList>> {
    let py = cards.py();
    let zone = pyo3::intern!(py, "zone");
    let oracle = pyo3::intern!(py, "oracle_id");
    let mut seen = std::collections::HashSet::new();
    let missing = PyList::empty(py);
    for (_, card) in cards.iter() {
        if !card.get_type().is(card_type) {
            continue;
        }
        let card_zone = card.getattr(zone)?;
        if card_zone
            .cast_exact::<PyString>()
            .ok()
            .and_then(|name| name.to_str().ok())
            != Some("battlefield")
        {
            continue;
        }
        let oracle_id = card.getattr(oracle)?;
        if let Ok(text) = oracle_id.cast_exact::<PyString>() {
            if let Ok(text) = text.to_str() {
                if !cached.contains(&oracle_id)? && seen.insert(text.to_owned()) {
                    missing.append(&oracle_id)?;
                    if missing.len() == 128 {
                        break;
                    }
                }
            }
        }
    }
    Ok(missing)
}

/// Project fields from a result already detached by its evaluator.
#[pyfunction]
pub fn project_owned_characteristic_fields<'py>(
    fields: &Bound<'py, PyAny>,
    requested: &Bound<'py, PyTuple>,
    miss: &Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyAny>> {
    let Ok(fields) = fields.cast_exact::<PyDict>() else {
        return Ok(miss.clone());
    };
    if !plain_dictionary_keys(fields) {
        return Ok(miss.clone());
    }
    let projected = PyDict::new(fields.py());
    for field in requested.iter() {
        if !field.is_exact_instance_of::<PyString>() {
            return Ok(miss.clone());
        }
        if let Some(value) = fields.get_item(&field)? {
            projected.set_item(field, value)?;
        }
    }
    Ok(projected.into_any())
}

fn project_cached_characteristic_fields_opt<'py>(
    snapshot: &Bound<'py, PyAny>,
    requested: &Bound<'py, PyTuple>,
) -> PyResult<Option<Bound<'py, PyAny>>> {
    let Some(fields) = cached_snapshot_fields(snapshot)? else {
        return Ok(None);
    };
    let projected = PyDict::new(snapshot.py());
    let mut copy = ReadCopy::<true>::new(false, None);
    for field in requested.iter() {
        if !field.is_exact_instance_of::<PyString>() {
            return Ok(None);
        }
        if let Some(value) = fields.get_item(&field)? {
            let Some(detached) = copy.copy(&value, 0)? else {
                return Ok(None);
            };
            projected.set_item(field, detached)?;
        }
    }
    Ok(Some(projected.into_any()))
}

// One copy memo preserves aliases between projected fields. An unsupported
// value returns a miss so the host can use the regular copy protocol.
#[pyfunction]
pub fn project_cached_characteristic_fields<'py>(
    snapshot: &Bound<'py, PyAny>,
    requested: &Bound<'py, PyTuple>,
    miss: &Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyAny>> {
    Ok(
        project_cached_characteristic_fields_opt(snapshot, requested)?
            .unwrap_or_else(|| miss.clone()),
    )
}

fn read_frame_context_value<'py>(reader: &Bound<'py, PyAny>) -> PyResult<Bound<'py, PyAny>> {
    static CONTEXT_VAR_TYPE: PyOnceLock<Py<PyType>> = PyOnceLock::new();
    let py = reader.py();
    let context_var = CONTEXT_VAR_TYPE.get_or_try_init(py, || {
        // SAFETY: The constructor takes a NUL-terminated name and returns
        // an owned reference or raises a Python exception.
        let witness = unsafe {
            Bound::from_owned_ptr_or_err(
                py,
                pyo3::ffi::PyContextVar_New(
                    c"quorune_read_frame_context".as_ptr(),
                    ptr::null_mut(),
                ),
            )
        }?;
        Ok::<_, PyErr>(witness.get_type().unbind())
    })?;
    if reader.get_type_ptr().cast::<pyo3::ffi::PyObject>() == context_var.as_ptr() {
        let mut value = ptr::null_mut();
        // SAFETY: The reader is a ContextVar. An unset variable without a
        // default falls through to get() so it preserves LookupError.
        if unsafe { pyo3::ffi::PyContextVar_Get(reader.as_ptr(), ptr::null_mut(), &mut value) } < 0
        {
            return Err(PyErr::fetch(py));
        }
        if !value.is_null() {
            // SAFETY: PyContextVar_Get returns a new reference here.
            return Ok(unsafe { Bound::from_owned_ptr(py, value) });
        }
    }
    reader.call_method0(intern!(py, "get"))
}

#[allow(clippy::too_many_arguments)]
fn read_in_frame_inner<'py>(
    frame: &Bound<'py, PyAny>,
    key: &Bound<'py, PyAny>,
    read: &Bound<'py, PyAny>,
    identity: Option<&Bound<'py, PyAny>>,
    retain: bool,
    library_fields: Option<&Bound<'py, PyAny>>,
    immutable: bool,
    detached_eval_type: &Bound<'py, PyType>,
    deepcopy: &Bound<'py, PyAny>,
    frozen_slots: Option<&Bound<'py, PyTuple>>,
    copy_root: Option<&Bound<'py, PyAny>>,
) -> PyResult<Bound<'py, PyAny>> {
    let py = frame.py();
    if let Some(identity) = identity {
        let identities = frame
            .getattr(intern!(py, "identities"))?
            .cast_into_exact::<PyDict>()?;
        identities.set_item(identity.as_ptr() as usize, identity)?;
    }
    let values = frame
        .getattr(intern!(py, "values"))?
        .cast_into_exact::<PyDict>()?;
    if let Some(cached) = values.get_item(key)? {
        if immutable {
            return Ok(cached);
        }
        if let Some(copy_root) = copy_root {
            return copy_root.call1((cached,));
        }
        return copy_characteristic_snapshot_inner(&cached, deepcopy, false, frozen_slots);
    }
    let active = frame
        .getattr(intern!(py, "active"))?
        .cast_into_exact::<PySet>()?;
    if active.contains(key)? {
        let value = read.call0()?;
        if library_fields.is_some() && value.get_type().is(detached_eval_type) {
            let fields = value.getattr(intern!(py, "fields"))?;
            return Ok(PyTuple::new(py, [fields, py.None().into_bound(py)])?.into_any());
        }
        return Ok(value);
    }
    active.add(key)?;
    let result = (|| -> PyResult<Bound<'py, PyAny>> {
        let value = read.call0()?;
        if let Some(requested) = library_fields
            && value.get_type().is(detached_eval_type)
        {
            let fields = value.getattr(intern!(py, "fields"))?;
            let wrapped = PyTuple::new(py, [fields, py.None().into_bound(py)])?.into_any();
            let requested = requested.cast_exact::<PyTuple>()?;
            if let Some(selected) = project_cached_characteristic_fields_opt(&wrapped, requested)? {
                if retain {
                    values.set_item(key, &wrapped)?;
                }
                return Ok(PyTuple::new(py, [selected, py.None().into_bound(py)])?.into_any());
            }
            if retain {
                let stored = if immutable {
                    wrapped.clone()
                } else if let Some(copy_root) = copy_root {
                    copy_root.call1((&wrapped,))?
                } else {
                    copy_characteristic_snapshot_inner(&wrapped, deepcopy, false, frozen_slots)?
                };
                values.set_item(key, stored)?;
            }
            return Ok(wrapped);
        }
        if retain {
            let stored = if immutable {
                value.clone()
            } else if let Some(copy_root) = copy_root {
                copy_root.call1((&value,))?
            } else {
                copy_characteristic_snapshot_inner(&value, deepcopy, false, frozen_slots)?
            };
            values.set_item(key, stored)?;
        }
        Ok(value)
    })();
    let remove_err = match active.discard(key) {
        Ok(true) => None,
        Ok(false) => Some(PyKeyError::new_err((key.clone().unbind(),))),
        Err(err) => Some(err),
    };
    match (result, remove_err) {
        (Ok(value), None) => Ok(value),
        (Ok(_), Some(err)) => Err(err),
        (Err(err), _) => Err(err),
    }
}

/// Native characteristic read-frame lookup, active-recursion guard, and
/// detached copy-on-read/store path.
#[pyfunction]
#[pyo3(signature = (
    frame,
    key,
    read,
    identity,
    retain,
    library_fields,
    immutable,
    detached_eval_type,
    deepcopy,
    frozen_slots=None,
    copy_root=None,
))]
#[allow(clippy::too_many_arguments)]
pub fn read_characteristic_in_frame<'py>(
    frame: &Bound<'py, PyAny>,
    key: &Bound<'py, PyAny>,
    read: &Bound<'py, PyAny>,
    identity: Option<&Bound<'py, PyAny>>,
    retain: bool,
    library_fields: Option<&Bound<'py, PyAny>>,
    immutable: bool,
    detached_eval_type: &Bound<'py, PyType>,
    deepcopy: &Bound<'py, PyAny>,
    frozen_slots: Option<&Bound<'py, PyTuple>>,
    copy_root: Option<&Bound<'py, PyAny>>,
) -> PyResult<Bound<'py, PyAny>> {
    read_in_frame_inner(
        frame,
        key,
        read,
        identity,
        retain,
        library_fields,
        immutable,
        detached_eval_type,
        deepcopy,
        frozen_slots,
        copy_root,
    )
}

/// Look up the active `_CharacteristicReadFrame` ContextVar directly in Rust
/// and execute the retained read-in-frame path when `frame.host is host`.
/// Returns `miss` when no matching frame is active.
#[pyfunction]
#[pyo3(signature = (
    frame_var,
    host,
    key,
    read,
    identity,
    library_fields,
    immutable,
    detached_eval_type,
    deepcopy,
    frozen_slots,
    miss,
))]
#[allow(clippy::too_many_arguments)]
pub fn read_active_characteristic_frame<'py>(
    frame_var: &Bound<'py, PyAny>,
    host: &Bound<'py, PyAny>,
    key: &Bound<'py, PyAny>,
    read: &Bound<'py, PyAny>,
    identity: Option<&Bound<'py, PyAny>>,
    library_fields: Option<&Bound<'py, PyAny>>,
    immutable: bool,
    detached_eval_type: &Bound<'py, PyType>,
    deepcopy: &Bound<'py, PyAny>,
    frozen_slots: Option<&Bound<'py, PyTuple>>,
    miss: &Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyAny>> {
    let frame = read_frame_context_value(frame_var)?;
    if frame.is_none() || !frame.getattr(intern!(frame.py(), "host"))?.is(host) {
        return Ok(miss.clone());
    }
    read_in_frame_inner(
        &frame,
        key,
        read,
        identity,
        true,
        library_fields,
        immutable,
        detached_eval_type,
        deepcopy,
        frozen_slots,
        None,
    )
}
