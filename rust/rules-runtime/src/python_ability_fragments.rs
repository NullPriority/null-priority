use crate::python_canonical_wire::canonical_ability_fragment_key;
use crate::python_declaration_wire::declaration_wire_can_be_reused;
use crate::python_static_presence::partition_static_component_fragments;
use pyo3::intern;
use pyo3::prelude::*;
use pyo3::types::{PyBytes, PyDict, PyInt, PyList, PySet, PyString, PyTuple, PyType};

struct FragmentWire<'py> {
    tag: Bound<'py, PyAny>,
    value: Bound<'py, PyAny>,
}

impl<'py> FragmentWire<'py> {
    fn envelope(&self) -> PyResult<Bound<'py, PyDict>> {
        let py = self.tag.py();
        let wire = PyDict::new(py);
        wire.set_item(intern!(py, "kind"), &self.tag)?;
        wire.set_item(intern!(py, "value"), &self.value)?;
        Ok(wire)
    }

    fn is_printed_static(&self) -> bool {
        let Ok(value) = self.value.cast_exact::<PyDict>() else {
            return false;
        };
        value.len() == 2
            && self
                .tag
                .cast_exact::<PyString>()
                .is_ok_and(|tag| tag.to_str().is_ok_and(|tag| tag == "static_component"))
            && value.iter().all(|(key, value)| {
                match key
                    .cast_exact::<PyString>()
                    .ok()
                    .and_then(|key| key.to_str().ok())
                {
                    Some("schema_version") => value.cast_exact::<PyInt>().is_ok_and(|number| {
                        number.extract::<u8>().is_ok_and(|version| version == 1)
                    }),
                    Some("semantic_key") => value.cast_exact::<PyString>().is_ok_and(|text| {
                        text.to_str().is_ok_and(|text| {
                            text.is_ascii()
                                && !text.is_empty()
                                && text
                                    == text.trim_matches(|c: char| {
                                        c.is_ascii_whitespace()
                                            || matches!(c, '\x0b' | '\x1c'..='\x1f')
                                    })
                        })
                    }),
                    _ => false,
                }
            })
    }
}

struct OrderedFragment<'py> {
    key: Vec<u8>,
    fragment: Bound<'py, PyAny>,
    wire: Option<FragmentWire<'py>>,
}

type DeclarationWireReuse<'py> = (
    Bound<'py, PyType>,
    Bound<'py, PyType>,
    Bound<'py, PyAny>,
    Bound<'py, PyDict>,
    Bound<'py, PyDict>,
);

struct FragmentCodec<'py> {
    by_type: Bound<'py, PyDict>,
    by_tag: Bound<'py, PyDict>,
    ordered_types: Bound<'py, PyTuple>,
    mapping: Bound<'py, PyAny>,
    error: Bound<'py, PyType>,
    thaw: Bound<'py, PyAny>,
    python_encoder: Bound<'py, PyAny>,
    encoder_codes: Option<Bound<'py, PyDict>>,
    declaration_reuse: Option<Bound<'py, PyAny>>,
}

impl<'py> FragmentCodec<'py> {
    fn from_layout(layout: &Bound<'py, PyTuple>) -> PyResult<Self> {
        Ok(Self {
            by_type: layout.get_item(0)?.cast_into::<PyDict>()?,
            by_tag: layout.get_item(1)?.cast_into::<PyDict>()?,
            ordered_types: layout.get_item(2)?.cast_into::<PyTuple>()?,
            mapping: layout.get_item(3)?,
            error: layout.get_item(4)?.cast_into::<PyType>()?,
            thaw: layout.get_item(5)?,
            python_encoder: layout.get_item(6)?,
            encoder_codes: layout
                .get_item(7)
                .ok()
                .and_then(|value| value.cast_into_exact().ok()),
            declaration_reuse: layout.get_item(8).ok().filter(|value| !value.is_none()),
        })
    }

    fn invalid(&self, message: impl Into<String>) -> PyErr {
        PyErr::from_type(self.error.clone(), (message.into(),))
    }

