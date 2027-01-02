use np_python_bridge::python_recursion::RecursiveCall;
use pyo3::exceptions::PyValueError;
use pyo3::types::iter::{BoundDictIterator, BoundTupleIterator};
use pyo3::types::{PyBool, PyDict, PyFloat, PyInt, PyIterator, PyList, PyString, PyTuple, PyType};
use pyo3::{intern, prelude::*};

#[pyfunction]
pub fn thaw_frozen_value<'py>(
    value: &Bound<'py, PyAny>,
    frozen_map: &Bound<'py, PyType>,
) -> PyResult<Bound<'py, PyAny>> {
    let mut parents = Vec::new();
    let result = thaw_with_parents(value, frozen_map, &mut parents);
    // Release logical recursion guards in child-first order on errors.
    while parents.pop().is_some() {}
    result
}

type ThawChild<'py> = (Option<Bound<'py, PyAny>>, Bound<'py, PyAny>);

enum ThawCursor<'py> {
    Dict(BoundDictIterator<'py>),
    Tuple(BoundTupleIterator<'py>),
    Items(Bound<'py, PyIterator>),
    Sequence(Bound<'py, PyIterator>),
}

struct ThawFrame<'py> {
    cursor: ThawCursor<'py>,
    output: Bound<'py, PyAny>,
    _depth: RecursiveCall<'py>,
}

impl<'py> ThawFrame<'py> {
    fn next(&mut self) -> PyResult<Option<ThawChild<'py>>> {
        match &mut self.cursor {
            ThawCursor::Dict(entries) => Ok(entries.next().map(|(key, item)| (Some(key), item))),
            ThawCursor::Tuple(items) => Ok(items.next().map(|item| (None, item))),
            ThawCursor::Sequence(items) => Ok(items.next().transpose()?.map(|item| (None, item))),
            ThawCursor::Items(items) => {
                let Some(pair) = items.next().transpose()? else {
                    return Ok(None);
                };
                let mut pair = pair.try_iter()?;
                let key = pair.next().transpose()?.ok_or_else(|| too_short(0))?;
                let value = pair.next().transpose()?.ok_or_else(|| too_short(1))?;
                if pair.next().transpose()?.is_some() {
                    return Err(PyValueError::new_err(
                        "too many values to unpack (expected 2)",
                    ));
                }
                Ok(Some((Some(key), value)))
            }
        }
    }

    fn append(&self, key: Option<Bound<'py, PyAny>>, value: Bound<'py, PyAny>) -> PyResult<()> {
        match key {
            Some(key) => self.output.cast_exact::<PyDict>()?.set_item(key, value),
            None => self.output.cast_exact::<PyList>()?.append(value),
        }
    }
}

enum ThawNode<'py> {
    Ready(Bound<'py, PyAny>),
    Open(ThawFrame<'py>),
}

fn thaw_with_parents<'py>(
    root: &Bound<'py, PyAny>,
    frozen_map: &Bound<'py, PyType>,
    parents: &mut Vec<(ThawFrame<'py>, Option<Bound<'py, PyAny>>)>,
) -> PyResult<Bound<'py, PyAny>> {
    let mut value = root.clone();
    'thaw: loop {
        let mut ready = match open_thaw_node(&value, frozen_map)? {
            ThawNode::Ready(ready) => ready,
            ThawNode::Open(mut frame) => {
                if let Some((key, child)) = frame.next()? {
                    parents.push((frame, key));
                    value = child;
                    continue;
                }
                frame.output
            }
        };
        while let Some((parent, key)) = parents.last_mut() {
            parent.append(key.take(), ready)?;
            if let Some((next_key, child)) = parent.next()? {
                *key = next_key;
                value = child;
                continue 'thaw;
            }
            ready = parents
                .pop()
                .expect("the completed thaw frame is on the stack")
                .0
                .output;
        }
        return Ok(ready);
    }
}

