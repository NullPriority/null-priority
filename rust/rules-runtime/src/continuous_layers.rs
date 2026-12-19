//! A detached continuous-effects evaluator. Python supplies checked rule descriptors.

use crate::battlefield::{Plan, Row, matches};
use crate::locked_effects::RecipientMask;
#[cfg(feature = "python")]
use crate::locked_effects::{EffectRecipients, RecipientScope};
use crate::{layer_order as order, stat_operations};
#[cfg(feature = "python")]
use pyo3::exceptions::PyTypeError;
#[cfg(feature = "python")]
use pyo3::intern;
#[cfg(feature = "python")]
use pyo3::prelude::*;
#[cfg(feature = "python")]
use pyo3::sync::PyOnceLock;
#[cfg(feature = "python")]
use pyo3::types::{PyDict, PyFrozenSet, PyList, PySet, PyString, PyTuple};
use std::collections::{BTreeMap, BTreeSet, HashMap, HashSet};
use std::sync::{
    Arc, Mutex,
    atomic::{AtomicU64, Ordering},
};

include!("generated_layer_schema.rs");

type Stats = (Option<i64>, Option<i64>);
type Categories<T> = (T, T, T, T);
type Fragment = (String, usize);
type Op = (u8, u8, Vec<String>, i64, i64, Option<Fragment>);
pub type ResultRow = (
    Categories<Vec<String>>,
    Stats,
    Vec<usize>,
    (Vec<usize>, Vec<usize>, Vec<Vec<usize>>),
    Option<i64>,
    Option<Stats>,
    (
        String,
        Option<String>,
        String,
        String,
        Vec<String>,
        Vec<String>,
        bool,
        bool,
        Vec<String>,
    ),
    bool,
);
#[cfg(feature = "python")]
type FragmentResult = (
    (Vec<String>, Vec<String>),
    Vec<usize>,
    usize,
    bool,
    bool,
    Vec<String>,
    bool,
);
struct CachedLayerResult {
    row: ResultRow,
    #[cfg(feature = "python")]
    immutable: PyOnceLock<Py<PyTuple>>,
    #[cfg(feature = "python")]
    with_effect_ids: PyOnceLock<Py<PyTuple>>,
}

impl CachedLayerResult {
    fn new(row: ResultRow) -> Self {
        Self {
            row,
            #[cfg(feature = "python")]
            immutable: PyOnceLock::new(),
            #[cfg(feature = "python")]
            with_effect_ids: PyOnceLock::new(),
        }
    }

    #[cfg(feature = "python")]
    fn immutable_wire<'py>(
        &self,
        py: Python<'py>,
        program: Option<&LayerProgram>,
    ) -> PyResult<Bound<'py, PyTuple>> {
        let output = if program.is_some() {
            &self.with_effect_ids
        } else {
            &self.immutable
        };
        output
            .get_or_try_init(py, || immutable_layer_wire(py, &self.row, program))
            .map(|wire| wire.bind(py).clone())
    }
}

type CacheKey = (u64, Base, RecipientMask, bool, bool);
const CACHE_CAPACITY: usize = 1536;
const MAX_CACHED_PROGRAM_EFFECTS: usize = 80;
static NEXT_PROGRAM: AtomicU64 = AtomicU64::new(1);

#[cfg_attr(feature = "python", derive(pyo3::FromPyObject), pyo3(from_item_all))]
pub struct VocabularyWire {
    pub correlated: HashMap<String, HashSet<String>>,
    pub creature_subtypes: HashSet<String>,
    pub all_creature_subtypes_title: Vec<String>,
    pub planeswalker_subtypes: HashSet<String>,
    pub landwalk: HashSet<String>,
    pub land_subtypes: HashSet<String>,
    pub hexproof: HashSet<String>,
}

#[cfg_attr(feature = "python", pyclass(frozen))]
pub struct Vocabulary {
    wire: VocabularyWire,
    read_cache: Mutex<HashMap<CacheKey, Arc<CachedLayerResult>>>,
}

