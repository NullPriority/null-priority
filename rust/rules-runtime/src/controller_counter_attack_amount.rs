//! Closed grouped-attack quantity and existing land-animation instruction routing.

use pyo3::exceptions::{PyNameError, PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyInt, PyList, PySet, PyString, PyTuple};

const COUNTER_KIND: &str = "controller_public_counter_count";
const COUNTER_CAPABILITY: &str = "quantity_expression.controller_public_counter_count";
const ANIMATION: &str = "earthbend_land";
const ANIMATION_CAPABILITY: &str = "keyword_action.earthbend";
const TARGET_REF: &str = "$target.0";
const GROUP_TARGETS: [&str; 2] = ["$target_group.target_0.0", "$target_group.target_1.0"];
const QUERY: &str =
    r"(?:you )?earthbend X, where X is (?P<twice>twice )?the number of (?P<subject>.+?)\.?";
const FIXED: &str = r"(?:you )?earthbend (?P<amount>0|[1-9][0-9]*)\.?";
const LINKED_UNTAP: &str = r"(?P<action>.+), then untap that land\.?";
const SEARCH: &str =
    "Search your library for a basic land card, put it onto the battlefield tapped, then shuffle.";

type Object<'py> = Bound<'py, PyAny>;
type Namespace<'py> = Bound<'py, PyDict>;

struct Host<'a, 'py>(&'a Namespace<'py>);

impl<'py> Host<'_, 'py> {
    fn py(&self) -> Python<'py> {
        self.0.py()
    }
    fn get(&self, name: &str) -> PyResult<Object<'py>> {
        self.0
            .get_item(name)?
            .ok_or_else(|| PyNameError::new_err(format!("name '{name}' is not defined")))
    }
    fn pattern(&self, pattern: &str, text: &Object<'py>) -> PyResult<Option<Object<'py>>> {
        let result = self
            .get("_regex_compile")?
            .call1((pattern, 2))?
            .call_method1("fullmatch", (text,))?;
        Ok((!result.is_none()).then_some(result))
    }
}

macro_rules! wire {
    ($py:expr, $($key:literal=>$value:expr),* $(,)?) => {{
        let result=PyDict::new($py); $(result.set_item($key,$value)?;)* result
    }};
}

fn invalid(message: &str) -> PyErr {
    PyValueError::new_err(message.to_owned())
}
fn option<'py>(value: &Object<'py>, key: &str) -> PyResult<Object<'py>> {
    value.call_method1("get", (key,))
}
fn int(value: &Object<'_>) -> bool {
    value.is_exact_instance_of::<PyInt>()
}
fn exact_true(value: &Object<'_>) -> PyResult<bool> {
    Ok(value.is_exact_instance_of::<PyBool>() && value.is_truthy()?)
}
fn mapping(value: &Object<'_>) -> PyResult<bool> {
    value.is_instance(&value.py().import("collections.abc")?.getattr("Mapping")?)
}
fn fields(value: &Object<'_>, expected: &[&str]) -> PyResult<bool> {
    if !mapping(value)? {
        return Ok(false);
    }
    let keys = value.py().get_type::<PySet>().call1((value,))?;
    if keys.len()? != expected.len() {
        return Ok(false);
    }
    for key in expected {
        if !keys.contains(key)? {
            return Ok(false);
        }
    }
    Ok(true)
}

fn folded(value: &Object<'_>) -> PyResult<String> {
    value.call_method0("casefold")?.extract()
}
fn normalized<'py>(value: &Object<'py>) -> PyResult<Object<'py>> {
    PyString::new(value.py(), " ").call_method1("join", (value.call_method0("split")?,))
}

fn tuple<'py>(values: &Object<'py>) -> PyResult<Vec<Object<'py>>> {
    values.try_iter()?.collect()
}

fn known_counter(name: &str) -> bool {
    matches!(name, "energy" | "experience" | "poison" | "rad")
}

struct CounterAmount<'py> {
    counter: Object<'py>,
    coefficient: Object<'py>,
}

impl<'py> CounterAmount<'py> {
    fn validate(&self) -> PyResult<()> {
        if !self.counter.is_exact_instance_of::<PyString>()
            || !known_counter(self.counter.cast::<PyString>()?.to_str()?)
        {
            return Err(invalid(
                "The controller amount requires a supported public player counter kind",
            ));
        }
        if !int(&self.coefficient) || (!self.coefficient.eq(1)? && !self.coefficient.eq(2)?) {
            return Err(invalid(
                "The controller counter amount coefficient must be one or two",
            ));
        }
        Ok(())
    }
    fn from(value: &Object<'py>) -> PyResult<Self> {
        if !fields(value, &["kind", "schema_version", "counter", "coefficient"])?
            || !value.get_item("kind")?.eq(COUNTER_KIND)?
        {
            return Err(invalid("Malformed controller public counter amount"));
        }
        let version = value.get_item("schema_version")?;
        if !int(&version) || !version.eq(1)? {
            return Err(invalid(
                "Unsupported controller public counter amount version",
            ));
        }
        let result = Self {
            counter: value.get_item("counter")?,
            coefficient: value.get_item("coefficient")?,
        };
        result.validate()?;
        Ok(result)
    }
}

fn counter_amount<'py>(
    py: Python<'py>,
    name: &str,
    coefficient: u8,
) -> PyResult<Option<Namespace<'py>>> {
    if !known_counter(name) || !matches!(coefficient, 1 | 2) {
        return Ok(None);
    }
    Ok(Some(
        wire!(py,"kind"=>COUNTER_KIND,"schema_version"=>1,"counter"=>name,"coefficient"=>coefficient),
    ))
}

#[pyfunction]
fn controller_counter_attack_condition(py: Python<'_>) -> PyResult<Namespace<'_>> {
    Ok(wire!(py,"field"=>"controller","op"=>"eq","value"=>"$source.controller"))
}

fn animation<'py>(
    py: Python<'py>,
    target: impl IntoPyObject<'py>,
    amount: impl IntoPyObject<'py>,
) -> PyResult<Namespace<'py>> {
    Ok(wire!(py,"op"=>ANIMATION,"target"=>target,"amount"=>amount))
}

fn cap_tuple<'py>(py: Python<'py>, values: Vec<Object<'py>>) -> PyResult<Bound<'py, PyTuple>> {
    PyTuple::new(py, values)
}

fn symbolic_caps<'py>(py: Python<'py>, names: &[&str]) -> PyResult<Bound<'py, PyTuple>> {
    PyTuple::new(py, names)
}

