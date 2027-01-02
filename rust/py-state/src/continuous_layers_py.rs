//! PyO3 bindings for `_np_rules_native::continuous_layers`.

use _np_rules_native::battlefield::Plan;
use _np_rules_native::continuous_layers::{self as cl, ResultRow};
use _np_rules_native::layer_order as order;
use _np_rules_native::locked_effects::{EffectRecipients, RecipientScope};
use pyo3::exceptions::{PyTypeError, PyValueError};
use pyo3::intern;
use pyo3::prelude::*;
use pyo3::sync::PyOnceLock;
use pyo3::types::{PyDict, PyFrozenSet, PyList, PySet, PyString, PyTuple};
use std::collections::{BTreeMap, HashMap, HashSet};
use std::sync::{Arc, Mutex};

type Stats = (Option<i64>, Option<i64>);
type Categories<T> = (T, T, T, T);
type Fragment = (String, usize);
type Op = (u8, u8, Vec<String>, i64, i64, Option<Fragment>);
type FragmentResult = (
    (Vec<String>, Vec<String>),
    Vec<usize>,
    usize,
    bool,
    bool,
    Vec<String>,
    bool,
);

#[derive(FromPyObject)]
#[pyo3(from_item_all)]
pub struct VocabularyWire {
    pub correlated: HashMap<String, HashSet<String>>,
    pub creature_subtypes: HashSet<String>,
    pub all_creature_subtypes_title: Vec<String>,
    pub planeswalker_subtypes: HashSet<String>,
    pub landwalk: HashSet<String>,
    pub land_subtypes: HashSet<String>,
    pub hexproof: HashSet<String>,
}

impl From<VocabularyWire> for cl::VocabularyWire {
    fn from(wire: VocabularyWire) -> Self {
        Self {
            correlated: wire.correlated,
            creature_subtypes: wire.creature_subtypes,
            all_creature_subtypes_title: wire.all_creature_subtypes_title,
            planeswalker_subtypes: wire.planeswalker_subtypes,
            landwalk: wire.landwalk,
            land_subtypes: wire.land_subtypes,
            hexproof: wire.hexproof,
        }
    }
}

#[derive(FromPyObject)]
#[pyo3(from_item_all)]
pub struct Base {
    pub card_types: Vec<String>,
    pub subtypes: Vec<String>,
    pub supertypes: Vec<String>,
    pub colors: Vec<String>,
    pub pt: Stats,
    pub mana_value: Option<i64>,
    pub fragments: Vec<Fragment>,
    pub fragment_removals: BTreeMap<usize, Vec<usize>>,
    pub zone: String,
    pub context_owner: Option<String>,
    pub context_controller: String,
    pub controller: Option<String>,
    pub name: String,
    pub text: String,
    pub executable_text: String,
    pub abilities: Vec<String>,
    pub reference: String,
    pub phased_out: bool,
    pub token: bool,
}

impl From<Base> for cl::Base {
    fn from(base: Base) -> Self {
        Self {
            card_types: base.card_types,
            subtypes: base.subtypes,
            supertypes: base.supertypes,
            colors: base.colors,
            pt: base.pt,
            mana_value: base.mana_value,
            fragments: base.fragments,
            fragment_removals: base.fragment_removals,
            zone: base.zone,
            context_owner: base.context_owner,
            context_controller: base.context_controller,
            controller: base.controller,
            name: base.name,
            text: base.text,
            executable_text: base.executable_text,
            abilities: base.abilities,
            reference: base.reference,
            phased_out: base.phased_out,
            token: base.token,
        }
    }
}

#[derive(FromPyObject)]
#[pyo3(from_item_all)]
pub struct Effect {
    pub order: order::EffectRow,
    pub plan: Plan,
    pub owner: Option<String>,
    pub controller: Option<String>,
    pub excluded_controllers: Vec<String>,
    pub reference_excluded: Option<String>,
    pub token: Option<bool>,
    pub controlled_by_nonowner: bool,
    pub recipient_anchor: Option<usize>,
    pub operations: Vec<Op>,
    pub source_absent: bool,
    pub temporary: bool,
}

