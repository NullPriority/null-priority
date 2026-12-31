//! Encode supported Python wire values without a separate validation traversal.

#![allow(unsafe_code)] // Audited Phase 5.1 FFI boundary inside np-python; keep np-rules-native safe.
use _np_rules_native::canonical_wire::write_string;
use pyo3::types::{PyBool, PyBytes, PyDict, PyFloat, PyInt, PyList, PyString, PyTuple, PyType};
use pyo3::{intern, prelude::*};
use std::cell::RefCell;
use std::fmt::Write;
use std::rc::Rc;

const MAX_DEPTH: usize = 96;
const STACK_DICT_ENTRIES: usize = 16;

struct ColumnHeaderCache {
    raw: Vec<String>,
    formatted: Rc<Vec<String>>,
}

thread_local! {
    static COLUMN_HEADER_CACHE: RefCell<ColumnHeaderCache> = RefCell::new(ColumnHeaderCache {
        raw: Vec::new(),
        formatted: Rc::new(Vec::new()),
    });
}

#[inline]
unsafe fn py_str_utf8<'a>(obj: *mut pyo3::ffi::PyObject) -> Option<&'a str> {
    unsafe {
        if pyo3::ffi::Py_TYPE(obj) != &raw mut pyo3::ffi::PyUnicode_Type {
            return None;
        }
        let mut size: pyo3::ffi::Py_ssize_t = 0;
        let ptr = pyo3::ffi::PyUnicode_AsUTF8AndSize(obj, &mut size);
        if ptr.is_null() || size < 0 {
            return None;
        }
        let bytes = std::slice::from_raw_parts(ptr.cast::<u8>(), size as usize);
        std::str::from_utf8(bytes).ok()
    }
}