fn resolved_caps<'py>(
    py: Python<'py>,
    groups: &[Vec<Object<'py>>],
) -> PyResult<Bound<'py, PyTuple>> {
    let builtins = py.import("builtins")?;
    let distinct = PySet::empty(py)?;
    for group in groups {
        for value in group {
            distinct.add(value)?;
        }
    }
    cap_tuple(py, tuple(&builtins.getattr("sorted")?.call1((distinct,))?)?)
}

fn host_schema<'py>(host: &Host<'_, 'py>, name: &str) -> PyResult<Object<'py>> {
    host.get(name)?.call0()
}

#[pyfunction]
fn native_earthbend_schema<'py>(namespace: &Namespace<'py>) -> PyResult<Object<'py>> {
    Host(namespace)
        .get("direct_permanent_target_spec")?
        .call1(("target land you control",))?
        .call_method0("to_target_schema")
}

#[pyfunction]
fn native_grouped_earthbend_schema<'py>(namespace: &Namespace<'py>) -> PyResult<Namespace<'py>> {
    let py = namespace.py();
    let groups = PyList::empty(py);
    for index in 0..2 {
        let group = wire!(py,"id"=>format!("target_{index}"));
        group.call_method1("update", (native_earthbend_schema(namespace)?,))?;
        groups.append(group)?;
    }
    Ok(wire!(py,"groups"=>groups))
}

#[pyfunction]
fn native_earthbend_search<'py>(namespace: &Namespace<'py>) -> PyResult<Option<Object<'py>>> {
    let factory = Host(namespace).get("_fixed_library_search_effect_template")?;
    let value = factory.call1((SEARCH,))?;
    if value.is_none() {
        return Ok(None);
    }
    Ok(Some(value.call_method0("compiled")?))
}

fn compiler_output<'py>(
    py: Python<'py>,
    template: &str,
    effects: Vec<Object<'py>>,
    schema: Object<'py>,
    mechanics: Bound<'py, PyTuple>,
) -> PyResult<Object<'py>> {
    Ok(PyTuple::new(
        py,
        [
            PyString::new(py, template).into_any(),
            PyTuple::new(py, effects)?.into_any(),
            schema,
            mechanics.into_any(),
        ],
    )?
    .into_any())
}

fn repeated<'py>(host: &Host<'_, 'py>, matched: &Object<'py>) -> PyResult<Option<Object<'py>>> {
    let py = host.py();
    let mut effects = Vec::new();
    for (name, reference) in ["first", "second"].into_iter().zip(GROUP_TARGETS) {
        let value = py.get_type::<PyInt>().call1((matched.get_item(name)?,))?;
        effects.push(animation(py, reference, value)?.into_any());
    }
    let mechanic = host.get("EARTHBEND_MECHANIC")?;
    let mut mechanics = vec![mechanic, PyString::new(py, "cr-115-targets").into_any()];
    let life = matched.get_item("life")?;
    if !life.is_none() {
        let amount = host.get("fixed_number")?.call1((life,))?;
        if !int(&amount) || amount.lt(1)? {
            return Ok(None);
        }
        effects.push(wire!(py,"op"=>"life","player"=>"$controller","delta"=>amount).into_any());
        mechanics.push(PyString::new(py, "cr-119-life").into_any());
    }
    Ok(Some(compiler_output(
        py,
        "repeated-earthbend-v1",
        effects,
        host_schema(host, "repeated_earthbend_target_schema")?,
        cap_tuple(py, mechanics)?,
    )?))
}

#[pyfunction]
fn native_earthbend_template<'py>(
    text: &Object<'py>,
    name: &Object<'py>,
    namespace: &Namespace<'py>,
) -> PyResult<Option<Object<'py>>> {
    let host = Host(namespace);
    let py = host.py();
    let material = normalized(text)?;
    let life: String = host.get("FIXED_COUNT_PATTERN")?.extract()?;
    let twice=format!(r"(?:you )?earthbend (?P<first>0|[1-9][0-9]*), then earthbend (?P<second>0|[1-9][0-9]*)(?:\. You gain (?P<life>{life}) life)?\.?").trim_end().to_owned();
    if let Some(result) = host.pattern(&twice, &material)? {
        return repeated(&host, &result);
    }
    let untap = host.pattern(LINKED_UNTAP, &material)?;
    let action = if let Some(untap) = &untap {
        untap.get_item("action")?
    } else {
        material
    };
    let escaped: String = host.get("_regex_escape")?.call1((SEARCH,))?.extract()?;
    let search = host.pattern(
        &format!(r"(?P<action>Earthbend (?:0|[1-9][0-9]*))\. Then {escaped}"),
        &action,
    )?;
    let action = if let Some(search) = &search {
        search.get_item("action")?
    } else {
        action
    };
    let amount = if let Some(result) = host.pattern(FIXED, &action)? {
        py.get_type::<PyInt>()
            .call1((result.get_item("amount")?,))?
    } else if let Some(result) = host.pattern(QUERY, &action)? {
        let args = wire!(py,"source_name"=>name);
        let quantity = host
            .get("resolution_quantity")?
            .call((result.get_item("subject")?,), Some(&args))?;
        if quantity.is_none() {
            return Ok(None);
        }
        let arguments =
            wire!(py,"coefficient"=>if result.get_item("twice")?.is_truthy()? {2} else {1});
        match host
            .get("PublicQueryAmountSpec")?
            .call((quantity,), Some(&arguments))
            .and_then(|value| value.call_method0("to_dict"))
        {
            Ok(amount) => amount,
            Err(error) if error.is_instance_of::<PyValueError>(py) => return Ok(None),
            Err(error) => return Err(error),
        }
    } else {
        return Ok(None);
    };
    let mut effects = vec![animation(py, TARGET_REF, amount)?.into_any()];
    let mut mechanics = vec![
        host.get("EARTHBEND_MECHANIC")?,
        PyString::new(py, "cr-115-targets").into_any(),
    ];
    if untap.is_some() {
        effects.push(wire!(py,"op"=>"untap","card"=>TARGET_REF).into_any());
        mechanics.push(PyString::new(py, "tap-and-untap").into_any());
    }
    let mut template = "targeted-earthbend-v1";
    if search.is_some() {
        let value = host_schema(&host, "earthbend_tapped_basic_search")?;
        if value.is_none() {
            return Ok(None);
        }
        effects.extend(tuple(&value.get_item(1)?)?);
        mechanics.extend(tuple(&value.get_item(3)?)?);
        template = "earthbend-then-basic-land-search-v1";
    }
    Ok(Some(compiler_output(
        py,
        template,
        effects,
        host_schema(&host, "earthbend_target_schema")?,
        cap_tuple(py, mechanics)?,
    )?))
}