impl Vocabulary {
    pub fn new(wire: VocabularyWire) -> Self {
        Self {
            wire,
            read_cache: Mutex::new(HashMap::new()),
        }
    }
}

#[derive(Clone, Eq, Hash, PartialEq)]
#[cfg_attr(feature = "python", derive(pyo3::FromPyObject), pyo3(from_item_all))]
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

impl Base {
    fn suitable_cache_key(&self) -> bool {
        self.text.len().saturating_add(self.executable_text.len()) <= 8192
            && self.fragments.len() <= 32
            && self.abilities.len() <= 32
            && (self.card_types.len() + self.subtypes.len() + self.supertypes.len()) <= 64
    }
}

#[cfg_attr(feature = "python", derive(pyo3::FromPyObject), pyo3(from_item_all))]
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

type PreparedOrder = (Vec<usize>, Vec<Vec<usize>>);

#[cfg(feature = "python")]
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

#[cfg(feature = "python")]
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

#[cfg(feature = "python")]
type ScopedBaseInput<'py> = (
    Categories<Bound<'py, PyAny>>,
    (Stats, Option<i64>),
    (Bound<'py, PyAny>, Option<BTreeMap<usize, Vec<usize>>>),
    (Option<String>, String, String, String, Bound<'py, PyAny>),
    Bound<'py, PyAny>,
);

#[cfg(feature = "python")]
type Occurrence = (String, Option<String>, String, String, bool, bool);

#[cfg(feature = "python")]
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

#[cfg(feature = "python")]
fn decode_scoped_base(input: &Bound<'_, PyAny>) -> PyResult<(Base, bool)> {
    // Existing SDK and diagnostic callers may still supply the named fields.
    let Ok(fields) = input.cast_exact::<PyTuple>() else {
        return Ok((input.extract()?, false));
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
    let base = Base {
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

#[cfg_attr(feature = "python", pyclass(frozen))]
pub struct LayerProgram {
    identity: u64,
    effects: Vec<Effect>,
    sorted: Option<PreparedOrder>,
    legacy: Option<PreparedOrder>,
    absent: Vec<usize>,
    #[cfg(feature = "python")]
    individual_fragments: bool,
    #[cfg(feature = "python")]
    recipients: Option<EffectRecipients>,
    #[cfg(feature = "python")]
    wire_effect_ids: PyOnceLock<Vec<Py<PyString>>>,
}

impl LayerProgram {
    pub fn new(effects: Vec<Effect>, presorted: bool) -> Self {
        let (indexes, absent): (Vec<_>, Vec<_>) =
            (0..effects.len()).partition(|&i| !effects[i].source_absent);
        let remap = |(ordered, cycles): PreparedOrder| {
            (
                ordered.into_iter().map(|i| indexes[i]).collect(),
                cycles
                    .into_iter()
                    .map(|cycle| cycle.into_iter().map(|i| indexes[i]).collect())
                    .collect(),
            )
        };
        let (sorted, legacy) = if presorted {
            let ordered = Some((indexes.clone(), Vec::new()));
            (ordered.clone(), ordered)
        } else {
            let rows: Vec<_> = indexes.iter().map(|&i| &effects[i].order).collect();
            match order::orders(&rows) {
                Some((current, historical)) => (Some(remap(current)), Some(remap(historical))),
                None => (None, None),
            }
        };
        #[cfg(feature = "python")]
        let individual_fragments = effects.iter().any(|effect| {
            effect
                .operations
                .iter()
                .any(|op| matches!(op.0, ADD_FRAGMENT | REMOVE_FRAGMENT))
        });
        let identity = NEXT_PROGRAM.fetch_add(1, Ordering::Relaxed);
        Self {
            identity,
            effects,
            sorted,
            legacy,
            absent,
            #[cfg(feature = "python")]
            individual_fragments,
            #[cfg(feature = "python")]
            recipients: None,
            #[cfg(feature = "python")]
            wire_effect_ids: PyOnceLock::new(),
        }
    }
}

fn lower(items: &BTreeSet<String>) -> Vec<String> {
    items.iter().map(|s| s.to_ascii_lowercase()).collect()
}

#[cfg(feature = "python")]
#[pyfunction]
pub fn evaluate_layers(
    base: Base,
    program: PyRef<'_, LayerProgram>,
    identity: Vec<bool>,
    vocab: PyRef<'_, Vocabulary>,
    legacy: bool,
    track_temporary: bool,
) -> Option<ResultRow> {
    evaluate(
        base,
        &program,
        &identity,
        &vocab.wire,
        legacy,
        track_temporary,
    )
}

#[cfg(feature = "python")]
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
        .filter(|program| program.effects.len() <= MAX_CACHED_PROGRAM_EFFECTS)
        .map(|program| {
            program.wire_effect_ids.get_or_init(py, || {
                program
                    .effects
                    .iter()
                    .map(|effect| PyString::new(py, &effect.order.4).unbind())
                    .collect()
            })
        });
    let effect_values = |positions: &[usize]| match (wire_effect_ids, program) {
        (Some(ids), _) => PyTuple::new(py, positions.iter().map(|&i| ids[i].bind(py))),
        (None, Some(program)) => {
            PyTuple::new(py, positions.iter().map(|&i| &program.effects[i].order.4))
        }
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

#[cfg(feature = "python")]
fn to_cached_wire<'py>(
    py: Python<'py>,
    (result, hit): (Option<Arc<CachedLayerResult>>, bool),
    immutable_output: bool,
    effect_ids: Option<&LayerProgram>,
) -> PyResult<(Option<Bound<'py, PyTuple>>, bool)> {
    let wire = result
        .as_deref()
        .map(|entry| {
            if !immutable_output && effect_ids.is_none() {
                (&entry.row).into_pyobject(py)
            } else if hit {
                entry.immutable_wire(py, effect_ids)
            } else {
                // A one-use Rust result does not retain a Python allocation.
                immutable_layer_wire(py, &entry.row, effect_ids).map(|wire| wire.into_bound(py))
            }
        })
        .transpose()?;
    Ok((wire, hit))
}

#[cfg(feature = "python")]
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
        cached_mask(
            base,
            &program,
            RecipientMask::from_bools(identity),
            &vocab,
            legacy,
            track_temporary,
        ),
        false,
        None,
    )
}

#[cfg(feature = "python")]
#[pyfunction]
#[pyo3(signature = (base, program, identity, vocab, legacy, track_temporary, *, immutable_output=false, effect_ids=false))]
pub fn evaluate_scoped_layers<'py>(
    py: Python<'py>,
    #[pyo3(from_py_with = decode_scoped_base)] base: (Base, bool),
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
    let active = recipients.active_mask(identity.0, identity.1);
    to_cached_wire(
        py,
        cached_mask(base, &program, active, &vocab, legacy, track_temporary),
        immutable_output,
        effect_ids.then_some(&*program),
    )
}

#[cfg(feature = "python")]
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
            let active = recipients.active_mask(&object, &incarnation);
            cached_mask(base, &program, active, &vocab, legacy, false)
                .0
                .map(|result| result.row.2.clone())
        })
        .collect()
}

