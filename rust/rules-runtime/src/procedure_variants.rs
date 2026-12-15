//! Compose complete private and public library procedures without changing their owners.

use pyo3::exceptions::{PyNameError, PyOverflowError};
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyList, PySlice, PyString, PyTuple};

const IGNORE_CASE: i32 = 2;
const GRAVEYARD_TYPES: &str = "an instant card and a sorcery card are in your graveyard";
const GRAVEYARD_TYPES_ALIAS: &str = "there is an instant card and a sorcery card in your graveyard";
const SHARED_TAIL: &str = concat!(
    r"(?P<normal>(?:Search your library for|Look at the top) [^.]+)\. If (?P<condition>[^.]+), ",
    r"(?P<alternative>(?:instead )?(?:search your library for|look at the top) [^.]+)\. (?P<tail>.+\.)",
);

type Object<'py> = Bound<'py, PyAny>;

struct Host<'a, 'py> {
    namespace: &'a Bound<'py, PyDict>,
    count_pattern: String,
}

impl<'a, 'py> Host<'a, 'py> {
    fn new(namespace: &'a Bound<'py, PyDict>) -> PyResult<Self> {
        let count_pattern = namespace
            .get_item("FIXED_COUNT_PATTERN")?
            .ok_or_else(|| PyNameError::new_err("name 'FIXED_COUNT_PATTERN' is not defined"))?
            .extract()?;
        Ok(Self {
            namespace,
            count_pattern,
        })
    }

    fn py(&self) -> Python<'py> {
        self.namespace.py()
    }

    fn get(&self, name: &str) -> PyResult<Object<'py>> {
        self.namespace
            .get_item(name)?
            .ok_or_else(|| PyNameError::new_err(format!("name '{name}' is not defined")))
    }

    fn number(&self) -> String {
        format!("(?:a|an|{})", self.count_pattern)
    }

    fn search_head(&self) -> String {
        format!(
            r"Search your library for (?P<optional>up to )?(?P<count>{}) (?:(?P<quality>.+?) )?cards?",
            self.number()
        )
    }

    fn look_head(&self) -> String {
        format!(
            r"Look at the top (?P<count>{}) cards? of your library",
            self.number()
        )
    }

    fn matched(
        &self,
        pattern: &str,
        text: &Object<'py>,
        prefix: bool,
    ) -> PyResult<Option<Object<'py>>> {
        let method = if prefix { "match" } else { "fullmatch" };
        let compiled = self.get("_regex_compile")?.call1((pattern, IGNORE_CASE))?;
        let matched = compiled.call_method1(method, (text,))?;
        Ok((!matched.is_none()).then_some(matched))
    }

    fn variant(
        &self,
        normal: impl IntoPyObject<'py>,
        alternative: impl IntoPyObject<'py>,
        condition: impl IntoPyObject<'py>,
    ) -> PyResult<Object<'py>> {
        self.get("LiteralProcedureVariant")?
            .call1((normal, alternative, condition))
    }
}

fn normalize<'py>(text: &Object<'py>) -> PyResult<Object<'py>> {
    let words = text.call_method0("strip")?.call_method0("split")?;
    PyString::new(text.py(), " ").call_method1("join", (words,))
}

fn folded(text: &Object<'_>) -> PyResult<String> {
    text.call_method0("casefold")?.extract()
}

fn suffix<'py>(text: &Object<'py>, from: isize) -> PyResult<Object<'py>> {
    let len = isize::try_from(text.len()?)
        .map_err(|_| PyOverflowError::new_err("Procedure source span is too large"))?;
    text.get_item(PySlice::new(text.py(), from, len, 1))
}

