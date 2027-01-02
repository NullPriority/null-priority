//! Deterministic whole-program win authority and live characteristic checks.

use std::collections::HashMap;

use pyo3::exceptions::{PyIndexError, PyKeyError, PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyInt, PyList, PySet, PyString};

use np_python_bridge::python_scalar_bridge::{
    Value, attr, call, exact_fields, exact_int, fields, get, map, string, truth, tuple, values,
};

const RULES: &str = "quorune.rules.upkeep_game_win";
const IMMUTABLE: &str = "quorune.replacement.immutable";
const CHAR: &str = "quorune.characteristic_fragments";
const COND: &str = "quorune.continuous_conditions";
const QUERIES: &str = "quorune.object_predicate";
const CURRENT: &str = "quorune.continuous_effect_state";
const ARTIFACT: &str = "shared_artifact_name_win_threshold";
const WIN: &str = "effect.player.game_win";
const WORLD: &str = "controlled_basic_land_and_creature_color_coverage_version";
const WORLD_TEMPLATE: &str = "live-basic-land-type-and-creature-color-win-v1";
const WORLD_CAPABILITIES: &[&str] = &[WIN, "resolution.effect.public_condition"];

fn error(message: &str) -> PyErr {
    PyValueError::new_err(message.to_owned())
}
fn fields_equal(first: &Value<'_>, second: &Value<'_>) -> PyResult<bool> {
    let class = attr(first.py(), IMMUTABLE, "FrozenMap")?;
    class.call1((first,))?.eq(class.call1((second,))?)
}
fn source_event(effect: &Value<'_>, event: &str, zone: &str) -> PyResult<bool> {
    Ok(effect.getattr("event")?.eq(event)? && effect.getattr("active_zone")?.eq(zone)?)
}
fn list_of<'py>(py: Python<'py>, rows: &[&str]) -> PyResult<Value<'py>> {
    tuple(
        py,
        &rows
            .iter()
            .map(|value| string(py, value))
            .collect::<Vec<_>>(),
    )
}
fn make_win<'py>(player: &Value<'py>) -> PyResult<Value<'py>> {
    Ok(fields!(player.py(), "op" => "win_game", "player" => player).into_any())
}
fn world_win<'py>(py: Python<'py>) -> PyResult<Value<'py>> {
    let data = fields!(py, "op" => "win_game", "player" => "$controller");
    data.set_item(WORLD, 1)?;
    Ok(data.into_any())
}
fn win_marker(effects: &Value<'_>, field: &str) -> PyResult<bool> {
    for effect in effects.try_iter()? {
        if effect?.contains(field)? {
            return Ok(true);
        }
    }
    Ok(false)
}
fn node_world<'py>(
    effects: &Value<'py>,
    target: &Value<'py>,
    cost: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = effects.py();
    if !target.is_none() || !cost.is_none() || effects.len()? != 1 {
        return tuple(py, &[]);
    }
    let instruction = effects.get_item(0)?;
    if !exact_int(&get(&instruction, WORLD)?, 1)? || !fields_equal(&instruction, &world_win(py)?)? {
        return tuple(py, &[]);
    }
    list_of(py, WORLD_CAPABILITIES)
}
fn world_dependencies<'py>(program: &Value<'py>) -> PyResult<Option<Value<'py>>> {
    let py = program.py();
    let effects = program.getattr("effects")?;
    let handlers = program.getattr("handlers")?;
    let marker = call(
        py,
        "quorune.rules.effect_shape_walkers",
        "contains_nested_key",
        ((&effects, &handlers), WORLD),
        None,
    )?;
    let template = get(&program.getattr("provenance")?, "template_id")?;
    if !truth(&marker)? && !template.eq(WORLD_TEMPLATE)? {
        return Ok(None);
    }
    let required = node_world(
        &effects,
        &program.getattr("target_schema")?,
        &program.getattr("cost_schema")?,
    )?;
    if !template.eq(WORLD_TEMPLATE)?
        || !truth(&required)?
        || !source_event(program, "resolve", "stack")?
        || !truth(
            &program
                .getattr("ability_id")?
                .call_method1("startswith", ("spell:",))?,
        )?
        || !program.getattr("event_condition")?.is_none()
        || !program.getattr("trigger_limit")?.is_none()
        || truth(&handlers)?
    {
        return Err(error(
            "Control coverage victory requires its whole original untargeted resolving spell",
        ));
    }
    Ok(Some(required))
}

