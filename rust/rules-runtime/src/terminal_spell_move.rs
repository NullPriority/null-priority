//! Compose an independently closed spell body with one exact terminal move.

use pyo3::exceptions::{PyAttributeError, PyNameError, PyOverflowError};
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyList, PySlice, PyString, PyTuple};

const EXILE: &str = r"Exile (?P<source>.+?)\.";
const SHUFFLE: &str = r"Shuffle (?P<source>.+?) into its owner['’]s library\.";
const BOTTOM: &str = r"Put (?P<source>.+?) on the bottom of its owner['’]s library\.";
const CONDITIONAL_RETURN: &str =
    r"Then if (?P<condition>.+?), return (?P<source>.+?) to its owner['’]s hand\.";
const IGNORE_CASE: i32 = 2;

type Object<'py> = Bound<'py, PyAny>;
type Body<'py> = (Object<'py>, Object<'py>);

struct Host<'a, 'py>(&'a Bound<'py, PyDict>);

impl<'py> Host<'_, 'py> {
    fn py(&self) -> Python<'py> {
        self.0.py()
    }

    fn get(&self, name: &str) -> PyResult<Object<'py>> {
        self.0
            .get_item(name)?
            .ok_or_else(|| PyNameError::new_err(format!("name '{name}' is not defined")))
    }

    fn fullmatch(&self, pattern: &str, text: &Object<'py>) -> PyResult<Option<Object<'py>>> {
        let matched = self
            .get("_regex_fullmatch")?
            .call1((pattern, text, IGNORE_CASE))?;
        Ok((!matched.is_none()).then_some(matched))
    }

    fn last_boundary(&self, text: &Object<'py>) -> PyResult<Option<usize>> {
        let positions = self.get("_top_level_positions")?.call1((text, ". "))?;
        if positions.is_truthy()? {
            Ok(Some(positions.get_item(-1)?.extract()?))
        } else {
            Ok(None)
        }
    }

    fn known_source(
        &self,
        candidate: &Object<'py>,
        source_name: &Object<'py>,
        allow_spell_reference: bool,
    ) -> PyResult<bool> {
        if allow_spell_reference && folded(candidate)?.eq("this spell")? {
            return Ok(true);
        }
        self.get("SourceReferenceSpec")?
            .call1((source_name,))?
            .call_method1("matches", (candidate,))?
            .is_truthy()
    }
}

fn folded<'py>(value: &Object<'py>) -> PyResult<Object<'py>> {
    value.call_method0("casefold")
}

fn normalized<'py>(value: &Object<'py>) -> PyResult<Object<'py>> {
    PyString::new(value.py(), " ").call_method1("join", (value.call_method0("split")?,))
}

fn slice<'py>(text: &Object<'py>, start: usize, end: usize) -> PyResult<Object<'py>> {
    let index = |value| {
        isize::try_from(value)
            .map_err(|_| PyOverflowError::new_err("Spell source span is too large"))
    };
    text.get_item(PySlice::new(text.py(), index(start)?, index(end)?, 1))
}

fn suffix<'py>(text: &Object<'py>, offset: usize) -> PyResult<Object<'py>> {
    slice(text, offset, text.len()?)
}

fn terminal_body<'py>(
    host: &Host<'_, 'py>,
    text: &Object<'py>,
    source_name: &Object<'py>,
    pattern: &str,
    allow_spell_reference: bool,
) -> PyResult<Option<Object<'py>>> {
    let material = normalized(&host.get("without_parenthetical_reminder")?.call1((text,))?)?;
    let Some(boundary) = host.last_boundary(&material)? else {
        return Ok(None);
    };
    let Some(matched) = host.fullmatch(pattern, &suffix(&material, boundary + 2)?)? else {
        return Ok(None);
    };
    if !host.known_source(
        &matched.get_item("source")?,
        source_name,
        allow_spell_reference,
    )? {
        return Ok(None);
    }
    Ok(Some(slice(&material, 0, boundary + 1)?))
}