#[pyfunction]
fn native_controller_attack_earthbend<'py>(
    binding: &Object<'py>,
    body: &Object<'py>,
    namespace: &Namespace<'py>,
) -> PyResult<Option<Object<'py>>> {
    let host = Host(namespace);
    let py = host.py();
    if !binding
        .getattr("event")?
        .getattr("value")?
        .eq("creature.attacks")?
        || !binding.getattr("variant")?.eq("controller_attack_batch")?
        || !binding.getattr("active_zone")?.eq("battlefield")?
        || !binding
            .getattr("event_condition")?
            .eq(controller_counter_attack_condition(py)?)?
        || !body.eq(binding.getattr("body")?)?
    {
        return Ok(None);
    }
    let Some(query) = host.pattern(QUERY, &normalized(body)?)? else {
        return Ok(None);
    };
    let Some(matched) = host.pattern(
        r"(?P<counter>[a-z]+) counters you have",
        &query.get_item("subject")?,
    )?
    else {
        return Ok(None);
    };
    let multiplier = if query.get_item("twice")?.is_truthy()? {
        2
    } else {
        1
    };
    let Some(amount) = counter_amount(py, &folded(&matched.get_item("counter")?)?, multiplier)?
    else {
        return Ok(None);
    };
    let mechanics = cap_tuple(
        py,
        vec![
            host.get("EARTHBEND_MECHANIC")?,
            PyString::new(py, "cr-115-targets").into_any(),
        ],
    )?;
    Ok(Some(compiler_output(
        py,
        "earthbend-controller-public-counter-count-v1",
        vec![animation(py, TARGET_REF, amount)?.into_any()],
        host_schema(&host, "earthbend_target_schema")?,
        mechanics,
    )?))
}

fn animation_descriptors<'py>(
    host: &Host<'_, 'py>,
    effect: &Object<'py>,
) -> PyResult<Bound<'py, PyTuple>> {
    let py = host.py();
    if !mapping(effect)? {
        return Err(invalid("Earthbend instructions must be objects"));
    }
    let operation = option(effect, "op")?;
    if operation.eq(host.get("EARTHBEND_FINISH_OPERATION")?)?
        || operation.eq(host.get("EARTHBEND_RETURN_OPERATION")?)?
    {
        return Err(invalid(
            "Earthbend continuations require committed game events",
        ));
    }
    if !operation.eq(ANIMATION)? {
        return Ok(PyTuple::empty(py));
    }
    if !fields(effect, &["op", "target", "amount"])? {
        return Err(invalid("Earthbend requires its one announced land target"));
    }
    let target = effect.get_item("target")?;
    if !target.eq(TARGET_REF)? && !target.eq(GROUP_TARGETS[0])? && !target.eq(GROUP_TARGETS[1])? {
        return Err(invalid("Earthbend requires its one announced land target"));
    }
    let amount = effect.get_item("amount")?;
    if int(&amount) && amount.ge(0)? {
        return symbolic_caps(py, &[ANIMATION_CAPABILITY]);
    }
    if mapping(&amount)? && option(&amount, "kind")?.eq(COUNTER_KIND)? {
        if !target.eq(TARGET_REF)? {
            return Err(invalid(
                "The controller counter amount requires one ordinary Earthbend target",
            ));
        }
        CounterAmount::from(&amount)?;
        return symbolic_caps(py, &[ANIMATION_CAPABILITY, COUNTER_CAPABILITY]);
    }
    let spec = host
        .get("PublicQueryAmountSpec")?
        .call_method1("from_dict", (amount,))?;
    let coefficient = spec.getattr("coefficient")?;
    if !spec.getattr("schema_version")?.eq(1)? || (!coefficient.eq(1)? && !coefficient.eq(2)?) {
        return Err(invalid(
            "Earthbend requires an independently resolved nonnegative quantity",
        ));
    }
    cap_tuple(
        py,
        vec![
            PyString::new(py, ANIMATION_CAPABILITY).into_any(),
            host.get("PUBLIC_QUERY_AMOUNT_CAPABILITY")?,
        ],
    )
}

#[pyfunction]
fn native_earthbend_descriptor<'py>(
    effect: &Object<'py>,
    namespace: &Namespace<'py>,
) -> PyResult<Bound<'py, PyTuple>> {
    animation_descriptors(&Host(namespace), effect)
}

fn recognize<'py>(
    py: Python<'py>,
    result: PyResult<Bound<'py, PyTuple>>,
) -> PyResult<Bound<'py, PyTuple>> {
    match result {
        Err(error)
            if error.is_instance_of::<PyTypeError>(py)
                || error.is_instance_of::<PyValueError>(py) =>
        {
            Ok(PyTuple::empty(py))
        }
        other => other,
    }
}

fn typed_result<'py>(
    host: &Host<'_, 'py>,
    owner: &str,
    effects: &[Object<'py>],
    target: &Object<'py>,
    mechanics: &Object<'py>,
) -> PyResult<Vec<Object<'py>>> {
    let options = wire!(host.py(),"effects"=>PyTuple::new(host.py(),effects)? ,"target_schema"=>target,"mechanic_ids"=>mechanics);
    tuple(&host.get(owner)?.call((), Some(&options))?)
}

fn repeated_schema_caps<'py>(
    host: &Host<'_, 'py>,
    effects: &[Object<'py>],
    mechanics: &Object<'py>,
) -> PyResult<Bound<'py, PyTuple>> {
    let py = host.py();
    if !(2..=3).contains(&effects.len()) {
        return Ok(PyTuple::empty(py));
    }
    let mut deps = vec![vec![
        PyString::new(py, "target.revalidate_resolution").into_any(),
    ]];
    for (effect, target) in effects.iter().zip(GROUP_TARGETS) {
        if !option(effect, "target")?.eq(target)? || !int(&option(effect, "amount")?) {
            return Ok(PyTuple::empty(py));
        }
        let required = animation_descriptors(host, effect)?;
        if required.is_empty() {
            return Ok(PyTuple::empty(py));
        }
        deps.push(tuple(&required.into_any())?);
    }
    if effects.len() == 3 {
        let life = typed_result(
            host,
            "_fixed_life_node_capabilities",
            &effects[2..],
            &py.None().into_bound(py),
            mechanics,
        )?;
        if life.is_empty()
            || !option(&effects[2], "op")?.eq("life")?
            || !option(&effects[2], "player")?.eq("$controller")?
        {
            return Ok(PyTuple::empty(py));
        }
        deps.push(life);
    }
    resolved_caps(py, &deps)
}