const BASIC_LAND: &[&str] = &["plains", "island", "swamp", "mountain", "forest"];
const COLORS: &[&str] = &["W", "U", "B", "R", "G"];

fn collective_match<'py>(host: &Value<'py>, seat: &Value<'py>) -> PyResult<bool> {
    let py = host.py();
    let zones = PySet::new(py, ["battlefield"])?;
    let objects = host.call_method(
        "_semantic_event_sources",
        (),
        Some(&fields!(py, "zones" => zones)),
    )?;
    let project = host.getattr("_public_object_query_result")?;
    let mut basic_mask = 0u8;
    let mut color_mask = 0u8;
    let full = (1u8 << BASIC_LAND.len()) - 1;
    for permanent in objects.try_iter()? {
        let card = permanent?;
        if !card.getattr("zone")?.eq("battlefield")?
            || !card.getattr("controller")?.eq(seat)?
            || truth(&card.getattr("phased_out")?)?
        {
            continue;
        }
        let row = project.call1((card,))?;
        if truth(&row.getattr("phased_out")?)? || !row.getattr("controller")?.eq(seat)? {
            continue;
        }
        let types = row.getattr("types")?;
        if types.contains("land")? {
            let facts = row.getattr("subtypes")?;
            for (i, basic) in BASIC_LAND.iter().enumerate() {
                if facts.contains(*basic)? {
                    basic_mask |= 1 << i;
                }
            }
        }
        if types.contains("creature")? {
            let facts = row.getattr("colors")?;
            for (i, color) in COLORS.iter().enumerate() {
                if facts.contains(*color)? {
                    color_mask |= 1 << i;
                }
            }
        }
        if basic_mask == full && color_mask == full {
            return Ok(true);
        }
    }
    Ok(false)
}

fn resolving_world_win<'py>(
    host: &Value<'py>,
    item: &Value<'py>,
    original: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = host.py();
    let player = item.getattr("controller")?;
    let program = host
        .getattr("semantics")?
        .call_method1("get", (item.getattr("semantic_key")?,))?;
    let kind = item.getattr("kind")?;
    if (!kind.eq("spell")? && !kind.eq("spell_copy")?)
        || !get(&item.getattr("context")?, "currently_resolving")?
            .is(&pyo3::types::PyBool::new(py, true))
        || !host.getattr("active_seats")?.contains(&player)?
        || truth(&item.getattr("targets")?)?
        || program.is_none()
        || !truth(&host.call_method1("semantic_program_is_current_trusted", (&program,))?)?
        || world_dependencies(&program)?.is_none()
        || !fields_equal(original, &world_win(py)?)?
    {
        return Err(error(
            "Control coverage victory lost its authenticated resolving spell",
        ));
    }
    if collective_match(host, &player)? {
        make_win(&player)
    } else {
        Ok(py.None().into_bound(py))
    }
}

fn old_artifact_instructions<'py>(py: Python<'py>) -> PyResult<Value<'py>> {
    let copy = "quorune.token_copy_recipes";
    let kwargs = fields!(py, "schema_version" => attr(py, copy, "ENCHANTED_ARTIFACT_COPY_VERSION")?, "attachment_kind" => "enchanted");
    let recipe = call(
        py,
        copy,
        "TokenCopyRecipeSpec",
        ("source_attachment",),
        Some(&kwargs),
    )?;
    let create = fields!(py, "op" => "create_token", "controller" => "$controller", "quantity" => 1,
        "copy_spec" => recipe.call_method0("to_dict")?);
    let win = fields!(py, "op" => "win_game", "player" => "$controller");
    win.set_item(ARTIFACT, 8)?;
    tuple(py, &[create.into_any(), win.into_any()])
}

fn uses_artifact(effects: &Value<'_>) -> PyResult<bool> {
    let py = effects.py();
    if win_marker(effects, ARTIFACT)? {
        return Ok(true);
    }
    let copy = "quorune.token_copy_recipes";
    let version = attr(py, copy, "ENCHANTED_ARTIFACT_COPY_VERSION")?;
    for recipe in call(py, copy, "copy_recipes", (effects,), None)?.try_iter()? {
        if recipe?.getattr("schema_version")?.eq(&version)? {
            return Ok(true);
        }
    }
    Ok(false)
}