#[cfg(feature = "python")]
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
        cached(base, &program, identity, &vocab, legacy, false)
    } else {
        (
            evaluate(base, &program, &identity, &vocab.wire, legacy, false),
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

pub fn cached(
    base: Base,
    program: &LayerProgram,
    identity: Vec<bool>,
    vocab: &Vocabulary,
    legacy: bool,
    track_temporary: bool,
) -> (Option<ResultRow>, bool) {
    let (result, hit) = cached_mask(
        base,
        program,
        RecipientMask::from_bools(identity),
        vocab,
        legacy,
        track_temporary,
    );
    let row = result.map(|entry| match Arc::try_unwrap(entry) {
        Ok(entry) => entry.row,
        Err(shared) => shared.row.clone(),
    });
    (row, hit)
}

fn cached_mask(
    base: Base,
    program: &LayerProgram,
    identity: RecipientMask,
    vocab: &Vocabulary,
    legacy: bool,
    track_temporary: bool,
) -> (Option<Arc<CachedLayerResult>>, bool) {
    if program.identity == 0
        || program.effects.len() > MAX_CACHED_PROGRAM_EFFECTS
        || !base.suitable_cache_key()
    {
        return (
            evaluate_mask(
                base,
                program,
                &identity,
                &vocab.wire,
                legacy,
                track_temporary,
            )
            .map(|row| Arc::new(CachedLayerResult::new(row))),
            false,
        );
    }
    let key = (program.identity, base, identity, legacy, track_temporary);
    if let Ok(cache) = vocab.read_cache.lock() {
        if let Some(answer) = cache.get(&key) {
            return (Some(answer.clone()), true);
        }
    }
    let result = evaluate_mask(
        key.1.clone(),
        program,
        &key.2,
        &vocab.wire,
        legacy,
        track_temporary,
    )
    .map(|row| Arc::new(CachedLayerResult::new(row)));
    if let (Some(answer), Ok(mut cache)) = (&result, vocab.read_cache.lock()) {
        if cache.len() >= CACHE_CAPACITY {
            cache.clear();
        }
        cache.insert(key, answer.clone());
    }
    (result, false)
}

pub fn evaluate(
    base: Base,
    program: &LayerProgram,
    identity: &[bool],
    vocab: &VocabularyWire,
    legacy: bool,
    track_temporary: bool,
) -> Option<ResultRow> {
    let mask = RecipientMask::from_slice(identity);
    evaluate_mask(base, program, &mask, vocab, legacy, track_temporary)
}

fn evaluate_mask(
    base: Base,
    program: &LayerProgram,
    identity: &RecipientMask,
    vocab: &VocabularyWire,
    legacy: bool,
    track_temporary: bool,
) -> Option<ResultRow> {
    let (sorted, cycles) = (if legacy {
        &program.legacy
    } else {
        &program.sorted
    })
    .as_ref()?;
    if identity.len() != program.effects.len() {
        return None;
    }
    let mut skipped = program.absent.clone();
    let mut applied = Vec::new();
    let mut categories = [base.card_types, base.subtypes, base.supertypes, base.colors]
        .map(|values| values.into_iter().collect::<BTreeSet<String>>());
    let mut row: Row = (
        base.zone,
        lower(&categories[0]),
        lower(&categories[1]),
        lower(&categories[2]),
        categories[3]
            .iter()
            .map(|s| s.to_ascii_uppercase())
            .collect(),
        base.phased_out,
    );
    let mut pt = base.pt;
    let mut fragments = base.fragments;
    let mut added_fragment = false;
    let mut controller = base.controller;
    let mut name = base.name;
    let mut text = base.text;
    let mut executable_text = base.executable_text;
    let mut abilities = base.abilities;
    let mut prohibited = BTreeSet::new();
    let mut clear_printed_activations = false;
    let mut clear_intrinsic_activations = false;
    let mut removed_static_activations = BTreeSet::new();
    let mut baseline: Option<Stats> = None;
    let mut uncertain = false;
    let mut base_power = None;
    let mut before_modifier = true;
    let mut memberships = BTreeMap::new();
    for &index in sorted {
        let effect = &program.effects[index];
        if !identity.enabled(index) {
            skipped.push(index);
            continue;
        }
        let (layer, rank, ..) = effect.order;
        if before_modifier && layer == POWER_LAYER && rank >= 2 {
            base_power = pt.0;
            before_modifier = false;
        }
        let controller_value = controller.as_deref().filter(|value| !value.is_empty());
        let owner = base
            .context_owner
            .as_deref()
            .or(controller_value)
            .unwrap_or("unrepresented");
        let active_controller = controller_value.unwrap_or(&base.context_controller);
        let admitted =
            if let Some(anchor) = effect.recipient_anchor.filter(|anchor| *anchor != index) {
                *memberships.get(&anchor)?
            } else {
                let matched = matches(&row, &effect.plan)
                    && effect
                        .owner
                        .as_ref()
                        .is_none_or(|expected| expected == owner)
                    && effect
                        .controller
                        .as_ref()
                        .is_none_or(|expected| expected == active_controller)
                    && !effect
                        .excluded_controllers
                        .iter()
                        .any(|value| value == active_controller)
                    && effect.reference_excluded.as_ref() != Some(&base.reference)
                    && effect.token.is_none_or(|token| token == base.token)
                    && (!effect.controlled_by_nonowner || owner != active_controller);
                if let Some(anchor) = effect.recipient_anchor {
                    memberships.insert(anchor, matched);
                }
                matched
            };
        if !admitted {
            skipped.push(index);
            continue;
        }
        if track_temporary && effect.temporary {
            if layer == POWER_LAYER {
                baseline.get_or_insert(pt);
            } else if layer != ABILITY_LAYER
                || effect.operations.iter().any(|row| row.0 != ADD_ABILITY)
            {
                uncertain = true;
            }
        }
        for (op, field, words, p, t, fragment) in &effect.operations {
            match *op {
                ADD_FRAGMENT => {
                    fragments.push(fragment.clone()?);
                    added_fragment = true;
                }
                REMOVE_FRAGMENT => {
                    let matching = base.fragment_removals.get(&fragment.as_ref()?.1)?;
                    fragments.retain(|(_, id)| !matching.contains(id));
                    if let Some(key) = words.first() {
                        removed_static_activations.insert(key.clone());
                    }
                }
                CLEAR_ABILITIES => {
                    abilities.clear();
                    fragments.clear();
                    clear_printed_activations = true;
                    clear_intrinsic_activations = true;
                }
                SET_BASIC_LAND_TYPES => {
                    if row.1.iter().any(|kind| kind == "land") {
                        categories[1].retain(|term| {
                            !vocab.land_subtypes.contains(&term.to_ascii_lowercase())
                        });
                        categories[1].extend(words.iter().cloned());
                        row.2 = lower(&categories[1]);
                        abilities.clear();
                        fragments.clear();
                        clear_printed_activations = true;
                    }
                }
                ADD_ENCHANTMENT_CREATURE => {
                    categories[0].insert("Creature".into());
                    row.1 = lower(&categories[0]);
                }
                SET_CONTROLLER => controller = Some(words.first()?.clone()),
                SET_NAME => name = words.first()?.clone(),
                REPLACE_TEXT => {
                    text = text.replace(words.first()?, words.get(1)?);
                    executable_text = executable_text.replace(words.first()?, words.get(1)?);
                    clear_printed_activations = true;
                }
                ADD_ABILITY => {
                    let ability = words.first()?;
                    if !prohibited
                        .iter()
                        .any(|term: &String| removes(ability, term, vocab))
                        && !abilities
                            .iter()
                            .any(|existing| existing.eq_ignore_ascii_case(ability))
                    {
                        abilities.push(ability.clone());
                    }
                }
                REMOVE_ABILITY | PROHIBIT_ABILITY | REMOVE_LANDWALK => {
                    let previous = abilities.len();
                    let landwalk = if *op == REMOVE_LANDWALK {
                        abilities
                            .retain(|term| !vocab.landwalk.contains(&term.to_ascii_lowercase()));
                        true
                    } else {
                        let target = words.first()?;
                        let folded = target.to_ascii_lowercase();
                        abilities.retain(|term| !removes(term, target, vocab));
                        let is_landwalk = vocab.landwalk.contains(&folded);
                        if *op == PROHIBIT_ABILITY {
                            prohibited.insert(folded);
                        }
                        is_landwalk
                    };
                    if landwalk
                        && abilities.len() < previous
                        && !abilities.iter().any(|ability| {
                            let folded = ability.to_ascii_lowercase();
                            folded.ends_with("walk") && folded != "landwalk"
                        })
                    {
                        abilities.retain(|term| !term.eq_ignore_ascii_case("landwalk"));
                    }
                }
                SET_CREATURE_SUBTYPE | SET_CREATURE_SUBTYPES | SET_CREATURE_SUBTYPE_SET => {
                    if row
                        .1
                        .iter()
                        .any(|kind| matches!(kind.as_str(), "creature" | "kindred"))
                    {
                        let borg_entry = *op == SET_CREATURE_SUBTYPES
                            && words.len() == 1
                            && words[0].eq_ignore_ascii_case("borg");
                        if borg_entry {
                            let other_types: Vec<String> = row
                                .1
                                .iter()
                                .filter(|kind| !matches!(kind.as_str(), "creature" | "kindred"))
                                .cloned()
                                .collect();
                            categories[1].retain(|term| correlated(term, &other_types, vocab));
                        } else {
                            categories[1].retain(|term| {
                                !vocab.creature_subtypes.contains(&normalized_subtype(term))
                            });
                        }
                        if *op == SET_CREATURE_SUBTYPE_SET {
                            if words.first()? == "all" {
                                categories[1]
                                    .extend(vocab.all_creature_subtypes_title.iter().cloned());
                            }
                        } else {
                            categories[1].extend(words.iter().cloned());
                        }
                        row.2 = lower(&categories[1]);
                    }
                }
                REMOVE_CREATURE | REMOVE_PLANESWALKER => {
                    let removed = if *op == REMOVE_CREATURE {
                        "creature"
                    } else {
                        "planeswalker"
                    };
                    categories[0].retain(|kind| !kind.eq_ignore_ascii_case(removed));
                    row.1 = lower(&categories[0]);
                    if *op == REMOVE_CREATURE && !row.1.iter().any(|kind| kind == "kindred") {
                        categories[1].retain(|subtype| {
                            !vocab
                                .creature_subtypes
                                .contains(&normalized_subtype(subtype))
                        });
                    } else if *op == REMOVE_PLANESWALKER {
                        categories[1].retain(|subtype| {
                            !vocab
                                .planeswalker_subtypes
                                .contains(&subtype.to_ascii_lowercase())
                                || correlated(subtype, &row.1, vocab)
                        });
                    }
                    row.2 = lower(&categories[1]);
                }
                ADD_TYPES | REMOVE_TYPES | SET_TYPES | ADD_COLORS | REMOVE_COLORS | SET_COLORS
                | CLEAR_COLORS => {
                    let field = usize::from(*field);
                    let set = categories.get_mut(field)?;
                    match *op {
                        // CR 205.3d. Check each new term against the types at
                        // this operation, including earlier operations in this layer.
                        SET_TYPES | ADD_TYPES if field == 1 => {
                            if *op == SET_TYPES {
                                set.clear();
                            }
                            set.extend(
                                words
                                    .iter()
                                    .filter(|term| correlated(term, &row.1, vocab))
                                    .cloned(),
                            );
                        }
                        SET_TYPES | SET_COLORS => {
                            set.retain(|word| {
                                *op == SET_TYPES
                                    && field == 0
                                    && (word.eq_ignore_ascii_case("instant")
                                        || word.eq_ignore_ascii_case("sorcery"))
                            });
                            set.extend(words.iter().cloned());
                        }
                        ADD_TYPES | ADD_COLORS => set.extend(words.iter().cloned()),
                        CLEAR_COLORS => set.clear(),
                        REMOVE_TYPES if field == 0 || field == 1 => {
                            set.retain(|term| {
                                !words.iter().any(|value| term.eq_ignore_ascii_case(value))
                            });
                        }
                        _ => set.retain(|term| !words.contains(term)),
                    }
                    match field {
                        0 => {
                            row.1 = lower(set);
                            if matches!(*op, SET_TYPES | REMOVE_TYPES) {
                                categories[1].retain(|term| correlated(term, &row.1, vocab));
                                row.2 = lower(&categories[1]);
                            }
                        }
                        1 => row.2 = lower(set),
                        2 => row.3 = lower(set),
                        3 => row.4 = set.iter().map(|s| s.to_ascii_uppercase()).collect(),
                        _ => return None,
                    }
                }
                SET_POWER | SET_TOUGHNESS | SET_PT | SET_MANA_VALUE_PT | DELTA_PT | SWITCH_PT
                | DEFAULT_PT => {
                    pt = apply_stat(*op, pt, *p, *t, &row.1, base.mana_value)?;
                    if !effect.temporary {
                        if let Some(value) = baseline {
                            if *op != DEFAULT_PT {
                                baseline =
                                    Some(apply_stat(*op, value, *p, *t, &row.1, base.mana_value)?);
                            }
                        }
                    }
                }
                _ => return None,
            }
        }
        applied.push(index);
    }
    if added_fragment {
        fragments.sort_by(|left, right| left.0.cmp(&right.0));
    }
    let temporary = match baseline {
        None => None,
        Some(_) if uncertain => Some((None, None)),
        Some((p, t)) => Some((subtract(pt.0, p)?, subtract(pt.1, t)?)),
    };
    let [types, subtypes, supertypes, colors] = categories.map(|set| set.into_iter().collect());
    Some((
        (types, subtypes, supertypes, colors),
        pt,
        fragments.into_iter().map(|f| f.1).collect(),
        (applied, skipped, cycles.clone()),
        if before_modifier { pt.0 } else { base_power },
        temporary,
        (
            name,
            controller,
            text,
            executable_text,
            abilities,
            prohibited.into_iter().collect(),
            clear_printed_activations,
            clear_intrinsic_activations,
            removed_static_activations.into_iter().collect(),
        ),
        added_fragment,
    ))
}

fn removes(ability: &str, requested: &str, vocab: &VocabularyWire) -> bool {
    ability.eq_ignore_ascii_case(requested)
        || (requested.eq_ignore_ascii_case("hexproof")
            && vocab.hexproof.contains(&ability.to_ascii_lowercase()))
}

fn normalized_subtype(value: &str) -> String {
    value
        .split_ascii_whitespace()
        .map(str::to_ascii_lowercase)
        .collect::<Vec<_>>()
        .join(" ")
}

fn correlated(term: &str, types: &[String], vocab: &VocabularyWire) -> bool {
    let lower = term.to_ascii_lowercase();
    types.iter().any(|kind| {
        vocab
            .correlated
            .get(kind)
            .is_some_and(|words| words.contains(&lower))
    })
}

fn subtract(value: Option<i64>, baseline: Option<i64>) -> Option<Option<i64>> {
    match (value, baseline) {
        (Some(value), Some(baseline)) => Some(Some(value.checked_sub(baseline)?)),
        _ => Some(None),
    }
}

#[cfg(feature = "python")]
#[pymethods]
impl Vocabulary {
    #[new]
    fn from_python(wire: VocabularyWire) -> Self {
        Self::new(wire)
    }
}

#[cfg(feature = "python")]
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
            return Err(pyo3::exceptions::PyValueError::new_err(
                "Each continuous effect requires one recipient scope",
            ));
        }
        let mut program = Self::new(effects, presorted);
        program.recipients = recipients.map(EffectRecipients::prepare);
        Ok(program)
    }
}

fn apply_stat(
    operation: u8,
    value: Stats,
    power: i64,
    toughness: i64,
    types: &[String],
    mana_value: Option<i64>,
) -> Option<Stats> {
    let name = match operation {
        SET_POWER => "set_power",
        SET_TOUGHNESS => "set_toughness",
        SET_PT => "set_power_toughness",
        SET_MANA_VALUE_PT => "set_power_toughness_to_mana_value",
        DELTA_PT => "modify_power_toughness",
        SWITCH_PT => "switch_power_toughness",
        DEFAULT_PT => "default_creature_stats",
        _ => return None,
    };
    stat_operations::stat(
        stat_operations::operation_code(name)?,
        value,
        power,
        toughness,
        types.iter().any(|value| value == "creature"),
        mana_value,
    )
}