fn literal<'py>(
    host: &Host<'_, 'py>,
    head: &Object<'py>,
    tail: &Object<'py>,
) -> PyResult<Option<String>> {
    if let Some(search) = host.matched(&host.search_head(), head, false)? {
        let count = host
            .get("fixed_number")?
            .call1((search.get_item("count")?,))?;
        let (pattern, replacement) = if count.eq(1)? {
            (r"\b(?:them|those cards)\b", "it")
        } else {
            (r"\b(?:it|that card)\b", "them")
        };
        let args = PyDict::new(host.py());
        args.set_item("flags", IGNORE_CASE)?;
        let modified = host
            .get("_regex_sub")?
            .call((pattern, replacement, tail), Some(&args))?;
        let sentence: String = modified.extract()?;
        let head: String = head.extract()?;
        let tail_folded = folded(&modified)?;
        if tail_folded.starts_with("reveal ") || tail_folded.starts_with("put ") {
            let mut chars = sentence.chars();
            if let Some(first) = chars.next() {
                return Ok(Some(format!(
                    "{head}, {}{}",
                    first.to_lowercase(),
                    chars.as_str()
                )));
            }
        }
        return Ok(Some(format!("{head}{sentence}")));
    }
    if host.matched(&host.look_head(), head, false)?.is_some() {
        return Ok(Some(format!(
            "{}. {}",
            head.extract::<String>()?,
            tail.extract::<String>()?
        )));
    }
    Ok(None)
}

fn count_only<'py>(host: &Host<'_, 'py>, matched: &Object<'py>) -> PyResult<Option<Object<'py>>> {
    let normal = matched.get_item("normal")?;
    let alternative = matched.get_item("alternative")?;
    let search = host.search_head();
    let Some(head) = host.matched(&search, &normal, true)? else {
        return Ok(None);
    };
    if host.matched(&search, &alternative, false)?.is_none() {
        return Ok(None);
    }
    let count = host.get("fixed_number")?;
    if !count
        .call1((head.get_item("count")?,))?
        .eq(count.call1((matched.get_item("old")?,))?)?
    {
        return Ok(None);
    }
    let mut tail = suffix(&normal, head.call_method0("end")?.extract()?)?;
    let tail_text: String = tail.extract()?;
    if tail_text.starts_with(", ") {
        tail = suffix(&tail, 2)?;
    } else if !tail_text.starts_with(". ") {
        return Ok(None);
    }
    let Some(complete) = literal(host, &alternative, &tail)? else {
        return Ok(None);
    };
    Ok(Some(host.variant(
        normal,
        complete,
        matched.get_item("condition")?,
    )?))
}

fn shared_tail<'py>(host: &Host<'_, 'py>, matched: &Object<'py>) -> PyResult<Option<Object<'py>>> {
    let normal = matched.get_item("normal")?;
    let alternate = matched.get_item("alternative")?;
    let tail = matched.get_item("tail")?;
    let lower = folded(&alternate)?;
    let leading = lower.starts_with("instead ");
    let trailing = lower.ends_with(" instead");
    if leading == trailing {
        return Ok(None);
    }
    let alternate = if leading {
        suffix(&alternate, 8)?
    } else {
        let len = isize::try_from(alternate.len()?)
            .map_err(|_| PyOverflowError::new_err("Procedure source span is too large"))?;
        alternate.get_item(PySlice::new(host.py(), 0, len - 8, 1))?
    };
    let look = host.look_head();
    if host.matched(&look, &normal, false)?.is_some()
        != host.matched(&look, &alternate, false)?.is_some()
    {
        return Ok(None);
    }
    let normal = literal(host, &normal, &tail)?;
    let alternate = literal(host, &alternate, &tail)?;
    if let (Some(normal), Some(alternate)) = (normal, alternate) {
        return Ok(Some(host.variant(
            normal,
            alternate,
            matched.get_item("condition")?,
        )?));
    }
    Ok(None)
}

#[pyfunction]
fn literal_library_procedure<'py>(
    text: &Object<'py>,
    namespace: &Bound<'py, PyDict>,
) -> PyResult<Option<Object<'py>>> {
    let host = Host::new(namespace)?;
    let material = normalize(text)?;
    let count = format!(
        concat!(
            r"(?P<normal>Search your library for .+\.) If (?P<condition>[^.]+), ",
            r"(?P<alternative>search your library for [^.]+) instead of (?P<old>{})\."
        ),
        host.number()
    );
    if let Some(matched) = host.matched(&count, &material, false)? {
        return count_only(&host, &matched);
    }
    if let Some(matched) = host.matched(SHARED_TAIL, &material, false)? {
        return shared_tail(&host, &matched);
    }
    Ok(None)
}