fn artifact_node_dependencies<'py>(
    effects: &Value<'py>,
    target: &Value<'py>,
    cost: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = effects.py();
    if win_marker(effects, WORLD)? {
        return node_world(effects, target, cost);
    }
    if !uses_artifact(effects)? {
        return Ok(py.None().into_bound(py));
    }
    if !target.is_none()
        || !cost.is_none()
        || effects.len()? != 2
        || !get(&effects.get_item(0)?, "quantity")?
            .get_type()
            .is(&py.get_type::<PyInt>())
        || !get(&effects.get_item(1)?, ARTIFACT)?
            .get_type()
            .is(&py.get_type::<PyInt>())
    {
        return tuple(py, &[]);
    }
    let known = old_artifact_instructions(py)?;
    for index in 0..2 {
        if !fields_equal(&effects.get_item(index)?, &known.get_item(index)?)? {
            return tuple(py, &[]);
        }
    }
    attr(py, RULES, "ARTIFACT_COPY_UPKEEP_WIN_DEPENDENCIES")
}

fn event_equality<'py>(py: Python<'py>, name: &str, value: &str) -> PyResult<Value<'py>> {
    Ok(fields!(py, "field" => name, "op" => "eq", "value" => value).into_any())
}

fn artifact_runtime_dependencies<'py>(program: &Value<'py>) -> PyResult<Value<'py>> {
    let py = program.py();
    let required = artifact_node_dependencies(
        &program.getattr("effects")?,
        &program.getattr("target_schema")?,
        &program.getattr("cost_schema")?,
    )?;
    let condition = fields!(py, "all" => PyList::new(py, [event_equality(py, "player", "$source.controller")?, event_equality(py, "step", "upkeep")?])?);
    let coverage = program.getattr("coverage")?;
    let current = attr(
        py,
        "quorune.ability_fragments",
        "CURRENT_ABILITY_FRAGMENT_COVERAGE",
    )?;
    let intervening = attr(py, COND, "FIXED_PUBLIC_STATE_INTERVENING_COVERAGE")?;
    if !truth(&required)?
        || !source_event(program, "step.begin", "battlefield")?
        || truth(&program.getattr("handlers")?)?
        || !program.getattr("trigger_limit")?.is_none()
        || coverage.contains("intervening_condition")?
        || coverage.contains(intervening)?
        || !coverage.contains(current)?
        || !fields_equal(&program.getattr("event_condition")?, condition.as_any())?
    {
        return Err(error(
            "Artifact copy and name check require the exact ordinary controller upkeep",
        ));
    }
    Ok(required)
}

fn bind_original_artifact<'py>(
    host: &Value<'py>,
    item: &Value<'py>,
    effect: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = host.py();
    let program = host
        .getattr("semantics")?
        .call_method1("get", (item.getattr("semantic_key")?,))?;
    let actor = item.getattr("controller")?;
    let context = item.getattr("context")?;
    if !item.getattr("kind")?.eq("triggered_ability")?
        || !get(&context, "currently_resolving")?.is(&pyo3::types::PyBool::new(py, true))
        || !get(&context, "event")?.eq("step.begin")?
        || !get(&context, "step")?.eq("upkeep")?
        || !host
            .getattr("state")?
            .getattr("players")?
            .contains(get(&context, "player")?)?
        || !host.getattr("active_seats")?.contains(&actor)?
        || truth(&item.getattr("targets")?)?
        || program.is_none()
        || !truth(&host.call_method1("semantic_program_is_current_trusted", (&program,))?)?
        || !truth(&artifact_runtime_dependencies(&program)?)?
        || !fields_equal(effect, &old_artifact_instructions(py)?.get_item(1)?)?
    {
        return Err(error(
            "The artifact name check requires its original resolving upkeep ability",
        ));
    }
    let predicate = call(
        py,
        QUERIES,
        "ObjectQuerySpec",
        (),
        Some(
            &fields!(py, "zones" => ("battlefield",), "controller" => &actor, "types_all" => ("artifact",)),
        ),
    )?;
    let artifacts = call(
        py,
        CURRENT,
        "matching_battlefield_objects",
        (host, predicate),
        None,
    )?;
    let names = attr(
        py,
        "quorune.carddb_characteristics",
        "public_object_rules_names",
    )?;
    let mut tally = HashMap::<String, usize>::new();
    for permanent in artifacts.try_iter()? {
        let object = permanent?;
        let rules = names.call1((
            &object,
            host.call_method1("_effective_card_data", (&object,))?,
            host.call_method1("card_record", (&object,))?,
        ))?;
        let unique = PySet::new(py, values(&rules)?)?;
        for name in unique.iter() {
            let amount = tally.entry(name.extract()?).or_default();
            *amount += 1;
        }
    }
    if tally.values().any(|count| *count >= 8) {
        make_win(&actor)
    } else {
        Ok(py.None().into_bound(py))
    }
}

