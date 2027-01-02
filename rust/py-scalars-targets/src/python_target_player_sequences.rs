use crate::target_player_sequences::{
    FIXED_PAIR_DRAW_TEMPLATE, GROUP_ID, GROUP_REFERENCE, Sequence, is_shared_player_child,
    ordinary_shared_operation, parse,
};
use pyo3::exceptions::{PyAttributeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyInt, PyList, PyMapping, PyTuple};
use std::collections::BTreeSet;

const SEQUENCE_CAPABILITY: &str = "resolution.effect.fixed_target_player_sequence";
const SEQUENCE_MECHANIC: &str = "fixed-target-player-effect-sequence";
const ORDERED_CAPABILITY: &str = "resolution.effect.opponent_sacrifice_discard_life_draw_gain";
const INSPECTION: &str = "fixed_hand_inspection";
const HAND_COUNT: &str = "target-player-hand-count-amount";

fn hand_size_gain(py: Python<'_>) -> PyResult<Bound<'_, PyAny>> {
    np_python_bridge::python_scalar_bridge::attr(
        py,
        "quorune.rules.target_hand_count_shapes",
        "upkeep_target_hand_life_effect",
    )?
    .call0()
}
const REVALIDATE: &str = "target.revalidate_resolution";

#[pyfunction]
pub fn fixed_clause_mechanics(mechanics: Vec<String>, targeted: bool) -> Vec<String> {
    mechanics
        .into_iter()
        .filter(|mechanic| {
            mechanic != "fixed-effect-clause-sequence" && (targeted || mechanic != "cr-115-targets")
        })
        .collect()
}

fn pair_draw(py: Python<'_>) -> PyResult<(Bound<'_, PyTuple>, Bound<'_, PyDict>)> {
    let draw = PyDict::new(py);
    draw.set_item("op", "draw_each_player")?;
    draw.set_item("players", GROUP_REFERENCE)?;
    draw.set_item("count", 1)?;
    let group = PyDict::new(py);
    group.set_item("id", GROUP_ID)?;
    group.set_item("zones", ["player"])?;
    group.set_item("categories", ["player"])?;
    group.set_item("count", 2)?;
    group.set_item("distinct", true)?;
    let schema = PyDict::new(py);
    schema.set_item("groups", PyList::new(py, [group])?)?;
    Ok((PyTuple::new(py, [draw])?, schema))
}

fn mapping<'py>(value: &Bound<'py, PyAny>) -> PyResult<Bound<'py, PyDict>> {
    let result = PyDict::new(value.py());
    result.update(value.cast::<PyMapping>()?)?;
    Ok(result)
}

fn matches_reference(value: &Bound<'_, PyAny>, expected: &str) -> PyResult<bool> {
    Ok(value
        .extract::<String>()
        .is_ok_and(|actual| actual == expected))
}

fn exact_int(value: &Bound<'_, PyAny>, expected: i64) -> bool {
    value.is_exact_instance_of::<PyInt>()
        && value
            .extract::<i64>()
            .is_ok_and(|number| number == expected)
}