fn earthbend_caps<'py>(
    host: &Host<'_, 'py>,
    effects: &Object<'py>,
    target: &Object<'py>,
    mechanics: &Object<'py>,
) -> PyResult<Bound<'py, PyTuple>> {
    let py = host.py();
    if !mechanics.contains(host.get("EARTHBEND_MECHANIC")?)?
        || !effects.is_truthy()?
        || !mapping(target)?
    {
        return Ok(PyTuple::empty(py));
    }
    let effects = tuple(effects)?;
    for effect in &effects {
        if !mapping(effect)? {
            return Ok(PyTuple::empty(py));
        }
    }
    let schema = host.get("thaw_value")?.call1((target,))?;
    if schema.eq(host_schema(host, "repeated_earthbend_target_schema")?)? {
        for group in schema.get_item("groups")?.try_iter()? {
            if !int(&group?.get_item("count")?) {
                return Ok(PyTuple::empty(py));
            }
        }
        return repeated_schema_caps(host, &effects, mechanics);
    }
    if !schema.eq(host_schema(host, "earthbend_target_schema")?)?
        || !int(&option(&schema, "count")?)
        || !option(&effects[0], "target")?.eq(TARGET_REF)?
    {
        return Ok(PyTuple::empty(py));
    }
    let required = animation_descriptors(host, &effects[0])?;
    if required.is_empty() {
        return Ok(PyTuple::empty(py));
    }
    let mut required = tuple(&required.into_any())?;
    if effects.len() == 1 {
        required.push(PyString::new(py, "target.revalidate_resolution").into_any());
        return cap_tuple(py, required);
    }
    if effects.len() != 2 {
        return Ok(PyTuple::empty(py));
    }
    for key in &required {
        if key.eq(COUNTER_CAPABILITY)? {
            return Ok(PyTuple::empty(py));
        }
    }
    if option(&effects[1], "op")?.eq("search")? {
        let search = host_schema(host, "earthbend_tapped_basic_search")?;
        let thaw = host.get("thaw_value")?;
        if search.is_none()
            || !int(&option(&effects[0], "amount")?)
            || !thaw
                .call1((PyTuple::new(py, &effects[1..])?,))?
                .eq(thaw.call1((search.get_item(1)?,))?)?
        {
            return Ok(PyTuple::empty(py));
        }
        let branch = typed_result(
            host,
            "_fixed_library_search_node_capabilities",
            &effects[1..],
            &py.None().into_bound(py),
            mechanics,
        )?;
        if branch.is_empty() {
            return Ok(PyTuple::empty(py));
        }
        required.push(PyString::new(py, "target.revalidate_resolution").into_any());
        return resolved_caps(py, &[required, branch]);
    }
    if !effects[1].eq(wire!(py,"op"=>"untap","card"=>TARGET_REF))? {
        return Ok(PyTuple::empty(py));
    }
    let branch = typed_result(
        host,
        "_targeted_tap_state_node_capabilities",
        &effects[1..],
        target,
        mechanics,
    )?;
    if branch.is_empty() {
        return Ok(PyTuple::empty(py));
    }
    resolved_caps(py, &[required, branch])
}

#[pyfunction]
fn native_earthbend_capabilities<'py>(
    effects: &Object<'py>,
    target: &Object<'py>,
    mechanics: &Object<'py>,
    namespace: &Namespace<'py>,
) -> PyResult<Bound<'py, PyTuple>> {
    recognize(
        effects.py(),
        earthbend_caps(&Host(namespace), effects, target, mechanics),
    )
}

#[pyfunction]
fn native_closed_earthbend_program<'py>(
    program: &Object<'py>,
    namespace: &Namespace<'py>,
) -> PyResult<bool> {
    let owned = native_earthbend_capabilities(
        &program.getattr("effects")?,
        &program.getattr("target_schema")?,
        &program.getattr("coverage")?,
        namespace,
    )?;
    if owned.is_empty() {
        return Ok(false);
    }
    let declared = program.getattr("capability_dependencies")?;
    for key in owned.iter() {
        if !declared.contains(key)? {
            return Ok(false);
        }
    }
    Ok(true)
}

#[pyfunction]
fn native_uses_controller_counter_count(value: &Object<'_>) -> PyResult<bool> {
    Ok(mapping(value)? && option(value, "kind")?.eq(COUNTER_KIND)?)
}

#[pyfunction]
fn controller_counter_attack_program_dependencies<'py>(
    program: &Object<'py>,
    contains_kind: &Object<'py>,
    expected_target: &Object<'py>,
    thaw: &Object<'py>,
    current_ability: &str,
) -> PyResult<Bound<'py, PyTuple>> {
    let py = program.py();
    let effects = program.getattr("effects")?;
    let handlers = program.getattr("handlers")?;
    let target = program.getattr("target_schema")?;
    let condition = program.getattr("event_condition")?;
    let cost = program.getattr("cost_schema")?;
    if !program
        .getattr("capability_dependencies")?
        .contains(COUNTER_CAPABILITY)?
        && !contains_kind
            .call1((
                (&effects, &handlers, &target, &condition, &cost),
                COUNTER_KIND,
            ))?
            .is_truthy()?
    {
        return Ok(PyTuple::empty(py));
    }
    let coverage = program.getattr("coverage")?;
    if !program.getattr("event")?.eq("creature.attacks")?
        || !program.getattr("active_zone")?.eq("battlefield")?
        || !condition.eq(controller_counter_attack_condition(py)?)?
        || !coverage.contains("one_or_more_event_batch")?
        || !coverage.contains(current_ability)?
        || coverage.contains("intervening_condition")?
        || !program.getattr("trigger_limit")?.is_none()
        || handlers.is_truthy()?
        || !cost.is_none()
        || effects.len()? != 1
        || !mapping(&target)?
        || !int(&option(&target, "count")?)
        || !thaw.call1((&target,))?.eq(expected_target.call0()?)?
    {
        return Err(invalid(
            "The public controller counter amount requires its closed targeted attack carrier",
        ));
    }
    let effect = effects.get_item(0)?;
    if !fields(&effect, &["op", "target", "amount"])?
        || !effect.get_item("op")?.eq(ANIMATION)?
        || !effect.get_item("target")?.eq(TARGET_REF)?
    {
        return Err(invalid(
            "The public controller counter amount requires one ordinary Earthbend instruction",
        ));
    }
    CounterAmount::from(&effect.get_item("amount")?)?;
    symbolic_caps(
        py,
        &[
            COUNTER_CAPABILITY,
            ANIMATION_CAPABILITY,
            "target.revalidate_resolution",
            "trigger.effect.fixed_event",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        ],
    )
}