fn condition_kind<'py>(py: Python<'py>, name: &str) -> PyResult<Value<'py>> {
    attr(py, COND, "FixedPublicStateConditionKind")?.getattr(name)
}
fn condition_is(value: &Value<'_>, name: &str) -> PyResult<bool> {
    Ok(value.getattr("kind")?.is(condition_kind(value.py(), name)?))
}

fn exact_quantity<'py>(amount: &Value<'py>, resource: &str) -> PyResult<Value<'py>> {
    let py = amount.py();
    let vocabulary = attr(py, RULES, "_EXACT_QUANTITY_KINDS")?;
    let mut terms = Vec::new();
    for kind in vocabulary.get_item(resource)?.try_iter()? {
        terms.push(call(
            py,
            COND,
            "FixedPublicStateConditionSpec",
            (kind?,),
            Some(&fields!(py, "amount" => amount)),
        )?);
    }
    call(
        py,
        COND,
        "FixedPublicStateConditionSpec",
        (condition_kind(py, "ALL")?,),
        Some(&fields!(py, "schema_version" => 6, "terms" => tuple(py, &terms)?)),
    )
}

fn count_condition<'py>(
    py: Python<'py>,
    zone: &str,
    card_type: &str,
    amount: &Value<'py>,
    treasure: bool,
) -> PyResult<Value<'py>> {
    let query_kwargs = fields!(py, "zones" => (zone,), "types_all" => (card_type,));
    if treasure {
        query_kwargs.set_item("subtypes_all", ("treasure",))?;
    }
    let query = call(py, QUERIES, "ObjectQuerySpec", (), Some(&query_kwargs))?;
    let scope = attr(py, CHAR, "CharacteristicQuantityScope")?.getattr("CONTROLLER_ZONE")?;
    let q = call(
        py,
        CHAR,
        "CharacteristicQuantitySpec",
        (scope,),
        Some(&fields!(py, "query" => query)),
    )?;
    call(
        py,
        COND,
        "FixedPublicStateConditionSpec",
        (condition_kind(py, "QUERY_COUNT_AT_LEAST")?,),
        Some(&fields!(py, "amount" => amount, "schema_version" => 2, "quantity" => q)),
    )
}