fn open_thaw_node<'py>(
    value: &Bound<'py, PyAny>,
    frozen_map: &Bound<'py, PyType>,
) -> PyResult<ThawNode<'py>> {
    let py = value.py();
    if exact_json_atom(value) {
        return Ok(ThawNode::Ready(value.clone()));
    }
    if value.get_type().is(frozen_map) {
        let depth = RecursiveCall::enter(py, c" while thawing an immutable value")?;
        let lookup = value
            .getattr(intern!(py, "_lookup"))?
            .cast_into::<PyDict>()?;
        if lookup.is_exact_instance_of::<PyDict>()
            && lookup.iter().all(|(key, value)| {
                key.is_exact_instance_of::<PyString>() && exact_json_atom(&value)
            })
        {
            return Ok(ThawNode::Ready(lookup.copy()?.into_any()));
        }
        return Ok(ThawNode::Open(ThawFrame {
            cursor: ThawCursor::Dict(lookup.iter()),
            output: PyDict::new(py).into_any(),
            _depth: depth,
        }));
    }
    if value.is_instance_of::<PyTuple>() {
        let depth = RecursiveCall::enter(py, c" while thawing an immutable value")?;
        let cursor = if let Ok(tuple) = value.cast_exact::<PyTuple>() {
            if tuple.iter_borrowed().all(|item| exact_json_atom(&item)) {
                return Ok(ThawNode::Ready(PyList::new(py, tuple.iter())?.into_any()));
            }
            ThawCursor::Tuple(tuple.iter())
        } else {
            ThawCursor::Sequence(value.try_iter()?)
        };
        return Ok(ThawNode::Open(ThawFrame {
            cursor,
            output: PyList::empty(py).into_any(),
            _depth: depth,
        }));
    }
    if value.is_instance(frozen_map)? {
        let depth = RecursiveCall::enter(py, c" while thawing an immutable value")?;
        return Ok(ThawNode::Open(ThawFrame {
            cursor: ThawCursor::Items(value.call_method0(intern!(py, "items"))?.try_iter()?),
            output: PyDict::new(py).into_any(),
            _depth: depth,
        }));
    }
    Ok(ThawNode::Ready(value.clone()))
}

fn too_short(count: u8) -> PyErr {
    PyValueError::new_err(format!(
        "not enough values to unpack (expected 2, got {count})"
    ))
}

#[pyfunction]
#[pyo3(signature = (value, layout, *, mode="freeze"))]
pub fn convert_builtin_action_json<'py>(
    value: &Bound<'py, PyAny>,
    layout: &Bound<'py, PyTuple>,
    mode: &str,
) -> Option<Bound<'py, PyAny>> {
    let codec = ActionJson {
        object_type: layout.get_item(0).ok()?.cast_into::<PyType>().ok()?,
        array_type: layout.get_item(1).ok()?.cast_into::<PyType>().ok()?,
        allocate: layout.get_item(2).ok()?,
        set_attribute: layout.get_item(3).ok()?,
    };
    match mode {
        "freeze" => codec.convert_plain(value, 0, false),
        "materialize" => codec.convert_plain(value, 0, true),
        "thaw" => codec.thaw(value, 0),
        _ => None,
    }
}

struct ActionJson<'py> {
    object_type: Bound<'py, PyType>,
    array_type: Bound<'py, PyType>,
    allocate: Bound<'py, PyAny>,
    set_attribute: Bound<'py, PyAny>,
}

const ACTION_JSON_DEPTH: usize = 96;