#[pyfunction]
fn terminal_exile_body<'py>(
    text: &Object<'py>,
    source_name: &Object<'py>,
    namespace: &Bound<'py, PyDict>,
) -> PyResult<Option<Object<'py>>> {
    let host = Host(namespace);
    let result = terminal_body(&host, text, source_name, EXILE, false)?;
    if result.is_some() || !source_name.is_instance_of::<PyString>() {
        return Ok(result);
    }
    let full_name = normalized(source_name)?;
    let name: String = full_name.extract()?;
    if !name.ends_with('!') && !name.ends_with('?') {
        return Ok(None);
    }
    let escaped: String = host.get("_regex_escape")?.call1((full_name,))?.extract()?;
    terminal_body(
        &host,
        text,
        source_name,
        &format!("Exile (?P<source>{escaped})"),
        false,
    )
}

#[pyfunction]
fn terminal_shuffle_body<'py>(
    text: &Object<'py>,
    source_name: &Object<'py>,
    namespace: &Bound<'py, PyDict>,
) -> PyResult<Option<Object<'py>>> {
    terminal_body(&Host(namespace), text, source_name, SHUFFLE, true)
}

#[pyfunction]
fn terminal_bottom_body<'py>(
    text: &Object<'py>,
    source_name: &Object<'py>,
    namespace: &Bound<'py, PyDict>,
) -> PyResult<Option<Object<'py>>> {
    terminal_body(&Host(namespace), text, source_name, BOTTOM, true)
}

#[pyfunction]
fn terminal_conditional_return_body<'py>(
    text: &Object<'py>,
    source_name: &Object<'py>,
    namespace: &Bound<'py, PyDict>,
) -> PyResult<Option<Body<'py>>> {
    let host = Host(namespace);
    let material = text.call_method0("strip")?;
    let Some(boundary) = host.last_boundary(&material)? else {
        return Ok(None);
    };
    let Some(matched) = host.fullmatch(CONDITIONAL_RETURN, &suffix(&material, boundary + 2)?)?
    else {
        return Ok(None);
    };
    if !host.known_source(&matched.get_item("source")?, source_name, true)? {
        return Ok(None);
    }
    let condition = folded(&matched.get_item("condition")?)?.call_method1("replace", ("’", "'"))?;
    let name: String = condition.extract()?;
    let variant = match name.as_str() {
        "an opponent has more life than you" => "OPPONENT_LIFE",
        "that player or that planeswalker's controller has more life than you" => {
            "TARGET_OR_CONTROLLER_LIFE"
        }
        "an opponent has more cards in hand than you" => "OPPONENT_HAND",
        "that player has more cards in hand than you" => "TARGET_HAND",
        "an opponent controls more creatures than you" => "OPPONENT_CREATURES",
        _ => return Ok(None),
    };
    let member = host.get("ConditionalSpellReturn")?.getattr(variant)?;
    let movement = host
        .get("CONDITIONAL_SPELL_RETURN_MOVES")?
        .get_item(member)?;
    Ok(Some((slice(&material, 0, boundary + 1)?, movement)))
}

fn parse_terminal_move<'py>(
    host: &Host<'_, 'py>,
    text: &Object<'py>,
    source_name: &Object<'py>,
) -> PyResult<Option<Body<'py>>> {
    // The existing named Python methods are stable dispatch points and mutation
    // witnesses. Their actual shape and subject rules live in the native methods.
    let args = PyDict::new(host.py());
    args.set_item("source_name", source_name)?;
    let conditional = host
        .get("conditional_self_return_body")?
        .call((text,), Some(&args))?;
    if !conditional.is_none() {
        return Ok(Some((conditional.get_item(0)?, conditional.get_item(1)?)));
    }
    for (parser, movement) in [
        ("terminal_self_exile_body", "SELF_EXILE"),
        ("terminal_self_shuffle_body", "SELF_SHUFFLE"),
        ("terminal_self_bottom_body", "SELF_BOTTOM"),
    ] {
        let body = host.get(parser)?.call((text,), Some(&args))?;
        if !body.is_none() {
            return Ok(Some((body, host.get(movement)?)));
        }
    }
    Ok(None)
}