#[inline]
fn collect_sorted_dict_ptrs<'py>(
    dict: &Bound<'py, PyDict>,
    check_ascii: bool,
) -> Option<Vec<(&'py str, *mut pyo3::ffi::PyObject)>> {
    let mut rows = Vec::with_capacity(dict.len());
    let mut pos: pyo3::ffi::Py_ssize_t = 0;
    let mut key: *mut pyo3::ffi::PyObject = std::ptr::null_mut();
    let mut value: *mut pyo3::ffi::PyObject = std::ptr::null_mut();
    while unsafe { pyo3::ffi::PyDict_Next(dict.as_ptr(), &mut pos, &mut key, &mut value) } != 0 {
        let text = unsafe { py_str_utf8(key) }?;
        if check_ascii && (!text.is_ascii() || text.as_bytes().contains(&0x7f)) {
            return None;
        }
        rows.push((text, value));
    }
    rows.sort_unstable_by(|left, right| left.0.cmp(right.0));
    Some(rows)
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum WireMode {
    AsciiInventory,
    Ordinary,
    RecordOrder,
    CompiledActivation,
    ActivationCatalog,
    CharacteristicCopy,
    Frozen(usize),
}

impl WireMode {
    fn supports_python_fallback(self) -> bool {
        matches!(self, Self::ActivationCatalog | Self::CharacteristicCopy)
    }
}

struct Writer {
    output: String,
    ancestors: [usize; MAX_DEPTH],
    sealed_dict: Option<usize>,
    sealed_list: Option<usize>,
    mode: WireMode,
    needs_python_encoding: bool,
}

impl Writer {
    fn ordinary() -> Self {
        Self {
            output: String::new(),
            ancestors: [0; MAX_DEPTH],
            sealed_dict: None,
            sealed_list: None,
            mode: WireMode::Ordinary,
            needs_python_encoding: false,
        }
    }

    fn append(&mut self, value: &Bound<'_, PyAny>, depth: usize, limit: usize) -> Option<()> {
        if value.is_none() {
            self.output.push_str("null");
            return Some(());
        }
        if let Ok(flag) = value.cast_exact::<PyBool>() {
            self.output
                .push_str(if flag.is_true() { "true" } else { "false" });
            return Some(());
        }
        if let Ok(text) = value.cast_exact::<PyString>() {
            let text = self.utf8(&text)?;
            write_string(&mut self.output, text);
            return Some(());
        }
        if let Ok(number) = value.cast_exact::<PyInt>() {
            return match number.extract::<i64>() {
                Ok(integer) => write!(&mut self.output, "{integer}").ok(),
                Err(_) => self.use_python_encoding(),
            };
        }
        if let Ok(number) = value.cast_exact::<PyFloat>() {
            let raw = number.value();
            if self.mode == WireMode::CompiledActivation && !raw.is_finite() {
                return None;
            }
            if raw.is_finite() {
                self.output.push_str(number.repr().ok()?.to_str().ok()?);
            } else {
                self.output.push_str(if raw.is_nan() {
                    "NaN"
                } else if raw.is_sign_negative() {
                    "-Infinity"
                } else {
                    "Infinity"
                });
            }
            return Some(());
        }
        let address = value.as_ptr() as usize;
        if depth == limit || self.ancestors[..depth].contains(&address) {
            return None;
        }
        self.ancestors[depth] = address;
        if let WireMode::Frozen(kind) = self.mode {
            if value.get_type().as_ptr() as usize == kind {
                let lookup = value.getattr(intern!(value.py(), "_lookup")).ok()?;
                return self.object(lookup.cast_exact::<PyDict>().ok()?, depth, limit);
            }
            let tuple = value.cast_exact::<PyTuple>().ok()?;
            return self.array(tuple.iter(), depth, limit);
        }
        if value.is_exact_instance_of::<PyDict>()
            || self
                .sealed_dict
                .is_some_and(|kind| value.get_type().as_ptr() as usize == kind)
        {
            self.object(value.cast::<PyDict>().ok()?, depth, limit)?;
        } else if value.is_exact_instance_of::<PyList>()
            || self
                .sealed_list
                .is_some_and(|kind| value.get_type().as_ptr() as usize == kind)
        {
            let list = value.cast::<PyList>().ok()?;
            self.array(list.iter(), depth, limit)?;
        } else if let Ok(tuple) = value.cast_exact::<PyTuple>() {
            if !matches!(
                self.mode,
                WireMode::Ordinary | WireMode::AsciiInventory | WireMode::RecordOrder
            ) {
                return None;
            }
            self.array(tuple.iter(), depth, limit)?;
        } else {
            return None;
        }
        Some(())
    }

    fn collect_dict_pairs<'py>(
        dict: &Bound<'py, PyDict>,
    ) -> Option<Vec<(Bound<'py, PyString>, Bound<'py, PyAny>)>> {
        let mut pairs = Vec::with_capacity(dict.len());
        for (key, value) in dict.iter() {
            pairs.push((key.cast_into_exact::<PyString>().ok()?, value));
        }
        Some(pairs)
    }

    fn sorted_dict_refs<'a, 'py>(
        &mut self,
        pairs: &'a [(Bound<'py, PyString>, Bound<'py, PyAny>)],
    ) -> Option<Vec<(&'a str, &'a Bound<'py, PyAny>)>> {
        let mut rows = Vec::with_capacity(pairs.len());
        for (key, value) in pairs {
            let text = match key.to_str() {
                Ok(value)
                    if self.mode == WireMode::AsciiInventory
                        && (!value.is_ascii() || value.as_bytes().contains(&0x7f)) =>
                {
                    return None;
                }
                Ok(value) => value,
                Err(_) => {
                    self.use_python_encoding()?;
                    ""
                }
            };
            rows.push((text, value));
        }
        rows.sort_unstable_by(|left, right| left.0.cmp(right.0));
        Some(rows)
    }

    fn object(&mut self, dict: &Bound<'_, PyDict>, depth: usize, limit: usize) -> Option<()> {
        if self.mode == WireMode::CharacteristicCopy && depth == 1 {
            return None;
        }
        if depth == 0 && !dict.is_empty() && self.output.is_empty() {
            self.output.reserve(dict.len().saturating_mul(32).min(4096));
        }
        self.output.push('{');
        if matches!(
            self.mode,
            WireMode::CompiledActivation | WireMode::RecordOrder
        ) {
            for (index, (key, item)) in dict.iter().enumerate() {
                if index != 0 {
                    self.output.push(',');
                }
                write_string(
                    &mut self.output,
                    key.cast_exact::<PyString>().ok()?.to_str().ok()?,
                );
                self.output.push(':');
                self.append(&item, depth + 1, limit)?;
            }
        } else if dict.is_empty() {
            self.output.push('}');
            return Some(());
        } else if dict.len() == 1 {
            let (key, item) = dict.iter().next()?;
            let key = key.cast_into_exact::<PyString>().ok()?;
            let key = self.utf8(&key)?;
            write_string(&mut self.output, key);
            self.output.push(':');
            let child_limit = if depth == 0
                && self.mode == WireMode::CharacteristicCopy
                && !matches!(key, "ability_fragments" | "activated_abilities")
            {
                2
            } else {
                limit
            };
            self.append(&item, depth + 1, child_limit)?;
        } else if self.mode == WireMode::Ordinary && dict.len() <= STACK_DICT_ENTRIES {
            let mut entries =
                [("", std::ptr::null_mut::<pyo3::ffi::PyObject>()); STACK_DICT_ENTRIES];
            let mut count = 0usize;
            let mut pos: pyo3::ffi::Py_ssize_t = 0;
            let mut key: *mut pyo3::ffi::PyObject = std::ptr::null_mut();
            let mut value: *mut pyo3::ffi::PyObject = std::ptr::null_mut();
            while unsafe { pyo3::ffi::PyDict_Next(dict.as_ptr(), &mut pos, &mut key, &mut value) }
                != 0
            {
                let text = unsafe { py_str_utf8(key) }?;
                entries[count] = (text, value);
                count += 1;
            }
            let slice = &mut entries[..count];
            slice.sort_unstable_by(|left, right| left.0.cmp(right.0));
            let py = dict.py();
            for (index, (key, item_ptr)) in slice.iter().enumerate() {
                if index != 0 {
                    self.output.push(',');
                }
                write_string(&mut self.output, key);
                self.output.push(':');
                let item = unsafe { Borrowed::from_ptr(py, *item_ptr) };
                self.append(&item, depth + 1, limit)?;
            }
        } else if self.mode == WireMode::Ordinary {
            let rows = collect_sorted_dict_ptrs(dict, false)?;
            let py = dict.py();
            for (index, (key, item_ptr)) in rows.into_iter().enumerate() {
                if index != 0 {
                    self.output.push(',');
                }
                write_string(&mut self.output, key);
                self.output.push(':');
                let item = unsafe { Borrowed::from_ptr(py, item_ptr) };
                self.append(&item, depth + 1, limit)?;
            }
        } else {
            let pairs = Self::collect_dict_pairs(dict)?;
            let rows = self.sorted_dict_refs(&pairs)?;
            for (index, (key, item)) in rows.into_iter().enumerate() {
                if index != 0 {
                    self.output.push(',');
                }
                write_string(&mut self.output, key);
                self.output.push(':');
                let child_limit = if depth == 0
                    && self.mode == WireMode::CharacteristicCopy
                    && !matches!(key, "ability_fragments" | "activated_abilities")
                {
                    2
                } else {
                    limit
                };
                self.append(item, depth + 1, child_limit)?;
            }
        }
        self.output.push('}');
        Some(())
    }

    fn use_python_encoding(&mut self) -> Option<()> {
        if !self.mode.supports_python_fallback() {
            return None;
        }
        // The shape is admissible even when Rust cannot represent its Unicode
        // or integer. Finish checking it before using the standard encoder.
        self.needs_python_encoding = true;
        Some(())
    }

    fn utf8<'a>(&mut self, text: &'a Bound<'_, PyString>) -> Option<&'a str> {
        match text.to_str() {
            Ok(value)
                if self.mode == WireMode::AsciiInventory
                    && (!value.is_ascii() || value.as_bytes().contains(&0x7f)) =>
            {
                None
            }
            Ok(value) => Some(value),
            Err(_) => self.use_python_encoding().map(|()| ""),
        }
    }

    fn array<'py>(
        &mut self,
        values: impl IntoIterator<Item = Bound<'py, PyAny>>,
        depth: usize,
        limit: usize,
    ) -> Option<()> {
        self.output.push('[');
        for (index, item) in values.into_iter().enumerate() {
            if index != 0 {
                self.output.push(',');
            }
            self.append(&item, depth + 1, limit)?;
        }
        self.output.push(']');
        Some(())
    }
}