impl<'py> ActionJson<'py> {
    fn convert_plain(
        &self,
        value: &Bound<'py, PyAny>,
        depth: usize,
        materialize: bool,
    ) -> Option<Bound<'py, PyAny>> {
        if action_json_atom(value) {
            return Some(value.clone());
        }
        if depth >= ACTION_JSON_DEPTH {
            return None;
        }
        let py = value.py();
        if let Ok(dict) = value.cast_exact::<PyDict>() {
            let keys = sorted_builtin_keys(dict).ok()??;
            let entries = keys.iter().map(|key| {
                let item =
                    self.convert_plain(&dict.get_item(&key).ok()??, depth + 1, materialize)?;
                Some((key, item))
            });
            if materialize {
                let result = PyDict::new(py);
                for entry in entries {
                    let (key, item) = entry?;
                    result.set_item(key, item).ok()?;
                }
                return Some(result.into_any());
            }
            let pairs: Option<Vec<_>> = entries
                .map(|entry| {
                    let (key, item) = entry?;
                    Some(PyTuple::new(py, [key, item]).ok()?.into_any())
                })
                .collect();
            return self.make(&self.object_type, intern!(py, "entries"), pairs?);
        }
        if let Ok(list) = value.cast_exact::<PyList>() {
            return self.convert_array(list.iter(), depth, materialize);
        }
        self.convert_array(
            value.cast_exact::<PyTuple>().ok()?.iter(),
            depth,
            materialize,
        )
    }

    fn convert_array(
        &self,
        items: impl ExactSizeIterator<Item = Bound<'py, PyAny>>,
        depth: usize,
        materialize: bool,
    ) -> Option<Bound<'py, PyAny>> {
        let array: Option<Vec<_>> = items
            .map(|item| self.convert_plain(&item, depth + 1, materialize))
            .collect();
        let py = self.array_type.py();
        if materialize {
            return Some(PyList::new(py, array?).ok()?.into_any());
        }
        self.make(&self.array_type, intern!(py, "items"), array?)
    }

    fn make(
        &self,
        kind: &Bound<'py, PyType>,
        attr: &Bound<'py, PyString>,
        rows: Vec<Bound<'py, PyAny>>,
    ) -> Option<Bound<'py, PyAny>> {
        let instance = self.allocate.call1((kind,)).ok()?;
        let rows = PyTuple::new(kind.py(), rows).ok()?;
        self.set_attribute.call1((&instance, attr, rows)).ok()?;
        Some(instance)
    }

    fn thaw(&self, value: &Bound<'py, PyAny>, depth: usize) -> Option<Bound<'py, PyAny>> {
        if action_json_atom(value) {
            return Some(value.clone());
        }
        if depth >= ACTION_JSON_DEPTH {
            return None;
        }
        let py = value.py();
        let kind = value.get_type();
        if kind.is(&self.object_type) {
            let entries = value.getattr(intern!(py, "entries")).ok()?;
            let result = PyDict::new(py);
            for entry in entries.cast_exact::<PyTuple>().ok()?.iter() {
                let pair = entry.cast_exact::<PyTuple>().ok()?;
                if pair.len() != 2 {
                    return None;
                }
                let key = pair.get_item(0).ok()?.cast_into_exact::<PyString>().ok()?;
                let item = self.thaw(&pair.get_item(1).ok()?, depth + 1)?;
                result.set_item(key, item).ok()?;
            }
            return Some(result.into_any());
        }
        if kind.is(&self.array_type) {
            let items = value.getattr(intern!(py, "items")).ok()?;
            let items: Option<Vec<_>> = items
                .cast_exact::<PyTuple>()
                .ok()?
                .iter()
                .map(|item| self.thaw(&item, depth + 1))
                .collect();
            return Some(PyList::new(py, items?).ok()?.into_any());
        }
        None
    }
}

fn action_json_atom(value: &Bound<'_, PyAny>) -> bool {
    if let Ok(number) = value.cast_exact::<PyFloat>() {
        number.value().is_finite()
    } else {
        exact_json_atom(value)
    }
}

fn sorted_builtin_keys<'py>(dict: &Bound<'py, PyDict>) -> PyResult<Option<Bound<'py, PyList>>> {
    let keys = dict.keys();
    if !keys
        .iter()
        .all(|key| key.is_exact_instance_of::<PyString>())
    {
        return Ok(None);
    }
    keys.sort()?;
    Ok(Some(keys))
}

#[pyfunction]
pub fn freeze_rules_value<'py>(
    value: &Bound<'py, PyAny>,
    field: &Bound<'py, PyAny>,
    types: &Bound<'py, PyTuple>,
) -> PyResult<Bound<'py, PyAny>> {
    Freezer::from_types(types)?.freeze(value, &FieldPath::Field(field))
}

#[pyfunction]
pub fn initialize_frozen_map<'py>(
    instance: &Bound<'py, PyAny>,
    values: &Bound<'py, PyAny>,
    types: &Bound<'py, PyTuple>,
) -> PyResult<()> {
    Freezer::from_types(types)?.initialize(instance, values)
}

enum FieldPath<'a, 'py> {
    Field(&'a Bound<'py, PyAny>),
    MappingKey(&'a Bound<'py, PyAny>),
    Index(&'a FieldPath<'a, 'py>, usize),
}

impl<'py> FieldPath<'_, 'py> {
    fn format(&self, py: Python<'py>) -> PyResult<Bound<'py, PyAny>> {
        match self {
            Self::Field(field) => format_component(field),
            Self::MappingKey(key) => concatenate(
                PyString::new(py, "mapping.").as_any(),
                &format_component(key)?,
            ),
            Self::Index(parent, index) => concatenate(
                &parent.format(py)?,
                PyString::new(py, &format!("[{index}]")).as_any(),
            ),
        }
    }
}

fn format_component<'py>(value: &Bound<'py, PyAny>) -> PyResult<Bound<'py, PyAny>> {
    if value.is_exact_instance_of::<PyString>() {
        return Ok(value.clone());
    }
    value
        .py()
        .import("builtins")?
        .getattr("format")?
        .call1((value,))
}