#[pyfunction(signature = (normalized, leaf_compilers, observe, half_library_draw, half_library_loss, half_library_mechanic, *, partition_source=None))]
pub fn compile_fixed_player_sequence<'py>(
    normalized: &str,
    leaf_compilers: &Bound<'py, PyTuple>,
    observe: &Bound<'py, PyAny>,
    half_library_draw: &Bound<'py, PyAny>,
    half_library_loss: &Bound<'py, PyAny>,
    half_library_mechanic: &str,
    partition_source: Option<&str>,
) -> PyResult<Option<Bound<'py, PyTuple>>> {
    let py = leaf_compilers.py();
    if let Some(source) = partition_source {
        if let Some((spans, lowered)) =
            crate::target_player_sequences::optional_other_boost(normalized)
        {
            return Ok(Some((PyTuple::new(py, spans)?, lowered).into_pyobject(py)?));
        }
        if let Some(spans) = crate::target_player_sequences::draw_loss_counter(normalized)
            .or_else(|| crate::target_player_sequences::mixed_public_pair(normalized, source))
        {
            return Ok(Some(
                (PyTuple::new(py, spans)?, py.None()).into_pyobject(py)?,
            ));
        }
        if let Some(spans) = crate::target_player_sequences::life_damage_draw(normalized, source) {
            return Ok(Some(
                (PyTuple::new(py, spans)?, py.None()).into_pyobject(py)?,
            ));
        }
        return Ok(None);
    }
    let Some(plan) = parse(normalized) else {
        return Ok(None);
    };
    match plan {
        Sequence::RevealThenGain => {
            let inspection = observe.call0()?;
            if inspection.is_none() {
                return Ok(None);
            }
            let mut mechanics = inspection.get_item(3)?.extract::<Vec<String>>()?;
            mechanics.extend(
                [
                    SEQUENCE_MECHANIC,
                    "cr-119-life",
                    "scalar-effect-amount",
                    "declared-effect-amount",
                    HAND_COUNT,
                ]
                .map(str::to_owned),
            );
            let effects = PyTuple::new(
                py,
                [inspection.get_item(1)?.get_item(0)?, hand_size_gain(py)?],
            )?;
            let result = (
                "fixed-target-player-effect-sequence-v1",
                effects,
                inspection.get_item(2)?,
                PyTuple::new(py, mechanics)?,
            )
                .into_pyobject(py)?;
            Ok(Some(result))
        }
        Sequence::TappedLoss(kind) => {
            let descriptor = np_python_bridge::python_scalar_bridge::attr(
                py,
                "quorune.rules.target_player_query_amounts",
                "tapped_permanent_loss",
            )?;
            Ok(Some(descriptor.call1((kind,))?.cast_into::<PyTuple>()?))
        }
        Sequence::DrawTwo => {
            let (effects, schema) = pair_draw(py)?;
            let mechanics = PyTuple::new(py, ["cr-121-drawing-a-card", "cr-115-targets"])?;
            let result =
                (FIXED_PAIR_DRAW_TEMPLATE, effects, schema, mechanics).into_pyobject(py)?;
            Ok(Some(result))
        }
        Sequence::HalfLibrary => {
            let loss =
                half_library_loss.call1(("Target player loses half their life, rounded up.",))?;
            let mut effects = vec![half_library_draw.call0()?];
            effects.extend(
                loss.getattr("effects")?
                    .try_iter()?
                    .collect::<PyResult<Vec<_>>>()?,
            );
            let mut mechanics = vec![
                SEQUENCE_MECHANIC.to_owned(),
                half_library_mechanic.to_owned(),
                "cr-121-drawing-a-card".to_owned(),
            ];
            mechanics.extend(loss.getattr("mechanics")?.extract::<Vec<String>>()?);
            let result = (
                "fixed-target-player-effect-sequence-v1",
                PyTuple::new(py, effects)?,
                loss.getattr("target_schema")?,
                PyTuple::new(py, mechanics)?,
            )
                .into_pyobject(py)?;
            Ok(Some(result))
        }
        Sequence::Shared { relation, clauses } => {
            let mut effects = Vec::new();
            let mut mechanics = vec![SEQUENCE_MECHANIC.to_owned()];
            let mut schema: Option<Bound<'py, PyDict>> = None;
            for clause in clauses {
                let line = if clause.controller_life {
                    format!("{}.", clause.material)
                } else {
                    format!("Target {relation} {}.", clause.material)
                };
                let Some(compiled) = compile_leaf(&line, leaf_compilers, observe)? else {
                    return Ok(None);
                };
                let result = compiled.get_item(1)?;
                if result.len()? != 1 {
                    return Ok(None);
                }
                let effect = result.get_item(0)?;
                let target = compiled.get_item(2)?;
                if clause.controller_life {
                    if !target.is_none()
                        || !matches_reference(&effect.get_item("op")?, "life")?
                        || !matches_reference(&effect.get_item("player")?, "$controller")?
                    {
                        return Ok(None);
                    }
                } else {
                    if target.is_none() {
                        return Ok(None);
                    }
                    let child = mapping(&target)?;
                    if !child.contains("player_relation")? {
                        child.set_item("player_relation", "any")?;
                    }
                    if let Some(prior) = &schema {
                        if !prior.eq(&child)? {
                            return Ok(None);
                        }
                    }
                    schema = Some(child);
                }
                effects.push(effect);
                for label in compiled.get_item(3)?.extract::<Vec<String>>()? {
                    if !mechanics.contains(&label) {
                        mechanics.push(label);
                    }
                }
            }
            let result = (
                "fixed-target-player-effect-sequence-v1",
                PyTuple::new(py, effects)?,
                schema,
                PyTuple::new(py, mechanics)?,
            )
                .into_pyobject(py)?;
            Ok(Some(result))
        }
    }
}