#[pyfunction]
pub fn canonical_json(value: &Bound<'_, PyAny>) -> Option<String> {
    let mut writer = Writer::ordinary();
    writer.append(value, 0, MAX_DEPTH)?;
    Some(writer.output)
}

pub(crate) fn canonical_ability_fragment_key(
    kind: &Bound<'_, PyAny>,
    value: &Bound<'_, PyAny>,
) -> Option<String> {
    // The envelope owns these two keys. Use the same writer and nesting
    // limit as the ordinary dictionary encoder for the two values.
    let mut writer = Writer::ordinary();
    writer.output.push_str("{\"kind\":");
    writer.append(kind, 1, MAX_DEPTH)?;
    writer.output.push_str(",\"value\":");
    writer.append(value, 1, MAX_DEPTH)?;
    writer.output.push('}');
    Some(writer.output)
}

#[pyfunction]
pub fn canonical_json_bytes<'py>(value: &Bound<'py, PyAny>) -> Option<Bound<'py, PyBytes>> {
    let mut writer = Writer::ordinary();
    writer.append(value, 0, MAX_DEPTH)?;
    Some(PyBytes::new(value.py(), writer.output.as_bytes()))
}

#[pyfunction]
pub fn ordered_record_json_bytes<'py>(value: &Bound<'py, PyAny>) -> Option<Bound<'py, PyBytes>> {
    let mut writer = Writer::ordinary();
    writer.mode = WireMode::RecordOrder;
    writer.append(value, 0, MAX_DEPTH)?;
    Some(PyBytes::new(value.py(), writer.output.as_bytes()))
}