impl From<Effect> for cl::Effect {
    fn from(effect: Effect) -> Self {
        Self {
            order: effect.order,
            plan: effect.plan,
            owner: effect.owner,
            controller: effect.controller,
            excluded_controllers: effect.excluded_controllers,
            reference_excluded: effect.reference_excluded,
            token: effect.token,
            controlled_by_nonowner: effect.controlled_by_nonowner,
            recipient_anchor: effect.recipient_anchor,
            operations: effect.operations,
            source_absent: effect.source_absent,
            temporary: effect.temporary,
        }
    }
}

#[pyclass(name = "Vocabulary", frozen, module = "_np_rules_native")]
pub struct Vocabulary {
    inner: cl::Vocabulary,
    immutable_wires: Mutex<HashMap<(u64, bool), Py<PyTuple>>>,
}

impl Vocabulary {
    fn immutable_wire<'py>(
        &self,
        py: Python<'py>,
        entry: &cl::CachedLayerResult,
        program: Option<&LayerProgram>,
    ) -> PyResult<Bound<'py, PyTuple>> {
        let key = (entry.id, program.is_some());
        if entry.id != 0 {
            if let Ok(cache) = self.immutable_wires.lock() {
                if let Some(wire) = cache.get(&key) {
                    return Ok(wire.bind(py).clone());
                }
            }
        }
        let wire = immutable_layer_wire(py, &entry.row, program)?;
        if entry.id != 0 {
            if let Ok(mut cache) = self.immutable_wires.lock() {
                if cache.len() >= cl::CACHE_CAPACITY {
                    cache.clear();
                }
                cache.insert(key, wire.clone_ref(py));
            }
        }
        Ok(wire.into_bound(py))
    }
}

#[pymethods]
impl Vocabulary {
    #[new]
    fn from_python(wire: VocabularyWire) -> Self {
        Self {
            inner: cl::Vocabulary::new(wire.into()),
            immutable_wires: Mutex::new(HashMap::new()),
        }
    }
}

#[pyclass(name = "LayerProgram", frozen, module = "_np_rules_native")]
pub struct LayerProgram {
    inner: cl::LayerProgram,
    individual_fragments: bool,
    recipients: Option<EffectRecipients>,
    wire_effect_ids: PyOnceLock<Vec<Py<PyString>>>,
}

#[pymethods]
impl LayerProgram {
    #[new]
    #[pyo3(signature = (effects, presorted=false, recipients=None))]
    fn from_python(
        effects: Vec<Effect>,
        presorted: bool,
        recipients: Option<Vec<RecipientScope>>,
    ) -> PyResult<Self> {
        if recipients
            .as_ref()
            .is_some_and(|scopes| scopes.len() != effects.len())
        {
            return Err(PyValueError::new_err(
                "Each continuous effect requires one recipient scope",
            ));
        }
        let individual_fragments = effects.iter().any(|effect| {
            effect.operations.iter().any(|op| {
                matches!(
                    op.0,
                    cl::ADD_FRAGMENT
                        | cl::REMOVE_FRAGMENT
                        | cl::REMOVE_COLOR_PROTECTION
                        | cl::REMOVE_DEFENSIVE_KEYWORD_FAMILIES
                )
            })
        });
        let effects: Vec<cl::Effect> = effects.into_iter().map(Into::into).collect();
        Ok(Self {
            inner: cl::LayerProgram::new(effects, presorted),
            individual_fragments,
            recipients: recipients.map(EffectRecipients::prepare),
            wire_effect_ids: PyOnceLock::new(),
        })
    }
}

fn collect_layer_words<'py>(
    values: impl ExactSizeIterator<Item = Bound<'py, PyAny>>,
) -> PyResult<Vec<String>> {
    let mut words = Vec::with_capacity(values.len());
    for value in values {
        let text = value.cast_exact::<PyString>()?.to_str()?;
        if !text.bytes().all(|byte| (b' '..=b'~').contains(&byte)) {
            return Err(PyTypeError::new_err(
                "Prepared layer terms require printable ASCII",
            ));
        }
        words.push(text.to_owned());
    }
    Ok(words)
}