fn distinct_demon_condition(py: Python<'_>) -> PyResult<Value<'_>> {
    let scope = attr(py, CHAR, "CharacteristicQuantityScope")?.getattr("CONTROLLER_ZONE")?;
    let reduction =
        attr(py, CHAR, "CharacteristicQuantityReduction")?.getattr("DISTINCT_PUBLIC_NAMES")?;
    let quantity = call(
        py,
        CHAR,
        "CharacteristicQuantitySpec",
        (scope,),
        Some(
            &fields!(py, "query" => attr(py, CHAR, "DISTINCT_DEMON_NAMES_QUERY")?,
            "schema_version" => 2, "reduction" => reduction),
        ),
    )?;
    call(
        py,
        COND,
        "FixedPublicStateConditionSpec",
        (condition_kind(py, "QUERY_COUNT_AT_LEAST")?,),
        Some(&fields!(py, "amount" => 4, "schema_version" => 2, "quantity" => quantity)),
    )
}

fn empty_hand_and_no_other_permanents(py: Python<'_>) -> PyResult<Value<'_>> {
    let query = call(
        py,
        QUERIES,
        "ObjectQuerySpec",
        (),
        Some(&fields!(py, "zones" => ("battlefield",))),
    )?;
    let scope = attr(py, CHAR, "CharacteristicQuantityScope")?.getattr("CONTROLLER_ZONE")?;
    let quantity = call(
        py,
        CHAR,
        "CharacteristicQuantitySpec",
        (scope,),
        Some(&fields!(py, "query" => query, "exclude_source" => true)),
    )?;
    let others = call(
        py,
        COND,
        "FixedPublicStateConditionSpec",
        (condition_kind(py, "QUERY_COUNT_AT_MOST")?,),
        Some(&fields!(py, "schema_version" => 2, "quantity" => quantity, "amount" => 0)),
    )?;
    let hand = call(
        py,
        COND,
        "FixedPublicStateConditionSpec",
        (condition_kind(py, "CONTROLLER_HAND_COUNT_AT_MOST")?,),
        Some(&fields!(py, "amount" => 0)),
    )?;
    call(
        py,
        COND,
        "FixedPublicStateConditionSpec",
        (condition_kind(py, "ALL")?,),
        Some(&fields!(py, "schema_version" => 6, "terms" => tuple(py, &[others, hand])?)),
    )
}

fn treasure_condition(py: Python<'_>) -> PyResult<Value<'_>> {
    count_condition(
        py,
        "battlefield",
        "artifact",
        &10i32.into_pyobject(py)?.into_any(),
        true,
    )
}

fn win_condition<'py>(condition: &Value<'py>) -> PyResult<Value<'py>> {
    let py = condition.py();
    let event = fields!(py, "field" => attr(py, COND, "FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD")?, "op" => "truthy",
        "value" => true, "condition" => condition.call_method0("to_dict")?);
    let upkeep = fields!(py, "all" => PyList::new(py, [event_equality(py, "step", "upkeep")?, event_equality(py, "player", "$source.controller")?])?);
    Ok(fields!(py, "all" => PyList::new(py, [upkeep, event])?).into_any())
}

fn admitted_condition(condition: &Value<'_>) -> PyResult<bool> {
    let py = condition.py();
    if condition_is(condition, "ALL")? {
        let amount = condition.getattr("terms")?.get_item(0)?.getattr("amount")?;
        if !truth(&amount)? {
            return condition.eq(empty_hand_and_no_other_permanents(py)?);
        }
        for resource in ["life", "cards in your hand"] {
            if condition.eq(exact_quantity(&amount, resource)?)? {
                return Ok(true);
            }
        }
        return Ok(false);
    }
    let amount = condition.getattr("amount")?;
    if !truth(&amount)? {
        return Ok(false);
    }
    if condition_is(condition, "CONTROLLER_LIFE_AT_LEAST")?
        || condition_is(condition, "SOURCE_COUNTER_AT_LEAST")?
        || condition.eq(treasure_condition(py)?)?
        || condition.eq(distinct_demon_condition(py)?)?
    {
        return Ok(true);
    }
    if !condition_is(condition, "QUERY_COUNT_AT_LEAST")? {
        return Ok(false);
    }
    for (zone, family) in [
        ("battlefield", "creature"),
        ("graveyard", "creature"),
        ("battlefield", "artifact"),
    ] {
        if condition.eq(count_condition(py, zone, family, &amount, false)?)? {
            return Ok(true);
        }
    }
    Ok(false)
}

fn condition_from_program<'py>(program: &Value<'py>) -> PyResult<Value<'py>> {
    let py = program.py();
    let shape = call(
        py,
        IMMUTABLE,
        "thaw_value",
        (call(
            py,
            IMMUTABLE,
            "freeze_value",
            (program.getattr("event_condition")?,),
            None,
        )?,),
        None,
    )?;
    let decode = || {
        let value = shape.get_item("all")?.get_item(1)?.get_item("condition")?;
        attr(py, COND, "FixedPublicStateConditionSpec")?.call_method1("from_dict", (value,))
    };
    let condition = decode().map_err(|cause| {
        if !(cause.is_instance_of::<PyValueError>(py)
            || cause.is_instance_of::<PyTypeError>(py)
            || cause.is_instance_of::<PyKeyError>(py)
            || cause.is_instance_of::<PyIndexError>(py))
        {
            return cause;
        }
        let wrapped = error("The upkeep win needs its typed intervening condition");
        wrapped.set_cause(py, Some(cause));
        wrapped
    })?;
    if !admitted_condition(&condition)? || !shape.eq(win_condition(&condition)?)? {
        return Err(error(
            "The upkeep win condition is outside the admitted live thresholds",
        ));
    }
    Ok(condition)
}