#[pyfunction]
fn check_ctr_attack_frame<'py>(
    program: &Object<'py>,
    item: &Object<'py>,
    effect: &Object<'py>,
    required: &Object<'py>,
    trusted: bool,
) -> PyResult<()> {
    let context = item.getattr("context")?;
    let targets = item.getattr("targets")?;
    if !trusted
        || !item.getattr("kind")?.eq("triggered_ability")?
        || !option(&context, "event")?.eq("creature.attacks")?
        || !exact_true(&option(&context, "currently_resolving")?)?
        || !exact_true(&option(&context, "targets_revalidated")?)?
        || targets.len()? != 1
        || !targets.get_item(0)?.is_exact_instance_of::<PyString>()
    {
        return Err(invalid(
            "The controller counter amount lost its original resolving targeted trigger",
        ));
    }
    if !required.is_truthy()? || !effect.eq(program.getattr("effects")?.get_item(0)?)? {
        return Err(invalid(
            "The controller counter amount differs from its registered attack result",
        ));
    }
    let declared = program.getattr("capability_dependencies")?;
    for value in required.try_iter()? {
        if !declared.contains(value?)? {
            return Err(invalid(
                "The controller counter amount differs from its registered attack result",
            ));
        }
    }
    Ok(())
}

#[pyfunction]
fn bind_controller_counter_attack_native<'py>(
    item: &Object<'py>,
    effect: &Object<'py>,
    transition: &Object<'py>,
    active: &Object<'py>,
    turn: &Object<'py>,
    counters: &Object<'py>,
) -> PyResult<Namespace<'py>> {
    let context = item.getattr("context")?;
    let controller = item.getattr("controller")?;
    let count = option(&context, "attacker_count")?;
    let assignments = transition.getattr("assignments")?;
    if !transition
        .getattr("transition_id")?
        .eq(option(&context, "event_id")?)?
        || !transition.getattr("active_player")?.eq(&controller)?
        || !option(&context, "controller")?.eq(&controller)?
        || !transition.getattr("turn_sequence")?.eq(turn)?
        || !active.contains(&controller)?
        || !int(&count)
        || !count.eq(assignments.len()?)?
    {
        return Err(invalid(
            "The controller counter amount requires its sealed declaration and current actor",
        ));
    }
    let declared = PySet::empty(item.py())?;
    for assignment in assignments.try_iter()? {
        declared.add(assignment?.getattr("attacker_object_id")?)?;
    }
    let reference = option(&context, "card")?;
    let mut authenticated = false;
    for participant in transition.getattr("participants")?.try_iter()? {
        let participant = participant?;
        if declared.contains(participant.getattr("object_id")?)?
            && participant.getattr("reference")?.eq(&reference)?
        {
            authenticated = true;
            break;
        }
    }
    if !authenticated {
        return Err(invalid(
            "The controller counter amount lost its original attack occurrence",
        ));
    }
    let spec = CounterAmount::from(&effect.get_item("amount")?)?;
    let value = counters.call_method1("get", (spec.counter, 0))?;
    if !int(&value) || value.lt(0)? {
        return Err(invalid("The current public counter amount is malformed"));
    }
    animation(
        item.py(),
        item.getattr("targets")?.get_item(0)?,
        value.mul(spec.coefficient)?,
    )
}

#[pyfunction]
fn native_other_attack_draw_binding<'py>(
    text: &Object<'py>,
    namespace: &Namespace<'py>,
) -> PyResult<Option<Object<'py>>> {
    let host = Host(namespace);
    let pattern = r"Whenever another player attacks with two or more creatures, (?P<draw>they draw a card if none of those creatures attacked you\.)";
    let Some(matched) = host.pattern(pattern, text)? else {
        return Ok(None);
    };
    let args = wire!(host.py(),"condition"=>host_schema(&host,"_other_attack_draw_condition")?,"capabilities"=>host.get("OTHER_ATTACK_DRAW_DEPENDENCIES")?);
    Ok(Some(host.get("_public_event_spec")?.call(
        (
            "creature.attacks",
            host.get("OTHER_ATTACK_DRAW_VARIANT")?,
            matched.get_item("draw")?,
            "fixed-counter-public-attack-trigger-v1",
            "trigger-event-normalized-public-action",
        ),
        Some(&args),
    )?))
}

#[pyfunction]
fn native_other_attack_draw_result<'py>(
    binding: &Object<'py>,
    namespace: &Namespace<'py>,
) -> PyResult<Option<Object<'py>>> {
    let host = Host(namespace);
    let py = host.py();
    if !binding
        .getattr("variant")?
        .eq(host.get("OTHER_ATTACK_DRAW_VARIANT")?)?
    {
        return Ok(None);
    }
    Ok(Some(compiler_output(
        py,
        "other-declared-attack-draw-v1",
        vec![host_schema(&host, "_other_attack_draw_effect")?],
        py.None().into_bound(py),
        symbolic_caps(py, &["cr-121-drawing-a-card"])?,
    )?))
}

const ATTACHED_GOLD: &str =
    r"create a Gold token\. Each opponent attacking that player does the same\.";

#[pyfunction]
fn native_attached_gold_body<'py>(
    body: &Object<'py>,
    namespace: &Namespace<'py>,
) -> PyResult<bool> {
    Ok(Host(namespace).pattern(ATTACHED_GOLD, body)?.is_some())
}

#[pyfunction]
fn native_attached_attack_offer(body: &str) -> bool {
    body.eq_ignore_ascii_case(
        "that attacking player may create a tapped 2/2 black Zombie creature token.",
    )
}

#[test]
fn attached_attack_offer_requires_tapped_and_optional() {
    let body = "that attacking player may create a tapped 2/2 black Zombie creature token.";
    assert!(native_attached_attack_offer(body));
    for word in ["tapped ", "may ", "black ", "attacking "] {
        assert!(!native_attached_attack_offer(&body.replace(word, "")));
    }
}

#[pyfunction]
fn native_attached_zombie_body(body: &str) -> bool {
    body.split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .eq_ignore_ascii_case(concat!(
            "create a 2/2 black Zombie creature token. ",
            "Each opponent attacking that player does the same."
        ))
}

#[pyfunction]
fn native_attached_player_attack_untap_body(body: &str) -> bool {
    body.split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .eq_ignore_ascii_case(concat!(
            "untap all nonland permanents you control. ",
            "Each opponent attacking that player untaps all nonland permanents they control."
        ))
}

#[test]
fn attached_player_untap_clause() {
    let body = concat!(
        "Untap all nonland permanents you control. ",
        "Each opponent attacking that player untaps all nonland permanents they control."
    );
    assert!(native_attached_player_attack_untap_body(body));
    for changed in [
        body.replace("nonland ", ""),
        body.replace("opponent", "player"),
        body.replace("that player", "you"),
        format!("{body} Draw a card."),
    ] {
        assert!(!native_attached_player_attack_untap_body(&changed));
    }
}

#[pyfunction]
fn native_attached_player_attack_draw_body(body: &str) -> bool {
    body.split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .eq_ignore_ascii_case("you draw a card. each opponent attacking that player does the same.")
}