fn private_take_override<'py>(
    host: &Host<'_, 'py>,
    text: &Object<'py>,
) -> PyResult<Option<Object<'py>>> {
    let number = &host.count_pattern;
    let pattern = format!(
        concat!(
            r"(?P<head>Look at the top (?:{number}) cards of your library)\. ",
            r"Put (?P<normal>{number}) of (?:them|those cards) into your hand ",
            r"(?P<remainder>and the rest on the bottom of your library in (?:any|a random) order)\. ",
            r"If (?P<condition>[^.,]+), instead ",
            r"put (?P<alternative>{number}) of (?:them|those cards) into your hand (?P=remainder)\."
        ),
        number = number
    );
    let Some(matched) = host.matched(&pattern, &normalize(text)?, false)? else {
        return Ok(None);
    };
    let condition = folded(&matched.get_item("condition")?)?;
    if !matches!(condition.as_str(), GRAVEYARD_TYPES | GRAVEYARD_TYPES_ALIAS) {
        return Ok(None);
    }
    let amount = host.get("fixed_number")?;
    let normal = matched.get_item("normal")?;
    let alternate = matched.get_item("alternative")?;
    if amount.call1((&normal,))?.eq(amount.call1((&alternate,))?)? {
        return Ok(None);
    }
    let head: String = matched.get_item("head")?.extract()?;
    let remainder: String = matched.get_item("remainder")?.extract()?;
    let body = |count| format!("{head}. Put {count} of them into your hand {remainder}.");
    Ok(Some(host.variant(
        body(normal.extract::<String>()?),
        body(alternate.extract::<String>()?),
        GRAVEYARD_TYPES,
    )?))
}

fn private_take_all_override<'py>(
    host: &Host<'_, 'py>,
    text: &Object<'py>,
) -> PyResult<Option<Object<'py>>> {
    let number = &host.count_pattern;
    let pattern = format!(
        concat!(
            r"(?P<normal>(?P<head>Look at the top (?:{number}) cards of your library)\. ",
            r"Put (?:{number}) of (?:them|those cards) into your hand ",
            r"and the rest on the bottom of your library in any order\.) ",
            r"If (?P<condition>there are (?:{number}) or more Lesson cards in your graveyard), ",
            r"Put each of those cards into your hand instead\."
        ),
        number = number,
    );
    let normalized = normalize(text)?;
    let Some(matched) = host.matched(&pattern, &normalized, false)? else {
        return Ok(None);
    };
    let head: String = matched.get_item("head")?.extract()?;
    let alternative = format!("{head}. Put each of those cards into your hand.");
    Ok(Some(host.variant(
        matched.get_item("normal")?,
        alternative,
        matched.get_item("condition")?,
    )?))
}

#[pyfunction]
fn native_private_library_take_all_result(text: &str) -> bool {
    text.eq_ignore_ascii_case("Put each of those cards into your hand.")
}

#[pyfunction]
fn compile_library_procedure_branches<'py>(
    variant: &Object<'py>,
    compile_component: &Object<'py>,
    namespace: &Bound<'py, PyDict>,
) -> PyResult<Option<(Object<'py>, Object<'py>)>> {
    let host = Host::new(namespace)?;
    let normal = compile_component.call1((variant.getattr("normal")?,))?;
    let alternate = compile_component.call1((variant.getattr("alternative")?,))?;
    for branch in [&normal, &alternate] {
        if !branch.get_item(0)?.is_truthy()? {
            return Ok(None);
        }
        let effects = branch.get_item(1)?;
        if effects.len()? != 1 || !branch.get_item(2)?.is_none() {
            return Ok(None);
        }
        let operation = effects.get_item(0)?.call_method1("get", ("op",))?;
        if (!operation.eq("search")? && !operation.eq("fixed_library_selection")?)
            || !host
                .get("cast_fact_result_is_fixed")?
                .call1((effects, branch.get_item(3)?))?
                .is_truthy()?
        {
            return Ok(None);
        }
    }
    Ok(Some((normal, alternate)))
}