fn fixed_as_drawn_line<'py>(host: &Host<'_, 'py>, line: &Object<'py>) -> PyResult<bool> {
    let matched = host
        .get("_FIXED_MIRACLE")?
        .call_method1("fullmatch", (normalized(line)?,))?;
    Ok(!matched.is_none())
}
fn expected_move<'py>(
    host: &Host<'_, 'py>,
    text: &Object<'py>,
    source: &Object<'py>,
) -> PyResult<Option<Body<'py>>> {
    if let Some(terminal) = parse_terminal_move(host, text, source)? {
        return Ok(Some(terminal));
    }
    let mut material = Vec::new();
    for row in text.call_method0("splitlines")?.try_iter()? {
        let row = row?;
        if row.call_method0("strip")?.is_truthy()? {
            material.push(row);
        }
    }
    let [body, keyword] = material.as_slice() else {
        return Ok(None);
    };
    if fixed_as_drawn_line(host, keyword)? {
        return parse_terminal_move(host, body, source);
    }
    if host
        .get("_fixed_foretell_line")?
        .call1((keyword,))?
        .is_truthy()?
        && let Some((body, movement)) = parse_terminal_move(host, body, source)?
        && movement.is(&host.get("SELF_EXILE")?)
    {
        return Ok(Some((body, movement)));
    }
    Ok(None)
}

fn unique_join<'py>(py: Python<'py>, rows: &[Object<'py>]) -> PyResult<Bound<'py, PyTuple>> {
    let joined = PyDict::new(py);
    for row in rows {
        for term in row.try_iter()? {
            joined.set_item(term?, py.None())?;
        }
    }
    PyTuple::new(py, joined.keys().iter())
}

fn ordered_discard_draw_damage<'py>(
    host: &Host<'_, 'py>,
    text: &Object<'py>,
    source: &Object<'py>,
) -> PyResult<Option<Object<'py>>> {
    let py = host.py();
    let positions = host.get("_top_level_positions")?.call1((text, ". "))?;
    if positions.is_none() || positions.len()? != 1 {
        return Ok(None);
    }
    let boundary: usize = positions.get_item(0)?.extract()?;
    let redraw = slice(text, 0, boundary + 1)?;
    if !folded(&redraw)?.contains(", then ")? {
        return Ok(None);
    }
    let hand = host
        .get("whole_hand_discard_draw_sequence_template")?
        .call1((redraw,))?;
    if hand.is_none() || !hand.get_item(2)?.is_none() {
        return Ok(None);
    }
    let hand_effects = hand.get_item(1)?;
    let discard = hand_effects.get_item(0)?;
    let draw = hand_effects.get_item(1)?;
    let expected = PyDict::new(py);
    expected.set_item("op", host.get("WHOLE_HAND_DISCARD_OPERATION")?)?;
    expected.set_item("actor", "$controller")?;
    expected.set_item("players", PyList::new(py, ["$controller"])?)?;
    let private = draw.call_method1("get", ("private",))?;
    if !discard.eq(expected)?
        || !draw.call_method1("get", ("op",))?.eq("draw")?
        || !draw.call_method1("get", ("player",))?.eq("$controller")?
        || !private.is_exact_instance_of::<PyBool>()
        || !private.is_truthy()?
    {
        return Ok(None);
    }
    let args = PyDict::new(py);
    args.set_item("card_name", source)?;
    let damage = host
        .get("fixed_damage_effect_template")?
        .call((suffix(text, boundary + 2)?,), Some(&args))?;
    if damage.is_none() {
        return Ok(None);
    }
    let compiled = damage.call_method0("compiled")?;
    let damage_id = compiled.get_item(0)?;
    if !damage_id.eq("damage-each-opponent-v1")? || !compiled.get_item(2)?.is_none() {
        return Ok(None);
    }
    let effects = PyList::empty(py);
    effects.append(discard)?;
    effects.append(draw)?;
    for instruction in compiled.get_item(1)?.try_iter()? {
        effects.append(instruction?)?;
    }
    let arguments = PyDict::new(py);
    arguments.set_item("component_template_ids", (hand.get_item(0)?, damage_id))?;
    arguments.set_item("component_effect_counts", (2, 1))?;
    arguments.set_item("_effects", PyTuple::new(py, effects.iter())?)?;
    arguments.set_item("_target_schema", py.None())?;
    arguments.set_item(
        "mechanic_ids",
        unique_join(py, &[hand.get_item(3)?, compiled.get_item(3)?])?,
    )?;
    Ok(Some(
        host.get("ClosedEffectProgramTemplate")?
            .call((), Some(&arguments))?
            .call_method0("compiled")?,
    ))
}