fn compile_leaf<'py>(
    line: &str,
    compilers: &Bound<'py, PyTuple>,
    observe: &Bound<'py, PyAny>,
) -> PyResult<Option<Bound<'py, PyAny>>> {
    if line.to_ascii_lowercase().ends_with(" at random.") {
        let result = np_python_bridge::python_scalar_bridge::attr(
            observe.py(),
            "quorune.random_discard",
            "random_discard_effect_template",
        )?
        .call1((line,))?;
        return Ok((!result.is_none()).then_some(result));
    }
    if line
        .strip_suffix('.')
        .unwrap_or(line)
        .eq_ignore_ascii_case("Target player reveals their hand")
    {
        let result = observe.call0()?;
        return Ok((!result.is_none()).then_some(result));
    }
    for compiler in compilers.iter() {
        let result = compiler.call1((line,))?;
        if !result.is_none() {
            return if result.is_instance_of::<PyTuple>() {
                Ok(Some(result))
            } else {
                result.call_method0("compiled").map(Some)
            };
        }
    }
    Ok(None)
}

#[pyfunction]
pub fn is_opponent_sacrifice_discard_trigger(
    binding: &Bound<'_, PyAny>,
    body: &str,
) -> PyResult<bool> {
    Ok(matches_reference(&binding.getattr("event")?.getattr("value")?, "permanent.enter")?
        && matches_reference(&binding.getattr("variant")?, "source_enters_or_attacks")?
        && matches_reference(&binding.getattr("active_zone")?, "battlefield")?
        && matches_reference(&binding.getattr("body")?, body)?
        && body.split_whitespace().collect::<Vec<_>>().join(" ").eq_ignore_ascii_case(
            "target opponent sacrifices a creature or planeswalker of their choice, discards a card, and loses 3 life. you draw a card and gain 3 life.",
        ))
}

#[pyfunction]
pub fn compose_opponent_sacrifice_discard<'py>(
    sacrifice: &Bound<'py, PyAny>,
    discard: &Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyTuple>> {
    let py = sacrifice.py();
    let mut effects = Vec::new();
    let mut mechanics = vec![SEQUENCE_MECHANIC.to_owned()];
    for component in [sacrifice, discard] {
        effects.extend(
            component
                .getattr("effects")?
                .try_iter()?
                .collect::<PyResult<Vec<_>>>()?,
        );
        for value in component.getattr("mechanics")?.extract::<Vec<String>>()? {
            if !mechanics.contains(&value) {
                mechanics.push(value);
            }
        }
    }
    for (op, player, amount_field, amount) in [
        ("lose_life", "$target.0", "amount", 3),
        ("draw", "$controller", "count", 1),
        ("life", "$controller", "delta", 3),
    ] {
        let instruction = PyDict::new(py);
        instruction.set_item("op", op)?;
        instruction.set_item("player", player)?;
        instruction.set_item(amount_field, amount)?;
        if op == "draw" {
            instruction.set_item("private", true)?;
        }
        effects.push(instruction.into_any());
    }
    for mechanic in ["cr-119-life", "cr-121-drawing-a-card"] {
        if !mechanics.iter().any(|value| value == mechanic) {
            mechanics.push(mechanic.into());
        }
    }
    Ok((
        PyTuple::new(py, effects)?,
        sacrifice.getattr("target_schema")?,
        PyTuple::new(py, mechanics)?,
    )
        .into_pyobject(py)?)
}

fn mapping_reference<'py>(effect: &Bound<'py, PyAny>, key: &str) -> PyResult<Option<String>> {
    Ok(mapping(effect)?
        .get_item(key)?
        .and_then(|value| value.extract().ok()))
}

fn optional_attribute<'py>(object: &Bound<'py, PyAny>, name: &str) -> PyResult<Bound<'py, PyAny>> {
    match object.getattr(name) {
        Err(error) if error.is_instance_of::<PyAttributeError>(object.py()) => {
            Ok(object.py().None().into_bound(object.py()))
        }
        result => result,
    }
}