    fn encode(&self, fragment: &Bound<'py, PyAny>) -> PyResult<Bound<'py, PyDict>> {
        self.encode_parts(fragment)?.envelope()
    }

    fn encode_parts(&self, fragment: &Bound<'py, PyAny>) -> PyResult<FragmentWire<'py>> {
        let py = fragment.py();
        let kind = fragment.get_type();
        let tag = if let Some(tag) = self.by_type.get_item(&kind)? {
            tag
        } else {
            let mut found = None;
            for row in self.ordered_types.iter() {
                let row = row.cast_into::<PyTuple>()?;
                if fragment.is_instance(&row.get_item(0)?)? {
                    found = Some(row.get_item(1)?);
                    break;
                }
            }
            match found {
                Some(tag) => tag,
                None => {
                    let name = kind.name()?;
                    return Err(self.invalid(format!(
                        "Unsupported ability fragment {}",
                        name.to_string_lossy()
                    )));
                }
            }
        };
        let value = fragment.call_method0(intern!(py, "to_dict"))?;
        Ok(FragmentWire { tag, value })
    }

    fn decode(&self, value: &Bound<'py, PyAny>) -> PyResult<Bound<'py, PyAny>> {
        let py = value.py();
        let kind = intern!(py, "kind");
        let payload = intern!(py, "value");
        let bad_envelope = || self.invalid("Ability fragments require exactly kind and value");
        let wire = if value.is_exact_instance_of::<PyDict>() {
            value.clone()
        } else {
            self.thaw.call1((value,))?
        };
        let (tag, data) = if let Ok(dict) = wire.cast_exact::<PyDict>() {
            if dict.len() != 2 {
                return Err(bad_envelope());
            }
            (
                dict.get_item(kind)?.ok_or_else(bad_envelope)?,
                dict.get_item(payload)?.ok_or_else(bad_envelope)?,
            )
        } else {
            if !wire.is_instance(&self.mapping)? {
                return Err(bad_envelope());
            }
            let keys = py
                .get_type::<PySet>()
                .call1((&wire,))?
                .cast_into::<PySet>()?;
            if keys.len() != 2 || !keys.contains(kind)? || !keys.contains(payload)? {
                return Err(bad_envelope());
            }
            (wire.get_item(kind)?, wire.get_item(payload)?)
        };
        if (!tag.is_instance_of::<PyString>()
            && !tag.is_instance(py.get_type::<PyString>().as_any())?)
            || (!data.is_exact_instance_of::<PyDict>() && !data.is_instance(&self.mapping)?)
        {
            return Err(self.invalid("Ability fragment kind must be a string and value an object"));
        }

        let decoder = if tag.is_exact_instance_of::<PyString>() {
            self.by_tag.get_item(&tag)?
        } else {
            let mut found = None;
            for (name, decoder) in self.by_tag.iter() {
                if tag.eq(name)? {
                    found = Some(decoder);
                    break;
                }
            }
            found
        };
        let Some(decoder) = decoder else {
            let repr = tag.repr()?;
            return Err(self.invalid(format!(
                "Unsupported ability fragment kind {}",
                repr.to_string_lossy()
            )));
        };
        let decoder = decoder.cast_into::<PyTuple>()?;
        let adapter = decoder.get_item(1)?;
        if adapter.is_none() {
            decoder
                .get_item(0)?
                .call_method1(intern!(py, "from_dict"), (data,))
        } else if decoder.get_item(2)?.is_truthy()? {
            adapter.call1((wire,))
        } else {
            adapter.call1((data,))
        }
    }

    fn python_sort_key(&self, wire: &Bound<'py, PyDict>) -> PyResult<Vec<u8>> {
        let encoded = self
            .python_encoder
            .call1((wire,))?
            .cast_into_exact::<PyString>()?;
        unicode_sort_key(&encoded)
    }

    fn decode_fragments(
        &self,
        values: &Bound<'py, PyAny>,
        fragment_types: &Bound<'py, PyTuple>,
    ) -> PyResult<Vec<Bound<'py, PyAny>>> {
        let mut fragments = Vec::new();
        for value in values.try_iter()? {
            let value = value?;
            if !value.is_exact_instance_of::<PyDict>()
                && (self.by_type.contains(value.get_type())?
                    || value.is_instance(fragment_types)?)
            {
                fragments.push(value);
            } else {
                fragments.push(self.decode(&value)?);
            }
        }
        Ok(fragments)
    }

    fn ordered(
        &self,
        fragments: Vec<Bound<'py, PyAny>>,
        stable_models: Option<&Bound<'py, PyDict>>,
    ) -> PyResult<Vec<OrderedFragment<'py>>> {
        let mut reusable = stable_models.is_some_and(|models| {
            let declaration = self
                .declaration_reuse
                .as_ref()
                .and_then(|value| value.extract().ok());
            stable_fragment_encoders(
                &fragments,
                models,
                self.encoder_codes.as_ref(),
                declaration.as_ref(),
            )
        });
        let retained_sort_wires = reusable;
        let mut ordered = Vec::with_capacity(fragments.len());
        for fragment in fragments {
            let wire = self.encode_parts(&fragment)?;
            let key = if let Some(encoded) = canonical_ability_fragment_key(&wire.tag, &wire.value)
            {
                encoded.into_bytes()
            } else {
                // Python callbacks may change later wire values. Preserve the
                // original second pass when this batch needs a custom encoder.
                reusable = false;
                self.python_sort_key(&wire.envelope()?)?
            };
            ordered.push(OrderedFragment {
                key,
                fragment,
                wire: reusable.then_some(wire),
            });
        }
        if retained_sort_wires && !reusable {
            for row in &mut ordered {
                row.wire = None;
            }
        }
        // Equal keys retain input order and physical-grant multiplicity.
        ordered.sort_by(|left, right| left.key.cmp(&right.key));
        Ok(ordered)
    }
}

#[pyfunction]
pub fn encode_ability_fragment<'py>(
    fragment: &Bound<'py, PyAny>,
    layout: &Bound<'py, PyTuple>,
) -> PyResult<Bound<'py, PyDict>> {
    FragmentCodec::from_layout(layout)?.encode(fragment)
}