#[pyclass(frozen, module = "_quorune_rules_native")]
struct TerminalSpellCompiler {
    compiler: Py<PyAny>,
    source_name: Py<PyAny>,
    movement: Py<PyAny>,
    namespace: Py<PyDict>,
}

#[pymethods]
impl TerminalSpellCompiler {
    #[pyo3(signature = (text, **kwargs))]
    fn __call__<'py>(
        &self,
        text: &Object<'py>,
        kwargs: Option<&Bound<'py, PyDict>>,
    ) -> PyResult<Object<'py>> {
        let py = text.py();
        let compiler = self.compiler.bind(py);
        let existing = compiler.call((text,), kwargs)?;
        if !existing.get_item(0)?.is_none() {
            return Ok(existing);
        }
        let host = Host(self.namespace.bind(py));
        let source = self.source_name.bind(py);
        let Some((body, movement)) = parse_terminal_move(&host, text, source)? else {
            return Ok(existing);
        };
        if !movement.eq(self.movement.bind(py))? {
            return Ok(existing);
        }
        let mut compiled = compiler.call((&body,), kwargs)?;
        if compiled.get_item(0)?.is_none()
            && movement.is(&host.get("SELF_EXILE")?)
            && let Some(result) = ordered_discard_draw_damage(&host, &body, source)?
        {
            compiled = result;
        }
        let template = compiled.get_item(0)?;
        if template.is_none()
            || !compiled.get_item(1)?.is_truthy()?
            || !compiled.get_item(3)?.is_truthy()?
        {
            return Ok(existing);
        }
        let prefix: String = movement.getattr("template")?.extract()?;
        let template: String = template.extract()?;
        let mechanics = PyTuple::new(py, [movement.getattr("mechanic")?])?.into_any();
        let joined = unique_join(py, &[compiled.get_item(3)?, mechanics])?;
        let values = [
            PyString::new(py, &format!("{prefix}+{template}")).into_any(),
            compiled.get_item(1)?,
            compiled.get_item(2)?,
            joined.into_any(),
        ];
        Ok(PyTuple::new(py, values)?.into_any())
    }
}

#[pyfunction]
fn terminal_spell_compiler<'py>(
    compiler: &Object<'py>,
    source: &Object<'py>,
    oracle_text: &Object<'py>,
    ordinary_spell: &Object<'py>,
    namespace: &Bound<'py, PyDict>,
) -> PyResult<Object<'py>> {
    let host = Host(namespace);
    if ordinary_spell.is_truthy()?
        && let Some((_, movement)) = expected_move(&host, oracle_text, source)?
    {
        return Ok(Bound::new(
            host.py(),
            TerminalSpellCompiler {
                compiler: compiler.clone().unbind(),
                source_name: source.clone().unbind(),
                movement: movement.unbind(),
                namespace: namespace.clone().unbind(),
            },
        )?
        .into_any());
    }
    Ok(compiler.clone())
}

fn attribute_or_none<'py>(value: &Object<'py>, name: &str) -> PyResult<Object<'py>> {
    match value.getattr(name) {
        Err(error) if error.is_instance_of::<PyAttributeError>(value.py()) => {
            Ok(value.py().None().into_bound(value.py()))
        }
        other => other,
    }
}