/// Encode a bounded batch of stock journal mappings with the canonical writer.
#[pyfunction]
pub fn pack_plain_journal_rows<'py>(
    rows: &Bound<'py, PyAny>,
    newline: &Bound<'py, PyBytes>,
) -> Option<Bound<'py, PyBytes>> {
    let py = rows.py();
    let mut writer = Writer::ordinary();
    let mut append = |row: Bound<'py, PyAny>| {
        row.cast_exact::<PyDict>().ok()?;
        writer.append(&row, 0, MAX_DEPTH)?;
        writer
            .output
            .push_str(std::str::from_utf8(newline.as_bytes()).ok()?);
        Some(())
    };
    if let Ok(rows) = rows.cast_exact::<PyList>() {
        if rows.len() > 128 {
            return None;
        }
        for row in rows.iter() {
            append(row)?;
        }
    } else {
        let rows = rows.cast_exact::<PyTuple>().ok()?;
        if rows.len() > 128 {
            return None;
        }
        for row in rows.iter() {
            append(row)?;
        }
    }
    Some(PyBytes::new(py, writer.output.as_bytes()))
}

#[pyfunction]
pub fn canonical_frozen_bytes<'py>(
    value: &Bound<'py, PyAny>,
    frozen_map: &Bound<'py, PyType>,
) -> Option<Bound<'py, PyBytes>> {
    let mut writer = Writer::ordinary();
    writer.mode = WireMode::Frozen(frozen_map.as_ptr() as usize);
    writer.append(value, 0, MAX_DEPTH)?;
    Some(PyBytes::new(value.py(), writer.output.as_bytes()))
}

#[pyfunction]
pub fn canonical_semantic_handler_rows<'py>(
    rows: &Bound<'py, PyList>,
    columns: &Bound<'py, PyTuple>,
) -> Option<Bound<'py, PyBytes>> {
    let columns: Vec<(Bound<'py, PyString>, usize)> = columns.extract().ok()?;
    let mut writer = Writer::ordinary();
    writer.mode = WireMode::AsciiInventory;
    writer.output.push_str("{\"handlers\":[");
    for (index, row) in rows.iter().enumerate() {
        let row = row.cast_exact::<PyTuple>().ok()?;
        if row.len() != columns.len() {
            return None;
        }
        if index != 0 {
            writer.output.push(',');
        }
        writer.output.push('{');
        for (field, (name, offset)) in columns.iter().enumerate() {
            if field != 0 {
                writer.output.push(',');
            }
            let key = writer.utf8(name)?;
            write_string(&mut writer.output, key);
            writer.output.push(':');
            writer.append(&row.get_item(*offset).ok()?, 3, MAX_DEPTH)?;
        }
        writer.output.push('}');
    }
    writer.output.push_str("],\"schema_version\":1}");
    Some(PyBytes::new(rows.py(), writer.output.as_bytes()))
}