#[pyfunction]
fn expand_library_procedure(variant: &Object<'_>) -> PyResult<String> {
    let normal: String = variant.getattr("normal")?.extract()?;
    let alternative: String = variant.getattr("alternative")?.extract()?;
    let condition: String = variant.getattr("condition")?.extract()?;
    Ok(format!(
        "{normal} If {condition}, {} instead.",
        alternative.trim_end_matches('.')
    ))
}

#[pyfunction]
fn public_library_procedure<'py>(
    text: &Object<'py>,
    source_name: &Object<'py>,
    compile_component: &Object<'py>,
    namespace: &Bound<'py, PyDict>,
) -> PyResult<Option<Object<'py>>> {
    let host = Host::new(namespace)?;
    let py = host.py();
    let variant = match private_take_override(&host, text)? {
        Some(variant) => variant,
        None => match private_take_all_override(&host, text)? {
            Some(variant) => variant,
            None => host.get("literal_procedure_variant")?.call1((text,))?,
        },
    };
    if variant.is_none() {
        return Ok(None);
    }
    let args = PyDict::new(py);
    args.set_item("source_name", source_name)?;
    let condition = host
        .get("fixed_public_state_condition")?
        .call((variant.getattr("condition")?,), Some(&args))?;
    if condition.is_none()
        || !host
            .get("resolution_condition_is_closed")?
            .call1((&condition,))?
            .is_truthy()?
    {
        return Ok(None);
    }
    let branches = host
        .get("compiled_procedure_branches")?
        .call1((variant, compile_component))?;
    if branches.is_none() {
        return Ok(None);
    }
    let normal = branches.get_item(0)?;
    let alternate = branches.get_item(1)?;
    let copy_branches = |branch: &Object<'py>| -> PyResult<_> {
        let list = py.get_type::<PyList>().call1((branch.get_item(1)?,))?;
        host.get("deepcopy")?.call1((list,))
    };
    let list = py.get_type::<PyList>();
    let wrapper = PyDict::new(py);
    wrapper.set_item("op", "apply_if_public_condition")?;
    wrapper.set_item("schema_version", 3)?;
    wrapper.set_item("player", "$controller")?;
    wrapper.set_item("condition", condition.call_method0("to_dict")?)?;
    wrapper.set_item("effects", copy_branches(&alternate)?)?;
    wrapper.set_item("mechanic_ids", list.call1((alternate.get_item(3)?,))?)?;
    wrapper.set_item("otherwise_effects", copy_branches(&normal)?)?;
    wrapper.set_item(
        "otherwise_mechanic_ids",
        list.call1((normal.get_item(3)?,))?,
    )?;
    wrapper.set_item("prefix_mechanic_ids", PyList::empty(py))?;
    let mechanics = PyDict::new(py);
    mechanics.set_item(host.get("RESOLUTION_CONDITION_MECHANIC")?, py.None())?;
    for branch in [normal, alternate] {
        for term in branch.get_item(3)?.try_iter()? {
            mechanics.set_item(term?, py.None())?;
        }
    }
    let values = [
        PyString::new(py, "fixed-public-self-replacement-v1").into_any(),
        PyTuple::new(py, [wrapper])?.into_any(),
        py.None().into_bound(py),
        PyTuple::new(py, mechanics.keys().iter())?.into_any(),
    ];
    Ok(Some(PyTuple::new(py, values)?.into_any()))
}

#[pyfunction]
fn native_private_creature_entry_counter_text(text: &str) -> bool {
    text.eq_ignore_ascii_case(concat!(
        "Look at the top seven cards of your library. ",
        "You may put a creature card from among them onto the battlefield. ",
        "If that card has mana value 3 or less, it enters with three additional +1/+1 counters on it. ",
        "Put the rest on the bottom of your library in a random order."
    ))
}

#[pyfunction]
fn native_qualified_library_entry_counter_count(value: u64, limit: u64, counters: u64) -> u64 {
    if value <= limit { counters } else { 0 }
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(literal_library_procedure, module)?)?;
    module.add_function(wrap_pyfunction!(
        compile_library_procedure_branches,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(expand_library_procedure, module)?)?;
    module.add_function(wrap_pyfunction!(public_library_procedure, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_private_library_take_all_result,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_private_creature_entry_counter_text,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_qualified_library_entry_counter_count,
        module
    )?)?;
    Ok(())
}