fn target_references(value: &Bound<'_, PyAny>, refs: &mut BTreeSet<String>) -> PyResult<()> {
    if let Ok(text) = value.extract::<String>() {
        if text.starts_with("$target.") {
            refs.insert(text);
        }
    } else if value.is_instance_of::<PyList>() || value.is_instance_of::<PyTuple>() {
        for child in value.try_iter()? {
            target_references(&child?, refs)?;
        }
    } else if let Ok(map) = value.cast::<PyMapping>() {
        for field in map.values()?.iter() {
            target_references(&field, refs)?;
        }
    }
    Ok(())
}

fn pair_matches(effects: &Bound<'_, PyAny>, target_schema: &Bound<'_, PyAny>) -> PyResult<bool> {
    if effects.len()? != 1 || target_schema.is_none() {
        return Ok(false);
    }
    let first = effects.get_item(0)?;
    let actual = mapping(&first)?;
    if actual
        .get_item("op")?
        .and_then(|value| value.extract::<String>().ok())
        .as_deref()
        != Some("draw_each_player")
        || actual
            .get_item("players")?
            .and_then(|value| value.extract::<String>().ok())
            .as_deref()
            != Some(GROUP_REFERENCE)
    {
        return Ok(false);
    }
    let (canonical, schema) = pair_draw(first.py())?;
    if !actual
        .get_item("count")?
        .is_some_and(|value| value.is_exact_instance_of::<PyInt>())
        || !actual.eq(canonical.get_item(0)?)?
        || !target_schema.eq(&schema)?
    {
        return Ok(false);
    }
    let group = target_schema.get_item("groups")?.get_item(0)?;
    Ok(exact_int(&group.get_item("count")?, 2)
        && group.get_item("distinct")?.is_exact_instance_of::<PyBool>())
}

fn ordered_matches(
    effects: &Bound<'_, PyAny>,
    target_schema: &Bound<'_, PyAny>,
    expected: &Bound<'_, PyAny>,
    freeze: &Bound<'_, PyAny>,
) -> PyResult<bool> {
    if effects.len()? != 5 || target_schema.is_none() {
        return Ok(false);
    }
    let schema = mapping(target_schema)?;
    if !schema
        .get_item("count")?
        .is_some_and(|value| value.is_exact_instance_of::<PyInt>())
        || !freeze
            .call1((target_schema,))?
            .eq(freeze.call1((expected.get_item(1)?,))?)?
    {
        return Ok(false);
    }
    let expected_effects = expected.get_item(0)?;
    for index in 0..5 {
        let provided = mapping(&effects.get_item(index)?)?;
        if !freeze
            .call1((&provided,))?
            .eq(freeze.call1((expected_effects.get_item(index)?,))?)?
        {
            return Ok(false);
        }
        if index == 3
            && !provided
                .get_item("private")?
                .is_some_and(|v| v.is_exact_instance_of::<PyBool>())
        {
            return Ok(false);
        }
    }
    Ok(true)
}

fn compare_shared_schema(schema: &Bound<'_, PyAny>, relation: &str) -> PyResult<bool> {
    let expected = PyDict::new(schema.py());
    expected.set_item("zones", ["player"])?;
    expected.set_item("categories", ["player"])?;
    expected.set_item("count", 1)?;
    expected.set_item("player_relation", relation)?;
    schema.eq(expected)
}