fn concatenate<'py>(
    left: &Bound<'py, PyAny>,
    right: &Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyAny>> {
    let py = left.py();
    PyString::new(py, "").call_method1(intern!(py, "join"), ((left, right),))
}

struct Freezer<'py> {
    frozen_map: Bound<'py, PyType>,
    mapping: Bound<'py, PyAny>,
    invalid_value: Bound<'py, PyType>,
}

impl<'py> Freezer<'py> {
    fn from_types(types: &Bound<'py, PyTuple>) -> PyResult<Self> {
        Ok(Self {
            frozen_map: types.get_item(0)?.cast_into::<PyType>()?,
            mapping: types.get_item(1)?,
            invalid_value: types.get_item(2)?.cast_into::<PyType>()?,
        })
    }

    fn freeze(
        &self,
        value: &Bound<'py, PyAny>,
        field: &FieldPath<'_, 'py>,
    ) -> PyResult<Bound<'py, PyAny>> {
        if exact_json_atom(value) {
            if let Ok(number) = value.cast_exact::<PyFloat>() {
                return self.finite_float(value, number, field);
            }
            return Ok(value.clone());
        }
        if value.get_type().is(&self.frozen_map) {
            return Ok(value.clone());
        }
        if value.is_exact_instance_of::<PyDict>() {
            return self.freeze_mapping(value);
        }
        if value.is_exact_instance_of::<PyList>() || value.is_exact_instance_of::<PyTuple>() {
            return self.freeze_sequence(value, field);
        }
        if value.is_instance(&self.frozen_map)? {
            return Ok(value.clone());
        }
        if value.is_instance(&self.mapping)? {
            return self.freeze_mapping(value);
        }
        if value.is_instance_of::<PyList>() || value.is_instance_of::<PyTuple>() {
            return self.freeze_sequence(value, field);
        }
        if value.is_instance_of::<PyString>() || value.is_instance_of::<PyInt>() {
            return Ok(value.clone());
        }
        if let Ok(number) = value.cast::<PyFloat>() {
            return self.finite_float(value, number, field);
        }
        Err(self.invalid(field, value.py())?)
    }

    fn finite_float(
        &self,
        original: &Bound<'py, PyAny>,
        number: &Bound<'py, PyFloat>,
        field: &FieldPath<'_, 'py>,
    ) -> PyResult<Bound<'py, PyAny>> {
        if number.value().is_finite() {
            Ok(original.clone())
        } else {
            Err(self.invalid(field, original.py())?)
        }
    }

    fn freeze_sequence(
        &self,
        value: &Bound<'py, PyAny>,
        field: &FieldPath<'_, 'py>,
    ) -> PyResult<Bound<'py, PyAny>> {
        let py = value.py();
        let _guard = RecursiveCall::enter(py, c" while freezing a rules sequence")?;
        let mut frozen = Vec::new();
        for (index, item) in value.try_iter()?.enumerate() {
            let item = item?;
            let member = FieldPath::Index(field, index);
            if matches!(field, FieldPath::Field(text) if !text.is_exact_instance_of::<PyString>()) {
                frozen.push(self.freeze(&item, &FieldPath::Field(&member.format(py)?))?);
            } else {
                frozen.push(self.freeze(&item, &member)?);
            }
        }
        Ok(PyTuple::new(py, frozen)?.into_any())
    }

    fn freeze_mapping(&self, values: &Bound<'py, PyAny>) -> PyResult<Bound<'py, PyAny>> {
        let py = values.py();
        let instance = self
            .frozen_map
            .getattr(intern!(py, "__new__"))?
            .call1((&self.frozen_map,))?;
        self.initialize(&instance, values)?;
        Ok(instance)
    }

    fn initialize(&self, instance: &Bound<'py, PyAny>, values: &Bound<'py, PyAny>) -> PyResult<()> {
        let py = values.py();
        let _guard = RecursiveCall::enter(py, c" while freezing a rules mapping")?;
        let lookup = PyDict::new(py);
        if values.is_truthy()? {
            for key in self.sorted_keys(values)?.iter() {
                let field = FieldPath::MappingKey(&key);
                let item = values.get_item(&key)?;
                let frozen = if key.is_exact_instance_of::<PyString>() {
                    self.freeze(&item, &field)?
                } else {
                    self.freeze(&item, &FieldPath::Field(&field.format(py)?))?
                };
                lookup.set_item(key, frozen)?;
            }
        }
        instance.setattr(intern!(py, "_lookup"), &lookup)?;
        let hash = if instance.get_type().is(&self.frozen_map) {
            lookup.items().to_tuple().hash()?
        } else {
            let items = instance
                .getattr(intern!(py, "_lookup"))?
                .call_method0(intern!(py, "items"))?;
            py.get_type::<PyTuple>().call1((items,))?.hash()?
        };
        instance.setattr(intern!(py, "_hash"), hash)
    }

    fn sorted_keys(&self, values: &Bound<'py, PyAny>) -> PyResult<Bound<'py, PyList>> {
        if let Ok(dict) = values.cast_exact::<PyDict>() {
            if let Some(keys) = sorted_builtin_keys(dict)? {
                return Ok(keys);
            }
        }
        let py = values.py();
        let string = py.get_type::<PyString>();
        for key in values.try_iter()? {
            if !key?.is_instance(string.as_any())? {
                return Err(PyErr::from_type(
                    self.invalid_value.clone(),
                    ("Immutable mappings require string keys",),
                ));
            }
        }
        let keys = py
            .get_type::<PyList>()
            .call1((values,))?
            .cast_into::<PyList>()?;
        keys.sort()?;
        Ok(keys)
    }

    fn invalid(&self, field: &FieldPath<'_, 'py>, py: Python<'py>) -> PyResult<PyErr> {
        let text = concatenate(
            &field.format(py)?,
            PyString::new(py, " must contain only canonical JSON values").as_any(),
        )?;
        Ok(PyErr::from_type(
            self.invalid_value.clone(),
            (text.unbind(),),
        ))
    }
}

fn exact_json_atom(value: &Bound<'_, PyAny>) -> bool {
    value.is_none()
        || value.is_exact_instance_of::<PyString>()
        || value.is_exact_instance_of::<PyInt>()
        || value.is_exact_instance_of::<PyBool>()
        || value.is_exact_instance_of::<PyFloat>()
}

enum JsonDepth<'py> {
    Integer(i64),
    Python(Bound<'py, PyAny>),
}

impl<'py> JsonDepth<'py> {
    fn from_python(depth: &Bound<'py, PyAny>) -> PyResult<Self> {
        if !depth.is_exact_instance_of::<PyInt>() {
            return Ok(Self::Python(depth.clone()));
        }
        // A Python integer outside this range exceeds the supported graph depth.
        let limit = match depth.extract::<i64>() {
            Ok(limit) => limit,
            Err(_) if depth.lt(0)? => i64::MIN,
            Err(_) => i64::MAX,
        };
        Ok(Self::Integer(limit))
    }

    fn exhausted(&self) -> PyResult<bool> {
        match self {
            Self::Integer(depth) => Ok(*depth == 0),
            Self::Python(depth) => Ok(!depth.is_truthy()?),
        }
    }

    fn child(&self) -> PyResult<Self> {
        match self {
            Self::Integer(depth) => Ok(Self::Integer(depth.saturating_sub(1))),
            Self::Python(depth) => Ok(Self::Python(depth.sub(1)?)),
        }
    }
}

#[pyfunction]
pub fn is_exact_rules_json(value: &Bound<'_, PyAny>, depth: &Bound<'_, PyAny>) -> PyResult<bool> {
    exact_json_shape(value, &JsonDepth::from_python(depth)?)
}

fn exact_json_shape(value: &Bound<'_, PyAny>, depth: &JsonDepth<'_>) -> PyResult<bool> {
    if exact_json_atom(value) {
        return Ok(true);
    }
    if depth.exhausted()? {
        return Ok(false);
    }
    let py = value.py();
    let _guard = RecursiveCall::enter(py, c" while checking a rules JSON shape")?;
    if let Ok(dict) = value.cast_exact::<PyDict>() {
        if matches!(depth, JsonDepth::Integer(_)) {
            for (key, item) in dict.iter() {
                if !key.is_exact_instance_of::<PyString>()
                    || !exact_json_shape(&item, &depth.child()?)?
                {
                    return Ok(false);
                }
            }
        } else {
            for row in dict.call_method0(intern!(py, "items"))?.try_iter()? {
                let row = row?.cast_into_exact::<PyTuple>()?;
                if !row.get_item(0)?.is_exact_instance_of::<PyString>()
                    || !exact_json_shape(&row.get_item(1)?, &depth.child()?)?
                {
                    return Ok(false);
                }
            }
        }
        Ok(true)
    } else if value.is_exact_instance_of::<PyList>() {
        for item in value.try_iter()? {
            if !exact_json_shape(&item?, &depth.child()?)? {
                return Ok(false);
            }
        }
        Ok(true)
    } else {
        Ok(false)
    }
}