#[pyfunction]
pub fn decode_ability_fragment<'py>(
    value: &Bound<'py, PyAny>,
    layout: &Bound<'py, PyTuple>,
) -> PyResult<Bound<'py, PyAny>> {
    FragmentCodec::from_layout(layout)?.decode(value)
}

fn stable_fragment_encoders<'py>(
    fragments: &[Bound<'py, PyAny>],
    models: &Bound<'py, PyDict>,
    encoder_codes: Option<&Bound<'py, PyDict>>,
    declaration_reuse: Option<&DeclarationWireReuse<'py>>,
) -> bool {
    let mut previous: Option<Bound<'py, PyType>> = None;
    let mut declaration_codecs_checked = false;
    for fragment in fragments {
        let kind = fragment.get_type();
        let declaration = declaration_reuse.filter(|(restriction, ..)| kind.is(restriction));
        if !previous.as_ref().is_some_and(|last| kind.is(last)) {
            let stable = if let Some((_, _, _, declaration_models, declaration_codes)) = declaration
            {
                stable_fragment_encoder(&kind, declaration_models, Some(declaration_codes), true)
            } else {
                stable_fragment_encoder(&kind, models, encoder_codes, false)
            };
            if !stable {
                return false;
            }
            previous = Some(kind.clone());
        }
        if let Some((_, predicate, stock, declaration_models, declaration_codes)) = declaration {
            if !declaration_codecs_checked {
                if !stable_fragment_encoder(
                    predicate,
                    declaration_models,
                    Some(declaration_codes),
                    true,
                ) || !stock
                    .call0()
                    .and_then(|value| value.is_truthy())
                    .unwrap_or(false)
                {
                    return false;
                }
                declaration_codecs_checked = true;
            }
            if !declaration_wire_can_be_reused(fragment, predicate) {
                return false;
            }
        }
    }
    true
}

fn stable_fragment_encoder<'py>(
    kind: &Bound<'py, PyType>,
    models: &Bound<'py, PyDict>,
    encoder_codes: Option<&Bound<'py, PyDict>>,
    use_raw_members: bool,
) -> bool {
    // Ordinary model types have an identity hash. Custom metaclasses
    // must not run extra lookup hooks just to decide whether to reuse.
    if !kind.is_exact_instance_of::<PyType>() {
        return false;
    }
    let Some(signature) = models.get_item(kind).ok().flatten() else {
        return false;
    };
    let Ok(signature) = signature.cast_into_exact::<PyTuple>() else {
        return false;
    };
    let py = kind.py();
    let raw_members = if use_raw_members {
        // A replacement slot descriptor must not run during speculative proof.
        let Ok(members) = kind.getattr(intern!(py, "__dict__")) else {
            return false;
        };
        if members
            .contains(intern!(py, "__getattribute__"))
            .unwrap_or(true)
            || !kind
                .getattr(intern!(py, "__base__"))
                .is_ok_and(|base| base.is(&py.get_type::<PyAny>()))
        {
            return false;
        }
        Some(members)
    } else {
        None
    };
    let member = |name: &Bound<'py, PyString>| match &raw_members {
        Some(members) => members.call_method1(intern!(py, "get"), (name,)),
        None => kind.getattr(name),
    };
    let stock_encoder = || {
        encoder_codes.is_none_or(|codes| {
            codes.get_item(kind).ok().flatten().is_some_and(|expected| {
                member(intern!(py, "to_dict"))
                    .and_then(|encoder| encoder.getattr(intern!(py, "__code__")))
                    .is_ok_and(|code| code.is(&expected))
            })
        })
    };
    if !use_raw_members && !stock_encoder() {
        return false;
    }
    for pair in signature.iter() {
        let Ok((name, expected)) = pair.extract::<(Bound<'_, PyString>, Bound<'_, PyAny>)>() else {
            return false;
        };
        if !member(&name).is_ok_and(|attribute| attribute.is(&expected)) {
            return false;
        }
    }
    !use_raw_members || stock_encoder()
}