fn read_layer_words(value: &Bound<'_, PyAny>) -> PyResult<Vec<String>> {
    if let Ok(words) = value.cast_exact::<PySet>() {
        return collect_layer_words(words.iter());
    }
    if let Ok(words) = value.cast_exact::<PyList>() {
        return collect_layer_words(words.iter());
    }
    if let Ok(words) = value.cast_exact::<PyTuple>() {
        return collect_layer_words(words.iter());
    }
    if let Ok(words) = value.cast_exact::<PyFrozenSet>() {
        return collect_layer_words(words.iter());
    }
    Err(PyTypeError::new_err(
        "Unsupported prepared layer term collection",
    ))
}

type ScopedBaseInput<'py> = (
    Categories<Bound<'py, PyAny>>,
    (Stats, Option<i64>),
    (Bound<'py, PyAny>, Option<BTreeMap<usize, Vec<usize>>>),
    (Option<String>, String, String, String, Bound<'py, PyAny>),
    Bound<'py, PyAny>,
);

type Occurrence = (String, Option<String>, String, String, bool, bool);

fn decode_occurrence(value: &Bound<'_, PyAny>) -> PyResult<Occurrence> {
    let Ok(context) = value.cast_exact::<PyDict>() else {
        return value.extract();
    };
    let py = context.py();
    let text = |key| -> PyResult<Option<String>> {
        if let Some(item) = context.get_item(key)?
            && item.is_truthy()?
        {
            let text = match item.cast_exact::<PyString>() {
                Ok(text) => text.clone(),
                Err(_) => item.str()?,
            };
            return Ok(Some(text.to_str()?.to_owned()));
        }
        Ok(None)
    };
    let flag = |key| -> PyResult<bool> {
        match context.get_item(key)? {
            Some(item) => item.is_truthy(),
            None => Ok(false),
        }
    };
    Ok((
        text(intern!(py, "zone"))?.unwrap_or_else(|| "battlefield".into()),
        text(intern!(py, "owner"))?,
        text(intern!(py, "controller"))?.unwrap_or_default(),
        text(intern!(py, "ref"))?.unwrap_or_else(|| "unrepresented".into()),
        flag(intern!(py, "phased_out"))?,
        flag(intern!(py, "token"))?,
    ))
}

fn decode_scoped_base(input: &Bound<'_, PyAny>) -> PyResult<(cl::Base, bool)> {
    // Existing SDK and diagnostic callers may still supply the named fields.
    let Ok(fields) = input.cast_exact::<PyTuple>() else {
        let base: Base = input.extract()?;
        return Ok((base.into(), false));
    };
    let (
        (card_types, subtypes, supertypes, colors),
        (pt, mana_value),
        (fragments, fragment_removals),
        (controller, name, text, executable_text, abilities),
        occurrence,
    ): ScopedBaseInput<'_> = fields.extract()?;
    let (zone, context_owner, context_controller, reference, phased_out, token) =
        decode_occurrence(&occurrence)?;
    // The old named abilities field accepted sequences. The live adapter uses
    // an exact list, and uncommon representations can return to Python.
    if !(abilities.is_exact_instance_of::<PyList>() || abilities.is_exact_instance_of::<PyTuple>())
    {
        return Err(PyTypeError::new_err(
            "Prepared layer abilities require a sequence",
        ));
    }
    let positions_only = fragment_removals.is_none();
    let (fragments, fragment_removals) = if let Some(removals) = fragment_removals {
        (fragments.extract()?, removals)
    } else {
        // No individual fragment participates in this program. The kernel
        // only needs the original positions, which it can retain or clear.
        let count = if let Ok(values) = fragments.cast_exact::<PyList>() {
            values.len()
        } else {
            fragments.cast_exact::<PyTuple>()?.len()
        };
        (
            (0..count).map(|index| (String::new(), index)).collect(),
            BTreeMap::new(),
        )
    };
    let base = cl::Base {
        card_types: read_layer_words(&card_types)?,
        subtypes: read_layer_words(&subtypes)?,
        supertypes: read_layer_words(&supertypes)?,
        colors: read_layer_words(&colors)?,
        pt,
        mana_value,
        fragments,
        fragment_removals,
        controller,
        name,
        text,
        executable_text,
        abilities: read_layer_words(&abilities)?,
        zone,
        context_owner,
        context_controller,
        reference,
        phased_out,
        token,
    };
    Ok((base, positions_only))
}

#[pyfunction]
pub fn evaluate_layers(
    base: Base,
    program: PyRef<'_, LayerProgram>,
    identity: Vec<bool>,
    vocab: PyRef<'_, Vocabulary>,
    legacy: bool,
    track_temporary: bool,
) -> Option<ResultRow> {
    cl::evaluate(
        base.into(),
        &program.inner,
        &identity,
        vocab.inner.wire(),
        legacy,
        track_temporary,
    )
}

fn immutable_layer_wire(
    py: Python<'_>,
    row: &ResultRow,
    program: Option<&LayerProgram>,
) -> PyResult<Py<PyTuple>> {
    let (
        (types, subtypes, supertypes, colors),
        pt,
        fragments,
        (used, skipped, cycles),
        power,
        temporary,
        details,
        sorted,
    ) = row;
    let categories = (
        PyTuple::new(py, types)?,
        PyTuple::new(py, subtypes)?,
        PyTuple::new(py, supertypes)?,
        PyTuple::new(py, colors)?,
    );
    // Result rows differ by recipient and base characteristics. The immutable
    // effect names belong to their program, independent of those row inputs.
    let wire_effect_ids = program
        .filter(|program| program.inner.effect_count() <= cl::MAX_CACHED_PROGRAM_EFFECTS)
        .map(|program| {
            program.wire_effect_ids.get_or_init(py, || {
                (0..program.inner.effect_count())
                    .map(|index| PyString::new(py, program.inner.effect_id(index)).unbind())
                    .collect()
            })
        });
    let effect_values = |positions: &[usize]| match (wire_effect_ids, program) {
        (Some(ids), _) => PyTuple::new(py, positions.iter().map(|&i| ids[i].bind(py))),
        (None, Some(program)) => PyTuple::new(
            py,
            positions.iter().map(|&i| program.inner.effect_id(i)),
        ),
        (None, None) => PyTuple::new(py, positions),
    };
    let cycles = cycles
        .iter()
        .map(|cycle| effect_values(cycle))
        .collect::<PyResult<Vec<_>>>()?;
    let application = (
        effect_values(used)?,
        effect_values(skipped)?,
        PyTuple::new(py, cycles)?,
    );
    let (name, controller, text, executable, abilities, prohibited, cleared, intrinsic, removed) =
        details;
    let details = (
        name,
        controller,
        text,
        executable,
        PyTuple::new(py, abilities)?,
        PyTuple::new(py, prohibited)?,
        cleared,
        intrinsic,
        PyTuple::new(py, removed)?,
    );
    (
        categories,
        pt,
        PyTuple::new(py, fragments)?,
        application,
        power,
        temporary,
        details,
        sorted,
    )
        .into_pyobject(py)
        .map(Bound::unbind)
}

fn to_cached_wire<'py>(
    py: Python<'py>,
    vocab: &Vocabulary,
    (result, hit): (Option<Arc<cl::CachedLayerResult>>, bool),
    immutable_output: bool,
    effect_ids: Option<&LayerProgram>,
) -> PyResult<(Option<Bound<'py, PyTuple>>, bool)> {
    let wire = result
        .as_deref()
        .map(|entry| {
            if !immutable_output && effect_ids.is_none() {
                (&entry.row).into_pyobject(py)
            } else if hit {
                vocab.immutable_wire(py, entry, effect_ids)
            } else {
                // A one-use Rust result does not retain a Python allocation.
                immutable_layer_wire(py, &entry.row, effect_ids).map(|wire| wire.into_bound(py))
            }
        })
        .transpose()?;
    Ok((wire, hit))
}