#[pyfunction]
pub fn target_player_node_dependencies<'py>(
    effects: &Bound<'py, PyAny>,
    target_schema: &Bound<'py, PyAny>,
    mechanics: BTreeSet<String>,
    expected_ordered: &Bound<'py, PyAny>,
    resolve_child: &Bound<'py, PyAny>,
    freeze: &Bound<'py, PyAny>,
) -> PyResult<Vec<String>> {
    if pair_matches(effects, target_schema)? {
        let has_rules =
            mechanics.contains("cr-121-drawing-a-card") && mechanics.contains("cr-115-targets");
        return Ok(if has_rules {
            vec![REVALIDATE.into(), "zone.draw.library_to_hand".into()]
        } else {
            Vec::new()
        });
    }
    if !mechanics.contains(SEQUENCE_MECHANIC) || target_schema.is_none() {
        return Ok(Vec::new());
    }
    let count = effects.len()?;
    let python = effects.py();
    let component_mechanics: Vec<_> = mechanics
        .iter()
        .filter(|value| *value != SEQUENCE_MECHANIC)
        .collect();
    let component_mechanics = PyTuple::new(python, component_mechanics)?;
    if count == 5 {
        let expected = expected_ordered.call0()?;
        if !ordered_matches(effects, target_schema, &expected, freeze)? {
            return Ok(Vec::new());
        }
        let mut dependencies = vec![
            ORDERED_CAPABILITY.into(),
            SEQUENCE_CAPABILITY.into(),
            REVALIDATE.into(),
        ];
        for index in 0..5 {
            let child = PyTuple::new(python, [effects.get_item(index)?])?;
            let schema = if index < 3 {
                target_schema.clone()
            } else {
                python.None().into_bound(python)
            };
            let owned = resolve_child
                .call1((child, schema, &component_mechanics))?
                .extract::<Vec<String>>()?;
            if owned.is_empty() {
                return Ok(Vec::new());
            }
            dependencies.extend(owned);
        }
        return Ok(dependencies);
    }
    if !(2..=4).contains(&count) {
        return Ok(Vec::new());
    }
    let schema = mapping(target_schema)?;
    let Some(relation) = schema
        .get_item("player_relation")?
        .and_then(|value| value.extract::<String>().ok())
    else {
        return Ok(Vec::new());
    };
    if !matches!(relation.as_str(), "any" | "opponent")
        || !compare_shared_schema(target_schema, &relation)?
    {
        return Ok(Vec::new());
    }
    let items: Vec<_> = effects.try_iter()?.collect::<PyResult<_>>()?;
    let operations: Vec<_> = items
        .iter()
        .map(|value| mapping_reference(value, "op"))
        .collect::<PyResult<Vec<_>>>()?;
    if operations
        .iter()
        .any(|op| op.as_deref() == Some("discard_random_cards"))
        && (count != 2
            || operations[0].as_deref() != Some("discard_random_cards")
            || operations[1].as_deref() != Some("choose_cards_apnap")
            || mapping_reference(&items[1], "then")?.as_deref() != Some("discard")
            || !mapping(&items[0])?
                .get_item("count")?
                .is_some_and(|n| exact_int(&n, 1))
            || !mapping(&items[1])?
                .get_item("count")?
                .is_some_and(|n| exact_int(&n, 1)))
    {
        return Ok(Vec::new());
    }
    if count == 2
        && operations
            .iter()
            .any(|value| value.as_deref() == Some(INSPECTION))
    {
        let loss_reveal = operations[0].as_deref() == Some("lose_life")
            && operations[1].as_deref() == Some(INSPECTION)
            && is_public_whole_hand_pair(&items[0], &items[1])?;
        // The scalar amount owner projects a single hand-count unit to 2
        // for the fixed-value shape pass. Runtime checks the full producer.
        let reveal_gain = operations[0].as_deref() == Some(INSPECTION)
            && operations[1].as_deref() == Some("life")
            && mapping_reference(&items[0], "inspection")?.as_deref() == Some("reveal")
            && mapping_reference(&items[0], "action")?.as_deref() == Some("observe")
            && mapping_reference(&items[1], "player")?.as_deref() == Some("$controller")
            && mapping(&items[1])?
                .get_item("delta")?
                .is_some_and(|value| exact_int(&value, 2));
        if relation != "any" || !(loss_reveal || reveal_gain) {
            return Ok(Vec::new());
        }
    } else if operations
        .iter()
        .any(|value| value.as_deref() == Some(INSPECTION))
    {
        return Ok(Vec::new());
    }
    let mut dependencies = BTreeSet::from([SEQUENCE_CAPABILITY.to_owned(), REVALIDATE.to_owned()]);
    let mut any_target = false;
    for (effect, operation) in items.into_iter().zip(operations) {
        let Some(operation) = operation else {
            return Ok(Vec::new());
        };
        if !ordinary_shared_operation(&operation) {
            return Ok(Vec::new());
        }
        let mut references = BTreeSet::new();
        target_references(&effect, &mut references)?;
        let player = mapping_reference(&effect, "player")?;
        let Some(controller) = is_shared_player_child(
            &operation,
            player.as_deref(),
            references.iter().map(String::as_str),
        ) else {
            return Ok(Vec::new());
        };
        any_target |= !controller;
        let child_schema = if controller {
            python.None().into_bound(python)
        } else if operation == "place_player_counters" && relation == "any" {
            let reduced = mapping(target_schema)?;
            reduced.del_item("player_relation")?;
            reduced.into_any()
        } else {
            target_schema.clone()
        };
        let child = PyTuple::new(python, [effect])?;
        let owned = resolve_child
            .call1((child, child_schema, &component_mechanics))?
            .extract::<Vec<String>>()?;
        if owned.is_empty() {
            return Ok(Vec::new());
        }
        dependencies.extend(owned);
    }
    Ok(if any_target {
        dependencies.into_iter().collect()
    } else {
        Vec::new()
    })
}