#[pyfunction]
pub fn canonical_semantic_program_map<'py>(
    programs: &Bound<'py, PyAny>,
    program_type: &Bound<'py, PyType>,
    read_fields: &Bound<'py, PyAny>,
    columns: &Bound<'py, PyTuple>,
    optional_positions: (usize, usize, usize),
    schema_version: u32,
) -> Option<Bound<'py, PyBytes>> {
    let programs = programs.cast_exact::<PyDict>().ok()?;
    let (trigger, dependencies, closure) = optional_positions;
    let mut writer = Writer::ordinary();
    let py = programs.py();
    let rows = collect_sorted_dict_ptrs(programs, false)?;
    let fields: Rc<Vec<String>> = COLUMN_HEADER_CACHE.with(|cell| {
        let mut cache = cell.borrow_mut();
        let mut matches = cache.raw.len() == columns.len();
        if matches {
            for (cached, column) in cache.raw.iter().zip(columns.iter()) {
                let name = column.cast_exact::<PyString>().ok()?;
                let text = writer.utf8(name)?;
                if cached != text {
                    matches = false;
                    break;
                }
            }
        }
        if !matches {
            cache.raw.clear();
            let mut formatted = Vec::with_capacity(columns.len());
            cache.raw.reserve(columns.len());
            for column in columns.iter() {
                let name = column.cast_exact::<PyString>().ok()?;
                let text = writer.utf8(name)?;
                let mut field = String::new();
                write_string(&mut field, text);
                field.push(':');
                cache.raw.push(text.to_owned());
                formatted.push(field);
            }
            cache.formatted = Rc::new(formatted);
        }
        Some(Rc::clone(&cache.formatted))
    })?;
    writer.output.reserve(programs.len().saturating_mul(3200));
    writer.output.push_str("{\"programs\":{");
    let mut separator = "";
    for (key, program_ptr) in rows {
        let program = unsafe { Borrowed::from_ptr(py, program_ptr) };
        // The stock registry returns no declaration for a falsey key.
        if key.is_empty() || program.is_none() {
            continue;
        }
        if !program.get_type().is(program_type) {
            return None;
        }
        let values = read_fields
            .call1((&*program,))
            .ok()?
            .cast_into_exact::<PyTuple>()
            .ok()?;
        if values.len() != fields.len() {
            return None;
        }
        let limit = values.get_item(trigger).ok()?;
        let has_trigger_limit = !limit.is_none();
        if has_trigger_limit {
            limit.cast_exact::<PyDict>().ok()?;
        }
        let dependencies_value = values.get_item(dependencies).ok()?;
        let has_dependencies = !dependencies_value.cast_exact::<PyList>().ok()?.is_empty();
        writer.output.push_str(separator);
        separator = ",";
        write_string(&mut writer.output, key);
        writer.output.push_str(":{");
        let mut field_separator = "";
        for (index, (field, value)) in fields.iter().zip(values.iter()).enumerate() {
            if (index == trigger && !has_trigger_limit)
                || ((index == dependencies || index == closure) && !has_dependencies)
            {
                continue;
            }
            writer.output.push_str(field_separator);
            field_separator = ",";
            writer.output.push_str(field);
            writer.append(&value, 3, MAX_DEPTH)?;
        }
        writer.output.push('}');
    }
    write!(writer.output, "}},\"schema_version\":{schema_version}}}").ok()?;
    Some(PyBytes::new(py, writer.output.as_bytes()))
}

#[pyfunction]
pub fn canonical_sealed_bytes<'py>(
    value: &Bound<'py, PyAny>,
    dictionary: &Bound<'py, PyType>,
    array: &Bound<'py, PyType>,
) -> Option<Bound<'py, PyBytes>> {
    let mut writer = Writer {
        output: String::new(),
        ancestors: [0; MAX_DEPTH],
        sealed_dict: Some(dictionary.as_ptr() as usize),
        sealed_list: Some(array.as_ptr() as usize),
        mode: WireMode::Ordinary,
        needs_python_encoding: false,
    };
    writer.append(value, 0, MAX_DEPTH)?;
    Some(PyBytes::new(value.py(), writer.output.as_bytes()))
}