#[pyfunction]
pub fn evaluate_cached_layers<'py>(
    py: Python<'py>,
    base: Base,
    program: PyRef<'_, LayerProgram>,
    identity: Vec<bool>,
    vocab: PyRef<'_, Vocabulary>,
    legacy: bool,
    track_temporary: bool,
) -> PyResult<(Option<Bound<'py, PyTuple>>, bool)> {
    to_cached_wire(
        py,
        &vocab,
        vocab.inner.cached_entry(
            base.into(),
            &program.inner,
            identity,
            legacy,
            track_temporary,
        ),
        false,
        None,
    )
}

#[pyfunction]
#[pyo3(signature = (base, program, identity, vocab, legacy, track_temporary, *, immutable_output=false, effect_ids=false))]
pub fn evaluate_scoped_layers<'py>(
    py: Python<'py>,
    #[pyo3(from_py_with = decode_scoped_base)] base: (cl::Base, bool),
    program: PyRef<'_, LayerProgram>,
    identity: (&str, &str),
    vocab: PyRef<'_, Vocabulary>,
    legacy: bool,
    track_temporary: bool,
    immutable_output: bool,
    effect_ids: bool,
) -> PyResult<(Option<Bound<'py, PyTuple>>, bool)> {
    let (base, positions_only) = base;
    if positions_only && program.individual_fragments {
        return Err(PyTypeError::new_err(
            "Fragment operations require prepared fragment descriptors",
        ));
    }
    let Some(recipients) = &program.recipients else {
        return Ok((None, false));
    };
    let active = recipients.active(identity.0, identity.1);
    to_cached_wire(
        py,
        &vocab,
        vocab
            .inner
            .cached_entry(base, &program.inner, active, legacy, track_temporary),
        immutable_output,
        effect_ids.then_some(&*program),
    )
}