#[pyfunction]
fn native_direct_player_attack_token<'py>(
    binding: &Object<'py>,
    body: &Object<'py>,
    namespace: &Namespace<'py>,
) -> PyResult<Option<Object<'py>>> {
    let host = Host(namespace);
    let py = host.py();
    let variant = binding.getattr("variant")?;
    if variant.eq(host.get("ATTACHED_PLAYER_ATTACK_VARIANT")?)?
        && host.pattern(ATTACHED_GOLD, body)?.is_some()
    {
        return Ok(Some(compiler_output(
            py,
            "attached-player-attack-token-v1",
            tuple(&host_schema(&host, "_attacking_opponent_token_effects")?)?,
            py.None().into_bound(py),
            symbolic_caps(py, &["cr-111-tokens"])?,
        )?));
    }
    if variant.eq(host.get("ATTACHED_PLAYER_ATTACK_VARIANT")?)?
        && binding
            .getattr("event")?
            .getattr("value")?
            .eq(host.get("DIRECT_PLAYER_ATTACK_EVENT")?)?
        && native_attached_attack_offer(&body.extract::<String>()?)
    {
        return Ok(Some(compiler_output(
            py,
            "attached-player-attack-token-v1",
            tuple(&host_schema(&host, "attacker_offer_effects")?)?,
            py.None().into_bound(py),
            symbolic_caps(py, &["cr-111-tokens", "fixed-optional-effect-choice"])?,
        )?));
    }
    let event = binding.getattr("event")?.getattr("value")?;
    if event.eq(host.get("DIRECT_PLAYER_ATTACK_EVENT")?)?
        && variant.eq(host.get("ATTACHED_PLAYER_ATTACK_VARIANT")?)?
        && body.extract::<String>()?.eq_ignore_ascii_case(
            "that attacking player may discard a card. If the player does, they draw a card.",
        )
    {
        return Ok(Some(compiler_output(
            py,
            "attached-player-attack-discard-draw-v1",
            tuple(&host_schema(&host, "_attack_discard_effects")?)?,
            py.None().into_bound(py),
            symbolic_caps(py, &["cr-402-hand", "cr-121-drawing-a-card"])?,
        )?));
    }
    if event.eq(host.get("DIRECT_PLAYER_ATTACK_EVENT")?)?
        && variant.eq(host.get("ATTACHED_PLAYER_ATTACK_VARIANT")?)?
        && native_attached_zombie_body(&body.extract::<String>()?)
    {
        return Ok(Some(compiler_output(
            py,
            "attached-player-attack-token-v1",
            tuple(&host_schema(&host, "_attacking_opponent_zombie_effects")?)?,
            py.None().into_bound(py),
            symbolic_caps(py, &["cr-111-tokens"])?,
        )?));
    }
    if event.eq(host.get("DIRECT_PLAYER_ATTACK_EVENT")?)?
        && variant.eq(host.get("ATTACHED_PLAYER_ATTACK_VARIANT")?)?
        && native_attached_player_attack_untap_body(&body.extract::<String>()?)
    {
        return Ok(Some(compiler_output(
            py,
            "attached-player-attack-untap-v1",
            tuple(&host_schema(&host, "_attacking_opponent_untap_effects")?)?,
            py.None().into_bound(py),
            symbolic_caps(py, &["tap-and-untap", "fixed-public-tap-state-set"])?,
        )?));
    }
    if event.eq(host.get("DIRECT_PLAYER_ATTACK_EVENT")?)?
        && variant.eq(host.get("ATTACHED_PLAYER_ATTACK_VARIANT")?)?
        && native_attached_player_attack_draw_body(&body.extract::<String>()?)
    {
        return Ok(Some(compiler_output(
            py,
            "attached-player-attack-draw-v1",
            tuple(&host_schema(&host, "_attacking_opponent_draw_effects")?)?,
            py.None().into_bound(py),
            symbolic_caps(py, &["cr-121-drawing-a-card"])?,
        )?));
    }
    if !event.eq(host.get("DIRECT_PLAYER_ATTACK_EVENT")?)?
        || !variant.eq("controller_attacks_player")?
    {
        return Ok(None);
    }
    let body = normalized(body)?.call_method1("replace", ("’", "'"))?;
    let Some(matched) = host.pattern(
        r"(?P<creation>Create .+ tapped and attacking) that player[.]",
        &body,
    )?
    else {
        return Ok(None);
    };
    let material: String = matched.get_item("creation")?.extract()?;
    let token = host
        .get("_fixed_attacking_token_template")?
        .call1((format!("{material}."),))?;
    if token.is_none() || !token.getattr("effect")?.get_item("quantity")?.eq(1)? {
        return Ok(None);
    }
    let effect = host
        .get("_declared_defender_token_effect")?
        .call1((token.getattr("effect")?,))?;
    let mut mechanics = tuple(&token.getattr("mechanics")?)?;
    mechanics.push(host.get("OPPONENT_ATTACKING_TOKEN_MECHANIC")?);
    mechanics.push(host.get("DECLARED_DEFENDER_TOKEN_MECHANIC")?);
    Ok(Some(compiler_output(
        py,
        "declared-defender-attacking-token-v1",
        vec![effect],
        py.None().into_bound(py),
        cap_tuple(py, mechanics)?,
    )?))
}

fn relative_attack_amounts<'py>(host: &Host<'_, 'py>, effect: &Namespace<'py>) -> PyResult<bool> {
    let py = host.py();
    let mut sealed = false;
    for field in ["power", "toughness"] {
        let Some(raw) = effect.get_item(field)? else {
            continue;
        };
        if !raw.is_instance_of::<PyDict>()
            || !option(&raw, "kind")?.eq(host.get("PUBLIC_QUERY_AMOUNT_KIND")?)?
        {
            continue;
        }
        let spec = host
            .get("PublicQueryAmountSpec")?
            .call_method1("from_dict", (raw,))?;
        let replace = host.get("replace")?;
        let opts = wire!(py,"exclude_source"=>true);
        let quantity = replace.call((spec.getattr("quantity")?,), Some(&opts))?;
        let opts = wire!(py,"schema_version"=>3,"quantity"=>quantity);
        effect.set_item(
            field,
            replace
                .call((spec,), Some(&opts))?
                .call_method0("to_dict")?,
        )?;
        sealed = true;
    }
    Ok(sealed)
}

fn compiled_attack_host<'py>(
    host: &Host<'_, 'py>,
    power: i32,
    keyword: Option<Object<'py>>,
) -> PyResult<Object<'py>> {
    let py = host.py();
    let kwargs = PyDict::new(py);
    if let Some(keyword) = keyword {
        kwargs.set_item("keywords", PyTuple::new(py, [keyword])?)?;
    } else {
        kwargs.set_item("power", power)?;
        kwargs.set_item("toughness", 0)?;
    }
    host.get("FixedSourceCharacteristicsTemplate")?
        .call(("attack-occurrence",), Some(&kwargs))?
        .call_method0("compiled")
}