#[pyfunction]
pub fn pack_cached_sealed_journal_prefix<'py>(
    rows: &Bound<'py, PyAny>,
    newline: &Bound<'py, PyBytes>,
    sequence_layouts: &Bound<'py, PyTuple>,
    row_layout: &Bound<'py, PyTuple>,
) -> PyResult<Option<(Bound<'py, PyBytes>, usize, bool)>> {
    const MAX_PREFIX_BYTES: usize = 256 * 1024;
    const MAX_PREFIX_ROWS: usize = 256;
    let Some((rows, row_type)) = stock_cached_journal(rows, sequence_layouts, row_layout) else {
        return Ok(None);
    };
    let py = rows.py();
    let newline = newline.as_bytes();
    let mut size = 0;
    let mut packets = Vec::new();
    for row in rows.iter().take(MAX_PREFIX_ROWS) {
        if !row.get_type().is(&row_type) {
            break;
        }
        let packet = match row.getattr(intern!(py, "_encoded")) {
            Ok(packet) => packet,
            Err(error) if error.is_instance_of::<pyo3::exceptions::PyAttributeError>(py) => break,
            Err(error) => return Err(error),
        };
        let Ok(packet) = packet.cast_into_exact::<PyBytes>() else {
            break;
        };
        let length = packet.as_bytes().len();
        let remaining = MAX_PREFIX_BYTES - size;
        if length > remaining || newline.len() > remaining - length {
            break;
        }
        size += length + newline.len();
        packets.push(packet);
    }
    if packets.is_empty() {
        return Ok(None);
    }
    let count = packets.len();
    let bytes = PyBytes::new_with(py, size, |output| {
        let mut offset = 0;
        for packet in packets {
            let packet = packet.as_bytes();
            let end = offset + packet.len();
            output[offset..end].copy_from_slice(packet);
            offset = end + newline.len();
            output[end..offset].copy_from_slice(newline);
        }
        Ok(())
    })?;
    Ok(Some((bytes, count, count == rows.len())))
}

fn stock_cached_journal<'py>(
    rows: &Bound<'py, PyAny>,
    sequence_layouts: &Bound<'py, PyTuple>,
    row_layout: &Bound<'py, PyTuple>,
) -> Option<(Bound<'py, PyList>, Bound<'py, PyType>)> {
    let py = rows.py();
    let kind = rows.get_type();
    let list_type = py.get_type::<PyList>();
    let mut stock_sequence = false;
    for layout in sequence_layouts.iter() {
        let layout = layout.cast_into_exact::<PyTuple>().ok()?;
        if !kind.is(&layout.get_item(0).ok()?) {
            continue;
        }
        let mro = kind.mro();
        if !mro.is(&layout.get_item(1).ok()?) {
            return None;
        }
        for class in mro.iter().take_while(|class| !class.is(&list_type)) {
            let namespace = class.getattr(intern!(py, "__dict__")).ok()?;
            if namespace.contains(intern!(py, "__iter__")).ok()? {
                return None;
            }
        }
        stock_sequence = true;
        break;
    }
    if !stock_sequence {
        return None;
    }
    let row_type = row_layout
        .get_item(0)
        .ok()?
        .cast_into_exact::<PyType>()
        .ok()?;
    if !row_type.mro().is(&row_layout.get_item(1).ok()?) {
        return None;
    }
    let namespace = row_type.getattr(intern!(py, "__dict__")).ok()?;
    if namespace.contains(intern!(py, "__getattribute__")).ok()?
        || namespace.contains(intern!(py, "__getattr__")).ok()?
        || !namespace
            .get_item(intern!(py, "_encoded"))
            .ok()?
            .is(&row_layout.get_item(2).ok()?)
    {
        return None;
    }
    let encoder = namespace.get_item(intern!(py, "canonical_bytes")).ok()?;
    if !encoder.is(&row_layout.get_item(3).ok()?)
        || !encoder
            .getattr(intern!(py, "__code__"))
            .ok()?
            .is(&row_layout.get_item(4).ok()?)
    {
        return None;
    }
    let globals = encoder
        .getattr(intern!(py, "__globals__"))
        .ok()?
        .cast_into_exact::<PyDict>()
        .ok()?;
    let builtins = encoder
        .getattr(intern!(py, "__builtins__"))
        .ok()?
        .cast_into_exact::<PyDict>()
        .ok()?;
    let getter = intern!(py, "getattr");
    let getter = globals
        .get_item(getter)
        .ok()?
        .or_else(|| builtins.get_item(getter).ok().flatten())?;
    if !getter.is(&row_layout.get_item(5).ok()?) {
        return None;
    }
    Some((rows.cast::<PyList>().ok()?.clone(), row_type))
}