fn is_public_whole_hand_pair(
    first: &Bound<'_, PyAny>,
    second: &Bound<'_, PyAny>,
) -> PyResult<bool> {
    let first = mapping(first)?;
    Ok(first.len() == 3
        && first
            .get_item("amount")?
            .is_some_and(|value| exact_int(&value, 1))
        && mapping_reference(first.as_any(), "player")?.as_deref() == Some("$target.0")
        && mapping_reference(second, "inspection")?.as_deref() == Some("reveal")
        && mapping_reference(second, "action")?.as_deref() == Some("observe"))
}

fn fixed_pair_runtime_dependencies(
    program: &Bound<'_, PyAny>,
    effects: &Bound<'_, PyAny>,
    target: &Bound<'_, PyAny>,
    coverage: &BTreeSet<String>,
) -> PyResult<Option<Vec<String>>> {
    let provenance = optional_attribute(program, "provenance")?;
    let declared_pair = !provenance.is_none()
        && mapping_reference(&provenance, "template_id")?.as_deref()
            == Some(FIXED_PAIR_DRAW_TEMPLATE);
    let matches_pair = pair_matches(effects, target)?;
    if !declared_pair && !matches_pair {
        return Ok(None);
    }
    let handlers = program.getattr("handlers")?;
    let activation = matches_reference(&program.getattr("event")?, "activate")?
        && matches_reference(&program.getattr("active_zone")?, "battlefield")?
        && !program.getattr("cost_schema")?.is_none()
        && handlers.len()? == 1
        && mapping_reference(&handlers.get_item(0)?, "handler_id")?.as_deref()
            == Some("activation.catalog.pinned.v1");
    let spell = declared_pair
        && matches_reference(&program.getattr("event")?, "resolve")?
        && matches_reference(&program.getattr("active_zone")?, "stack")?
        && program
            .getattr("ability_id")?
            .extract::<String>()?
            .starts_with("spell:")
        && program.getattr("cost_schema")?.is_none()
        && handlers.is_empty()?;
    if !matches_pair
        || !(activation || spell)
        || !program.getattr("event_condition")?.is_none()
        || !program.getattr("trigger_limit")?.is_none()
        || !coverage.contains("cr-121-drawing-a-card")
        || !coverage.contains("cr-115-targets")
    {
        return Err(PyValueError::new_err(
            "Fixed pair draw requires an original activation or spell and two player targets",
        ));
    }
    Ok(Some(vec![
        REVALIDATE.into(),
        "zone.draw.library_to_hand".into(),
    ]))
}

fn ordered_runtime_dependencies<'py>(
    program: &Bound<'py, PyAny>,
    effects: &Bound<'py, PyAny>,
    target: &Bound<'py, PyAny>,
    coverage: &BTreeSet<String>,
    expected_ordered: &Bound<'py, PyAny>,
    expected_subscription: &Bound<'py, PyAny>,
    current_fragment: &str,
    resolve_child: &Bound<'py, PyAny>,
    freeze: &Bound<'py, PyAny>,
) -> PyResult<Option<Vec<String>>> {
    let declared: Vec<String> = program.getattr("capability_dependencies")?.extract()?;
    if !declared.iter().any(|name| name == ORDERED_CAPABILITY) {
        if effects.len()? != 5
            || !ordered_matches(effects, target, &expected_ordered.call0()?, freeze)?
        {
            return Ok(None);
        }
    }
    let required = target_player_node_dependencies(
        effects,
        target,
        coverage.clone(),
        expected_ordered,
        resolve_child,
        freeze,
    )?;
    let condition = program.getattr("event_condition")?;
    if required.is_empty()
        || !matches_reference(&program.getattr("event")?, "permanent.enter")?
        || !matches_reference(&program.getattr("active_zone")?, "battlefield")?
        || !program.getattr("cost_schema")?.is_none()
        || !program.getattr("trigger_limit")?.is_none()
        || program.getattr("handlers")?.is_truthy()?
        || condition.is_none()
        || !freeze
            .call1((condition,))?
            .eq(freeze.call1((expected_subscription.call0()?,))?)?
        || ![
            SEQUENCE_MECHANIC,
            current_fragment,
            "fixed_multi_event_subscription",
        ]
        .into_iter()
        .all(|value| coverage.contains(value))
    {
        return Err(PyValueError::new_err(
            "The ordered opponent result needs the complete sequence and original entry-or-attack trigger",
        ));
    }
    let mut result = required;
    result.extend(
        [
            "trigger.subscription.fixed_multi_event",
            "trigger.event.normalized_zone_change",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        ]
        .map(str::to_owned),
    );
    Ok(Some(result))
}