fn result_tuple<'py>(result: Object<'py>, shaped: bool) -> PyResult<Bound<'py, PyTuple>> {
    let py = result.py();
    Ok(PyTuple::new(
        py,
        [result, PyBool::new(py, shaped).to_owned().into_any()],
    )?)
}

fn unrecognized_attack(py: Python<'_>) -> PyResult<Bound<'_, PyTuple>> {
    let absent = py.None().into_bound(py);
    let empty = PyTuple::empty(py).into_any();
    result_tuple(
        PyTuple::new(py, [absent.clone(), empty.clone(), absent, empty])?.into_any(),
        false,
    )
}

fn existing_attack_capabilities<'py>(
    host: &Host<'_, 'py>,
    effects: &Object<'py>,
    mechanics: &Object<'py>,
) -> PyResult<bool> {
    let py = host.py();
    let args = wire!(py,"effects"=>effects,"target_schema"=>py.None(),"mechanic_ids"=>mechanics);
    host.get("_attack_event_characteristic_capabilities")?
        .call((), Some(&args))?
        .is_truthy()
}

#[pyfunction]
fn native_qualified_attack_characteristic<'py>(
    binding: &Object<'py>,
    body: &Object<'py>,
    resolver: &Object<'py>,
    name: &Object<'py>,
    namespace: &Namespace<'py>,
) -> PyResult<Option<Bound<'py, PyTuple>>> {
    let host = Host(namespace);
    let py = host.py();
    let variant = binding.getattr("variant")?;
    let special = host
        .get("_controller_counter_earthbend_result")?
        .call1((binding, body))?;
    if special.is_truthy()? {
        return Ok(Some(result_tuple(special, true)?));
    }
    let token = host.pattern(
        r"You may have its controller (create .+ tapped and attacking\.)",
        body,
    )?;
    if let Some(matched) = token
        && variant.eq(host.get("QUALIFIED_ATTACK_VARIANT")?)?
    {
        let creation = host
            .get("_fixed_attacking_token_template")?
            .call1((matched.get_item(1)?,))?;
        if !creation.is_none() {
            let effect = PyDict::new(py);
            effect.call_method1("update", (creation.getattr("effect")?,))?;
            effect.set_item("player", "$context.controller")?;
            effect.set_item(
                "token_entry_version",
                host.get("ATTACKER_CONTROLLER_TOKEN_VERSION")?,
            )?;
            let mut mechanics = vec![host.get("FIXED_OPTIONAL_EFFECT_MECHANIC")?];
            mechanics.extend(tuple(&creation.getattr("mechanics")?)?);
            let wrapped = host
                .get("FixedOptionalEffectTemplate")?
                .call1((
                    "optional-attacker-controller-token-v1",
                    PyTuple::new(py, [effect])?,
                    py.None(),
                    PyTuple::new(py, mechanics)?,
                ))?
                .call_method0("compiled")?;
            return Ok(Some(result_tuple(wrapped, true)?));
        }
    }
    let becomes = host.pattern(
        r"Target creature that player controls becomes an? ([a-z][a-z'-]*)\.",
        body,
    )?;
    let event = binding.getattr("event")?.getattr("value")?;
    if let Some(matched) = becomes
        && variant.eq(host.get("QUALIFIED_ATTACK_BATCH_VARIANT")?)?
        && host
            .get("_grouped_player_attack_binding_is_closed")?
            .call1((&event, binding.getattr("event_condition")?))?
            .is_truthy()?
    {
        let subtype = host
            .get("_canonical_creature_subtype")?
            .call1((matched.get_item(1)?,))?;
        if !subtype.is_none() {
            let result = host
                .get("CreatureSubtypeSetResult")?
                .call1(("attacked_player_creature", subtype))?;
            let mechanics = cap_tuple(
                py,
                vec![
                    host.get("CREATURE_SUBTYPE_SET_RESULT_MECHANIC")?,
                    PyString::new(py, "cr-611-continuous-effects").into_any(),
                    PyString::new(py, "cr-115-targets").into_any(),
                ],
            )?;
            let compiled = compiler_output(
                py,
                "fixed-defending-player-creature-permanent-subtype-v1",
                vec![result.call_method0("to_instruction")?],
                result.call_method0("to_target_schema")?,
                mechanics,
            )?;
            return Ok(Some(result_tuple(compiled, true)?));
        }
    }
    if !event.eq("creature.attacks")?
        || (!variant.eq(host.get("QUALIFIED_ATTACK_VARIANT")?)?
            && !host
                .get("ATTACHED_CREATURE_ATTACK_VARIANTS")?
                .contains(&variant)?
            && !variant
                .call_method1("startswith", ("public_attack_",))?
                .is_truthy()?)
    {
        return Ok(None);
    }
    if variant.eq(host.get("GOADED_ATTACK_VARIANT")?)?
        && folded(body)? == "it deals 1 damage to its controller."
    {
        let value = compiler_output(
            py,
            "goaded-attacker-dealer-damage-v1",
            vec![host_schema(&host, "_goaded_attack_damage_effect")?],
            py.None().into_bound(py),
            symbolic_caps(py, &["cr-120-damage"])?,
        )?;
        return Ok(Some(result_tuple(value, true)?));
    }
    if variant.eq("public_attack_a_creature_you_control")?
        && folded(&normalized(body)?)? == "up to one target creature blocks it this combat if able."
        && binding.getattr("active_zone")?.eq("battlefield")?
        && binding
            .getattr("event_condition")?
            .eq(host.get("ATTACK_BLOCK_REQUIREMENT_CONDITION")?)?
    {
        let compiled = host_schema(&host, "attack_block_requirement_result")?;
        return Ok(Some(result_tuple(compiled, true)?));
    }
    if variant.eq("public_attack_a_creature_you_control")?
        && folded(&normalized(body)?)?
            == "it gets +1/+0 until end of turn for each other attacking creature that shares a creature type with it."
    {
        let fixed = compiled_attack_host(&host, 1, None)?;
        let effect = PyDict::new(py);
        effect.call_method1("update", (fixed.get_item(1)?.get_item(0)?,))?;
        effect.set_item("card", "$event.permanent_object")?;
        effect.set_item(
            "power",
            host_schema(&host, "_attack_shared_type_amount_spec")?.call_method0("to_dict")?,
        )?;
        let mut mechanics = tuple(&fixed.get_item(3)?)?;
        mechanics.push(host.get("PUBLIC_QUERY_EFFECT_AMOUNT_MECHANIC")?);
        let result = compiler_output(
            py,
            "fixed-attack-shared-type-power-v1",
            vec![effect.into_any()],
            py.None().into_bound(py),
            cap_tuple(py, mechanics)?,
        )?;
        return Ok(Some(result_tuple(result, true)?));
    }
    let multiplier = host
        .get("_attack_occurrence_multiplier_template")?
        .call1((body,))?;
    if !multiplier.is_none()
        && existing_attack_capabilities(&host, &multiplier.get_item(1)?, &multiplier.get_item(3)?)?
    {
        return Ok(Some(result_tuple(multiplier, true)?));
    }
    let Some(matched) = host.pattern(r"(?:it|that creature|that permanent) (?P<body>.+)", body)?
    else {
        return Ok(None);
    };
    let original = matched.get_item("body")?;
    let other=host.pattern(r"(?P<result>gets [+-]\d+/[+-]\d+ until end of turn) for each other creature you control\.?",&original)?;
    let material = if let Some(other) = &other {
        format!(
            "{} for each creature you control.",
            other.get_item("result")?.extract::<String>()?
        )
    } else {
        original.extract()?
    };
    let args = wire!(py,"card_name"=>name);
    let mut compiled = resolver.call((format!("This permanent {material}"),), Some(&args))?;
    if compiled.get_item(1)?.len()? != 1
        || !option(&compiled.get_item(1)?.get_item(0)?, "op")?
            .eq("apply_source_characteristics_until_end_of_turn")?
    {
        let value = PyString::new(py, &material).into_any();
        if let Some(grant) =
            host.pattern(r"gains (?P<keyword>[a-z ]+) until end of turn\.", &value)?
        {
            let keyword = grant.get_item("keyword")?.call_method0("title")?;
            if host
                .get("FIXED_CHARACTERISTIC_KEYWORDS")?
                .contains(&keyword)?
            {
                compiled = compiled_attack_host(&host, 0, Some(keyword))?;
            }
        }
    }
    if !compiled.get_item(0)?.is_none()
        && compiled.get_item(2)?.is_none()
        && compiled.get_item(1)?.len()? == 1
    {
        let raw = compiled.get_item(1)?.get_item(0)?;
        let card = option(&raw, "card")?;
        if card.eq("$source")? || card.eq("$source.zone_object")? {
            let effect = PyDict::new(py);
            effect.call_method1("update", (raw,))?;
            effect.set_item("card", "$event.permanent_object")?;
            if other.is_some() {
                match relative_attack_amounts(&host, &effect) {
                    Ok(true) => {}
                    Ok(false) => return Ok(Some(unrecognized_attack(py)?)),
                    Err(error)
                        if error.is_instance_of::<PyValueError>(py)
                            || error.is_instance_of::<PyTypeError>(py) =>
                    {
                        return Ok(Some(unrecognized_attack(py)?));
                    }
                    Err(error) => return Err(error),
                }
            }
            let mechanics = compiled.get_item(3)?;
            let wrapped = PyTuple::new(py, [&effect])?.into_any();
            if existing_attack_capabilities(&host, &wrapped, &mechanics)? {
                let value = compiler_output(
                    py,
                    "fixed-attack-occurrence-characteristics-v1",
                    vec![effect.into_any()],
                    py.None().into_bound(py),
                    cap_tuple(py, tuple(&mechanics)?)?,
                )?;
                return Ok(Some(result_tuple(value, true)?));
            }
        }
    }
    Ok(Some(unrecognized_attack(py)?))
}