#[pyfunction]
pub fn activation_descriptor_key(value: &Bound<'_, PyAny>) -> Option<String> {
    value.cast_exact::<PyDict>().ok()?;
    let mut writer = Writer {
        output: String::with_capacity(512),
        ancestors: [0; MAX_DEPTH],
        sealed_dict: None,
        sealed_list: None,
        mode: WireMode::CompiledActivation,
        needs_python_encoding: false,
    };
    writer.append(value, 0, MAX_DEPTH)?;
    (writer.output.len() <= 16_384).then_some(writer.output)
}

#[pyfunction]
pub fn read_compiled_descriptor<'py>(
    value: &Bound<'py, PyAny>,
    decode: &Bound<'py, PyAny>,
    cache: &Bound<'py, PyDict>,
) -> PyResult<Bound<'py, PyAny>> {
    let Some(key) = activation_descriptor_key(value) else {
        return decode.call1((value,));
    };
    let decoded = if let Some(decoded) = cache.get_item(decode)? {
        decoded.cast_into_exact::<PyDict>()?
    } else {
        let decoded = PyDict::new(value.py());
        cache.set_item(decode, &decoded)?;
        decoded
    };
    if let Some(model) = decoded.get_item(&key)? {
        return Ok(model);
    }
    let model = decode.call1((value,))?;
    if decoded.len() < 256 {
        decoded.set_item(key, &model)?;
    }
    Ok(model)
}

#[pyfunction]
#[pyo3(signature = (value, python_encoder, *, characteristic_copy=false))]
pub fn rules_descriptor_cache_key<'py>(
    value: &Bound<'py, PyAny>,
    python_encoder: &Bound<'py, PyAny>,
    characteristic_copy: bool,
) -> PyResult<Option<Bound<'py, PyString>>> {
    if !value.is_exact_instance_of::<PyDict>() {
        return Ok(None);
    }
    let mut writer = Writer::ordinary();
    writer.output.reserve(256);
    let limit = if characteristic_copy {
        writer.mode = WireMode::CharacteristicCopy;
        // A nested ability value starts its depth budget after the outer copy map.
        13
    } else {
        writer.mode = WireMode::ActivationCatalog;
        12
    };
    if writer.append(value, 0, limit).is_none() {
        return Ok(None);
    }
    if writer.needs_python_encoding {
        return Ok(Some(
            python_encoder.call1((value,))?.cast_into::<PyString>()?,
        ));
    }
    Ok(Some(PyString::new(value.py(), &writer.output)))
}

/// Detached copy of exact JSON values, preserving insertion order. A tuple,
/// foreign key or scalar with special encoder semantics uses the caller's codec.
#[pyfunction]
pub fn clone_plain_json<'py>(value: &Bound<'py, PyAny>) -> Option<Bound<'py, PyAny>> {
    copy_json(value, 0)
}

fn copy_json<'py>(value: &Bound<'py, PyAny>, depth: usize) -> Option<Bound<'py, PyAny>> {
    if depth == MAX_DEPTH {
        // Also bounds cyclic inputs before the stock encoder reports them.
        return None;
    }
    if value.is_none() || value.is_exact_instance_of::<PyBool>() {
        return Some(value.clone());
    }
    if let Ok(text) = value.cast_exact::<PyString>() {
        text.to_str().ok()?;
        return Some(value.clone());
    }
    if let Ok(integer) = value.cast_exact::<PyInt>() {
        integer.extract::<i64>().ok()?;
        return Some(value.clone());
    }
    if let Ok(number) = value.cast_exact::<PyFloat>() {
        return number.value().is_finite().then(|| value.clone());
    }
    if let Ok(list) = value.cast_exact::<PyList>() {
        let items = list
            .iter()
            .map(|v| copy_json(&v, depth + 1))
            .collect::<Option<Vec<_>>>()?;
        return PyList::new(value.py(), items).ok().map(Bound::into_any);
    }
    let source = value.cast_exact::<PyDict>().ok()?;
    let result = PyDict::new(value.py());
    for (key, value) in source.iter() {
        key.cast_exact::<PyString>().ok()?.to_str().ok()?;
        result.set_item(key, copy_json(&value, depth + 1)?).ok()?;
    }
    Some(result.into_any())
}