#[pyfunction]
pub fn target_player_runtime_dependencies<'py>(
    program: &Bound<'py, PyAny>,
    nested: &Bound<'py, PyAny>,
    expected_ordered: &Bound<'py, PyAny>,
    expected_subscription: &Bound<'py, PyAny>,
    current_fragment: &str,
    resolve_child: &Bound<'py, PyAny>,
    freeze: &Bound<'py, PyAny>,
    verify_half_draw: &Bound<'py, PyAny>,
    composed_scope: &Bound<'py, PyAny>,
    resolve_program: &Bound<'py, PyAny>,
) -> PyResult<Vec<String>> {
    let effects = program.getattr("effects")?;
    let target = program.getattr("target_schema")?;
    let coverage: BTreeSet<String> = program
        .getattr("coverage")?
        .extract::<Vec<_>>()?
        .into_iter()
        .collect();
    if let Some(required) = fixed_pair_runtime_dependencies(program, &effects, &target, &coverage)?
    {
        return Ok(required);
    }
    if let Some(required) = ordered_runtime_dependencies(
        program,
        &effects,
        &target,
        &coverage,
        expected_ordered,
        expected_subscription,
        current_fragment,
        resolve_child,
        freeze,
    )? {
        return Ok(required);
    }
    verify_half_draw.call1((program, nested))?;
    let mut hand_inspections = Vec::new();
    for effect in nested.try_iter()? {
        let value = effect?;
        if mapping_reference(&value, "op")?.as_deref() == Some(INSPECTION) {
            hand_inspections.push(value);
        }
    }
    if !coverage.contains(SEQUENCE_MECHANIC) {
        for inspection in hand_inspections {
            if mapping_reference(&inspection, "inspection")?.as_deref() == Some("reveal")
                && mapping_reference(&inspection, "action")?.as_deref() == Some("observe")
            {
                return Err(PyValueError::new_err(
                    "Public whole-hand observation requires its closed target player sequence",
                ));
            }
        }
        return Ok(Vec::new());
    }
    let scoped = composed_scope.call1((program,))?;
    if !scoped.is_none() {
        return scoped.extract();
    }
    let mechanics: BTreeSet<_> = coverage
        .into_iter()
        .filter(|value| !matches!(value.as_str(), "generated_oracle_ir" | "spell_resolution"))
        .collect();
    let reveal_gain = !hand_inspections.is_empty()
        && effects.len()? == 2
        && mapping_reference(&effects.get_item(0)?, "op")?.as_deref() == Some(INSPECTION);
    if reveal_gain
        && (!mechanics.contains(HAND_COUNT)
            || !mechanics.contains("scalar-effect-amount")
            || !matches_reference(&program.getattr("event")?, "resolve")?
            || !matches_reference(&program.getattr("active_zone")?, "stack")?
            || !optional_attribute(program, "cost_schema")?.is_none()
            || !freeze
                .call1((effects.get_item(1)?,))?
                .eq(freeze.call1((hand_size_gain(program.py())?,))?)?)
    {
        return Err(PyValueError::new_err(
            "Hand reveal requires the exact controller gain from this player's hand",
        ));
    }
    let required = if hand_inspections.is_empty() || reveal_gain {
        let labels = PyTuple::new(program.py(), mechanics)?;
        resolve_program
            .call1((
                &effects,
                &target,
                labels,
                optional_attribute(program, "cost_schema")?,
            ))?
            .extract()?
    } else {
        target_player_node_dependencies(
            &effects,
            &target,
            mechanics,
            expected_ordered,
            resolve_child,
            freeze,
        )?
    };
    if !required
        .iter()
        .any(|value: &String| value == SEQUENCE_CAPABILITY)
    {
        return Err(PyValueError::new_err(
            "Shared player sequence lacks its closed child shapes and one target schema",
        ));
    }
    Ok(required)
}