fn can_skip_sort(
    fragments: &[Bound<'_, PyAny>],
    static_component: &Bound<'_, PyType>,
) -> PyResult<bool> {
    if fragments.is_empty() {
        return Ok(true);
    }
    if let [fragment] = fragments
        && fragment.get_type().is(static_component)
    {
        // Exact static components have validated scalar fields. A custom
        // event still needs the canonical encoder's validation.
        let event = fragment.getattr(intern!(fragment.py(), "event"))?;
        return Ok(event.is_none() || event.is_exact_instance_of::<PyString>());
    }
    Ok(false)
}

fn is_plain_text(value: &Bound<'_, PyAny>) -> bool {
    value
        .cast_exact::<PyString>()
        .is_ok_and(|text| text.to_str().is_ok())
}

fn is_native_integer(value: &Bound<'_, PyAny>) -> bool {
    value
        .cast_exact::<PyInt>()
        .is_ok_and(|number| number.extract::<i64>().is_ok())
}

fn flat_static_batch<'py>(
    fragments: &[Bound<'py, PyAny>],
    static_component: &Bound<'py, PyType>,
    stable_models: &Bound<'py, PyDict>,
    encoder_codes: Option<&Bound<'py, PyDict>>,
) -> PyResult<bool> {
    if !fragments
        .iter()
        .all(|fragment| fragment.get_type().is(static_component))
        || encoder_codes.is_none()
        || !stable_fragment_encoders(fragments, stable_models, encoder_codes, None)
    {
        return Ok(false);
    }
    // With no parent scopes, partitioning exposes only a set. Keep the full
    // canonical path if any data would need the Python encoder or a custom slot.
    for fragment in fragments {
        let py = fragment.py();
        let version = fragment.getattr(intern!(py, "schema_version"))?;
        let event = fragment.getattr(intern!(py, "event"))?;
        let timestamp = fragment.getattr(intern!(py, "grant_timestamp"))?;
        if !is_native_integer(&version)
            || !is_plain_text(&fragment.getattr(intern!(py, "semantic_key"))?)
            || !(event.is_none() || is_plain_text(&event))
            || !(timestamp.is_none() || is_native_integer(&timestamp))
        {
            return Ok(false);
        }
    }
    Ok(true)
}

#[pyfunction]
#[pyo3(signature = (values, static_component, fragment_types, layout, stable_models, scope_type=None))]
pub fn canonical_static_component_parts<'py>(
    values: &Bound<'py, PyAny>,
    static_component: &Bound<'py, PyType>,
    fragment_types: &Bound<'py, PyTuple>,
    layout: &Bound<'py, PyTuple>,
    stable_models: &Bound<'py, PyDict>,
    scope_type: Option<&Bound<'py, PyType>>,
) -> PyResult<(Bound<'py, PySet>, Bound<'py, PyTuple>)> {
    let codec = FragmentCodec::from_layout(layout)?;
    let fragments = codec.decode_fragments(values, fragment_types)?;
    if can_skip_sort(&fragments, static_component)?
        || flat_static_batch(
            &fragments,
            static_component,
            stable_models,
            codec.encoder_codes.as_ref(),
        )?
    {
        return partition_static_component_fragments(
            fragments.into_iter().map(Ok),
            static_component,
            scope_type,
        );
    }
    let ordered = codec.ordered(fragments, None)?;
    partition_static_component_fragments(
        ordered.into_iter().map(|row| Ok(row.fragment)),
        static_component,
        scope_type,
    )
}

#[pyfunction]
pub fn canonical_ability_fragments<'py>(
    values: &Bound<'py, PyAny>,
    static_component: &Bound<'py, PyType>,
    fragment_types: &Bound<'py, PyTuple>,
    layout: &Bound<'py, PyTuple>,
) -> PyResult<Bound<'py, PyTuple>> {
    let codec = FragmentCodec::from_layout(layout)?;
    let fragments = codec.decode_fragments(values, fragment_types)?;
    if can_skip_sort(&fragments, static_component)? {
        return PyTuple::new(values.py(), fragments);
    }
    let ordered = codec.ordered(fragments, None)?;
    PyTuple::new(values.py(), ordered.into_iter().map(|row| row.fragment))
}