#[pyfunction]
fn native_vehicle_attack_first_strike<'py>(
    header: &Object<'py>,
    body: &Object<'py>,
    namespace: &Namespace<'py>,
) -> PyResult<Option<Object<'py>>> {
    if !folded(header)?.starts_with("whenever a vehicle you control attacks, choose one ")
        || folded(body)? != "that vehicle gains first strike until end of turn."
    {
        return Ok(None);
    }
    let host = Host(namespace);
    let py = host.py();
    let fixed = compiled_attack_host(&host, 0, Some(PyString::new(py, "First Strike").into_any()))?;
    let effect = PyDict::new(py);
    effect.call_method1("update", (fixed.get_item(1)?.get_item(0)?,))?;
    effect.set_item("card", "$event.permanent_object")?;
    let mechanics = cap_tuple(py, tuple(&fixed.get_item(3)?)?)?;
    Ok(Some(compiler_output(
        py,
        "fixed-vehicle-attack-first-strike-v1",
        vec![effect.into_any()],
        py.None().into_bound(py),
        mechanics,
    )?))
}

#[pyfunction]
fn native_create_goblin_attack_this_combat(text: &str) -> bool {
    text.eq_ignore_ascii_case(concat!(
        "At the beginning of combat on your turn, create a 1/1 red Goblin creature token. ",
        "That token attacks this combat if able."
    ))
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(
        native_create_goblin_attack_this_combat,
        module
    )?)?;
    module.add("CONTROLLER_PUBLIC_COUNTER_COUNT_KIND", COUNTER_KIND)?;
    module.add(
        "CONTROLLER_PUBLIC_COUNTER_COUNT_CAPABILITY",
        COUNTER_CAPABILITY,
    )?;
    module.add(
        "EARTHBEND_GROUP_TARGETS",
        PyTuple::new(module.py(), GROUP_TARGETS)?,
    )?;
    module.add_function(wrap_pyfunction!(
        controller_counter_attack_condition,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_earthbend_schema, module)?)?;
    module.add_function(wrap_pyfunction!(native_grouped_earthbend_schema, module)?)?;
    module.add_function(wrap_pyfunction!(native_earthbend_search, module)?)?;
    module.add_function(wrap_pyfunction!(native_earthbend_template, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_controller_attack_earthbend,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_earthbend_descriptor, module)?)?;
    module.add_function(wrap_pyfunction!(native_earthbend_capabilities, module)?)?;
    module.add_function(wrap_pyfunction!(native_closed_earthbend_program, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_uses_controller_counter_count,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        controller_counter_attack_program_dependencies,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(check_ctr_attack_frame, module)?)?;
    module.add_function(wrap_pyfunction!(
        bind_controller_counter_attack_native,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_other_attack_draw_binding, module)?)?;
    module.add_function(wrap_pyfunction!(native_other_attack_draw_result, module)?)?;
    module.add_function(wrap_pyfunction!(native_attached_gold_body, module)?)?;
    module.add_function(wrap_pyfunction!(native_attached_attack_offer, module)?)?;
    module.add_function(wrap_pyfunction!(native_attached_zombie_body, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_attached_player_attack_draw_body,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_attached_player_attack_untap_body,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(native_direct_player_attack_token, module)?)?;
    module.add_function(wrap_pyfunction!(
        native_qualified_attack_characteristic,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        native_vehicle_attack_first_strike,
        module
    )?)?;
    Ok(())
}