fn upkeep_condition_capabilities<'py>(condition: &Value<'py>) -> PyResult<Value<'py>> {
    let py = condition.py();
    let base = attr(py, RULES, "UPKEEP_GAME_WIN_CAPABILITIES")?;
    let mut required = values(&base)?;
    if condition_is(condition, "SOURCE_COUNTER_AT_LEAST")? {
        required.push(attr(py, RULES, "SOURCE_COUNTER_UPKEEP_WIN_CAPABILITY")?);
    } else if condition.eq(treasure_condition(py)?)? {
        required.push(attr(py, RULES, "UPKEEP_TREASURE_THRESHOLD_CAPABILITY")?);
    } else if condition.eq(distinct_demon_condition(py)?)? {
        required.push(attr(py, CHAR, "DISTINCT_PUBLIC_NAMES_CAPABILITY")?);
    }
    tuple(py, &required)
}

fn other_upkeep<'py>(program: &Value<'py>) -> PyResult<Value<'py>> {
    let py = program.py();
    if let Some(world) = world_dependencies(program)? {
        return Ok(world);
    }
    let deps = program.getattr("capability_dependencies")?;
    let effects = program.getattr("effects")?;
    let cov = program.getattr("coverage")?;
    if deps.contains(attr(py, RULES, "ARTIFACT_COPY_UPKEEP_WIN_CAPABILITY")?)?
        || uses_artifact(&effects)?
    {
        return artifact_runtime_dependencies(program);
    }
    let marked = get(&program.getattr("provenance")?, "template_id")?.eq(attr(
        py,
        RULES,
        "UPKEEP_GAME_WIN_TEMPLATE",
    )?)?;
    let explicit = attr(py, RULES, "SOURCE_COUNTER_UPKEEP_WIN_COVERAGE")?;
    let mut wins = false;
    for effect in effects.try_iter()? {
        if get(&effect?, "op")?.eq("win_game")? {
            wins = true;
            break;
        }
    }
    if !marked
        && !wins
        && !cov.contains(&explicit)?
        && !deps.contains(attr(py, RULES, "SOURCE_COUNTER_UPKEEP_WIN_CAPABILITY")?)?
    {
        return tuple(py, &[]);
    }
    if !marked
        || !call(
            py,
            IMMUTABLE,
            "thaw_value",
            (call(py, IMMUTABLE, "freeze_value", (effects,), None)?,),
            None,
        )?
        .eq(PyList::new(py, [make_win(&string(py, "$controller"))?])?)?
        || !source_event(program, "step.begin", "battlefield")?
        || truth(&program.getattr("handlers")?)?
        || !program.getattr("target_schema")?.is_none()
        || !program.getattr("cost_schema")?.is_none()
        || !cov.contains("intervening_condition")?
        || !cov.contains(attr(py, COND, "FIXED_PUBLIC_STATE_INTERVENING_COVERAGE")?)?
    {
        return Err(error(
            "An upkeep win requires its complete current controller trigger",
        ));
    }
    let condition = condition_from_program(program)?;
    if condition_is(&condition, "SOURCE_COUNTER_AT_LEAST")? {
        for required in attr(py, RULES, "SOURCE_COUNTER_UPKEEP_WIN_COVERAGES")?.try_iter()? {
            if !cov.contains(required?)? {
                return Err(error(
                    "A source-counter upkeep win requires its exact departure observation",
                ));
            }
        }
    } else if cov.contains(explicit)? {
        return Err(error(
            "Only a source-counter upkeep win uses the original counter observation",
        ));
    }
    upkeep_condition_capabilities(&condition)
}

fn valid_nonnegative(value: &Value<'_>) -> PyResult<bool> {
    Ok(value.get_type().is(&value.py().get_type::<PyInt>()) && !value.lt(0)?)
}

fn strict_name(value: &Value<'_>) -> PyResult<bool> {
    Ok(value.get_type().is(&value.py().get_type::<PyString>()) && value.len()? > 0)
}