#[pyfunction]
pub fn scoped_layer_fragment_batch(
    rows: Vec<(Bound<'_, PyAny>, String, String)>,
    program: PyRef<'_, LayerProgram>,
    vocab: PyRef<'_, Vocabulary>,
    legacy: bool,
) -> Vec<Option<Vec<usize>>> {
    let Some(recipients) = &program.recipients else {
        return vec![None; rows.len()];
    };
    rows.into_iter()
        .map(|(input, object, incarnation)| {
            let (base, positions_only) = decode_scoped_base(&input).ok()?;
            if positions_only && program.individual_fragments {
                return None;
            }
            let active = recipients.active(&object, &incarnation);
            vocab
                .inner
                .cached_entry(base, &program.inner, active, legacy, false)
                .0
                .map(|result| result.row.2.clone())
        })
        .collect()
}

#[pyfunction]
pub fn evaluate_layer_fragments(
    base: Base,
    program: PyRef<'_, LayerProgram>,
    identity: Vec<bool>,
    vocab: PyRef<'_, Vocabulary>,
    legacy: bool,
    memoize: bool,
) -> (Option<FragmentResult>, bool) {
    let (result, hit) = if memoize {
        cl::cached(
            base.into(),
            &program.inner,
            identity,
            &vocab.inner,
            legacy,
            false,
        )
    } else {
        (
            cl::evaluate(
                base.into(),
                &program.inner,
                &identity,
                vocab.inner.wire(),
                legacy,
                false,
            ),
            false,
        )
    };
    let fragments = result.map(
        |((types, subtypes, _, _), _, indices, (used, _, _), _, _, details, sorted)| {
            (
                (types, subtypes),
                indices,
                used.len(),
                details.6,
                details.7,
                details.8,
                sorted,
            )
        },
    );
    (fragments, hit)
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add("CONTINUOUS_LAYERS_SCHEMA", cl::LAYER_SCHEMA)?;
    module.add(
        "CONTINUOUS_LAYER_OPERATIONS",
        cl::LAYER_OPERATIONS.to_vec(),
    )?;
    module.add_class::<Vocabulary>()?;
    module.add_class::<LayerProgram>()?;
    module.add_function(wrap_pyfunction!(evaluate_layers, module)?)?;
    module.add_function(wrap_pyfunction!(evaluate_cached_layers, module)?)?;
    module.add_function(wrap_pyfunction!(evaluate_scoped_layers, module)?)?;
    module.add_function(wrap_pyfunction!(scoped_layer_fragment_batch, module)?)?;
    module.add_function(wrap_pyfunction!(evaluate_layer_fragments, module)?)?;
    Ok(())
}