#[pyfunction]
pub fn canonical_ability_fragment_dicts<'py>(
    values: &Bound<'py, PyAny>,
    static_component: &Bound<'py, PyType>,
    fragment_types: &Bound<'py, PyTuple>,
    layout: &Bound<'py, PyTuple>,
    stable_models: &Bound<'py, PyDict>,
) -> PyResult<Bound<'py, PyList>> {
    let codec = FragmentCodec::from_layout(layout)?;
    fragment_dicts(
        values,
        static_component,
        fragment_types,
        stable_models,
        &codec,
        None,
    )
}

fn fragment_dicts<'py>(
    values: &Bound<'py, PyAny>,
    static_component: &Bound<'py, PyType>,
    fragment_types: &Bound<'py, PyTuple>,
    stable_models: &Bound<'py, PyDict>,
    codec: &FragmentCodec<'py>,
    mut no_scope: Option<&mut bool>,
) -> PyResult<Bound<'py, PyList>> {
    let fragments = codec.decode_fragments(values, fragment_types)?;
    let output = PyList::empty(values.py());
    let mut append = |fragment: &Bound<'py, PyAny>, wire: FragmentWire<'py>| -> PyResult<()> {
        if let Some(proven) = no_scope.as_deref_mut() {
            *proven =
                *proven && fragment.get_type().is(static_component) && wire.is_printed_static();
        }
        output.append(wire.envelope()?)
    };
    if can_skip_sort(&fragments, static_component)? {
        for fragment in fragments {
            append(&fragment, codec.encode_parts(&fragment)?)?;
        }
        return Ok(output);
    }
    let ordered = codec.ordered(fragments, Some(stable_models))?;
    for row in ordered {
        let wire = match row.wire {
            Some(wire) => wire,
            None => codec.encode_parts(&row.fragment)?,
        };
        append(&row.fragment, wire)?;
    }
    Ok(output)
}

#[pyfunction]
pub fn compiled_fragment_dicts_without_scope<'py>(
    values: &Bound<'py, PyAny>,
    static_component: &Bound<'py, PyType>,
    fragment_types: &Bound<'py, PyTuple>,
    layout: &Bound<'py, PyTuple>,
    stable_models: &Bound<'py, PyDict>,
    expected_reader: &Bound<'py, PyAny>,
    members: &Bound<'py, PyTuple>,
) -> PyResult<(Bound<'py, PyList>, bool)> {
    let codec = FragmentCodec::from_layout(layout)?;
    let mut no_scope = true;
    let output = fragment_dicts(
        values,
        static_component,
        fragment_types,
        stable_models,
        &codec,
        Some(&mut no_scope),
    )?;
    if !no_scope || output.is_empty() {
        return Ok((output, no_scope));
    }
    let py = values.py();
    if !codec
        .by_tag
        .get_item(intern!(py, "static_component"))?
        .is_some_and(|reader| reader.is(expected_reader))
    {
        return Ok((output, false));
    }
    // Inspect the class table directly, without invoking replacement descriptors.
    let class_members = static_component.getattr(intern!(py, "__dict__"))?;
    for member in members.iter() {
        let (name, original, callable, code) = member.extract::<(
            Bound<'_, PyString>,
            Bound<'_, PyAny>,
            Bound<'_, PyAny>,
            Bound<'_, PyAny>,
        )>()?;
        if !class_members
            .call_method1(intern!(py, "get"), (name,))?
            .is(&original)
            || (!code.is_none() && !callable.getattr(intern!(py, "__code__"))?.is(&code))
        {
            return Ok((output, false));
        }
    }
    Ok((output, true))
}

fn unicode_sort_key(key: &Bound<'_, PyString>) -> PyResult<Vec<u8>> {
    if let Ok(text) = key.to_str() {
        return Ok(text.as_bytes().to_owned());
    }
    // UTF-8 byte order follows code-point order, including the surrogate
    // code points that Python's canonical JSON strings can retain.
    let bytes = key
        .call_method1(intern!(key.py(), "encode"), ("utf-8", "surrogatepass"))?
        .cast_into_exact::<PyBytes>()?;
    Ok(bytes.as_bytes().to_owned())
}