fn original_observation<'py>(context: &Value<'py>) -> PyResult<(Value<'py>, Value<'py>)> {
    let py = context.py();
    let marker = attr(py, RULES, "SOURCE_COUNTER_UPKEEP_WIN_OBSERVATION")?;
    let observation = context.call_method1("get", (marker,))?;
    if !map(&observation)?
        || !exact_fields(&observation, &["counter", "departure_count", "subject"])?
    {
        return Err(error("Source-counter upkeep win has no sealed observation"));
    }
    let subject = get(&observation, "subject")?;
    let departure = get(&observation, "departure_count")?;
    if !strict_name(&get(&observation, "counter")?)?
        || (!departure.is_none() && !valid_nonnegative(&departure)?)
        || !map(&subject)?
        || !exact_fields(&subject, &["reference", "logical_object_id"])?
        || !strict_name(&get(&subject, "reference")?)?
        || !strict_name(&get(&subject, "logical_object_id")?)?
    {
        return Err(error(
            "Source-counter upkeep win has malformed observation facts",
        ));
    }
    Ok((observation, subject))
}

fn authenticated_count<'py>(
    host: &Value<'py>,
    program: &Value<'py>,
    context: &Value<'py>,
    controller: &Value<'py>,
    source: &Value<'py>,
) -> PyResult<bool> {
    let condition = condition_from_program(program)?;
    let (observed, subject) = original_observation(context)?;
    let logical = get(&subject, "logical_object_id")?;
    let pieces = logical.call_method1("rpartition", ("@",))?;
    let id = pieces.get_item(0)?;
    let old_controller = get(context, "intervening_condition_controller")?;
    let copy_from = get(context, "copied_from_stack")?;
    let players = host.getattr("state")?.getattr("players")?;
    let counter = get(&observed, "counter")?;
    if !get(context, "event")?.eq("step.begin")?
        || !get(context, "step")?.eq("upkeep")?
        || !get(context, "player")?.eq(&old_controller)?
        || !players.contains(&old_controller)?
        || !players.contains(controller)?
        || (copy_from.is_none() && !controller.eq(old_controller)?)
        || (context.contains("copied_from_stack")? && !strict_name(&copy_from)?)
        || !counter.eq(condition.getattr("counter_name")?)?
        || !logical.eq(get(context, "source_logical_object_id")?)?
        || !truth(&pieces.get_item(1)?)?
        || !truth(&pieces.get_item(2)?.call_method0("isdigit")?)?
        || !id.eq(source)?
    {
        return Err(error(
            "Source-counter upkeep win changed its original source or upkeep",
        ));
    }
    let card = host
        .getattr("state")?
        .getattr("cards")?
        .call_method1("get", (id,))?;
    let mut count = get(&observed, "departure_count")?;
    if !card.is_none()
        && card.getattr("zone")?.eq("battlefield")?
        && card.getattr("ref")?.eq(get(&subject, "reference")?)?
        && card.getattr("logical_object_id")?.eq(logical)?
    {
        count = card
            .getattr("counters")?
            .call_method1("get", (counter, 0))?;
    }
    if !valid_nonnegative(&count)? {
        return Err(error(
            "The original source's current or final counter count is unavailable",
        ));
    }
    count.ge(condition.getattr("amount")?)
}

#[pyclass]
pub(crate) struct VictoryScope;