#[pyfunction]
fn terminal_spell_program_closed<'py>(
    program: &Object<'py>,
    body_is_closed: &Object<'py>,
    price_is_closed: &Object<'py>,
    namespace: &Bound<'py, PyDict>,
) -> PyResult<Object<'py>> {
    let host = Host(namespace);
    let py = host.py();
    let coverage = program.getattr("coverage")?;
    let movement = host.get("terminal_spell_move")?.call1((&coverage,))?;
    if movement.is_none()
        || !program
            .getattr("capability_dependencies")?
            .contains(movement.getattr("capability")?)?
    {
        return Ok(PyBool::new(py, false).to_owned().into_any());
    }
    let event = attribute_or_none(program, "event")?;
    let zone = attribute_or_none(program, "active_zone")?;
    let ability_id = attribute_or_none(program, "ability_id")?.str()?;
    if !event.eq("resolve")?
        || !zone.eq("stack")?
        || !ability_id.to_str()?.starts_with("spell:")
        || !program
            .getattr("destination")?
            .eq(movement.getattr("destination")?)?
    {
        return Ok(PyBool::new(py, false).to_owned().into_any());
    }
    let provenance = program.getattr("provenance")?;
    let template = provenance.call_method1("get", ("template_id",))?;
    let template = if template.is_truthy()? {
        template.str()?.extract::<String>()?
    } else {
        String::new()
    };
    let prefix = format!("{}+", movement.getattr("template")?.extract::<String>()?);
    let Some(body_template) = template.strip_prefix(&prefix) else {
        let args = PyDict::new(py);
        args.set_item("recognizers", PyTuple::new(py, [body_is_closed])?)?;
        return price_is_closed.call((program,), Some(&args));
    };
    if body_template == "composed-spell-effect-sequence-v1" {
        let components = provenance.call_method1("get", ("components",))?;
        if !movement.is(&host.get("SELF_EXILE")?)
            || !components.is_instance_of::<PyList>()
            || components.len()? != 2
            || !program.getattr("cost_schema")?.is_none()
        {
            return Ok(PyBool::new(py, false).to_owned().into_any());
        }
        for index in 0..2 {
            let child = components.get_item(index)?;
            let terminal = index == 1;
            if !child.is_instance_of::<PyDict>()
                || !child
                    .call_method1("get", ("coverage",))?
                    .is_instance_of::<PyList>()
                || !child
                    .call_method1("get", ("capability_dependencies",))?
                    .is_instance_of::<PyList>()
                || child
                    .call_method1("get", ("template_id",))?
                    .extract::<String>()
                    .is_ok_and(|id| id.starts_with(&prefix))
                    != terminal
                || child
                    .get_item("coverage")?
                    .contains(movement.getattr("mechanic")?)?
                    != terminal
                || child
                    .get_item("capability_dependencies")?
                    .contains(movement.getattr("capability")?)?
                    != terminal
            {
                return Ok(PyBool::new(py, false).to_owned().into_any());
            }
        }
    }
    if !program.getattr("cost_schema")?.is_none() {
        return host
            .get("fixed_overload_program_is_closed")?
            .call1((program,));
    }
    let data = PyDict::new(py);
    data.call_method1("update", (provenance,))?;
    data.set_item("template_id", body_template)?;
    let body_coverage = PyList::empty(py);
    let mechanics = movement.getattr("mechanic")?;
    for term in coverage.try_iter()? {
        let term = term?;
        if !term.eq(&mechanics)? {
            body_coverage.append(term)?;
        }
    }
    let args = PyDict::new(py);
    args.set_item("destination", "graveyard")?;
    args.set_item("provenance", data)?;
    args.set_item("coverage", body_coverage)?;
    let body = host.get("replace")?.call((program,), Some(&args))?;
    body_is_closed.call1((body,))
}

#[pyfunction]
fn is_double_target_player_life_total(text: &str) -> bool {
    text.eq_ignore_ascii_case("Double target player's life total.")
        || text.eq_ignore_ascii_case("Double target player’s life total.")
}

pub(crate) fn register(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_class::<TerminalSpellCompiler>()?;
    module.add_function(wrap_pyfunction!(
        is_double_target_player_life_total,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(terminal_exile_body, module)?)?;
    module.add_function(wrap_pyfunction!(terminal_shuffle_body, module)?)?;
    module.add_function(wrap_pyfunction!(terminal_bottom_body, module)?)?;
    module.add_function(wrap_pyfunction!(terminal_conditional_return_body, module)?)?;
    module.add_function(wrap_pyfunction!(terminal_spell_compiler, module)?)?;
    module.add_function(wrap_pyfunction!(terminal_spell_program_closed, module)?)?;
    Ok(())
}