#[pymethods]
impl VictoryScope {
    #[staticmethod]
    fn world_instruction(py: Python<'_>) -> PyResult<Value<'_>> {
        world_win(py)
    }
    #[staticmethod]
    fn bind_world<'py>(
        host: &Value<'py>,
        item: &Value<'py>,
        effect: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        resolving_world_win(host, item, effect)
    }
    #[staticmethod]
    fn artifact_copy_upkeep_win_instructions(py: Python<'_>) -> PyResult<Value<'_>> {
        old_artifact_instructions(py)
    }
    #[staticmethod]
    fn uses_artifact_copy_upkeep_win(effects: &Value<'_>) -> PyResult<bool> {
        uses_artifact(effects)
    }
    #[staticmethod]
    fn artifact_copy_upkeep_win_node_capabilities<'py>(
        effects: &Value<'py>,
        target: &Value<'py>,
        cost: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        artifact_node_dependencies(effects, target, cost)
    }
    #[staticmethod]
    fn artifact_copy_upkeep_win_runtime_dependencies<'py>(
        program: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        artifact_runtime_dependencies(program)
    }
    #[staticmethod]
    fn bind_shared_artifact_name_win<'py>(
        host: &Value<'py>,
        item: &Value<'py>,
        effect: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        bind_original_artifact(host, item, effect)
    }
    #[staticmethod]
    fn exact_controller_quantity_win_condition<'py>(
        resource: &str,
        amount: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        exact_quantity(amount, resource)
    }
    #[staticmethod]
    fn count_win_condition<'py>(
        zone: &str,
        card_type: &str,
        amount: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        count_condition(amount.py(), zone, card_type, amount, false)
    }
    #[staticmethod]
    fn distinct_demon_upkeep_win_condition<'py>(
        py: Python<'py>,
        text: &str,
    ) -> PyResult<Option<Value<'py>>> {
        if !text.eq_ignore_ascii_case("you control four or more Demons with different names") {
            return Ok(None);
        }
        distinct_demon_condition(py).map(Some)
    }
    #[staticmethod]
    fn treasure_count_win_condition(py: Python<'_>) -> PyResult<Value<'_>> {
        treasure_condition(py)
    }
    #[staticmethod]
    fn empty_hand_and_no_other_permanents_condition(py: Python<'_>) -> PyResult<Value<'_>> {
        empty_hand_and_no_other_permanents(py)
    }
    #[staticmethod]
    fn upkeep_game_win_capabilities<'py>(condition: &Value<'py>) -> PyResult<Value<'py>> {
        upkeep_condition_capabilities(condition)
    }
    #[staticmethod]
    fn upkeep_game_win_effect(py: Python<'_>) -> PyResult<Value<'_>> {
        make_win(&string(py, "$controller"))
    }
    #[staticmethod]
    fn upkeep_game_win_condition<'py>(condition: &Value<'py>) -> PyResult<Value<'py>> {
        win_condition(condition)
    }
    #[staticmethod]
    fn upkeep_game_win_runtime_dependencies<'py>(program: &Value<'py>) -> PyResult<Value<'py>> {
        other_upkeep(program)
    }
    #[staticmethod]
    fn is_closed_upkeep_game_win_program(program: &Value<'_>) -> PyResult<bool> {
        let py = program.py();
        let needed = match other_upkeep(program) {
            Ok(result) => result,
            Err(err)
                if err.is_instance_of::<PyTypeError>(py)
                    || err.is_instance_of::<PyValueError>(py) =>
            {
                return Ok(false);
            }
            Err(err) => return Err(err),
        };
        if !truth(&needed)? {
            return Ok(false);
        }
        let proposed = program.getattr("capability_dependencies")?;
        for cap in needed.try_iter()? {
            if !proposed.contains(cap?)? {
                return Ok(false);
            }
        }
        Ok(true)
    }
    #[staticmethod]
    fn source_counter_upkeep_win_context<'py>(
        source: &Value<'py>,
        program: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        let py = source.py();
        let coverage = attr(py, RULES, "SOURCE_COUNTER_UPKEEP_WIN_COVERAGE")?;
        if !program.getattr("coverage")?.contains(coverage)? {
            return Ok(PyDict::new(py).into_any());
        }
        let condition = condition_from_program(program)?;
        let subject = fields!(py, "reference" => source.getattr("ref")?, "logical_object_id" => source.getattr("logical_object_id")?);
        let observed = fields!(py, "counter" => condition.getattr("counter_name")?, "departure_count" => py.None(), "subject" => subject);
        let context = PyDict::new(py);
        context.set_item(
            attr(py, RULES, "SOURCE_COUNTER_UPKEEP_WIN_OBSERVATION")?,
            observed,
        )?;
        Ok(context.into_any())
    }
    #[staticmethod]
    fn source_counter_upkeep_win_observation<'py>(
        context: &Value<'py>,
    ) -> PyResult<(Value<'py>, Value<'py>)> {
        original_observation(context)
    }
    #[staticmethod]
    fn recheck_source_counter_upkeep_win<'py>(
        host: &Value<'py>,
        program: &Value<'py>,
        context: &Value<'py>,
        controller: &Value<'py>,
        source: &Value<'py>,
    ) -> PyResult<bool> {
        authenticated_count(host, program, context, controller, source)
    }
}
